import logging
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import Config

logger = logging.getLogger(__name__)

DEFAULT_PRODUCTS = [
    {"name": "Principal matcha Kiwami Choan", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Unkaku", "url": "https://www.marukyu-koyamaen.co.jp/english/shop/products/1141020c1", "price": None},
    {"name": "Principal matcha Wako", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Tenju", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Eiju", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Kinrin", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Yugen", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Isuzu", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Aoarashi", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Choan", "url": Config.CATALOG_URL, "price": None},
    {"name": "Principal matcha Chigi no Shiro", "url": Config.CATALOG_URL, "price": None},
]

def detect_stock_status(text):
    text = (text or "").casefold()
    sold = ("out of stock", "sold out", "soldout", "currently unavailable")
    available = ("in stock", "add to cart", "add to basket")
    if any(word in text for word in sold):
        return "out_of_stock"
    if any(word in text for word in available):
        return "in_stock"
    return "unknown"

def extract_price(text):
    match = re.search(r"[¥￥]\s?[\d,]+(?:\.\d+)?", text or "")
    return match.group(0) if match else None

def parse_variants(soup):
    """
    保守型通用解析：擷取頁面中的 select/radio 選項。
    官網若以自訂元件或 API 動態呈現規格，需依實際頁面 DOM 再調整。
    """
    variants, seen = [], set()
    for select in soup.find_all("select"):
        for option in select.find_all("option"):
            label = option.get_text(" ", strip=True)
            if not label or label.casefold() in {"select", "choose", "please select"}:
                continue
            key = (label, option.get("value", ""))
            if key in seen:
                continue
            seen.add(key)
            variants.append({"name": label, "stock_status": detect_stock_status(option.get_text(" ", strip=True))})
    for node in soup.select('input[type="radio"]'):
        label = ""
        if node.get("id"):
            found = soup.find("label", attrs={"for": node["id"]})
            if found:
                label = found.get_text(" ", strip=True)
        if not label:
            label = node.get("value", "").strip()
        if label and label not in seen:
            seen.add(label)
            variants.append({"name": label, "stock_status": "unknown"})
    return variants

def parse_products(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    products, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        if "/english/shop/products/" not in href or "/catalog/" in href or href in seen:
            continue
        card = a.find_parent("li") or a.find_parent("article") or a.find_parent("div")
        if not card:
            continue
        name = a.get_text(" ", strip=True)
        if not name:
            heading = card.find(["h2", "h3", "h4"])
            name = heading.get_text(" ", strip=True) if heading else ""
        if not name:
            continue
        card_text = card.get_text(" ", strip=True)
        status = detect_stock_status(card_text)
        products.append({
            "name": name,
            "url": href,
            "price": extract_price(card_text),
            "stock_status": status,
            "in_stock": True if status == "in_stock" else False if status == "out_of_stock" else None,
            "variants": [],
        })
        seen.add(href)
    return products

def scrape_catalog():
    """
    先使用原專案的 requests 目錄讀取方式。
    這不是會員登入擷取，也不宣稱可取得會員限定庫存。
    未取得官網授權前，不會自動化登入或繞過存取控制。
    """
    headers = {
        "User-Agent": Config.USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    response = requests.get(Config.CATALOG_URL, headers=headers, timeout=Config.REQUEST_TIMEOUT)
    response.raise_for_status()
    if "html" not in response.headers.get("Content-Type", "").lower():
        raise ValueError("官網回傳內容不是 HTML")
    products = parse_products(response.text, Config.CATALOG_URL)
    if not products:
        raise RuntimeError("沒有解析到商品；可能是網站結構變更、存取受限或內容由 JavaScript 載入")
    return {
        "products": products,
        "source": "public_catalog",
        "message": "目前為公開目錄解析；各規格會員庫存尚未整合",
    }
