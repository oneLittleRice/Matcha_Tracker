# 抹茶殺手 MATCHA KILLER — Render 版

Flask 儀表板 + 輕量爬蟲。**不開瀏覽器**：用一般 HTTP 登入官方帳號，讀取商品目錄與商品頁，
解析價格、規格與庫存。免費方案即可執行，手機瀏覽器直接開網址就能看。

## 運作方式

1. 服務啟動後**自動檢查一次**，之後每 `CHECK_INTERVAL` 秒（預設 30 分鐘，最低 10 分鐘）檢查一次。
2. 目錄解析完成後（約數秒）就先顯示商品名稱與價格，接著逐頁補上規格與庫存。
3. 最近一次成功的結果會存成快照（`data/snapshot.json`），重啟後馬上有資料可看。
4. 失敗時頁面上方會顯示紅色橫幅：完整錯誤原因 + 每一步的 HTTP 狀態診斷。

庫存只有在頁面**明確標示**時才判為「有貨 / 缺貨」，否則顯示「未知」，不猜測。
規格庫存優先讀 WooCommerce 的 `data-product_variations`，其次 CSS class，最後才是頁面文字。

## 部署到 Render

1. 把整個資料夾推到 GitHub（`.env` 已在 `.gitignore`，不要提交帳密）。
2. Render → New → **Blueprint**，選這個 repo（會讀 `render.yaml`）；或 New → Web Service，手動設定：
   - Runtime：**Python 3**（不需要 Docker）
   - Build Command：`pip install -r requirements.txt`
   - Start Command：`gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT main:app`
3. Environment 新增：`MARUKYU_EMAIL`、`MARUKYU_PASSWORD`
4. 部署完成後開 `https://你的網址/health`，約 10～60 秒內 `products` 會大於 0。

> 若之前建立的是 Docker 版服務，請刪除重建，或把 Runtime 改回 Python。

## 環境變數（皆有預設值）

| 變數 | 預設 | 說明 |
|---|---|---|
| `MARUKYU_EMAIL` / `MARUKYU_PASSWORD` | — | 官網帳密（必填） |
| `ENABLE_SCHEDULER` | `true` | 啟動時與定時自動檢查 |
| `CHECK_INTERVAL` | `1800` | 自動檢查間隔秒數（最低 600） |
| `MAX_PRODUCTS_PER_CHECK` | `40` | 每次最多讀幾個商品頁（上限 80） |
| `PRODUCT_PAGE_DELAY_SECONDS` | `0.8` | 商品頁之間的等待（最低 0.5） |
| `MANUAL_CHECK_COOLDOWN` | `60` | 手動檢查最短間隔，避免手機連按 |
| `MAX_CHECK_SECONDS` | `150` | 單次檢查時間上限 |

## 本機執行與測試

```bash
pip install -r requirements.txt
cp .env.example .env   # 填入帳密
python main.py         # http://localhost:10000
pip install pytest && pytest -q tests
```

測試使用本機模擬的 WooCommerce 風格官網，涵蓋登入、規格解析、錯誤帳密、CAPTCHA、403。

## 限制與提醒

- 程式**不會**繞過 CAPTCHA、403/429、人機驗證或任何存取控制，遇到就停止並顯示原因。
- 若官網封鎖資料中心 IP（Render 屬於此類），橫幅會顯示 HTTP 403；此時只能改在自己的電腦執行。
- 若官網的登入表單或商品列表需要 JavaScript 才會出現，輕量爬蟲讀不到，橫幅會明確說明。
- Render 免費方案閒置 15 分鐘會休眠，喚醒後會讀取快照並重新檢查；重新部署會清空快照。
- 請確認官網使用條款允許個人自動化存取，並維持低頻率。

## API

| 路徑 | 方法 | 說明 |
|---|---|---|
| `/` | GET | 儀表板（支援手機版面） |
| `/api/status` | GET | 商品、統計、執行狀態與診斷 |
| `/api/search?q=` | GET | 搜尋商品／規格 |
| `/api/check` | POST | 手動檢查（有冷卻時間） |
| `/health` | GET | 健康檢查，含目前進度與錯誤 |
