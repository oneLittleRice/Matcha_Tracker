"""Normal account-form login using credentials from environment variables only.

This module does not bypass CAPTCHA, access denials, rate limits, or other
anti-automation controls. The authenticated browser context is reused for all
catalog and product-page requests in the current check.
"""
import logging
from urllib.parse import urlparse

from config import Config
from progress import set_step
from shop_client import ShopError, credentials_configured

logger = logging.getLogger(__name__)

BLOCK_MARKERS = (
    "captcha", "verify you are human", "access denied", "temporarily blocked",
    "attention required", "unusual traffic", "just a moment",
)


def _body_text(page):
    try:
        return page.locator("body").inner_text(timeout=5000)
    except Exception:
        return ""


def _blocked_message(page):
    body = _body_text(page).casefold()
    title = ""
    try:
        title = page.title().casefold()
    except Exception:
        pass
    return next((m for m in BLOCK_MARKERS if m in body or m in title), None)


def login(page) -> None:
    if not credentials_configured():
        raise ShopError(
            "缺少 MARUKYU_EMAIL 或 MARUKYU_PASSWORD；請在 Render → Environment 設定。"
        )

    set_step("開啟官網登入頁")
    try:
        response = page.goto(
            Config.ACCOUNT_URL, wait_until="domcontentloaded",
            timeout=Config.REQUEST_TIMEOUT * 1000,
        )
    except Exception as exc:
        raise ShopError(f"無法開啟官網登入頁：{type(exc).__name__}: {exc}") from exc

    if response and response.status >= 400:
        raise ShopError(f"官網登入頁回應 HTTP {response.status}。")
    blocked = _blocked_message(page)
    if blocked:
        raise ShopError(f"官網頁面觸發存取驗證（{blocked}）；程式已停止，不會嘗試繞過。")

    # If the account page already has a valid authenticated session, reuse it.
    logged_in = page.locator(
        'a[href*="customer-logout"], a[href*="logout"], .woocommerce-MyAccount-navigation'
    ).count() > 0
    if logged_in:
        logger.info("官網已有有效登入狀態；沿用目前 Browser Context")
        return

    password = page.locator("input[type='password']").first
    try:
        password.wait_for(state="visible", timeout=15000)
    except Exception as exc:
        excerpt = " ".join(_body_text(page).split())[:240]
        raise ShopError(
            "登入頁找不到可見的密碼欄位；官網頁面可能已變更或需要額外驗證。"
            f" 頁面摘要：{excerpt!r}"
        ) from exc

    form = password.locator("xpath=ancestor::form[1]")
    email = None
    for selector in (
        "input#username", "input[name='username']", "input[type='email']",
        "input[name='email']", "input[autocomplete='username']",
    ):
        candidate = form.locator(selector).first
        if candidate.count() and candidate.is_visible():
            email = candidate
            break
    if email is None:
        raise ShopError("找到密碼欄位，但找不到同一登入表單中的帳號欄位；請確認官網表單是否改版。")

    if page.locator(".g-recaptcha, .h-captcha, [data-sitekey], iframe[src*='captcha'], iframe[src*='challenge']").count():
        raise ShopError("登入頁包含 CAPTCHA／人機驗證；程式不會嘗試繞過。")

    # Fill the site's regular login form. Hidden nonce fields and cookies remain
    # in the same browser context and are submitted by the browser normally.
    email.fill(Config.MARUKYU_EMAIL)
    password.fill(Config.MARUKYU_PASSWORD)

    submit = None
    for selector in (
        "button[name='login']", "input[name='login']", "button[type='submit']",
        "input[type='submit']",
    ):
        candidate = form.locator(selector).first
        if candidate.count() and candidate.is_visible():
            submit = candidate
            break
    if submit is None:
        raise ShopError("登入表單中找不到可用的送出按鈕。")

    set_step("送出官網登入表單")
    try:
        submit.click(timeout=15000)
        page.wait_for_load_state("domcontentloaded", timeout=15000)
        page.wait_for_timeout(1200)
    except Exception as exc:
        # Some shops submit the form asynchronously; inspect the resulting page
        # before deciding whether the action failed.
        logger.info("登入表單送出後未完成一般載入等待：%s", type(exc).__name__)

    blocked = _blocked_message(page)
    if blocked:
        raise ShopError(f"官網要求額外驗證或拒絕自動化存取（{blocked}）；程式已停止。")

    body = _body_text(page)
    error = page.locator(
        ".woocommerce-error, .login-error, .notice-error, [role='alert']"
    ).first
    if error.count() and error.is_visible():
        message = " ".join(error.inner_text().split())[:300]
        raise ShopError(f"官網登入失敗：{message}")

    logged_in = page.locator(
        'a[href*="customer-logout"], a[href*="logout"], .woocommerce-MyAccount-navigation'
    ).count() > 0
    password_still_visible = page.locator("input[type='password']").count() > 0
    if not logged_in and password_still_visible:
        raise ShopError(
            "送出登入後仍停留在登入表單，無法確認登入成功。請檢查帳密、官網登入流程及是否有額外驗證。"
        )
    if not logged_in:
        # Some themes do not expose the WooCommerce logout link on every page.
        # A redirect away from the account login form is a useful but weaker signal.
        current_host = urlparse(page.url).hostname
        account_path = urlparse(Config.ACCOUNT_URL).path.rstrip("/")
        if current_host != urlparse(Config.ACCOUNT_URL).hostname or page.url.rstrip("/").endswith(account_path):
            excerpt = " ".join(body.split())[:240]
            raise ShopError(f"無法確認官網登入成功。頁面摘要：{excerpt!r}")

    logger.info("官網登入流程完成；host=%s", urlparse(page.url).hostname)
