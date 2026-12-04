import os
import re
import secrets
from dotenv import load_dotenv

load_dotenv()


def _bool_env(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _int_env(key: str, default: int, min_val: int = 1, max_val: int = 86400) -> int:
    val = os.getenv(key)
    if not val:
        return default
    try:
        num = int(val.strip())
        return max(min_val, min(max_val, num))
    except ValueError:
        return default


def mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "未設定"
    user, domain = email.split("@", 1)
    if len(user) <= 2:
        masked_user = user[0] + "*" * max(1, len(user) - 1)
    else:
        masked_user = user[:2] + "*" * (len(user) - 2)
    return f"{masked_user}@{domain}"


def sanitize_log_text(text: str, extra_secrets: list[str] | None = None) -> str:
    """防止任何密碼、Token、Cookie 或敏感資訊意外寫入 Log。"""
    if not text:
        return ""
    cleaned = str(text)
    sensitive_candidates = [
        os.getenv("MARUKYU_PASSWORD", ""),
        os.getenv("INGEST_SECRET_TOKEN", ""),
        os.getenv("DASHBOARD_PASSCODE", ""),
    ]
    if extra_secrets:
        sensitive_candidates.extend(extra_secrets)

    for sec in sensitive_candidates:
        if sec and len(sec) >= 3:
            cleaned = cleaned.replace(sec, "***REDACTED***")

    # 遮罩常見表單或 Header 中的敏感欄位
    cleaned = re.sub(
        r'(password|passwd|token|secret|cookie|authorization)["'\s:=]+([^&"'\s,;]+)',
        r'\1=***REDACTED***',
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


class Config:
    APP_NAME = os.getenv("APP_NAME", "抹茶殺手").strip() or "抹茶殺手"
    HOST = os.getenv("HOST", "0.0.0.0").strip()
    PORT = _int_env("PORT", 10000, 1, 65535)
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()

    ENABLE_SCHEDULER = _bool_env("ENABLE_SCHEDULER", False)
    ENABLE_MANUAL_CHECK = _bool_env("ENABLE_MANUAL_CHECK", True)
    CHECK_INTERVAL = _int_env("CHECK_INTERVAL", 3600, 60, 86400)
    MANUAL_CHECK_COOLDOWN = _int_env("MANUAL_CHECK_COOLDOWN", 15, 3, 600)
    MAX_PRODUCTS_PER_CHECK = _int_env("MAX_PRODUCTS_PER_CHECK", 12, 1, 100)
    PRODUCT_PAGE_DELAY_SECONDS = _int_env("PRODUCT_PAGE_DELAY_SECONDS", 3, 1, 30)

    BASE_URL = os.getenv("BASE_URL", "https://www.marukyu-koyamaen.net").rstrip("/")
    ACCOUNT_URL = os.getenv("ACCOUNT_URL", f"{BASE_URL}/login").strip()
    CATALOG_URL = os.getenv("CATALOG_URL", f"{BASE_URL}/matcha.html").strip()

    # 選填伺服器預設帳密 (建議留空，改由本機代理或網頁端輸入)
    MARUKYU_EMAIL = os.getenv("MARUKYU_EMAIL", "").strip()
    MARUKYU_PASSWORD = os.getenv("MARUKYU_PASSWORD", "")

    # 安全機制設定
    DASHBOARD_PASSCODE = os.getenv("DASHBOARD_PASSCODE", "").strip()
    INGEST_SECRET_TOKEN = os.getenv("INGEST_SECRET_TOKEN", "").strip()
    ALLOWED_PUSH_IPS = [
        ip.strip() for ip in os.getenv("ALLOWED_PUSH_IPS", "").split(",") if ip.strip()
    ]

    # 產生當次啟動的臨時防護提示
    @classmethod
    def validate_security(cls, logger):
        if os.path.exists(".env"):
            logger.info("[資安檢查] 偵測到本機 .env 檔案（已由 .gitignore 保護，不會上傳 GitHub）。")
        if not cls.INGEST_SECRET_TOKEN or cls.INGEST_SECRET_TOKEN == "change-me-to-a-strong-random-token":
            cls.INGEST_SECRET_TOKEN = secrets.token_urlsafe(24)
            logger.warning(
                "[資安防呆] 未設定自訂 INGEST_SECRET_TOKEN，已自動產生本次執行期間的臨時金鑰。"
                "若要使用本機 IP 推送至 Render，請在 Render 環境變數設定固定 INGEST_SECRET_TOKEN！"
            )
        if not cls.DASHBOARD_PASSCODE:
            logger.info("[資安提示] 未設定 DASHBOARD_PASSCODE，儀表板讀取為公開模式；敏感寫入與推送端點仍受 Token 保護。")


def log_config_summary(logger):
    Config.validate_security(logger)
    logger.info(
        "啟動設定摘要 | APP=%s | PORT=%s | SCHEDULER=%s | MANUAL_CHECK=%s | DEFAULT_ACC=%s",
        Config.APP_NAME,
        Config.PORT,
        Config.ENABLE_SCHEDULER,
        Config.ENABLE_MANUAL_CHECK,
        mask_email(Config.MARUKYU_EMAIL),
    )
