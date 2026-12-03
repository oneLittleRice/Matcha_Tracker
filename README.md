# 抹茶殺手 MATCHA KILLER — Render 版（無資料庫）

Flask Dashboard + Playwright。商品狀態只保存在單一 Flask worker 的記憶體中，不使用 SQLite 或其他資料庫。Render 重啟後狀態會重置。

## Render 部署

1. 將此專案內容推送到 GitHub（不要提交 `.env`、密碼、Cookie 或登入狀態）。
2. 在 Render 建立 Web Service，連接此 GitHub Repository。
3. 設定：
   - **Build Command**：`pip install -r requirements.txt && playwright install --with-deps chromium`
   - **Start Command**：`gunicorn --workers 1 --threads 4 --timeout 180 main:app`
4. 在 Render → Environment 新增：
   - `MARUKYU_EMAIL`：丸久小山園國際網店登入 Email
   - `MARUKYU_PASSWORD`：網店密碼
5. 儲存並部署。部署後開啟 `/health`，確認服務回傳 `status: ok`。
6. Dashboard 按「立即檢查」時才會啟動登入及讀取流程。預設不啟用背景排程。

也可使用 `render.yaml` Blueprint。密碼欄位會要求在 Render Dashboard 手動填入。

## 本機執行（選用）

Python 3.10+：

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
python main.py
```

## 監控行為與限制

- 使用 Render Environment Variables 提供帳密，不會將密碼寫入程式碼或檔案。
- 使用官方網站正常帳號登入表單；不會繞過 CAPTCHA、人機驗證、403、封鎖、速率限制或其他存取控制。遇到這些情況會停止並回報錯誤。
- 每次檢查最多讀取 `MAX_PRODUCTS_PER_CHECK` 個商品頁，商品頁之間至少等待 `PRODUCT_PAGE_DELAY_SECONDS` 秒。
- `CHECK_INTERVAL` 最低為 1800 秒（30 分鐘）；背景排程預設關閉。請先確認官網最新使用條款及自動化存取政策，若網站不允許自動化，請停用檢查並改用人工瀏覽。
- 只會把頁面明確標示的「有貨／缺貨」判斷為狀態。無法明確辨識時顯示「未知」，不會猜測。
- 官網若變更登入欄位、商品 DOM 或資料呈現方式，可能需要更新程式。首次部署請先用少量商品驗證。
- 不保證每一個規格都能取得庫存狀態；商品頁只顯示規格而沒有明確庫存訊息時，規格會標示未知。

## Render 注意事項

- 使用單一 Gunicorn worker，避免記憶體狀態分散及同時啟動多個檢查器。
- Render 免費服務可能休眠；休眠/重啟會清空記憶體狀態。
- 不需要 `auth_state.json`、`save_session.py`、`open_chrome.bat` 或本機 Chrome。
- 請勿在 GitHub 提交 `.env`、帳密、Cookie 或瀏覽器 session。

## API

| 路徑 | 方法 | 說明 |
|---|---|---|
| `/` | GET | Dashboard |
| `/api/status` | GET | 商品及監控狀態 |
| `/api/search?q=...` | GET | 搜尋商品 |
| `/api/check` | POST | 手動開始檢查 |
| `/health` | GET | 健康檢查 |
