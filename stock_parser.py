"""商品規格與庫存解析工具。實際選擇器須依官網授權頁面 DOM 驗證。"""
import re

SOLD_OUT_TERMS = ("out of stock", "sold out", "soldout", "currently unavailable")
IN_STOCK_TERMS = ("in stock", "add to cart", "add to basket")


def detect_stock_status(text: str) -> str:
    text = (text or "").casefold()
    if any(term in text for term in SOLD_OUT_TERMS):
        return "out_of_stock"
    if any(term in text for term in IN_STOCK_TERMS):
        return "in_stock"
    return "unknown"


def extract_price(text: str):
    match = re.search(r"[¥￥]\s?[\d,]+(?:\.\d+)?", text or "")
    return match.group(0) if match else None


def parse_variants(soup):
    """保守擷取 HTML select/radio 選項；未知狀態不猜測。"""
    variants, seen = [], set()
    for select in soup.find_all("select"):
        for option in select.find_all("option"):
            name = option.get_text(" ", strip=True)
            if not name or name.casefold() in {"select", "choose", "please select"}:
                continue
            if name not in seen:
                seen.add(name)
                variants.append({"name": name, "stock_status": detect_stock_status(option.get_text(" ", strip=True))})
    for node in soup.select('input[type="radio"]'):
        name = ""
        if node.get("id"):
            label = soup.find("label", attrs={"for": node["id"]})
            if label:
                name = label.get_text(" ", strip=True)
        name = name or (node.get("value") or "").strip()
        if name and name not in seen:
            seen.add(name)
            variants.append({"name": name, "stock_status": "unknown"})
    return variants
