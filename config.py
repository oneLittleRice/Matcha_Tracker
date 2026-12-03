import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


class Config:
    APP_NAME = os.getenv("APP_NAME", "抹茶殺手")
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "10000"))
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    # Respectful defaults: do not poll the shop more often than every 30 minutes.
    CHECK_INTERVAL = max(1800, int(os.getenv("CHECK_INTERVAL", "3600")))
    ENABLE_SCHEDULER = os.getenv("ENABLE_SCHEDULER", "false").lower() == "true"
    ENABLE_MANUAL_CHECK = os.getenv("ENABLE_MANUAL_CHECK", "true").lower() == "true"
    MARUKYU_EMAIL = os.getenv("MARUKYU_EMAIL", "").strip()
    MARUKYU_PASSWORD = os.getenv("MARUKYU_PASSWORD", "")
    ACCOUNT_URL = os.getenv(
        "ACCOUNT_URL",
        "https://www.marukyu-koyamaen.co.jp/english/shop/account/",
    )
    CATALOG_URL = os.getenv(
        "CATALOG_URL",
        "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1",
    )
    MAX_PRODUCTS_PER_CHECK = min(20, max(1, int(os.getenv("MAX_PRODUCTS_PER_CHECK", "12"))))
    PRODUCT_PAGE_DELAY_SECONDS = max(2.0, float(os.getenv("PRODUCT_PAGE_DELAY_SECONDS", "3")))
    USER_AGENT = os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    )
