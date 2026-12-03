import logging
import threading
from datetime import datetime

from flask import Flask, jsonify, render_template, request

from config import Config
from scraper import scrape_catalog
from auth_client import credentials_configured
from scheduler import start_scheduler
from progress import get_step, set_step

logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("matcha_killer")

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

check_lock = threading.Lock()
state_lock = threading.Lock()

# 所有商品資料只存在目前 Flask 程序的記憶體中；重啟後會回到未知狀態。
products_state = []

runtime = {
    "is_checking": False,
    "last_error": None,
    "last_checked": None,
    "source": "not_checked",
}

def perform_check(lock_already_acquired=False):
    acquired_here = False
    if not lock_already_acquired:
        acquired_here = check_lock.acquire(blocking=False)
        if not acquired_here:
            return False, "已有檢查程序執行中"

    with state_lock:
        runtime["is_checking"] = True
    set_step("啟動瀏覽器")
    try:
        if not credentials_configured():
            raise RuntimeError("Render 尚未設定 MARUKYU_EMAIL / MARUKYU_PASSWORD。")
        result = scrape_catalog()
        fresh_products = result.get("products", [])
        if not fresh_products:
            raise RuntimeError(result.get("message") or "沒有取得可確認的商品資料")

        source = result.get("source", "unknown")
        for product in fresh_products:
            product["source"] = source

        with state_lock:
            products_state[:] = fresh_products
            runtime["last_checked"] = datetime.now().astimezone().isoformat(timespec="seconds")
            runtime["last_error"] = None
            runtime["source"] = source

        logger.info("檢查完成：%s 個商品", len(fresh_products))
        return True, "庫存資料已更新（僅暫存於記憶體）"
    except Exception as exc:
        logger.exception("庫存檢查失敗")
        with state_lock:
            runtime["last_error"] = f"{type(exc).__name__}: {exc}"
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
        snapshot_runtime = dict(runtime)
    snapshot_runtime["progress"] = get_step()

    in_stock = sum(1 for p in products if p.get("stock_status") == "in_stock")
    out_of_stock = sum(1 for p in products if p.get("stock_status") == "out_of_stock")
    unknown = len(products) - in_stock - out_of_stock
    return {
        "products": products,
        "total_products": len(products),
        "in_stock": in_stock,
        "out_of_stock": out_of_stock,
        "unknown": unknown,
        "last_checked": snapshot_runtime.get("last_checked"),
        "runtime": snapshot_runtime,
        "app_name": Config.APP_NAME,
        "storage": "memory_only",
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
    if not check_lock.acquire(blocking=False):
        return jsonify({"status": "already_running", "message": "目前已有檢查程序執行中"}), 409
    thread = threading.Thread(
        target=check_worker, daemon=True, name="manual-stock-check"
    )
    thread.start()
    return jsonify({"status": "started", "message": "已開始檢查"}), 202

@app.get("/health")
def health():
    with state_lock:
        snapshot = dict(runtime)
    snapshot["progress"] = get_step()
    return jsonify({"status": "ok", "app": Config.APP_NAME, **snapshot})

def create_app():
    return app


# gunicorn 以 `main:app` 匯入時不會執行 __main__，所以排程要在模組載入時啟動。
# 排程第一輪會立刻檢查一次，部署完成後不用手動按按鈕就會有資料。
if Config.ENABLE_SCHEDULER:
    start_scheduler(perform_check, Config.CHECK_INTERVAL)

if __name__ == "__main__":
    create_app()
    app.run(
        host=Config.HOST,
        port=Config.PORT,
        debug=False,
        threaded=True,
        use_reloader=False,
    )
