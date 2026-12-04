import logging
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, render_template, request

from config import Config, log_config_summary, mask_email
from progress import get_step, set_step
from scheduler import start_scheduler
from scraper import scrape_catalog
from shop_client import ShopClient, ShopError, _snippet
from storage import load_snapshot, save_snapshot

logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("matcha_killer")
log_config_summary(logger)

APP_VERSION = "2026-12-04-web-login-complete"

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 86400

check_lock = threading.Lock()
state_lock = threading.Lock()

products_state = []
web_credentials = {
    "email": "",
    "password": "",
}

runtime = {
    "is_checking": False,
    "logged_in": False,
    "active_account": mask_email(Config.MARUKYU_EMAIL),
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


def _effective_credentials():
    with state_lock:
        email = web_credentials["email"].strip() or Config.MARUKYU_EMAIL
        password = web_credentials["password"] or Config.MARUKYU_PASSWORD
    return email, password


def _has_credentials():
    email, password = _effective_credentials()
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

    email, password = _effective_credentials()
    live_diag = []
    with state_lock:
        runtime["is_checking"] = True
        runtime["last_started"] = time.time()
        runtime["last_error"] = None
        runtime["diagnostics"] = live_diag
        runtime["active_account"] = mask_email(email)
    set_step("準備中")

    try:
        if not (email and password):
            raise ShopError("尚未設定官網帳號密碼；請先在上方輸入丸久小山園帳號與密碼登入。")

        result, diag = scrape_catalog(
            on_progress=_publish_partial,
            email=email,
            password=password,
            diag=live_diag,
        )
        fresh = result["products"]
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with state_lock:
            products_state[:] = fresh
            runtime.update(
                logged_in=bool(result.get("logged_in", True)),
                last_checked=now,
                last_error=None,
                source="live",
                diagnostics=list(diag[-20:]),
            )
        save_snapshot(fresh, now, "live")
        logger.info("檢查完成：%s 個商品", len(fresh))
        return True, "官網登入成功，庫存資料已更新"
    except Exception as exc:
        logger.exception("庫存檢查失敗")
        exc_diag = getattr(exc, "diag", None)
        merged = list(exc_diag) if exc_diag else list(live_diag)
        with state_lock:
            runtime["logged_in"] = False
            runtime["last_error"] = f"{type(exc).__name__}: {exc}"
            runtime["diagnostics"] = merged[-20:]
        return False, str(exc)
    finally:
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
        snap["diagnostics"] = list(runtime["diagnostics"])[-20:]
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
        "credentials_configured": _has_credentials(),
    }


@app.get("/")
def index():
    return render_template("index.html", app_name=Config.APP_NAME)


@app.post("/api/login")
def api_login():
    """接收網頁端輸入的官網帳密，保存於記憶體並立即觸發登入與商品抓取。"""
    payload = request.get_json(silent=True) or request.form or {}
    email = str(payload.get("username") or payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    if not email or not password:
        return jsonify({"status": "error", "message": "請輸入官網帳號與密碼"}), 400

    with state_lock:
        web_credentials["email"] = email
        web_credentials["password"] = password
        runtime["active_account"] = mask_email(email)
        runtime["last_error"] = None

    if not check_lock.acquire(blocking=False):
        return jsonify({
            "status": "already_running",
            "message": "已更新帳密；上一輪檢查正在結束中，請稍候或再次點擊檢查",
        }), 202

    threading.Thread(target=check_worker, daemon=True, name="web-login-check").start()
    return jsonify({
        "status": "started",
        "message": f"已接收帳號 {mask_email(email)}，Render 正在登入官網並抓取商品…",
    }), 202


@app.post("/api/logout")
def api_logout():
    with state_lock:
        web_credentials["email"] = ""
        web_credentials["password"] = ""
        runtime["logged_in"] = False
        runtime["active_account"] = mask_email(Config.MARUKYU_EMAIL)
    return jsonify({"status": "ok", "message": "已清除網頁暫存的官網登入帳密"})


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
    if not _has_credentials():
        return jsonify({"status": "missing_credentials", "message": "請先在上方輸入官網帳號與密碼登入"}), 400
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
    """不登入，只用 Render 的連線打一次官網登入頁，回報官網回應狀況。"""
    started = time.time()
    client = ShopClient()
    try:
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
        snap["diagnostics"] = list(runtime["diagnostics"])[-20:]
    snap["progress"] = get_step()
    snap.pop("last_started", None)
    return jsonify({
        "status": "ok",
        "version": APP_VERSION,
        "app": Config.APP_NAME,
        "products": len(products_state),
        "credentials_configured": _has_credentials(),
        **snap,
    })


def create_app():
    return app


if Config.ENABLE_SCHEDULER:
    start_scheduler(perform_check, Config.CHECK_INTERVAL)

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=False, threaded=True, use_reloader=False)
