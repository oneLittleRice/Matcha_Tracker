# 抹茶殺手 (Marukyu Matcha Monitor - 安全混合架構版)

本專案提供 **步驟化診斷 Log**、**全方位防呆與資安防護**，並支援 **「自己網路 IP 登入官網 + Render 雲端渲染」** 的混合架構，徹底解決雲端機房 IP 被官網阻擋的問題，同時確保敏感資訊絕不暴露於 GitHub。

---

## 專案檔案結構（檔名完全一致）

```text
marukyu-matcha-monitor-web-login/
├── app.py               # Flask 主程式（含資安標頭、速率限制、/api/ingest 接收端點）
├── config.py            # 設定載入、啟動防呆驗證、Log 敏感字元自動遮罩
├── local_agent.py       # 本機住宅 IP 登入代理腳本（用自己網路登入並推送到 Render）
├── progress.py          # 即時執行步驟狀態追蹤
├── render.yaml          # Render 部署設定檔（環境變數標記 sync: false）
├── requirements.txt     # Python 套件清單
├── scheduler.py         # 背景排程模組
├── scraper.py           # 商品與庫存解析器
├── shop_client.py       # 官網連線客戶端（6 階段詳細診斷 Log 與表單/CSRF 自動解析）
├── storage.py           # 原子化快照儲存（過濾敏感資訊）
├── templates/
│   └── index.html       # 響應式監控儀表板（含即時診斷 Log 檢視器）
├── .env.example         # 環境變數範本（不含任何密碼）
└── .gitignore           # 嚴格排除 .env、快照資料與快取，防止外洩至 GitHub
```

---

## 快速開始與兩種登入模式

### 1. 本機啟動與測試
```bash
# 安裝依賴
pip install -r requirements.txt

# 複製環境變數範本（.env 已被 .gitignore 排除，不會上傳 GitHub）
cp .env.example .env

# 啟動伺服器
python app.py
```
啟動後開啟瀏覽器前往 `http://localhost:10000`。

---

### 2. 透過「自己的網路 IP」登入官網並推送至 Render（推薦）

當 Render 的雲端 IP 被丸久小山園防火牆或 Cloudflare 攔截時，請使用此模式：

1. **在 Render 後台設定環境變數**（`Environment` 分頁）：
   - `INGEST_SECRET_TOKEN`：設定一組高強度隨機字串（例如 `mk_live_98a7f6d5e4c3b2a1...`）。
   - `DASHBOARD_PASSCODE`：（選填）設定網頁儀表板的存取密碼。
2. **在自己電腦（使用家中 Wi-Fi 或手機熱點 IP）執行代理腳本**：
   ```bash
   python local_agent.py
   ```
3. 依提示輸入 Render 網址、`INGEST_SECRET_TOKEN` 與官網帳號密碼：
   - 帳號密碼**只留在您電腦的記憶體**，直接向丸久小山園官網登入，**完全不會經過 Render**。
   - 登入與抓取完成後，`local_agent.py` 會透過 HTTPS 攜帶 `X-Ingest-Token` 將商品庫存狀態推送至 Render 的 `/api/ingest`，網頁隨即自動渲染最新結果！

---

## 步驟化診斷 Log 說明

無論使用雲端或本機模式，系統都會記錄以下 7 個階段的詳細狀態，出錯時會直接標示卡在哪一步：
1. `1.取得登入頁面`：檢查是否能連線官網及 HTTP 狀態碼（若回傳 403/503 代表 IP 被阻擋）。
2. `1.5.安全驗證偵測`：自動偵測 Cloudflare Turnstile、reCAPTCHA 或 WAF。
3. `2.解析登入表單`：自動抓取 `<form>` 的 `action`、隱藏 CSRF Token 與實際帳號/密碼欄位名稱。
4. `3.送出登入請求`：送出 POST 並檢查是否成功取得 Session Cookie。
5. `4.驗證登入狀態`：檢查頁面是否出現登出/會員中心標記，或擷取官網的錯誤提示文字。
6. `5.抓取商品目錄頁` & `6.解析商品庫存`：驗證商品清單抓取數量。
7. `7.Render雲端接收渲染`：確認本機 IP 資料已安全寫入 Render。
