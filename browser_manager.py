"""Create one isolated Chromium context for each stock check."""
from contextlib import contextmanager
import logging

from playwright.sync_api import sync_playwright

from auth_client import login
from config import Config
from shop_client import ShopError

logger = logging.getLogger(__name__)
BLOCKED_RESOURCES = {"image", "media", "font"}


def _diagnostics(page):
    try:
        body = " ".join(page.locator("body").inner_text(timeout=3000).split())[:350]
        return f"[url={page.url} | title={page.title()!r} | body={body!r}]"
    except Exception:
        return "[無法取得頁面診斷資訊]"


@contextmanager
def authorized_page():
    """Yield a logged-in page; every request shares this page's cookies/session."""
    with sync_playwright() as playwright:
        browser = None
        context = None
        try:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
            )
            context = browser.new_context(
                locale="en-US",
                user_agent=Config.USER_AGENT,
                viewport={"width": 1280, "height": 900},
                accept_downloads=False,
            )
            context.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in BLOCKED_RESOURCES
                else route.continue_(),
            )
            page = context.new_page()
            page.set_default_timeout(Config.REQUEST_TIMEOUT * 1000)
            login(page)
            yield page
        except ShopError as exc:
            if "page" in locals():
                raise ShopError(f"{exc} {_diagnostics(page)}") from exc
            raise
        except Exception as exc:
            if "page" in locals():
                raise ShopError(f"瀏覽器執行失敗：{type(exc).__name__}: {exc} {_diagnostics(page)}") from exc
            raise ShopError(f"無法啟動 Chromium：{type(exc).__name__}: {exc}") from exc
        finally:
            if context:
                context.close()
            if browser:
                browser.close()
