# 抹茶殺手 MATCHA KILLER

Flask 手機版商品監控儀表板。登入方式已統一為 **Render Environment 帳密 + Playwright Chromium**；登入、商品目錄與商品頁共用同一個 Browser Context，不再使用 requests 登入、手動 Cookie 匯出或 `auth_state.json`。

## 登入與資料流程

1. Render 啟動服務，從 Environment 讀取 `MARUKYU_EMAIL` 與 `MARUKYU_PASSWORD`。
2. Playwright 啟動 Chromium，開啟官網帳戶頁並透過正常登入表單送出帳密。
3. 保留同一個 Browser Context 的 Cookie、nonce 與登入狀態。
4. 使用同一個 Page 讀取商品目錄及各商品頁。
5. BeautifulSoup 解析商品名稱、價格、規格與庫存；不明確的庫存狀態顯示 `unknown`。

密碼不會寫入檔案、快照或診斷訊息。程式不會繞過 CAPTCHA、人機驗證、403/429、IP 封鎖或其他存取控制。

## 部署到 Render

1. 將整個專案資料夾推送到 GitHub。不要提交 `.env` 或任何帳密。
2. Render 選 **New → Blueprint**，連接 GitHub repository，讓 Render 讀取 `render.yaml`；或建立 Web Service 並選 Docker。
3. 等待 Docker build 完成。映像檔會安裝 Playwright 與 Chromium 執行環境。
4. 到服務的 **Environment** 設定：
   - `MARUKYU_EMAIL`：官網會員 Email
   - `MARUKYU_PASSWORD`：官網會員密碼
5. 儲存後重新部署。打開 `https://你的服務網址/health` 確認服務狀態，再開首頁查看檢查進度。

若已經建立舊的 Python Runtime 服務，請依 Blueprint 的 Docker 設定建立/更新服務；舊 Python Start Command 不適用於此版。

## 本機執行

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
copy .env.example .env
# 編輯 .env，填入 MARUKYU_EMAIL / MARUKYU_PASSWORD
python main.py
```

瀏覽 `http://localhost:10000`。

## 重要環境變數

| 變數 | 預設 | 說明 |
|---|---:|---|
| `MARUKYU_EMAIL` | 空 | 官網登入 Email，必填 |
| `MARUKYU_PASSWORD` | 空 | 官網密碼，必填 |
| `ACCOUNT_URL` | 官網帳戶頁 | 登入頁網址 |
| `CATALOG_URL` | Matcha 目錄 | 商品目錄網址 |
| `ENABLE_SCHEDULER` | `true`（Render） | 啟用自動檢查 |
| `CHECK_INTERVAL` | `1800` | 自動檢查間隔秒數，最低 600 |
| `MAX_PRODUCTS_PER_CHECK` | `40` | 每輪最多檢查商品數 |
| `PRODUCT_PAGE_DELAY_SECONDS` | `1.5` | 商品頁間隔，最低 0.5 秒 |
| `MAX_CHECK_SECONDS` | `150` | 單輪檢查時間上限 |
| `MANUAL_CHECK_COOLDOWN` | `60` | 手動檢查冷卻秒數 |

## 功能/API

- `/`：手機版 Dashboard
- `/api/status`：商品、庫存統計、執行狀態
- `/api/search?q=`：搜尋商品與規格
- `/api/check`：手動啟動檢查（有冷卻時間）
- `/health`：健康檢查

## 故障判讀

- `缺少 MARUKYU_EMAIL...`：Render Environment 未設定或變數名稱錯誤。
- `登入失敗`：官網表單回報登入錯誤，請確認帳密。
- `找不到帳號欄位/密碼欄位`：官網登入頁 DOM 可能已變更。
- `CAPTCHA／人機驗證`：官網要求額外驗證；程式會停止，不會繞過。
- `HTTP 403`：伺服器拒絕存取，不等同於密碼錯誤；可能與 Render 出口 IP 或官網政策有關。
- `HTTP 429`：請求頻率受限。請降低檢查頻率，不要連續手動觸發。
- 登入成功但目錄為 0 筆：檢查商品目錄 DOM、會員權限或商品是否由額外請求載入。

Render 免費方案可能休眠，且本機檔案系統不應視為永久儲存。若需跨部署保存快照，應另接持久化資料庫或磁碟。
