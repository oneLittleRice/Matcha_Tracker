from __future__ import annotations

import json
import logging
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

TARGET_URL = "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1"
BASE_URL = "https://www.marukyu-koyamaen.co.jp"
MIN_DELAY_SECONDS = 6
MAX_DELAY_SECONDS = 11
SHIPPING_CACHE_HOURS = 24
PAGE_TIMEOUT_MS = 45000

log = logging.getLogger("matcha-tracker.scraper")


class RateLimitedError(RuntimeError):
    def __init__(self, retry_after: int | None = None):
        super().__init__("網站回應 HTTP 429，已停止本輪檢查")
        self.retry_after = retry_after


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def detect_stock_status(text: str) -> str:
    text = _normalise(text).lower()
    if re.search(r"\bout[- ]of[- ]stock\b|\bsold\s*out\b|\bsoldout\b|currently unavailable|品切れ|在庫切れ", text):
        return "out_of_stock"
    if "not in stock" not in text and re.search(r"\bin[- ]stock\b|在庫あり", text):
        return "in_stock"
    return "unknown"


def _stock_from_node(node) -> str:
    if node is None:
        return "unknown"
    try:
        classes = (node.get_attribute("class") or "").lower()
        text = _normalise(node.inner_text()).lower()
    except Exception:
        return "unknown"
    if "out-of-stock" in classes or "outofstock" in classes:
        return "out_of_stock"
    if "in-stock" in classes or "instock" in classes:
        return "in_stock"
    return detect_stock_status(text)


def _jsonld_availability(html: str) -> list[str]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    found: list[str] = []

    def walk(value):
        if isinstance(value, dict):
            if value.get("availability"):
                found.append(str(value["availability"]))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            walk(json.loads(script.string or script.get_text()))
        except (ValueError, TypeError):
            continue
    return found


def _parse_variations_from_json(raw: str) -> list[dict]:
    variations = []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return variations
    if not isinstance(data, list):
        return variations

    for index, variation in enumerate(data, start=1):
        if not isinstance(variation, dict):
            continue
        attrs = variation.get("attributes") or {}
        name = " / ".join(str(v) for v in attrs.values() if v) or f"Variation {index}"
        # WooCommerce's is_in_stock is the clearest signal; do not infer stock
        # from the product's aggregate catalog class.
        # Match Matcha Slayer Pro v2.5:
        # a variation is available only when in stock AND not explicitly
        # marked as not purchasable. Missing stock data stays unknown.
        if variation.get("is_in_stock") is True and variation.get("is_purchasable") is not False:
            status = "in_stock"
        elif variation.get("is_in_stock") is False or variation.get("is_purchasable") is False:
            status = "out_of_stock"
        else:
            status = "unknown"
        variations.append({
            "variation_id": str(variation.get("variation_id") or ""),
            "name": name,
            "stock_status": status,
        })
    return variations


def _summarise_variations(variations: list[dict], source: str) -> dict:
    if any(v["stock_status"] == "in_stock" for v in variations):
        status = "in_stock"
        reason = source
    elif variations and all(v["stock_status"] == "out_of_stock" for v in variations):
        status = "out_of_stock"
        reason = source
    else:
        status = "unknown"
        unknown_count = sum(v["stock_status"] == "unknown" for v in variations)
        reason = f"{unknown_count}/{len(variations)} variations lack explicit stock information ({source})"
    return {"stock_status": status, "variations": variations, "stock_reason": reason}


def parse_product_stock(page, html: str) -> dict:
    # (a) WooCommerce variation JSON
    form = page.locator("form.variations_form").first
    if form.count():
        raw = form.get_attribute("data-product_variations")
        if raw and raw != "false":
            variations = _parse_variations_from_json(raw)
            if variations:
                return _summarise_variations(variations, "variation json")

    # (b) Variation rows actually rendered in the page
    rows = page.locator(".woocommerce-variation[data-variation_id], [data-variation_id].woocommerce-variation")
    variations = []
    for index in range(rows.count()):
        row = rows.nth(index)
        variation_id = row.get_attribute("data-variation_id") or ""
        info = row.locator(".product-form-info-block").first
        name = _normalise(info.inner_text()) if info.count() else f"Variation {index + 1}"
        stock_node = row.locator(".stock, .woocommerce-variation-availability").first
        variations.append({
            "variation_id": variation_id,
            "name": name or f"Variation {index + 1}",
            "stock_status": _stock_from_node(stock_node) if stock_node.count() else "unknown",
        })
    if variations:
        return _summarise_variations(variations, "variation rows")

    # (c) Explicit product-level stock marker
    stock_node = page.locator(".summary .stock, p.stock, .stock").first
    if stock_node.count():
        status = _stock_from_node(stock_node)
        if status != "unknown":
            return {"stock_status": status, "variations": [], "stock_reason": "stock element"}

    # (d) JSON-LD fallback
    availability = _jsonld_availability(html)
    if availability:
        if any(re.search(r"InStock", item, re.I) for item in availability):
            return {"stock_status": "in_stock", "variations": [], "stock_reason": "json-ld"}
        if all(re.search(r"OutOfStock|SoldOut", item, re.I) for item in availability):
            return {"stock_status": "out_of_stock", "variations": [], "stock_reason": "json-ld"}

    # (e) Only use button state for simple products, never variable products
    button = page.locator(".single_add_to_cart_button").first
    if button.count() and not form.count():
        disabled = button.is_disabled() or button.get_attribute("disabled") is not None
        button_text = _normalise(button.inner_text()).lower()
        disabled = disabled or bool(re.search(r"sold\s*out|out\s*of\s*stock", button_text))
        return {
            "stock_status": "out_of_stock" if disabled else "in_stock",
            "variations": [],
            "stock_reason": "add-to-cart button",
        }

    return {
        "stock_status": "unknown",
        "variations": [],
        "stock_reason": "no explicit stock signal found",
    }


def _extract_catalog(page) -> list[dict]:
    page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
    page.wait_for_timeout(2500)
    if re.search(r"just a moment|attention required", page.title(), re.I):
        raise RuntimeError("目錄頁出現 Cloudflare／網站驗證頁，無法讀取商品")

    # Same strategy as JS parseCatalogPage(): collect product links from the
    # catalog, then use the final URL path segment as the SKU.
    links = page.locator('a[href*="/products/"]')
    by_sku: dict[str, dict] = {}
    for index in range(links.count()):
        link = links.nth(index)
        href = link.get_attribute("href") or ""
        url = urljoin(BASE_URL, href)
        path = urlparse(url).path.rstrip("/")
        if "/catalog/" in path or not path.startswith("/english/shop/products/"):
            continue
        sku = path.rsplit("/", 1)[-1]
        if not sku or sku in by_sku:
            continue
        name = _normalise(link.inner_text())
        card = link.locator("xpath=ancestor::li[contains(@class,'product')][1]")
        if not card.count():
            card = link.locator("xpath=ancestor::*[self::article or self::div][1]")
        card_text = _normalise(card.inner_text()) if card.count() else name
        if not name:
            name = _normalise(card.locator("h2,h3,h4").first.inner_text()) if card.count() and card.locator("h2,h3,h4").count() else ""
        if not name:
            continue
        price_match = re.search(r"[¥￥]\s?[\d,]+(?:\.\d+)?", card_text)
        by_sku[sku] = {
            "name": name,
            "sku": sku,
            "url": url,
            "price": price_match.group(0) if price_match else None,
        }
    return list(by_sku.values())


def _shipping_cache_valid(previous: dict) -> bool:
    checked = previous.get("shipping_checked_at")
    if not checked:
        return False
    try:
        stamp = datetime.fromisoformat(checked.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - stamp < timedelta(hours=SHIPPING_CACHE_HOURS)
    except (ValueError, TypeError):
        return False


def _check_taiwan_shipping(page, product_url: str, html: str, previous: dict | None) -> dict:
    # Keep a successful or confirmed-not-available result for 24 hours.
    if previous and _shipping_cache_valid(previous):
        if previous.get("shipping_status") in {"available", "unavailable"}:
            return {
                "ship_to_taiwan": previous.get("ship_to_taiwan"),
                "shipping_cost": previous.get("shipping_cost"),
                "shipping_status": previous.get("shipping_status"),
                "shipping_checked_at": previous.get("shipping_checked_at"),
            }

    form = page.locator("#ajax-woocommerce-shipping-calculator").first
    if not form.count():
        return {
            "ship_to_taiwan": None,
            "shipping_cost": "找不到配送表單",
            "shipping_status": "unknown",
            "shipping_checked_at": previous.get("shipping_checked_at") if previous else None,
        }

    ajax_url = form.get_attribute("data-ajax") or form.get_attribute("action")
    product_id = form.locator('[name="product_id"]').get_attribute("value")
    nonce = form.locator('[name="woocommerce-shipping-calculator-nonce"]').get_attribute("value")
    referer = form.locator('[name="_wp_http_referer"]').get_attribute("value") or urlparse(product_url).path
    if not ajax_url or not product_id or not nonce:
        return {
            "ship_to_taiwan": None, "shipping_cost": "配送資料不完整",
            "shipping_status": "unknown",
            "shipping_checked_at": previous.get("shipping_checked_at") if previous else None,
        }

    # The site's AJAX action follows the existing v2.5 userscript implementation.
    # Treat unrecognised responses as unknown rather than falsely claiming no Taiwan shipping.
    response = page.evaluate("""async ({url, productId, nonce, referer}) => {
      const p = new URLSearchParams();
      p.set('action', 'shipping_calculator');
      p.set('product_id', productId);
      p.set('calc_shipping_country', 'TW');
      p.set('calc_shipping_state', '');
      p.set('calc_shipping', '1');
      p.set('woocommerce-shipping-calculator-nonce', nonce);
      p.set('_wp_http_referer', referer);
      try {
        const r = await fetch(url, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'X-Requested-With': 'XMLHttpRequest'
          },
          body: p.toString()
        });
        return {status: r.status, text: await r.text()};
      } catch (e) {
        return {status: 0, text: String(e)};
      }
    }""", {"url": ajax_url, "productId": product_id, "nonce": nonce, "referer": referer})

    status = response.get("status", 0)
    text = response.get("text", "") or ""
    if status == 429:
        raise RateLimitedError()
    if status != 200:
        return {"ship_to_taiwan": None, "shipping_cost": f"配送請求失敗 (HTTP {status})",
                "shipping_status": "unknown",
                "shipping_checked_at": previous.get("shipping_checked_at") if previous else None}

    if re.search(r"no shipping methods|no shipping options|cannot ship|not available for your country|shipping is unavailable|台灣禁運", text, re.I):
        return {"ship_to_taiwan": False, "shipping_cost": "台灣禁運",
                "shipping_status": "unavailable", "shipping_checked_at": now_iso()}

    # Only a returned shipping method/result is positive evidence.
    if re.search(r"EMS|shipping-calculation-result|woocommerce-shipping-methods|shipping method", text, re.I):
        price = re.search(r"[¥￥]\s*[\d,]+", text)
        return {"ship_to_taiwan": True, "shipping_cost": price.group(0) if price else "支援台灣",
                "shipping_status": "available", "shipping_checked_at": now_iso()}

    return {"ship_to_taiwan": None, "shipping_cost": "配送結果無法確認",
            "shipping_status": "unknown",
            "shipping_checked_at": previous.get("shipping_checked_at") if previous else None}


def fetch_products(previous_products: list[dict] | None = None) -> list[dict]:
    previous_by_sku = {
        str(p.get("sku")): p for p in (previous_products or [])
        if isinstance(p, dict) and p.get("sku")
    }
    products: list[dict] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="Asia/Taipei",
        )
        page = context.new_page()
        page.set_default_navigation_timeout(PAGE_TIMEOUT_MS)
        try:
            catalog = _extract_catalog(page)
            if not catalog:
                raise RuntimeError("目錄頁沒有解析到商品；可能是網站版型改變或存取遭阻擋")
            log.info("目錄找到 %d 項商品，開始逐項檢查", len(catalog))

            for index, item in enumerate(catalog, start=1):
                old = previous_by_sku.get(item["sku"], {})
                log.info("[%d/%d] 檢查 %s (%s)", index, len(catalog), item["name"], item["sku"])
                try:
                    # IMPORTANT: navigate to the exact URL discovered on the catalog,
                    # just as fetchProductPage(product.url, product.sku) does in v2.5.
                    response = page.goto(
                        item["url"],
                        wait_until="domcontentloaded",
                        timeout=PAGE_TIMEOUT_MS,
                    )
                    if response and response.status == 429:
                        retry_header = response.headers.get("retry-after", "")
                        retry_seconds = int(retry_header) if retry_header.isdigit() else None
                        raise RateLimitedError(retry_seconds)
                    if response and response.status >= 400:
                        raise RuntimeError(f"商品頁 HTTP {response.status}")
                    page.wait_for_timeout(1800)
                    if "/english/shop/products/" not in urlparse(page.url).path:
                        raise RuntimeError(f"導向非商品頁：{page.url}")
                    log.info("已開啟商品頁：%s", page.url)
                    title = page.title()
                    if re.search(r"just a moment|attention required", title, re.I):
                        raise RuntimeError("商品頁出現 Cloudflare／網站驗證頁")
                    html = page.content()
                    stock = parse_product_stock(page, html)
                    shipping = _check_taiwan_shipping(page, item["url"], html, old)
                    product = {
                        **item,
                        **stock,
                        **shipping,
                        "last_checked": now_iso(),
                        "failed": False,
                    }
                    products.append(product)
                    log.info(
                        "判讀結果 SKU=%s stock=%s reason=%s Taiwan=%s",
                        item["sku"], product["stock_status"],
                        product.get("stock_reason"), product.get("shipping_status"),
                    )
                except RateLimitedError:
                    raise
                except (PlaywrightTimeoutError, Exception) as exc:
                    log.warning("商品檢查失敗 %s: %s", item["sku"], exc)
                    # Keep last successful values for this SKU; new failures remain explicitly unknown.
                    if old:
                        preserved = dict(old)
                        preserved.update({"name": item["name"], "sku": item["sku"], "url": item["url"],
                                          "price": item["price"], "failed": True,
                                          "last_attempt": now_iso(),
                                          "last_error": f"{type(exc).__name__}: {exc}"})
                        products.append(preserved)
                    else:
                        products.append({
                            **item, "stock_status": "unknown", "stock_reason": f"check failed: {exc}",
                            "variations": [], "ship_to_taiwan": None,
                            "shipping_cost": "商品頁無法取得", "shipping_status": "unknown",
                            "last_checked": None, "last_attempt": now_iso(), "failed": True,
                            "last_error": f"{type(exc).__name__}: {exc}",
                        })
                if index < len(catalog):
                    time.sleep(random.uniform(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))
        finally:
            context.close()
            browser.close()
    return products
