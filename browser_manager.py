"""Short-lived Playwright browser context for one controlled check."""
from contextlib import contextmanager
from playwright.sync_api import sync_playwright
from config import Config
from auth_client import login

BLOCKED_RESOURCES = {"image", "media", "font"}


def _diagnostics(page):
    """失敗時回傳目前頁面 URL / 標題 / 內文前段，方便在儀表板直接看到原因。"""
    try:
        body = page.locator("body").inner_text(timeout=3000)
        body = " ".join(body.split())[:400]
        return f"[url={page.url} | title={page.title()!r} | body={body!r}]"
    except Exception:
        return "[無法取得頁面診斷資訊]"


@contextmanager
def authorized_page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
                "--disable-background-networking",
            ],
        )
        context = browser.new_context(
            locale="en-US",
            user_agent=Config.USER_AGENT,
            viewport={"width": 1280, "height": 900},
        )
        # Render 記憶體有限：不載入圖片、影片、字型
        context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in BLOCKED_RESOURCES
            else route.continue_(),
        )
        page = context.new_page()
        page.set_default_timeout(30000)
        try:
            login(page)
            yield page
        except Exception as exc:
            raise RuntimeError(f"{exc} {_diagnostics(page)}") from exc
        finally:
            context.close()
            browser.close()
