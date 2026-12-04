"""讀取商品目錄與商品頁，解析價格、規格與庫存。

庫存判斷原則：只有頁面明確標示才算「有貨 / 缺貨」，否則一律「未知」，不猜測。
解析順序（由可靠到不可靠）：
  1. WooCommerce 的 data-product_variations JSON（每個規格的 is_in_stock）
  2. 頁面 CSS class / .stock 元素
  3. 頁面文字（Out of stock / Add to cart ...）
"""
import json
import logging
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config import Config
from progress import set_step
from browser_manager import authorized_page
from shop_client import ShopError

logger = logging.getLogger(__name__)

PRODUCT_PATH = "/english/shop/products/"
SOLD_TERMS = ("out of stock", "sold out", "soldout", "currently unavailable", "在庫切れ", "品切れ")
AVAILABLE_TERMS = ("in stock", "add to cart", "add to basket", "在庫あり")


def detect_stock_status(text):
    text = (text or "").casefold()
    if any(term in text for term in SOLD_TERMS):
        return "out_of_stock"
    if any(term in text for term in AVAILABLE_TERMS):
        return "in_stock"
    return "unknown"


def extract_price(text):
    match = re.search(r"[¥￥]\s?[\d,]+(?:\.\d+)?", text or "")
    return match.group(0) if match else None


def _in_stock_flag(status):
    return True if status == "in_stock" else False if status == "out_of_stock" else None


def _class_status(node):
    classes = " ".join(node.get("class", [])).casefold() if node else ""
    if "outofstock" in classes or "out-of-stock" in classes:
        return "out_of_stock"
    if "instock" in classes or "in-stock" in classes:
        return "in_stock"
    return "unknown"


# ---------------- 商品目錄 ----------------

def _is_product_href(href):
    return PRODUCT_PATH in href and "/catalog/" not in href and not href.rstrip("/").endswith("/products")


def _card_for(anchor, product_hrefs_by_node):
    """往上找「只包含這一個商品連結」的最大容器，避免把整個列表當成一張卡片。"""
    card = anchor
    for parent in anchor.parents:
        if parent.name in ("body", "html", "[document]"):
            break
        hrefs = {
            a["href"].split("#", 1)[0]
            for a in parent.find_all("a", href=True)
            if _is_product_href(a["href"])
        }
        if len(hrefs) > 1:
            break
        card = parent
    return card


def parse_products(html, base_url, limit=None):
    soup = BeautifulSoup(html, "html.parser")
    limit = limit or Config.MAX_PRODUCTS_PER_CHECK
    products, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(base_url, anchor["href"]).split("#", 1)[0].split("?", 1)[0]
        if not _is_product_href(href) or href in seen:
            continue
        card = _card_for(anchor, None)
        heading = card.find(class_=re.compile("product.*title|title", re.I)) or card.find(["h2", "h3", "h4"])
        name = (heading.get_text(" ", strip=True) if heading else "") or anchor.get_text(" ", strip=True)
        if not name:
            img = anchor.find("img", alt=True)
            name = img["alt"].strip() if img else ""
        if not name:
            continue
        card_text = card.get_text(" ", strip=True)
        status = _class_status(card)
        if status == "unknown":
            status = detect_stock_status(card_text)
        products.append({
            "name": name,
            "url": href,
            "price": extract_price(card_text),
            "stock_status": status,
            "in_stock": _in_stock_flag(status),
            "variants": [],
            "source": "catalog",
        })
        seen.add(href)
        if len(products) >= limit:
            break
    return products


# ---------------- 商品頁 ----------------

def parse_woocommerce_variations(soup):
    form = soup.select_one("form.variations_form[data-product_variations]")
    if not form:
        return []
    try:
        raw = json.loads(form["data-product_variations"])
    except (ValueError, KeyError):
        return []
    variants = []
    for item in raw if isinstance(raw, list) else []:
        attrs = item.get("attributes") or {}
        label = " / ".join(str(v) for v in attrs.values() if v) or item.get("sku") or "規格"
        if item.get("is_in_stock") is True:
            status = "in_stock"
        elif item.get("is_in_stock") is False:
            status = "out_of_stock"
        else:
            status = detect_stock_status(BeautifulSoup(item.get("availability_html") or "", "html.parser").get_text(" "))
        price = item.get("display_price")
        variants.append({
            "name": label,
            "stock_status": status,
            "price": f"¥{int(price):,}" if isinstance(price, (int, float)) else None,
            "sku": item.get("sku") or None,
        })
    return variants


def parse_variants_fallback(scope):
    variants, seen = [], set()
    for select in scope.find_all("select"):
        for option in select.find_all("option"):
            name = option.get_text(" ", strip=True)
            if not name or name.casefold() in {"select", "choose", "please select", "choose an option"}:
                continue
            if name in seen:
                continue
            seen.add(name)
            variants.append({"name": name, "stock_status": detect_stock_status(name)})
    for node in scope.select('input[type="radio"]'):
        name = ""
        if node.get("id"):
            label = scope.find("label", attrs={"for": node["id"]})
            name = label.get_text(" ", strip=True) if label else ""
        name = name or (node.get("value") or "").strip()
        if name and name not in seen:
            seen.add(name)
            variants.append({"name": name, "stock_status": "unknown"})
    return variants


def parse_product_page(html, product):
    soup = BeautifulSoup(html, "html.parser")
    text_all = soup.get_text(" ", strip=True).casefold()
    if "you must register and login to shop" in text_all:
        raise ShopError("商品頁顯示尚未登入；請確認官網帳號與 Render 帳密。")

    scope = soup.select_one("div.product.type-product, .type-product, main, #content") or soup
    scope_text = scope.get_text(" ", strip=True)

    variants = parse_woocommerce_variations(scope) or parse_variants_fallback(scope)

    status = "unknown"
    if variants:
        known = [v["stock_status"] for v in variants]
        if "in_stock" in known:
            status = "in_stock"
        elif known and all(s == "out_of_stock" for s in known):
            status = "out_of_stock"
    if status == "unknown":
        stock_node = scope.select_one("p.stock, .stock")
        if stock_node is not None:
            status = _class_status(stock_node)
            if status == "unknown":
                status = detect_stock_status(stock_node.get_text(" "))
    if status == "unknown":
        status = _class_status(scope)
    if status == "unknown" and scope.select_one("button.single_add_to_cart_button, [name='add-to-cart']"):
        status = "in_stock"
    if status == "unknown":
        status = detect_stock_status(scope_text)

    heading = scope.select_one("h1")
    if heading and heading.get_text(strip=True):
        product["name"] = heading.get_text(" ", strip=True)
    product["price"] = extract_price(scope_text) or product.get("price")
    product["variants"] = variants
    product["stock_status"] = status
    product["in_stock"] = _in_stock_flag(status)
    product["source"] = "product_page"
    return product


# ---------------- 主流程 ----------------

def scrape_catalog(on_progress=None):
    """單一 Playwright Browser Context：登入 → 目錄 → 商品頁。"""
    diagnostics = []
    try:
        set_step("登入官網")
        with authorized_page() as page:
            diagnostics.append("官網登入流程完成；後續頁面沿用同一個 Browser Context")

            def open_page(url, label):
                try:
                    response = page.goto(
                        url, wait_until="domcontentloaded",
                        timeout=Config.REQUEST_TIMEOUT * 1000,
                    )
                    page.wait_for_timeout(500)
                except Exception as exc:
                    raise ShopError(f"{label}載入失敗：{type(exc).__name__}: {exc}") from exc
                status = response.status if response else None
                diagnostics.append(f"GET {label} → HTTP {status if status is not None else 'unknown'}，{page.url}")
                if status in (401, 403, 429, 503):
                    raise ShopError(
                        f"{label}回應 HTTP {status}：官網拒絕或限制這次存取；程式不會嘗試繞過。"
                    )
                if status and status >= 400:
                    raise ShopError(f"{label}回應 HTTP {status}。")
                body = " ".join(page.locator("body").inner_text(timeout=10000).split())
                lowered = body.casefold()
                if any(term in lowered for term in (
                    "verify you are human", "access denied", "temporarily blocked",
                    "attention required", "unusual traffic", "just a moment",
                )):
                    raise ShopError(f"{label}觸發官網存取驗證或封鎖；程式已停止。")
                return page.content()

            set_step("讀取商品目錄")
            catalog_html = open_page(Config.CATALOG_URL, "商品目錄")
            products = parse_products(catalog_html, page.url)
            diagnostics.append(f"目錄解析出 {len(products)} 個商品")
            if not products:
                excerpt = " ".join(BeautifulSoup(catalog_html, "html.parser").get_text(" ", strip=True).split())[:240]
                raise ShopError(
                    "沒有解析到商品；可能是目錄 DOM 已變更、商品需要額外載入，或登入權限不足。"
                    f" 頁面摘要：{excerpt!r}"
                )
            if on_progress:
                on_progress(products, "catalog")

            started = time.time()
            errors = 0
            for index, product in enumerate(products):
                if index:
                    time.sleep(Config.PRODUCT_PAGE_DELAY_SECONDS)
                if time.time() - started > Config.MAX_CHECK_SECONDS:
                    diagnostics.append(
                        f"超過 {Config.MAX_CHECK_SECONDS} 秒，已停止；其餘商品保留目錄資料"
                    )
                    break
                set_step(f"讀取商品頁 {index + 1}/{len(products)}：{product['name'][:30]}")
                try:
                    product_html = open_page(product["url"], f"商品頁 {index + 1}")
                    parse_product_page(product_html, product)
                except ShopError as exc:
                    message = str(exc)
                    if any(term in message for term in ("HTTP 401", "HTTP 403", "HTTP 429", "HTTP 503", "存取驗證", "尚未登入")):
                        raise
                    errors += 1
                    diagnostics.append(f"商品頁 {index + 1} 失敗：{message[:250]}")
                if on_progress:
                    on_progress(products, "product_page")
            return {"products": products, "errors": errors}, diagnostics
    except ShopError as exc:
        exc.diag = diagnostics[-12:]
        raise
