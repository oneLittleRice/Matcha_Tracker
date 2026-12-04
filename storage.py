import json
import os
import threading
from pathlib import Path

_storage_lock = threading.Lock()
DATA_DIR = Path("data")
SNAPSHOT_FILE = DATA_DIR / "snapshot.json"


def save_snapshot(products: list[dict], last_checked: str, source: str, client_ip: str = ""):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    # 淨化資料，確保不包含任何敏感認證資訊
    safe_products = []
    for p in products:
        safe_products.append({
            "id": str(p.get("id", "")),
            "name": str(p.get("name", "未命名商品")),
            "price": str(p.get("price", "")),
            "stock_status": str(p.get("stock_status", "unknown")),
            "stock_label": str(p.get("stock_label", "狀態未知")),
            "url": str(p.get("url", "")),
            "image": str(p.get("image", "")),
            "variants": list(p.get("variants", [])),
        })

    payload = {
        "last_checked": last_checked,
        "source": source,
        "client_ip_hint": client_ip,
        "products": safe_products,
    }
    tmp_file = SNAPSHOT_FILE.with_suffix(".tmp")
    with _storage_lock:
        tmp_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_file, SNAPSHOT_FILE)


def load_snapshot() -> dict | None:
    if not SNAPSHOT_FILE.exists():
        return None
    with _storage_lock:
        try:
            data = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("products"), list):
                return data
        except Exception:
            return None
    return None
