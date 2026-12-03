import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

class Config:
    APP_NAME = os.getenv("APP_NAME", "抹茶殺手")
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "10000"))
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    CHECK_INTERVAL = max(60, int(os.getenv("CHECK_INTERVAL", "1800")))
    ENABLE_SCHEDULER = os.getenv("ENABLE_SCHEDULER", "false").lower() == "true"
    ENABLE_MANUAL_CHECK = os.getenv("ENABLE_MANUAL_CHECK", "true").lower() == "true"
    AUTH_STATE_PATH = os.getenv("AUTH_STATE_PATH", str(ROOT / "secrets" / "auth_state.json"))
    CATALOG_URL = os.getenv(
        "CATALOG_URL",
        "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1",
    )
    REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "25"))
    USER_AGENT = os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (compatible; MatchaKillerInventoryMonitor/1.0)",
    )
