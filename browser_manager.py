"""Short-lived Playwright browser context for one controlled check."""
from contextlib import contextmanager
from playwright.sync_api import sync_playwright
from config import Config
from auth_client import login


@contextmanager
def authorized_page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context = browser.new_context(
            locale="en-US",
            user_agent=Config.USER_AGENT,
            viewport={"width": 1440, "height": 1000},
        )
        page = context.new_page()
        page.set_default_timeout(30000)
        try:
            login(page)
            yield page
        finally:
            context.close()
            browser.close()
