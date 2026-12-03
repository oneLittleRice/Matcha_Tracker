
import os
import re
import threading
import time
import logging

from datetime import datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template


# ==========================================
# 1. Flask 設定
# ==========================================

app = Flask(__name__)

TARGET_URL = (
    "https://www.marukyu-koyamaen.co.jp/"
    "english/shop/products/catalog/matcha?viewall=1"
)

CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "180"))

REQUEST_TIMEOUT = 30

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==========================================
# 2. 監控狀態
# ==========================================

state = {
    "last_checked": None,
    "is_checking": False,
    "products": [],
    "error": None,
    "total_products": 0,
    "in_stock": 0,
    "out_of_stock": 0,
    "unknown": 0,
}

lock = threading.Lock()


# ==========================================
# 3. HTTP Session
# ==========================================

session = requests.Session()

session.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
})


# ==========================================
# 4. 商品庫存判斷
# ==========================================

def detect_stock_status(text):

    text = text.lower()

    sold_out_keywords = [
        "out of stock",
        "sold out",
        "soldout",
        "currently unavailable",
        "unavailable",
    ]

    in_stock_keywords = [
        "in stock",
        "add to cart",
        "add to basket",
        "buy now",
    ]

    for keyword in sold_out_keywords:
        if keyword in text:
            return "out_of_stock"

    for keyword in in_stock_keywords:
        if keyword in text:
            return "in_stock"

    return "unknown"


# ==========================================
# 5. 價格解析
# ==========================================

def extract_price(text):

    match = re.search(
        r"[¥￥]\s?[\d,]+(?:\.\d+)?",
        text
    )

    if match:
        return match.group(0)

    return None


# ==========================================
# 6. 商品解析
# ==========================================

def parse_products(html):

    soup = BeautifulSoup(html, "html.parser")

    products = []
    seen = set()

    for a in soup.find_all("a", href=True):

        href = urljoin(TARGET_URL, a["href"])

        # 只接受商品詳細頁連結
        if "/products/" not in href:
            continue

        # 避免重複
        if href in seen:
            continue

        # 取得商品卡片
        card = (
            a.find_parent("li")
            or a.find_parent("article")
            or a.find_parent("div")
        )

        if not card:
            continue

        card_text = card.get_text(" ", strip=True)

        # 沒有價格的內容不視為商品
        price = extract_price(card_text)

        if not price:
            continue

        # 商品名稱
        name = a.get_text(" ", strip=True)

        if not name:
            heading = card.find(["h2", "h3", "h4"])

            if heading:
                name = heading.get_text(" ", strip=True)

        if not name:
            continue

        # 庫存狀態
        stock_status = detect_stock_status(card_text)

        products.append({
            "name": name,
            "price": price,
            "url": href,
            "stock_status": stock_status,
            "in_stock": (
                True if stock_status == "in_stock"
                else False if stock_status == "out_of_stock"
                else None
            ),
        })

        seen.add(href)

    return products


# ==========================================
# 7. 商品庫存檢查
# ==========================================

def check_stock():

    if not lock.acquire(blocking=False):
        logger.info("已有檢查程序執行中，跳過本次檢查")
        return

    state["is_checking"] = True

    try:

        logger.info("開始檢查商品庫存...")

        response = session.get(
            TARGET_URL,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        # 避免取得非預期內容
        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "html" not in content_type:
            raise ValueError(
                f"網站回傳的不是 HTML: {content_type}"
            )

        products = parse_products(response.text)

        if not products:
            raise ValueError(
                "已連線官網，但沒有解析到商品。"
                "可能是 HTML 結構改變、商品由 JavaScript 載入，"
                "或網站限制自動化請求。"
            )

        # 統計商品數量
        in_stock = sum(
            p["stock_status"] == "in_stock"
            for p in products
        )

        out_of_stock = sum(
            p["stock_status"] == "out_of_stock"
            for p in products
        )

        unknown = sum(
            p["stock_status"] == "unknown"
            for p in products
        )

        # 更新監控資料
        state.update({
            "last_checked": datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "products": products,
            "total_products": len(products),
            "in_stock": in_stock,
            "out_of_stock": out_of_stock,
            "unknown": unknown,
            "error": None,
        })

        logger.info(
            "檢查完成：商品 %d 件，有貨 %d 件，"
            "缺貨 %d 件，未知 %d 件",
            len(products),
            in_stock,
            out_of_stock,
            unknown
        )

    except Exception as e:

        state["last_checked"] = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        state["error"] = (
            f"{type(e).__name__}: {str(e)}"
        )

        logger.exception("商品檢查失敗")

    finally:

        state["is_checking"] = False

        lock.release()


# ==========================================
# 8. 背景自動監控
# ==========================================

def background_loop():

    logger.info(
        "背景監控啟動，檢查間隔：%d 秒",
        CHECK_INTERVAL
    )

    while True:

        try:
            check_stock()

        except Exception:
            logger.exception("背景監控發生未預期錯誤")

        time.sleep(CHECK_INTERVAL)


# ==========================================
# 9. Flask API
# ==========================================

@app.route("/")
def index():

    return render_template("index.html")


@app.route("/api/status")
def api_status():

    with lock:
        return jsonify(state)


@app.route("/check", methods=["GET", "POST"])
def trigger_check():

    if state["is_checking"]:
        return jsonify({
            "status": "already_running"
        }), 409

    thread = threading.Thread(
        target=check_stock,
        daemon=True
    )

    thread.start()

    return jsonify({
        "status": "started"
    })


@app.route("/health")
def health():

    return jsonify({
        "status": "ok",
        "last_checked": state["last_checked"]
    })


# ==========================================
# 10. 啟動 Flask
# ==========================================

if __name__ == "__main__":

    port = int(os.environ.get("PORT", 10000))

    # 避免 Flask Debug reloader 啟動兩份背景執行緒
    threading.Thread(
        target=background_loop,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False
    )
