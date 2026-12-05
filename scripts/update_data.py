from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from scraper import RateLimitedError, fetch_products

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "docs" / "data.json"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("matcha-tracker")


def load_previous() -> dict | None:
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def main() -> None:
    previous = load_previous()
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    previous_products = previous.get("products", []) if previous else []

    try:
        products = fetch_products(previous_products=previous_products)
        # failed entries with an old record retain their previous stock fields;
        # failed new entries remain unknown. Do not publish the internal flag.
        clean_products = []
        for product in products:
            item = dict(product)
            item.pop("failed", None)
            clean_products.append(item)

        counts = Counter(p.get("stock_status", "unknown") for p in clean_products)
        payload = {
            "app_name": "抹茶殺手",
            "last_checked": checked_at,
            "source": "website",
            "status": "ok",
            "error": None,
            "total_products": len(clean_products),
            "in_stock": counts["in_stock"],
            "out_of_stock": counts["out_of_stock"],
            "unknown": counts["unknown"],
            "taiwan_available": sum(p.get("ship_to_taiwan") is True for p in clean_products),
            "products": clean_products,
        }
        log.info(
            "Catalog updated: %d products (in stock=%d, out=%d, unknown=%d, Taiwan=%d)",
            len(clean_products), payload["in_stock"], payload["out_of_stock"],
            payload["unknown"], payload["taiwan_available"]
        )
    except Exception as exc:
        log.exception("Scrape failed")
        if previous:
            payload = dict(previous)
            payload.update({
                "last_attempt": checked_at,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            })
            log.warning("Keeping previous successful product data.")
        else:
            payload = {
                "app_name": "抹茶殺手", "last_checked": None, "last_attempt": checked_at,
                "source": "default_catalog", "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
                "total_products": 0, "in_stock": 0, "out_of_stock": 0,
                "unknown": 0, "taiwan_available": 0, "products": [],
            }

        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log.info("Wrote %s", DATA_FILE)


if __name__ == "__main__":
    main()
