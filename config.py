import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def _int(name, default, lo=None, hi=None):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def _float(name, default, lo=None):
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(lo, value) if lo is not None else value


def _bool(name, default):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    APP_NAME = os.getenv("APP_NAME", "抹茶殺手")
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = _int("PORT", 10000)
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    # 自動檢查：預設開啟，服務啟動後立刻檢查一次，之後每 CHECK_INTERVAL 秒一次（最低 10 分鐘）
    ENABLE_SCHEDULER = _bool("ENABLE_SCHEDULER", True)
    CHECK_INTERVAL = _int("CHECK_INTERVAL", 1800, lo=600)
    ENABLE_MANUAL_CHECK = _bool("ENABLE_MANUAL_CHECK", True)
    # 手動檢查的最短間隔（秒），避免手機上連按造成對官網過度請求
    MANUAL_CHECK_COOLDOWN = _int("MANUAL_CHECK_COOLDOWN", 60, lo=10)

    MARUKYU_EMAIL = os.getenv("MARUKYU_EMAIL", "").strip()
    MARUKYU_PASSWORD = os.getenv("MARUKYU_PASSWORD", "")
    ACCOUNT_URL = os.getenv(
        "ACCOUNT_URL", "https://www.marukyu-koyamaen.co.jp/english/shop/account/"
    )
    CATALOG_URL = os.getenv(
        "CATALOG_URL",
        "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1",
    )

    MAX_PRODUCTS_PER_CHECK = _int("MAX_PRODUCTS_PER_CHECK", 40, lo=1, hi=80)
    PRODUCT_PAGE_DELAY_SECONDS = _float("PRODUCT_PAGE_DELAY_SECONDS", 0.8, lo=0.5)
    REQUEST_TIMEOUT = _int("REQUEST_TIMEOUT", 25, lo=5, hi=60)
    # 單一請求的「硬性」總時間上限（含 DNS、連線、下載），超過就放棄並回報
    HARD_REQUEST_TIMEOUT = _int("HARD_REQUEST_TIMEOUT", 30, lo=5, hi=120)
    # 一次檢查的總時間上限（秒），超過就保留已讀到的資料
    MAX_CHECK_SECONDS = _int("MAX_CHECK_SECONDS", 150, lo=30, hi=600)

    DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
    USER_AGENT = os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    )
