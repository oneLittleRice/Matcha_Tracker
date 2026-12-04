from __future__ import annotations

import json
import logging
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from scraper import fetch_products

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
    try:
        products = fetch_products()
        counts = Counter(p["stock_status"] for p in products)
        payload = {
            "app_name": "抹茶殺手",
            "last_checked": checked_at,
            "source": "website",
            "status": "ok",
            "error": None,
            "total_products": len(products),
            "in_stock": counts["in_stock"],
            "out_of_stock": counts["out_of_stock"],
            "unknown": counts["unknown"],
            "products": products,
        }
        log.info("Catalog updated: %d products (in stock=%d, out=%d, unknown=%d)",
                 len(products), payload["in_stock"], payload["out_of_stock"], payload["unknown"])
    except Exception as exc:
        log.exception("Scrape failed")
        if previous:
            payload = dict(previous)
            payload.update({"last_attempt": checked_at, "status": "error", "error": f"{type(exc).__name__}: {exc}"})
            # Keep last successful last_checked and product values intact.
            log.warning("Keeping previous successful data; docs/data.json will record the failed attempt.")
        else:
            payload = {
                "app_name": "抹茶殺手", "last_checked": None, "last_attempt": checked_at,
                "source": "default_catalog", "status": "error", "error": f"{type(exc).__name__}: {exc}",
                "total_products": 0, "in_stock": 0, "out_of_stock": 0, "unknown": 0, "products": [],
            }
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # Fail the workflow so the Actions run is visibly red and can be investigated.
        raise
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log.info("Wrote %s", DATA_FILE)


if __name__ == "__main__":
    main()
