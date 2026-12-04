import logging
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config import Config
from progress import set_step
from shop_client import ShopClient, ShopError

logger = logging.getLogger("matcha_killer.scraper")


def parse_products_from_html(html: str, base_url: str) -> list[dict]:
    """從丸久小山園商品列表頁解析商品名稱、價格與庫存狀態。"""
    soup = BeautifulSoup(html, "html.parser")
    products = []
    seen_urls = set()

    # 兼容常見電商商品卡片選擇器
    candidates = soup.select(
        ".product-item, .product, .item, li.product, .products-grid > div, .product-list > div"
    )
    if not candidates:
        candidates = soup.find_all(["article", "li", "div"], class_=lambda c: c and any(
            k in " ".join(c).lower() for k in ("product", "item", "goods")
        ))

    for idx, card in enumerate(candidates):
        link_el = card.find("a", href=True)
        if not link_el:
            continue
        href = urljoin(base_url, link_el["href"])
        if href in seen_urls or "#" in href:
            continue

        title_el = card.select_one("h2, h3, h4, .product-name, .item-name, .title") or link_el
        name = " ".join(title_el.get_text(" ", strip=True).split())
        if not name or len(name) < 2:
            continue

        card_text = " ".join(card.get_text(" ", strip=True).split())
        lower_text = card_text.lower()

        price_el = card.select_one(".price, .amount, .money")
        price = " ".join(price_el.get_text(" ", strip=True).split()) if price_el else ""

        out_markers = ["sold out", "out of stock", "售罄", "缺货", "缺貨", "売り切れ", "在庫なし", "品切れ"]
        in_markers = ["add to cart", "放进购物车", "加入購物車", "カートに入れる", "在庫あり", "in stock"]

        if any(m in lower_text for m in out_markers):
            status = "out_of_stock"
            label = "缺貨中"
        elif any(m in lower_text for m in in_markers):
            status = "in_stock"
            label = "有現貨"
        else:
            status = "unknown"
            label = "請確認頁面"

        img_el = card.find("img")
        img_url = urljoin(base_url, img_el["src"]) if img_el and img_el.get("src") else ""

        seen_urls.add(href)
        products.append({
            "id": f"mk-{idx + 1}",
            "name": name,
            "price": price,
            "stock_status": status,
            "stock_label": label,
            "url": href,
            "image": img_url,
            "variants": [],
        })

        if len(products) >= Config.MAX_PRODUCTS_PER_CHECK:
            break

    return products


def scrape_catalog(on_progress=None, email: str = "", password: str = "", diag: list | None = None):
    client = ShopClient(diag_list=diag)

    set_step("步驟 1/3：連線官網並進行登入驗證")
    client.login(email, password)

    set_step("步驟 2/3：讀取抹茶商品目錄")
    resp = client.get(Config.CATALOG_URL, "5.抓取商品目錄頁")

    set_step("步驟 3/3：解析商品與庫存狀態")
    products = parse_products_from_html(resp.text, resp.url)
    client.record_step(
        "6.解析商品庫存",
        True,
        f"共解析到 {len(products)} 項商品（有貨={sum(1 for p in products if p['stock_status']=='in_stock')}）",
    )

    if on_progress and products:
        on_progress(products, "live_partial")

    if not products:
        raise ShopError(
            f"已登入但未在 {resp.url} 解析到任何商品卡片，請確認 CATALOG_URL 設定是否正確。",
            step="6.解析商品庫存",
            diag=client.diag,
        )

    return {"logged_in": True, "products": products}, client.diag
