import os
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, render_template
import requests
from bs4 import BeautifulSoup

app = Flask(__name__)

TARGET_URL = "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1"
CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "180"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()

state = {
    "last_checked": None,
    "products": [],
    "error": None,
}


def check_stock():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        resp = requests.get(TARGET_URL, headers=headers, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        parsed_products = []
        seen_names = set()

        for item in soup.select("ul.products li.product, .product-item, li.type-product"):
            title_el = item.select_one("h2, h3, h4, .woocommerce-loop-product__title")
            if not title_el:
                continue
            name = title_el.get_text(strip=True)
            if not name or name in seen_names:
                continue
            seen_names.add(name)

            link_el = item.select_one("a[href]")
            link = link_el["href"] if link_el else TARGET_URL

            price_el = item.select_one(".price")
            price = price_el.get_text(" ", strip=True) if price_el else ""

            text_lower = item.get_text(" ", strip=True).lower()
            is_sold_out = (
                "out of stock" in text_lower
                or "sold out" in text_lower
                or item.select_one(".outofstock, .sold-out") is not None
            )

            parsed_products.append({
                "name": name,
                "url": link,
                "price": price,
                "in_stock": not is_sold_out,
            })

        prev_in_stock = {p["name"] for p in state["products"] if p["in_stock"]}
        newly_restocked = [
            p for p in parsed_products
            if p["in_stock"] and p["name"] not in prev_in_stock
        ]

        state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state["products"] = parsed_products
        state["error"] = None

        if newly_restocked and WEBHOOK_URL:
            msg = "🍵 丸久小山園補貨通知：\n" + "\n".join(
                f"- {p['name']}: {p['url']}" for p in newly_restocked
            )
            try:
                requests.post(WEBHOOK_URL, data=msg.encode("utf-8"), timeout=10)
            except Exception:
                pass

    except Exception as e:
        state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state["error"] = str(e)


def background_loop():
    while True:
        check_stock()
        time.sleep(CHECK_INTERVAL)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    return jsonify(state)


@app.route("/check")
def trigger_check():
    check_stock()
    return jsonify(state)


threading.Thread(target=background_loop, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)