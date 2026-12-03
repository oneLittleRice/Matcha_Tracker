
"""
MATCHA KILLER - Save Chrome Login Session

用途：
連接已經登入丸久小山園的 Chrome，
將登入 Cookie / Local Storage 保存到：
secrets/auth_state.json

注意：
1. 必須先執行 open_chrome.bat。
2. 必須在 Chrome 手動登入會員。
3. 保存後不要分享 auth_state.json。
4. 不要將登入狀態上傳 GitHub。
"""

from pathlib import Path
from playwright.sync_api import sync_playwright
import sys

# 專案根目錄
ROOT = Path(__file__).resolve().parents[1]

# Session 保存位置
STATE_FILE = ROOT / "secrets" / "auth_state.json"

# Chrome Remote Debugging
CHROME_CDP_URL = "http://127.0.0.1:9222"

# 官網網址
TARGET_DOMAIN = "marukyu-koyamaen.co.jp"


def save_session():

    print("=" * 50)
    print("MATCHA KILLER - SESSION SAVER")
    print("=" * 50)

    STATE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    print("\n正在連接 Chrome...")

    with sync_playwright() as p:

        try:
            browser = p.chromium.connect_over_cdp(
                CHROME_CDP_URL
            )

        except Exception as e:
            raise RuntimeError(
                "無法連接 Chrome！\n"
                "請先雙擊 open_chrome.bat，"
                "並保持 Chrome 開啟。\n"
                f"詳細錯誤：{e}"
            )

        contexts = browser.contexts

        if not contexts:
            raise RuntimeError(
                "找不到 Chrome Browser Context。"
            )

        context = contexts[0]

        pages = context.pages

        if not pages:
            raise RuntimeError(
                "Chrome 沒有開啟任何網頁。"
            )

        # 確認官網分頁存在
        website_open = False

        for page in pages:

            url = page.url.lower()

            if TARGET_DOMAIN in url:

                website_open = True

                print("\n找到丸久小山園網頁：")
                print(url)

                break

        if not website_open:

            raise RuntimeError(
                "找不到丸久小山園網站分頁。\n"
                "請先在 Chrome 開啟官網並登入。"
            )

        print("\n正在保存登入狀態...")

        context.storage_state(
            path=str(STATE_FILE)
        )

        print("\n" + "=" * 50)
        print("SESSION 保存成功！")
        print("=" * 50)

        print("\n保存位置：")
        print(STATE_FILE)

        print("\n請勿分享這個檔案，也不要上傳 GitHub。")

        # 不關閉使用者的 Chrome
        # 不登出會員


if __name__ == "__main__":

    try:
        save_session()

    except Exception as error:

        print("\nSESSION 保存失敗！")
        print(error)

        sys.exit(1)
