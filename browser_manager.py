"""Playwright 瀏覽器上下文管理。僅在官方允許的流程中使用。"""
from contextlib import contextmanager
from pathlib import Path
from playwright.sync_api import sync_playwright
from auth_client import has_saved_session, storage_state_path


@contextmanager
def authorized_browser(headless=True):
    """以已保存的登入狀態建立瀏覽器；沒有狀態時使用未登入上下文。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        kwargs = {}
        if has_saved_session():
            kwargs["storage_state"] = str(storage_state_path())
        context = browser.new_context(**kwargs)
        try:
            yield context
        finally:
            context.close()
            browser.close()
