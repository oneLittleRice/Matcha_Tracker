import logging
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, render_template, request

from config import Config
from progress import get_step, set_step
from scheduler import start_scheduler
from scraper import scrape_catalog
from shop_client import ShopError, credentials_configured
from storage import load_snapshot, save_snapshot

logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("matcha_killer")

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

check_lock = threading.Lock()
state_lock = threading.Lock()

products_state = []
runtime = {
    "is_checking": False,
    "last_error": None,
    "last_checked": None,
    "source": "not_checked",
    "diagnostics": [],
    "last_started": 0.0,
}

# 啟動時先載入上次的快照，打開頁面就有資料可看
_snap = load_snapshot()
if _snap:
    products_state[:] = _snap["products"]
    runtime["last_checked"] = _snap.get("last_checked")
    runtime["source"] = "snapshot"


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

    with state_lock:
        runtime["is_checking"] = True
        runtime["last_started"] = time.time()
    set_step("準備中")
    try:
        if not credentials_configured():
            raise ShopError("Render 尚未設定 MARUKYU_EMAIL / MARUKYU_PASSWORD。")
        result, diag = scrape_catalog(on_progress=_publish_partial)
        fresh = result["products"]
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with state_lock:
            products_state[:] = fresh
            runtime.update(last_checked=now, last_error=None, source="live", diagnostics=diag[-12:])
        save_snapshot(fresh, now, "live")
        logger.info("檢查完成：%s 個商品", len(fresh))
        return True, "庫存資料已更新"
    except Exception as exc:
        logger.exception("庫存檢查失敗")
        with state_lock:
            runtime["last_error"] = f"{type(exc).__name__}: {exc}"
            runtime["diagnostics"] = list(getattr(exc, "diag", []))[-12:]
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
        products = [dict(p, variants=[dict(v) for v in p.get("variants", [])]) for p in products_state]
        snap = dict(runtime)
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
        "credentials_configured": credentials_configured(),
    }


@app.get("/")
def index():
    return render_template("index.html", app_name=Config.APP_NAME)


@app.get("/api/status")
def api_status():
    return jsonify(dashboard_snapshot())


@app.get("/api/search")
def api_search():
    keyword = request.args.get("q", "").strip().casefold()
    products = dashboard_snapshot()["products"]
    if keyword:
        products = [
            p for p in products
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


@app.get("/health")
def health():
    with state_lock:
        snap = dict(runtime)
    snap["progress"] = get_step()
    snap.pop("last_started", None)
    return jsonify({"status": "ok", "app": Config.APP_NAME, "products": len(products_state), **snap})


def create_app():
    return app


# gunicorn 以 `main:app` 匯入時不會執行 __main__，排程要在模組載入時啟動。
# 排程第一輪立即檢查，部署完成後不用按按鈕就會開始抓資料。
if Config.ENABLE_SCHEDULER:
    start_scheduler(perform_check, Config.CHECK_INTERVAL)

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=False, threaded=True, use_reloader=False)
