# 抹茶殺手｜GitHub Actions + GitHub Pages

這份專案把原本需要常駐 Flask/Render 背景執行緒的監控，改成 GitHub Actions 定時執行：

1. Actions 每 30 分鐘抓取 Marukyu Koyamaen 英文版抹茶目錄。
2. 成功時更新 `docs/data.json`，並由 `GITHUB_TOKEN` 自動 commit/push。
3. GitHub Pages 從 `docs/` 發佈 `index.html`，前端讀取同資料夾的 `data.json`。

> 重要：目前採用你舊專案可確認的公開目錄 `requests + BeautifulSoup` 流程，**不使用 Playwright、不需要本機 Python、不需要手動登入或 `auth_state.json`**。舊程式的網站登入選擇器與實際受保護頁面資訊沒有完整資料，因此不能憑空編造登入流程。若網站後續要求登入，需先取得實際登入頁面/欄位流程，再加入安全登入步驟。

## 1. 建立 GitHub 私有倉庫

1. 到 https://github.com/new
2. Repository name 輸入 `matcha-tracker`。
3. 選 **Private**。
4. 不要勾選自動建立 README、`.gitignore` 或 License（ZIP 已經包含）。
5. 建立倉庫。

## 2. 上傳 ZIP 內容

1. 解壓縮 `matcha-tracker.zip`。
2. 進入解壓後的 `matcha-tracker` 資料夾。
3. 將裡面的所有檔案與資料夾上傳到 GitHub 倉庫根目錄。要看得到 `.github`、`docs`、`scripts`、`requirements.txt`、`README.md`，不能多包一層 `matcha-tracker/matcha-tracker/`。
4. GitHub 網頁按 **Add file → Upload files**，拖入上述內容並 Commit changes 到 `main`。

## 3. 開啟 Actions 寫入權限

1. 倉庫 → **Settings → Actions → General**。
2. 找到 **Workflow permissions**。
3. 選 **Read and write permissions**。
4. Save。

Workflow 已宣告 `permissions: contents: write`；這個設定允許內建 `GITHUB_TOKEN` 把 `docs/data.json` commit 回同一個倉庫，不需要另外建立 Personal Access Token。

## 4. 第一次手動測試

1. 倉庫 → **Actions**。
2. 左側選 **Update matcha stock data**。
3. 按 **Run workflow → Run workflow**。
4. 等待工作完成，點進執行紀錄查看 `Scrape catalog and update JSON` 的 log。
5. 成功後到 `docs/data.json` 檢查 `last_checked`、`products` 和統計數字。

排程設為每 30 分鐘一次（UTC cron `*/30 * * * *`）。GitHub 排程可能延遲，不保證整點準時；排程只會在預設分支 `main` 啟用。

## 5. 開啟 GitHub Pages

1. 倉庫 → **Settings → Pages**。
2. Build and deployment 選 **Deploy from a branch**。
3. Branch 選 `main`，資料夾選 `/docs`，按 Save。
4. 等待 Pages 部署完成，該頁面會顯示網站網址。

**私有倉庫注意事項：** GitHub Pages 對私有倉庫的可用性與網站可見性取決於 GitHub 帳戶/組織方案。若設定頁面不允許從 Private repo 發佈，不能單靠這份程式突破方案限制。另請注意，Pages 網站與 `data.json` 可能對外公開；不要把帳號、密碼、Cookie、登入狀態或私人資料寫進 `docs/`。

## 6. 資安

- 不要把帳密寫進 Python、HTML、JSON 或 Git。
- `.env`、`secrets/`、`auth_state.json` 已列入 `.gitignore`。
- 目前這個公開商品目錄版本不需要帳密，也不需要在 GitHub Secrets 設定登入資訊。
- 若未來確認目標網站必須登入，再到 **Settings → Secrets and variables → Actions → New repository secret** 設定，例如 `MARUKYU_EMAIL`、`MARUKYU_PASSWORD`，並只由 workflow 的環境變數傳入程式；切勿輸出環境變數或頁面 Cookie 到 log。

## 7. 庫存狀態判讀限制

- 只在商品卡片明確出現 `in stock` 時標記有庫存。
- 明確出現 `out of stock` / `sold out` 等字樣時標記售罄。
- 其他情況標記「無法確認」，不會把未知當成缺貨。
- 若網站改版、拒絕請求或解析不到商品，workflow 會失敗並留下錯誤 log；若已有成功資料，會保留上一份商品資料，不會用空清單覆蓋。
- 目前舊專案的商品清單中，除 Unkaku 外多數商品網址指向分類頁，因此初始清單只作參考；成功抓取時以官網實際商品詳細頁連結為準。

## 專案結構

```text
matcha-tracker/
├── .github/workflows/update.yml
├── docs/
│   ├── index.html
│   └── data.json
├── scripts/
│   ├── scraper.py
│   └── update_data.py
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```
