"""
選用工具：以可見瀏覽器手動登入。
不要求輸入或保存帳號密碼；使用者自行在瀏覽器完成官網登入。
登入狀態會寫入 secrets/auth_state.json，該檔案等同機密，已列入 .gitignore。
使用前請先確認官網條款允許此類瀏覽器工作流程。
"""
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "secrets" / "auth_state.json"
URL = "https://www.marukyu-koyamaen.co.jp/"

def main():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    print("將開啟瀏覽器。請自行登入官網；不要把密碼貼到終端機。")
    print("完成登入後，回到終端機按 Enter 儲存登入狀態。")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(URL, wait_until="domcontentloaded")
        input("完成登入後按 Enter：")
        context.storage_state(path=str(STATE))
        print(f"登入狀態已保存至：{STATE}")
        print("注意：此檔案含有登入 Cookie/Token，請勿分享或提交 Git。")
        browser.close()

if __name__ == "__main__":
    main()
