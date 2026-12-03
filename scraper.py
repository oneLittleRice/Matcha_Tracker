import logging
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from browser_manager import authorized_page
from config import Config
from progress import set_step

logger = logging.getLogger(__name__)


def detect_stock_status(text):
    text = (text or "").casefold()
    sold = ("out of stock", "sold out", "soldout", "currently unavailable", "在庫切れ")
    available = ("in stock", "add to cart", "add to basket", "在庫あり")
    if any(word in text for word in sold):
        return "out_of_stock"
    if any(word in text for word in available):
        return "in_stock"
    return "unknown"


def extract_price(text):
    match = re.search(r"[¥￥]\s?[\d,]+(?:\.\d+)?", text or "")
    return match.group(0) if match else None


def parse_variants(soup):
    """Read explicit size/variation controls; unknown availability stays unknown."""
    variants, seen = [], set()
    for select in soup.find_all("select"):
        for option in select.find_all("option"):
            name = option.get_text(" ", strip=True)
            if not name or name.casefold() in {"select", "choose", "please select"}:
                continue
            if name in seen:
                continue
            seen.add(name)
            nearby = option.get_text(" ", strip=True)
            variants.append({"name": name, "stock_status": detect_stock_status(nearby)})

    for node in soup.select('input[type="radio"], input[type="checkbox"]'):
        name = ""
        if node.get("id"):
            label = soup.find("label", attrs={"for": node["id"]})
            if label:
                name = label.get_text(" ", strip=True)
        name = name or (node.get("value") or "").strip()
        if name and name not in seen:
            seen.add(name)
            variants.append({"name": name, "stock_status": "unknown"})

    # WooCommerce variable products often expose variation rows as buttons or
    # swatches instead of native selects.
    for node in soup.select(".variable-item, .swatch, [data-value]"):
        name = (node.get("data-value") or node.get("aria-label") or node.get_text(" ", strip=True)).strip()
        if name and name not in seen and len(name) < 100:
            seen.add(name)
            variants.append({"name": name, "stock_status": "unknown"})
    return variants


def parse_products(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    products, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(base_url, anchor["href"]).split("#", 1)[0]
        if "/english/shop/products/" not in href or "/catalog/" in href or href in seen:
            continue
        card = anchor.find_parent("li") or anchor.find_parent("article") or anchor.find_parent("div")
        if not card:
            continue
        name = anchor.get_text(" ", strip=True)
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
        if len(products) >= Config.MAX_PRODUCTS_PER_CHECK:
            break
    return products


def _read_product_page(page, product):
    response = page.goto(product["url"], wait_until="domcontentloaded", timeout=30000)
    if response and response.status >= 400:
        raise RuntimeError(f"商品頁回應 HTTP {response.status}：{product['url']}")
    page.wait_for_timeout(700)
    body_text = page.locator("body").inner_text(timeout=20000)
    lower = body_text.casefold()
    if any(term in lower for term in ("captcha", "verify you are human", "access denied", "temporarily blocked")):
        raise RuntimeError("官網要求額外驗證或拒絕自動化存取；已停止檢查，沒有嘗試繞過。")
    if "you must register and login to shop" in lower:
        raise RuntimeError("商品頁顯示尚未登入；請確認 Render 帳密及官網帳號狀態。")

    soup = BeautifulSoup(page.content(), "html.parser")
    product["price"] = extract_price(body_text) or product.get("price")
    product["variants"] = parse_variants(soup)
    status = detect_stock_status(body_text)
    if status != "unknown":
        product["stock_status"] = status
    product["in_stock"] = True if product["stock_status"] == "in_stock" else False if product["stock_status"] == "out_of_stock" else None
    product["source"] = "authenticated_product_page"
    return product


def scrape_catalog():
    """Login normally, read the public catalog and a limited set of product pages.

    This intentionally does not bypass CAPTCHA, access denials, rate limits, or
    other anti-bot controls. Checks are serialized and should be infrequent.
    """
    with authorized_page() as page:
        set_step("讀取商品目錄")
        response = page.goto(Config.CATALOG_URL, wait_until="domcontentloaded", timeout=30000)
        if response and response.status >= 400:
            raise RuntimeError(f"商品目錄回應 HTTP {response.status}。")
        page.wait_for_timeout(1000)
        catalog_text = page.locator("body").inner_text(timeout=20000).casefold()
        if any(term in catalog_text for term in ("captcha", "verify you are human", "access denied", "temporarily blocked")):
            raise RuntimeError("官網拒絕目前請求或要求額外驗證；已停止檢查。")
        products = parse_products(page.content(), Config.CATALOG_URL)
        if not products:
            raise RuntimeError("沒有解析到商品；可能是目錄結構變更或官網暫時無法存取。")

        enriched = []
        started = time.time()
        for index, product in enumerate(products):
            if index:
                time.sleep(Config.PRODUCT_PAGE_DELAY_SECONDS)
            if enriched and time.time() - started > 150:
                logger.warning("已超過 150 秒，只回傳已讀取的 %s 個商品", len(enriched))
                break
            set_step(f"讀取商品頁 {index + 1}/{len(products)}：{product['name'][:30]}")
            enriched.append(_read_product_page(page, product))
        return {
            "products": enriched,
            "source": "authenticated_shop_pages",
            "message": "已讀取登入後商品頁；未能明確辨識的規格庫存會標示為未知。",
        }
