
"""
使用電腦已安裝的 Google Chrome 手動登入丸久小山園。
登入狀態儲存於 secrets/auth_state.json。
"""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "secrets" / "auth_state.json"
URL = "https://www.marukyu-koyamaen.co.jp/"

def main():
    STATE.parent.mkdir(parents=True, exist_ok=True)

    print("正在開啟電腦已安裝的 Google Chrome...")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=False
        )

        context = browser.new_context()
        page = context.new_page()

        page.goto(URL, wait_until="domcontentloaded")

        input("請在 Chrome 完成會員登入，確認成功後按 Enter：")

        context.storage_state(path=str(STATE))

        print("登入狀態已保存：", STATE)

        browser.close()

if __name__ == "__main__":
    main()
