from __future__ import annotations

import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

TARGET_URL = "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1"
BASE_URL = "https://www.marukyu-koyamaen.co.jp"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MatchaTracker/1.0; +https://github.com)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
DEFAULT_PRODUCTS = [
    ("Principal matcha Kiwami Choan", TARGET_URL),
    ("Principal matcha Unkaku", BASE_URL + "/english/shop/products/1141020c1"),
    ("Principal matcha Wako", TARGET_URL),
    ("Principal matcha Tenju", TARGET_URL),
    ("Principal matcha Eiju", TARGET_URL),
    ("Principal matcha Kinrin", TARGET_URL),
    ("Principal matcha Yugen", TARGET_URL),
    ("Principal matcha Isuzu", TARGET_URL),
    ("Principal matcha Aoarashi", TARGET_URL),
    ("Principal matcha Choan", TARGET_URL),
    ("Principal matcha Chigi no Shiro", TARGET_URL),
]


def detect_stock_status(text: str) -> str:
    text = re.sub(r"\s+", " ", text).lower()
    if any(x in text for x in ("out of stock", "sold out", "soldout", "currently unavailable")):
        return "out_of_stock"
    # Check positive wording only after sold-out wording, to avoid matching phrases such as
    # "not in stock" as available.
    if "not in stock" not in text and "in stock" in text:
        return "in_stock"
    return "unknown"


def extract_price(text: str) -> str | None:
    m = re.search(r"[¥￥]\s?[\d,]+(?:\.\d+)?", text)
    return m.group(0) if m else None


def parse_products(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    products: list[dict] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = urljoin(TARGET_URL, a["href"])
        if "/english/shop/products/" not in href or "/catalog/" in href or href in seen:
            continue
        card = a.find_parent("li") or a.find_parent("article") or a.find_parent("div")
        if card is None:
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
        })
        seen.add(href)
    return products


def fetch_products() -> list[dict]:
    response = requests.get(TARGET_URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").lower()
    if "html" not in content_type:
        raise RuntimeError(f"Expected HTML, received Content-Type={content_type!r}")
    products = parse_products(response.text)
    if not products:
        raise RuntimeError("Connected to the catalog, but parsed zero products; website markup may have changed or access was blocked.")
    return products


def fallback_catalog() -> list[dict]:
    return [{"name": name, "url": url, "price": None, "stock_status": "unknown", "in_stock": None}
            for name, url in DEFAULT_PRODUCTS]
