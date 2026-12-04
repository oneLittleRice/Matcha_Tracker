import logging
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, render_template, request

from config import Config
from progress import get_step, set_step
from scheduler import start_scheduler
from scraper import scrape_catalog
from shop_client import ShopClient, ShopError, credentials_configured, _snippet
from storage import load_snapshot, save_snapshot

logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("matcha_killer")

APP_VERSION = "2026-12-04-web-login-relay"

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 86400

check_lock = threading.Lock()
state_lock = threading.Lock()

products_state = []
# 僅存放在記憶體中的使用者輸入帳密（不會寫入磁碟或回傳給前端）
session_creds = {
    "email": "",
    "password": "",
}

runtime = {
    "is_checking": False,
    "last_error": None,
    "last_checked": None,
    "source": "not_checked",
    "diagnostics": [],
    "last_started": 0.0,
}

_snap = load_snapshot()
if _snap:
    products_state[:] = _snap["products"]
    runtime["last_checked"] = _snap.get("last_checked")
    runtime["source"] = "snapshot"


def _get_active_credentials():
    with state_lock:
        email = session_creds["email"].strip() or Config.MARUKYU_EMAIL
        password = session_creds["password"] or Config.MARUKYU_PASSWORD
    return email, password


def _has_any_credentials():
    email, password = _get_active_credentials()
    return bool(email and password)


def _publish_partial(products, note):
    with state_lock:
        products_state[:] = [dict(p) for p in products]
        runtime["source"] = note


def perform_check(lock_already_acquired=False):
    acquired_here = False
    if not lock_already_acquired:
        acquired_here = check_lock.acquire(blocking=False)
        if not acquired_here:
            return False, "已有檢查程序執行中"

    live_diag = []
    with state_lock:
        runtime["is_checking"] = True
        runtime["last_started"] = time.time()
        runtime["diagnostics"] = live_diag
    set_step("準備中")

    email, password = _get_active_credentials()
    orig_email, orig_password = Config.MARUKYU_EMAIL, Config.MARUKYU_PASSWORD

    try:
        if not (email and password):
            raise ShopError("尚未提供官網帳號或密碼（請在網頁登入或設定環境變數）。")

        # 暫時將本次要使用的帳密套用到 Config，讓現有 ShopClient / scrape_catalog 直接讀取
        Config.MARUKYU_EMAIL = email
        Config.MARUKYU_PASSWORD = password

        result, diag = scrape_catalog(on_progress=_publish_partial)
        fresh = result["products"]
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with state_lock:
            products_state[:] = fresh
            runtime.update(
                last_checked=now,
                last_error=None,
                source="live",
                diagnostics=list(diag)[-15:],
            )
        save_snapshot(fresh, now, "live")
        logger.info("檢查完成：%s 個商品", len(fresh))
        return True, "庫存資料已更新"
    except Exception as exc:
        logger.exception("庫存檢查失敗")
        exc_diag = getattr(exc, "diag", None)
        merged = list(exc_diag) if exc_diag else list(live_diag)
        with state_lock:
            runtime["last_error"] = f"{type(exc).__name__}: {exc}"
            runtime["diagnostics"] = merged[-15:]
        return False, str(exc)
    finally:
        # 還原原始環境變數組態，避免殘留
        Config.MARUKYU_EMAIL = orig_email
        Config.MARUKYU_PASSWORD = orig_password
        set_step("idle")
        with state_lock:
            runtime["is_checking"] = False
        if lock_already_acquired or acquired_here:
            check_lock.release()


def check_worker():
    perform_check(lock_already_acquired=True)


def dashboard_snapshot():
    with state_lock:
        products = [
            dict(p, variants=[dict(v) for v in p.get("variants", [])])
            for p in products_state
        ]
        snap = dict(runtime)
        snap["diagnostics"] = list(runtime["diagnostics"])[-15:]
    snap["progress"] = get_step()
    snap.pop("last_started", None)
    in_stock = sum(1 for p in products if p.get("stock_status") == "in_stock")
    out_of_stock = sum(1 for p in products if p.get("stock_status") == "out_of_stock")
    return {
        "products": products,
        "total_products": len(products),
        "in_stock": in_stock,
        "out_of_stock": out_of_stock,
        "unknown": len(products) - in_stock - out_of_stock,
        "last_checked": snap.get("last_checked"),
        "runtime": snap,
        "app_name": Config.APP_NAME,
        "credentials_configured": _has_any_credentials() or credentials_configured(),
    }


@app.get("/")
def index():
    return render_template("index.html", app_name=Config.APP_NAME)


@app.post("/api/login")
def api_login():
    """接收前端表單送來的官網帳密並立即觸發一次登入與庫存檢查。"""
    payload = request.get_json(silent=True) or request.form or {}
    email = str(payload.get("username") or payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    if not email or not password:
        return jsonify({"status": "error", "message": "請輸入帳號與密碼"}), 400

    with state_lock:
        session_creds["email"] = email
        session_creds["password"] = password

    if not check_lock.acquire(blocking=False):
        return jsonify({"status": "already_running", "message": "已更新帳密，目前有檢查程序執行中"}), 202

    threading.Thread(target=check_worker, daemon=True, name="web-login-check").start()
    return jsonify({"status": "started", "message": "已接收帳密，正在前往官網登入並抓取商品"}), 202


@app.get("/api/status")
def api_status():
    return jsonify(dashboard_snapshot())


@app.get("/api/search")
def api_search():
    keyword = request.args.get("q", "").strip().casefold()
    products = dashboard_snapshot()["products"]
    if keyword:
        products = [
            p
            for p in products
            if keyword in p.get("name", "").casefold()
            or any(keyword in str(v.get("name", "")).casefold() for v in p.get("variants", []))
        ]
    return jsonify(products)


@app.post("/api/check")
def api_check():
    if not Config.ENABLE_MANUAL_CHECK:
        return jsonify({"status": "disabled", "message": "手動檢查功能已停用"}), 403
    with state_lock:
        wait = Config.MANUAL_CHECK_COOLDOWN - (time.time() - runtime["last_started"])
    if wait > 0 and not runtime["is_checking"]:
        return jsonify({"status": "cooldown", "message": f"請等 {int(wait) + 1} 秒後再檢查"}), 429
    if not check_lock.acquire(blocking=False):
        return jsonify({"status": "already_running", "message": "目前已有檢查在執行，結果會自動更新"}), 409
    threading.Thread(target=check_worker, daemon=True, name="manual-stock-check").start()
    return jsonify({"status": "started", "message": "已開始檢查"}), 202


@app.get("/api/probe")
def api_probe():
    started = time.time()
    client = ShopClient()
    try:
        if hasattr(client, "_request"):
            resp = client._request("GET", Config.ACCOUNT_URL, "探測登入頁")
        else:
            resp = client.get(Config.ACCOUNT_URL, "探測登入頁")
        text = resp.text
        lower = text.lower().replace("'", '"')
        info = {
            "ok": resp.status_code < 400,
            "status_code": resp.status_code,
            "elapsed_seconds": round(time.time() - started, 1),
            "final_url": resp.url,
            "server": resp.headers.get("Server"),
            "via_cloudflare": "cf-ray" in {k.lower() for k in resp.headers},
            "content_length": len(text),
            "has_username_input": 'name="username"' in lower,
            "has_password_form": 'type="password"' in lower,
            "has_captcha_marker": any(m in lower for m in ("g-recaptcha", "h-captcha", "cf-turnstile")),
            "page_text": _snippet(text, 300),
        }
    except ShopError as exc:
        info = {
            "ok": False,
            "elapsed_seconds": round(time.time() - started, 1),
            "error": str(exc),
        }
    return jsonify(info)


@app.get("/health")
def health():
    with state_lock:
        snap = dict(runtime)
    snap["progress"] = get_step()
    snap.pop("last_started", None)
    return jsonify(
        {
            "status": "ok",
            "version": APP_VERSION,
            "app": Config.APP_NAME,
            "products": len(products_state),
            **snap,
        }
    )


def create_app():
    return app


if Config.ENABLE_SCHEDULER:
    start_scheduler(perform_check, Config.CHECK_INTERVAL)

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=False, threaded=True, use_reloader=False)