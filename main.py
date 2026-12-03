import os
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, render_template
import requests
from bs4 import BeautifulSoup

app = Flask(__name__)

TARGET_URL = "https://marukyu-koyamaen.co.jp"
CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "180"))

state = {
    "last_checked": None,
    "is_checking": False,
    "products": [],
    "error": None,
}
lock = threading.Lock()


def check_stock():
    if state["is_checking"]:
        return
    with lock:
        state["is_checking"] = True
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        try:
            resp = requests.get(TARGET_URL, headers=headers, timeout=45)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            parsed_products = []
            seen = set()

            for h4 in soup.find_all("h4"):
                name = h4.get_text(" ", strip=True)
                if not name or name in seen:
                    continue

                card = h4.find_parent("li") or h4.find_parent("div")
                if not card:
                    continue

                card_text = card.get_text(" ", strip=True)
                if "¥" not in card_text and "$" not in card_text:
                    continue

                seen.add(name)
                link_el = card.find("a", href=True)
                link = link_el["href"] if link_el else TARGET_URL

                text_lower = card_text.lower()
                is_sold_out = (
                    "out of stock" in text_lower
                    or "sold out" in text_lower
                    or "soldout" in text_lower
                    or "currently unavailable" in text_lower
                )

                parsed_products.append({
                    "name": name,
                    "url": link,
                    "in_stock": not is_sold_out,
                })

            state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            state["products"] = parsed_products
            state["error"] = None if parsed_products else "已連線官網，但未解析到商品（可能被防火牆擋下）"

        except Exception as e:
            state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            state["error"] = f"{type(e).__name__}: {str(e)}"
        finally:
            state["is_checking"] = False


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
    threading.Thread(target=check_stock, daemon=True).start()
    return jsonify({"status": "started"})


threading.Thread(target=background_loop, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
