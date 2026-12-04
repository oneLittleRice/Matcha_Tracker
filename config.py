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

    # 啟動時預設不自動卡死背景排程，等待使用者在網頁登入（或設 ENABLE_SCHEDULER=true 開啟）
    ENABLE_SCHEDULER = _bool("ENABLE_SCHEDULER", False)
    CHECK_INTERVAL = _int("CHECK_INTERVAL", 1800, lo=600)
    ENABLE_MANUAL_CHECK = _bool("ENABLE_MANUAL_CHECK", True)
    MANUAL_CHECK_COOLDOWN = _int("MANUAL_CHECK_COOLDOWN", 15, lo=5)

    # 官網登入帳密（可由 Render Environment 預設，或由網頁登入表單動態設定）
    MARUKYU_EMAIL = os.getenv("MARUKYU_EMAIL", "").strip()
    MARUKYU_PASSWORD = os.getenv("MARUKYU_PASSWORD", "").strip()

    # 對齊官網 WooCommerce 登入表單 action="/english/shop/account"
    ACCOUNT_URL = os.getenv(
        "ACCOUNT_URL",
        "https://www.marukyu-koyamaen.co.jp/english/shop/account",
    ).strip()
    CATALOG_URL = os.getenv(
        "CATALOG_URL",
        "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1",
    ).strip()

    # 選填：若 Render 機房 IP 被官網限流或丟包，可填入外部 HTTP/SOCKS5 Proxy URL
    PROXY_URL = os.getenv("PROXY_URL", "").strip()

    MAX_PRODUCTS_PER_CHECK = _int("MAX_PRODUCTS_PER_CHECK", 40, lo=1, hi=80)
    PRODUCT_PAGE_DELAY_SECONDS = _float("PRODUCT_PAGE_DELAY_SECONDS", 0.8, lo=0.5)
    REQUEST_TIMEOUT = _int("REQUEST_TIMEOUT", 15, lo=5, hi=60)
    HARD_REQUEST_TIMEOUT = _int("HARD_REQUEST_TIMEOUT", 20, lo=5, hi=120)
    MAX_CHECK_SECONDS = _int("MAX_CHECK_SECONDS", 150, lo=30, hi=600)

    DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
    USER_AGENT = os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    )


def mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "(未設定)" if not email else "(格式異常)"
    name, domain = email.split("@", 1)
    prefix = name[:2] + "***" if len(name) > 2 else name[:1] + "***"
    return f"{prefix}@{domain}"


def log_config_summary(logger):
    logger.info(
        "[Config] APP=%s | ACCOUNT_URL=%s | EMAIL=%s | PW_LEN=%d | PROXY=%s",
        Config.APP_NAME,
        Config.ACCOUNT_URL,
        mask_email(Config.MARUKYU_EMAIL),
        len(Config.MARUKYU_PASSWORD),
        "已設定" if Config.PROXY_URL else "未設定",
    )
