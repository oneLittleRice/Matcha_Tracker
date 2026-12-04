"""Official account login helper for the Marukyu Koyamaen international shop.

Uses credentials supplied through Render environment variables. It does not
bypass CAPTCHA, access denials, or other anti-automation controls.
"""
import logging
import os
from urllib.parse import urlparse

from config import Config
from progress import set_step

logger = logging.getLogger(__name__)


def credentials_configured() -> bool:
    return bool(Config.MARUKYU_EMAIL and Config.MARUKYU_PASSWORD)


def login(page) -> None:
    """Sign in through the site's normal account form or fail clearly."""
    if not credentials_configured():
        raise RuntimeError(
            "缺少 MARUKYU_EMAIL 或 MARUKYU_PASSWORD；請在 Render Environment 設定兩個變數。"
        )

    set_step("開啟登入頁")
    response = page.goto(Config.ACCOUNT_URL, wait_until="domcontentloaded", timeout=30000)
    if response and response.status >= 400:
        raise RuntimeError(f"官網登入頁回應 HTTP {response.status}。")
    page.locator("input[type='password']").first.wait_for(state="visible", timeout=30000)

    email_candidates = [
        "input#username", "input[name='username']", "input[type='email']",
        "input[name='email']", "input[autocomplete='username']",
    ]
    email_field = None
    for selector in email_candidates:
        candidate = page.locator(selector).first
        if candidate.count() and candidate.is_visible():
            email_field = candidate
            break
    if email_field is None:
        raise RuntimeError("找不到官網登入帳號欄位；網站登入頁可能已變更。")

    password_field = page.locator("input[type='password']").first
    email_field.fill(Config.MARUKYU_EMAIL)
    password_field.fill(Config.MARUKYU_PASSWORD)

    submit_candidates = [
        "button[name='login']", "input[name='login']", "button[type='submit']",
        "input[type='submit']",
    ]
    submit = None
    for selector in submit_candidates:
        candidate = page.locator(selector).first
        if candidate.count() and candidate.is_visible():
            submit = candidate
            break
    if submit is None:
        raise RuntimeError("找不到官網登入按鈕；網站登入頁可能已變更。")

    set_step("送出登入表單")
    submit.click()
    page.wait_for_load_state("domcontentloaded", timeout=30000)
    page.wait_for_timeout(1200)

    body = page.locator("body").inner_text(timeout=15000).casefold()
    if any(term in body for term in ("captcha", "verify you are human", "access denied", "temporarily blocked")):
        raise RuntimeError(
            "官網要求額外驗證或拒絕自動化存取。程式不會嘗試繞過；請稍後手動確認帳號或聯絡官網。"
        )

    # A failed WooCommerce login normally leaves the login form visible and
    # displays an error notice. Do not mistake a redirect for a valid session.
    still_has_login = page.locator("input[type='password']").count() > 0
    error_notice = page.locator(".woocommerce-error, .login-error, .notice-error").count() > 0
    if still_has_login:
        if error_notice:
            message = page.locator(".woocommerce-error, .login-error, .notice-error").first.inner_text()
            raise RuntimeError(f"官網登入失敗：{message[:300]}")
        raise RuntimeError("登入後仍停留在登入表單；請確認帳密或官網登入流程。")

    logger.info("Account login submitted; current page host=%s", urlparse(page.url).hostname)
