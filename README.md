# 丸久小山園（Marukyu Koyamaen）抹茶補貨監控器

專為免寫程式／無本機開發環境設計，可直接上傳至雲端託管平台（如 Render、Railway、Zeabur、Koyeb、Replit）自動執行。

## 監控目標
- `https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1`

## 專案檔案說明
- `main.py`：主程式，內建定時背景排程與網頁健康檢查 API（`/` 與 `/check`）。
- `requirements.txt`：Python 相依套件清單，託管平台會自動安裝。
- `Procfile`：標準雲端託管啟動指令。

## 部署步驟（免裝 VS Code）
1. **上傳程式碼**：將整個 ZIP 專案上傳到 GitHub（可用網頁版「Upload files」直接拖曳解壓後的檔案），或直接匯入支援 ZIP 部署的平台（如 Zeabur / Replit）。
2. **設定環境變數（選填）**：
   - `WEBHOOK_URL`：填入你的 **Discord Webhook** 或 **Slack Webhook** 網址，有補貨時會立刻推播通知。
   - `CHECK_INTERVAL`：檢查間隔秒數，預設 `300`（每 5 分鐘檢查一次）。
   - `TARGET_URL`：預設已設為 `https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha?viewall=1`。
3. **啟動服務**：啟動指令為 `python main.py`。部署完成後，打開平台給你的網址即可看到目前監控狀態；連到 `/check` 可手動觸發一次即時檢查。
