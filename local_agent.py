"""
本機住宅 IP 登入與同步代理 (Local IP Agent)
----------------------------------------------------------------
用途：
1. 解決 Render 雲端機房 IP 被丸久小山園防火牆/Cloudflare 封鎖的問題。
2. 帳號與密碼完全在「您自己的電腦」記憶體中輸入並直接連線官網，不經過第三方伺服器，
   也不會寫入任何檔案或上傳至 GitHub。
3. 抓取完庫存結果後，透過加密 HTTPS + INGEST_SECRET_TOKEN 推送到您的 Render 網站渲染。

執行方式：
  python local_agent.py
"""
import getpass
import os
import sys
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

from config import Config, mask_email
from scraper import scrape_catalog

load_dotenv()


def main():
    print("=" * 64)
    print("  抹茶殺手 - 本機住宅 IP 安全登入與 Render 同步工具")
    print("=" * 64)
    print("說明：本工具將使用您目前的家裡/手機網路 IP 直接登入丸久小山園官網，")
    print("      並將最新庫存結果安全推送至您的 Render 雲端網頁進行渲染。
")

    render_url = os.getenv("RENDER_URL", "").strip()
    if not render_url:
        render_url = input("1. 請輸入您的 Render 網址 (例如 https://your-app.onrender.com): ").strip()
    render_url = render_url.rstrip("/")

    if not render_url.startswith("http"):
        print("[防呆錯誤] Render 網址必須以 http:// 或 https:// 開頭！")
        sys.exit(1)

    ingest_token = os.getenv("INGEST_SECRET_TOKEN", "").strip()
    if not ingest_token or ingest_token == "change-me-to-a-strong-random-token":
        ingest_token = getpass.getpass("2. 請輸入與 Render 環境變數一致的 INGEST_SECRET_TOKEN: ").strip()

    if not ingest_token:
        print("[防呆錯誤] INGEST_SECRET_TOKEN 不可為空！")
        sys.exit(1)

    # 測試 Render 連線與 Token 是否正確
    print(f"\n[檢查] 正在連線測試 Render 伺服器 ({render_url}/health)...")
    try:
        h_resp = requests.get(f"{render_url}/health", timeout=20)
        if h_resp.status_code != 200:
            print(f"[防呆警告] Render 健康檢查回傳 HTTP {h_resp.status_code}，可能正在喚醒中，稍後將自動重試。")
        else:
            print(f"[成功] Render 伺服器在線 (版本: {h_resp.json().get('version')})")
    except Exception as exc:
        print(f"[防呆錯誤] 無法連線到 Render 網址：{exc}")
        sys.exit(1)

    # 取得官網帳密（不回顯密碼，不存檔）
    email = Config.MARUKYU_EMAIL or input("3. 請輸入丸久小山園官網帳號 (Email): ").strip()
    password = Config.MARUKYU_PASSWORD or getpass.getpass("4. 請輸入丸久小山園官網密碼 (輸入時不會顯示字元): ")

    if not email or not password:
        print("[防呆錯誤] 帳號與密碼不可為空！")
        sys.exit(1)

    print(f"\n[開始] 正在使用本機網路 IP 登入官網 ({mask_email(email)})...")
    diag = []
    try:
        result, diag = scrape_catalog(email=email, password=password, diag=diag)
    except Exception as exc:
        print("
" + "!" * 64)
        print(f"[登入/抓取失敗] {exc}")
        print("--- 詳細步驟診斷 Log ---")
        for d in diag:
            mark = "OK" if d.get("ok") else "FAIL"
            print(f"  [{d.get('time')}] [{mark}] {d.get('step')}: {d.get('detail')}")
        print("!" * 64)
        sys.exit(1)
    finally:
        # 立即從記憶體清除密碼變數
        password = ""

    products = result["products"]
    now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
    print(f"\n[成功] 已透過本機 IP 成功抓取 {len(products)} 項商品！正在推送到 Render...")

    push_payload = {
        "products": products,
        "last_checked": now_iso,
        "logged_in": True,
        "active_account": mask_email(email),
        "diagnostics": diag[-20:],
    }

    for attempt in range(1, 4):
        try:
            resp = requests.post(
                f"{render_url}/api/ingest",
                json=push_payload,
                headers={"X-Ingest-Token": ingest_token},
                timeout=30,
            )
            if resp.status_code == 200:
                print(f"[完成] 資料已成功推送並渲染於 {render_url} ！")
                break
            elif resp.status_code in (401, 403):
                print(f"[資安阻擋] HTTP {resp.status_code}: INGEST_SECRET_TOKEN 驗證失敗或 IP 不在白名單。")
                sys.exit(1)
            else:
                print(f"[重試 {attempt}/3] Render 回傳 HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            print(f"[重試 {attempt}/3] 推送連線異常: {exc}")
        time.sleep(3)


if __name__ == "__main__":
    main()
