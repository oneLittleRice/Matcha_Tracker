
import os
import re
import time
import copy
import logging
import threading
from datetime import datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template, request


# ==========================================
# 1. Flask 設定
# ==========================================

app = Flask(__name__)

TARGET_URL = (
    "https://www.marukyu-koyamaen.co.jp/"
    "english/shop/products/catalog/matcha?viewall=1"
)

BASE_URL = "https://www.marukyu-koyamaen.co.jp"

# 預設 30 分鐘檢查一次
CHECK_INTERVAL = int(
    os.environ.get("CHECK_INTERVAL", "1800")
)

REQUEST_TIMEOUT = 25

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)


# ==========================================
# 2. 預設商品目錄
# ==========================================

# 官網拒絕自動化請求時，仍可使用這份商品清單。
# 注意：這只是商品目錄，不代表即時庫存。

DEFAULT_PRODUCTS = [

    {
        "name": "Principal matcha Kiwami Choan",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Unkaku",
        "url": (
            BASE_URL +
            "/english/shop/products/1141020c1"
        ),
        "price": None
    },

    {
        "name": "Principal matcha Wako",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Tenju",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Eiju",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Kinrin",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Yugen",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Isuzu",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Aoarashi",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Choan",
        "url": TARGET_URL,
        "price": None
    },

    {
        "name": "Principal matcha Chigi no Shiro",
        "url": TARGET_URL,
        "price": None
    },

]


# ==========================================
# 3. 初始監控資料
# ==========================================

def make_default_products():

    return [
        {
            **p,
            "stock_status": "unknown",
            "in_stock": None,
        }
        for p in DEFAULT_PRODUCTS
    ]


state = {

    "last_checked": None,

    "is_checking": False,

    "products": make_default_products(),

    "error": None,

    "total_products": len(DEFAULT_PRODUCTS),

    "in_stock": 0,

    "out_of_stock": 0,

    "unknown": len(DEFAULT_PRODUCTS),

    "source": "default_catalog",

}


# ==========================================
# 4. 執行緒鎖
# ==========================================

# 監控工作鎖：防止同時執行多次檢查
check_lock = threading.Lock()

# 資料鎖：保護 state
state_lock = threading.Lock()

# 背景執行緒啟動鎖
worker_lock = threading.Lock()

worker_started = False


# ==========================================
# 5. HTTP Session
# ==========================================

session = requests.Session()

session.headers.update({

    "User-Agent": "Mozilla/5.0",

    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    ),

    "Accept-Language": "en-US,en;q=0.9",

})


# ==========================================
# 6. 庫存狀態判斷
# ==========================================

def detect_stock_status(text):

    text = text.lower()

    sold_out_keywords = [

        "out of stock",

        "sold out",

        "soldout",

        "currently unavailable",

    ]

    in_stock_keywords = [

        "in stock",

    ]

    for keyword in sold_out_keywords:

        if keyword in text:

            return "out_of_stock"

    for keyword in in_stock_keywords:

        if keyword in text:

            return "in_stock"

    # 無法確認時不猜測
    return "unknown"


# ==========================================
# 7. 價格解析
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
# 8. 解析官網商品目錄
# ==========================================

def parse_products(html):

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    products = []

    seen = set()

    for a in soup.find_all("a", href=True):

        href = urljoin(
            TARGET_URL,
            a["href"]
        )

        # 只接受商品詳細頁
        if "/english/shop/products/" not in href:

            continue

        # 排除商品分類頁
        if "/catalog/" in href:

            continue

        if href in seen:

            continue

        name = a.get_text(
            " ",
            strip=True
        )

        card = (
            a.find_parent("li")
            or a.find_parent("article")
            or a.find_parent("div")
        )

        if not card:

            continue

        card_text = card.get_text(
            " ",
            strip=True
        )

        # 嘗試從商品卡片取得標題
        if not name:

            heading = card.find(
                ["h2", "h3", "h4"]
            )

            if heading:

                name = heading.get_text(
                    " ",
                    strip=True
                )

        if not name:

            continue

        # 不以價格作為必要條件
        # 避免商品卡片沒有直接顯示價格時被漏掉

        price = extract_price(card_text)

        stock_status = detect_stock_status(
            card_text
        )

        products.append({

            "name": name,

            "url": href,

            "price": price,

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
# 9. 更新統計
# ==========================================

def calculate_statistics(products):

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

    return {

        "total_products": len(products),

        "in_stock": in_stock,

        "out_of_stock": out_of_stock,

        "unknown": unknown,

    }


# ==========================================
# 10. 商品檢查
# ==========================================

def check_stock(lock_already_acquired=False):

    if not lock_already_acquired:

        if not check_lock.acquire(
            blocking=False
        ):

            logger.info(
                "已有檢查程序執行中，跳過本次檢查"
            )

            return False

    try:

        with state_lock:

            state["is_checking"] = True

        logger.info(
            "開始檢查官網商品目錄..."
        )

        response = session.get(

            TARGET_URL,

            timeout=REQUEST_TIMEOUT

        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type",
            ""
        ).lower()

        if "html" not in content_type:

            raise ValueError(
                "官網回傳的內容不是 HTML"
            )

        products = parse_products(
            response.text
        )

        if not products:

            raise ValueError(
                "成功連線，但沒有解析到商品。"
                "可能是網站 HTML 結構改變。"
            )

        statistics = calculate_statistics(
            products
        )

        with state_lock:

            state.update({

                "last_checked": datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),

                "products": products,

                "error": None,

                "source": "website",

                **statistics,

            })

        logger.info(
            "官網商品目錄更新成功，共 %d 款",
            len(products)
        )

        return True

    except requests.exceptions.HTTPError as e:

        status_code = (
            e.response.status_code
            if e.response is not None
            else None
        )

        error_message = (
            f"官網拒絕請求：HTTP {status_code}。"
            "目前改用預設商品目錄，"
            "即時庫存無法確認。"
        )

        logger.warning(error_message)

        with state_lock:

            state.update({

                "last_checked": datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),

                "products": make_default_products(),

                "error": error_message,

                "source": "default_catalog",

                **calculate_statistics(
                    make_default_products()
                ),

            })

        return False

    except Exception as e:

        error_message = (
            f"{type(e).__name__}: {str(e)}"
        )

        logger.exception(
            "商品檢查失敗"
        )

        with state_lock:

            # 保留原本商品清單
            # 不因網路錯誤就刪除使用者可搜尋的商品

            state["last_checked"] = datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            state["error"] = error_message

        return False

    finally:

        with state_lock:

            state["is_checking"] = False

        check_lock.release()


# ==========================================
# 11. 背景監控
# ==========================================

def background_loop():

    logger.info(
        "背景監控啟動，間隔 %d 秒",
        CHECK_INTERVAL
    )

    while True:

        check_stock()

        time.sleep(CHECK_INTERVAL)


# ==========================================
# 12. 啟動背景執行緒
# ==========================================

def start_background_worker():

    global worker_started

    with worker_lock:

        if worker_started:

            return

        worker_started = True

        thread = threading.Thread(

            target=background_loop,

            daemon=True

        )

        thread.start()

        logger.info(
            "背景執行緒已啟動"
        )


@app.before_request
def initialize_worker():

    start_background_worker()


# ==========================================
# 13. 首頁
# ==========================================

@app.route("/")
def index():

    return render_template(
        "index.html"
    )


# ==========================================
# 14. 監控資料 API
# ==========================================

@app.route("/api/status")
def api_status():

    with state_lock:

        result = copy.deepcopy(state)

    return jsonify(result)


# ==========================================
# 15. 搜尋商品 API
# ==========================================

@app.route("/api/search")
def api_search():

    keyword = request.args.get(
        "q",
        ""
    ).strip().lower()

    with state_lock:

        products = copy.deepcopy(
            state["products"]
        )

    if not keyword:

        return jsonify(products)

    results = [

        p for p in products

        if keyword in p["name"].lower()

    ]

    return jsonify(results)


# ==========================================
# 16. 手動觸發檢查
# ==========================================

@app.route(
    "/check",
    methods=["GET", "POST"]
)
def trigger_check():

    if not check_lock.acquire(
        blocking=False
    ):

        return jsonify({

            "status": "already_running",

            "message": "目前已有檢查程序執行中"

        }), 409

    with state_lock:

        state["is_checking"] = True

    thread = threading.Thread(

        target=check_stock,

        kwargs={
            "lock_already_acquired": True
        },

        daemon=True

    )

    thread.start()

    return jsonify({

        "status": "started",

        "message": "已開始檢查"

    }), 202


# ==========================================
# 17. 健康檢查
# ==========================================

@app.route("/health")
def health():

    return jsonify({

        "status": "ok",

        "last_checked": state["last_checked"],

        "is_checking": state["is_checking"],

    })


# ==========================================
# 18. 啟動 Flask
# ==========================================

if __name__ == "__main__":

    port = int(
        os.environ.get("PORT", 10000)
    )

    app.run(

        host="0.0.0.0",

        port=port,

        debug=False,

        use_reloader=False

    )
