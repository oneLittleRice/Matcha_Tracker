import hmac
import logging
import os
import threading
import time
from datetime import datetime
from functools import wraps

from flask import Flask, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config, log_config_summary, mask_email, sanitize_log_text
from progress import get_step, set_step
from scheduler import start_scheduler
from scraper import scrape_catalog
from shop_client import ShopClient, ShopError, _snippet
from storage import load_snapshot, save_snapshot

logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("matcha_killer")
log_config_summary(logger)

APP_VERSION = "2026-12-04-secure-hybrid-v2"

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config["JSON_AS_ASCII"] = False
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 86400
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 限制最大請求 2MB 防 DoS

check_lock = threading.Lock()
state_lock = threading.Lock()
rate_lock = threading.Lock()

# 簡易記憶體速率限制與暴力破解防護
_ip_attempts: dict[str, list[float]] = {}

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
    "last_error_step": None,
    "last_checked": None,
    "source": "not_checked",
    "client_ip_hint": "",
    "diagnostics": [],
    "last_started": 0.0,
}

_snap = load_snapshot()
if _snap:
    products_state[:] = _snap["products"]
    runtime["last_checked"] = _snap.get("last_checked")
    runtime["source"] = _snap.get("source", "snapshot")
    runtime["client_ip_hint"] = _snap.get("client_ip_hint", "")


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _mask_ip(ip: str) -> str:
    if "." in ip:
        parts = ip.split(".")
        if len(parts) == 4:
            return f"{parts[0]}.{parts[1]}.*.*"
    if ":" in ip:
        return ip[:8] + ":****"
    return ip


def _is_rate_limited(ip: str, max_hits: int = 15, window_sec: int = 60) -> bool:
    now = time.time()
    with rate_lock:
        history = [t for t in _ip_attempts.get(ip, []) if now - t < window_sec]
        if len(history) >= max_hits:
            _ip_attempts[ip] = history
            return True
        history.append(now)
        _ip_attempts[ip] = history
        return False


def _verify_passcode_if_required() -> bool:
    if not Config.DASHBOARD_PASSCODE:
        return True
    provided = (
        request.headers.get("X-Dashboard-Passcode")
        or request.args.get("passcode")
        or (request.get_json(silent=True) or {}).get("passcode")
        or ""
    )
    return hmac.compare_digest(str(provided), Config.DASHBOARD_PASSCODE)


def require_dashboard_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        ip = _client_ip()
        if _is_rate_limited(ip, max_hits=30, window_sec=60):
            return jsonify({"status": "rate_limited", "message": "請求過於頻繁，請稍後再試"}), 429
        if not _verify_passcode_if_required():
            return jsonify({"status": "unauthorized", "message": "需要管理存取密碼 (DASHBOARD_PASSCODE)"}), 401
        return fn(*args, **kwargs)
    return wrapper


@app.after_request
def add_security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' https: data:; "
        "connect-src 'self';"
    )
    return resp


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
        runtime["last_error_step"] = None
        runtime["diagnostics"] = live_diag
        runtime["active_account"] = mask_email(email)
    set_step("準備中")

    try:
        if not (email and password):
            raise ShopError(
                "尚未設定官網帳號密碼；請在網頁上方登入，或使用本機 IP 代理工具 (local_agent.py) 同步。",
                step="參數防呆",
            )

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
                last_error_step=None,
                source="render_live",
                client_ip_hint="Render 雲端 IP",
                diagnostics=list(diag[-25:]),
            )
        save_snapshot(fresh, now, "render_live", "Render 雲端 IP")
        logger.info("檢查完成：%s 個商品", len(fresh))
        return True, "官網登入成功，庫存資料已更新"
    except Exception as exc:
        safe_err = sanitize_log_text(f"{type(exc).__name__}: {exc}", [password])
        err_step = getattr(exc, "step", "未知步驟")
        logger.error("庫存檢查失敗 [步驟=%s]: %s", err_step, safe_err)
        exc_diag = getattr(exc, "diag", None)
        merged = list(exc_diag) if exc_diag else list(live_diag)
        with state_lock:
            runtime["logged_in"] = False
            runtime["last_error"] = safe_err
            runtime["last_error_step"] = err_step
            runtime["diagnostics"] = merged[-25:]
        return False, safe_err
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
        snap["diagnostics"] = list(runtime["diagnostics"])[-25:]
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
        "passcode_required": bool(Config.DASHBOARD_PASSCODE),
        "viewer_ip": _mask_ip(_client_ip()),
    }


@app.get("/")
def index():
    return render_template(
        "index.html",
        app_name=Config.APP_NAME,
        passcode_required=bool(Config.DASHBOARD_PASSCODE),
    )


@app.post("/api/login")
@require_dashboard_auth
def api_login():
    """接收網頁端輸入的官網帳密，僅保存於記憶體並立即觸發登入與商品抓取。"""
    payload = request.get_json(silent=True) or request.form or {}
    email = str(payload.get("username") or payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    if not email or not password:
        return jsonify({"status": "error", "message": "請輸入官網帳號與密碼"}), 400
    if "@" not in email or len(email) > 120 or len(password) > 128:
        return jsonify({"status": "error", "message": "帳號或密碼格式不正確"}), 400

    with state_lock:
        web_credentials["email"] = email
        web_credentials["password"] = password
        runtime["active_account"] = mask_email(email)
        runtime["last_error"] = None
        runtime["last_error_step"] = None

    if not check_lock.acquire(blocking=False):
        return jsonify({
            "status": "already_running",
            "message": "已更新帳密；上一輪檢查正在結束中，請稍候或再次點擊檢查",
        }), 202

    threading.Thread(target=check_worker, daemon=True, name="web-login-check").start()
    return jsonify({
        "status": "started",
        "message": f"已接收帳號 {mask_email(email)}，正在執行步驟化登入並記錄診斷 Log…",
    }), 202


@app.post("/api/logout")
@require_dashboard_auth
def api_logout():
    with state_lock:
        web_credentials["email"] = ""
        web_credentials["password"] = ""
        runtime["logged_in"] = False
        runtime["active_account"] = mask_email(Config.MARUKYU_EMAIL)
    return jsonify({"status": "ok", "message": "已清除記憶體中的官網登入帳密"})


@app.post("/api/ingest")
def api_ingest():
    """
    安全接收端點：讓使用者在自己電腦（家用/手機 IP）登入丸久小山園後，
    將抓取結果安全推送到 Render 進行渲染。帳號密碼完全不經過 Render。
    """
    ip = _client_ip()
    if _is_rate_limited(ip, max_hits=10, window_sec=60):
        return jsonify({"status": "rate_limited", "message": "推送過於頻繁"}), 429

    if Config.ALLOWED_PUSH_IPS and ip not in Config.ALLOWED_PUSH_IPS:
        logger.warning("[資安攔截] 拒絕非白名單 IP 推送: %s", _mask_ip(ip))
        return jsonify({"status": "forbidden", "message": "來源 IP 不在允許白名單內"}), 403

    token = request.headers.get("X-Ingest-Token", "")
    if not token or not hmac.compare_digest(token, Config.INGEST_SECRET_TOKEN):
        logger.warning("[資安攔截] /api/ingest Token 驗證失敗，來源 IP=%s", _mask_ip(ip))
        return jsonify({"status": "unauthorized", "message": "INGEST_SECRET_TOKEN 驗證失敗"}), 401

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("products"), list):
        return jsonify({"status": "bad_request", "message": "JSON 格式錯誤，缺少 products 陣列"}), 400

    products = payload["products"]
    now = str(payload.get("last_checked") or datetime.now().astimezone().isoformat(timespec="seconds"))
    account_hint = str(payload.get("active_account") or "本機 IP 代理")
    diag = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), list) else []
    masked_sender = _mask_ip(ip)

    diag.append({
        "time": time.strftime("%H:%M:%S"),
        "step": "7.Render雲端接收渲染",
        "ok": True,
        "detail": f"已成功接收來自本機 IP ({masked_sender}) 的 {len(products)} 筆商品資料",
    })

    with state_lock:
        products_state[:] = products
        runtime.update(
            logged_in=bool(payload.get("logged_in", True)),
            last_checked=now,
            last_error=None,
            last_error_step=None,
            source="local_ip_push",
            client_ip_hint=masked_sender,
            active_account=account_hint,
            diagnostics=diag[-25:],
        )

    save_snapshot(products, now, "local_ip_push", masked_sender)
    logger.info("已透過 /api/ingest 接收來自 %s 的 %s 項商品資料", masked_sender, len(products))
    return jsonify({"status": "ok", "received_products": len(products)}), 200


@app.get("/api/status")
@require_dashboard_auth
def api_status():
    return jsonify(dashboard_snapshot())


@app.get("/api/search")
@require_dashboard_auth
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
@require_dashboard_auth
def api_check():
    if not Config.ENABLE_MANUAL_CHECK:
        return jsonify({"status": "disabled", "message": "手動檢查功能已停用"}), 403
    if not _has_credentials():
        return jsonify({
            "status": "missing_credentials",
            "message": "尚未設定帳密；請先登入，或在本機執行 local_agent.py 透過自己網路 IP 登入同步",
        }), 400
    with state_lock:
        wait = Config.MANUAL_CHECK_COOLDOWN - (time.time() - runtime["last_started"])
    if wait > 0 and not runtime["is_checking"]:
        return jsonify({"status": "cooldown", "message": f"請等 {int(wait) + 1} 秒後再檢查"}), 429
    if not check_lock.acquire(blocking=False):
        return jsonify({"status": "already_running", "message": "目前已有檢查在執行，結果會自動更新"}), 409
    threading.Thread(target=check_worker, daemon=True, name="manual-stock-check").start()
    return jsonify({"status": "started", "message": "已開始檢查"}), 202


@app.get("/api/probe")
@require_dashboard_auth
def api_probe():
    """不登入，只用目前伺服器連線探測官網登入頁，回報防火牆、表單欄位與驗證碼狀況。"""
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
            "has_email_or_user_input": any(k in lower for k in ('name="email"', 'name="username"', 'type="email"')),
            "has_password_form": 'type="password"' in lower,
            "has_captcha_marker": any(m in lower for m in ("g-recaptcha", "h-captcha", "cf-turnstile")),
            "page_text": _snippet(text, 260),
            "diagnostics": client.diag,
        }
    except ShopError as exc:
        info = {
            "ok": False,
            "elapsed_seconds": round(time.time() - started, 1),
            "error": str(exc),
            "diagnostics": client.diag,
        }
    return jsonify(info)


@app.get("/health")
def health():
    with state_lock:
        snap = dict(runtime)
    snap["progress"] = get_step()
    snap.pop("last_started", None)
    snap.pop("diagnostics", None)  # /health 公開端點不暴露詳細診斷資訊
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
