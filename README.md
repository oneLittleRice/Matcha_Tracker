# 抹茶殺手｜MATCHA KILLER（無資料庫版）

個人用途的 Flask 商品目錄與庫存監控儀表板。包含 3D 庫存狀態視覺化、商品搜尋、手動檢查，以及可選的定時檢查。

**本版本不使用 SQLite、其他資料庫或持久化商品快取。** 商品檢查結果只保存在 Flask 程序的記憶體中；關閉或重新啟動程式後，資料會回到初始「未知」狀態。

## 重要功能與限制

- 3D 商品/規格庫存狀態圖。
- 商品名稱搜尋。
- 手動檢查及可選的定時檢查。
- 不建立資料庫、不保存歷史庫存紀錄。
- 不會把官網帳號密碼寫入程式碼。
- 可選擇使用 Playwright 的可見瀏覽器人工登入，登入狀態保存在 `secrets/auth_state.json`。該檔案含 Cookie/Token，必須視同密碼保護，不能分享或提交 Git。
- **目前 `scraper.py` 仍是公開商品目錄解析器，不是已驗證的會員登入規格庫存擷取器。** 不能保證能讀到登入後每一個規格的即時庫存。要完成這部分，仍需依官網允許的存取方式及實際頁面結構調整解析器。
- 使用自動化前，請先確認官網條款及官方授權；不得繞過 CAPTCHA、403、速率限制或其他存取控制。

## 1. 安裝

建議 Python 3.10 或更新版本。

### Windows PowerShell

```powershell
cd matcha_killer_nodb
py -m venv .venv
.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

### macOS / Linux

```bash
cd matcha_killer_nodb
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

若要使用 Playwright 人工登入工具，安裝 Chromium：

```bash
playwright install chromium
```

## 2. 啟動 Dashboard

```bash
python main.py
```

瀏覽器開啟：

http://127.0.0.1:10000

## 3. （選用）人工登入並保存登入狀態

```bash
python tools/manual_login.py
```

工具會開啟可見瀏覽器，請自行登入官網；程式不會要求你把密碼輸入終端機。登入完成後回到終端機按 Enter，登入狀態會保存到：

`secrets/auth_state.json`

注意：目前公開目錄 scraper 尚未使用這份登入狀態抓取會員規格庫存。這個登入工具只是保存本機瀏覽器 session，並不代表會員庫存監控已完成。

## 4. 定時檢查

編輯 `.env`：

```env
CHECK_INTERVAL=1800
ENABLE_SCHEDULER=true
```

`CHECK_INTERVAL` 單位為秒，最低 60 秒。預設關閉定時檢查。此排程只在目前 Flask 程序存活期間執行。

## 5. GitHub 安全

`.gitignore` 已排除 `.env`、`secrets/`、登入狀態檔、日誌、Python 快取及虛擬環境。請勿刪除這些規則。

請確認沒有將 `.env` 或 `secrets/auth_state.json` 加入 Git。若密碼或 Cookie 曾經推送到 GitHub，應立即更換密碼/撤銷 session；只刪除檔案不會清除 Git 歷史中的秘密。

## 6. API

| 路徑 | 方法 | 功能 |
|---|---|---|
| `/` | GET | Dashboard |
| `/api/status` | GET | 目前記憶體中的儀表板資料 |
| `/api/search?q=...` | GET | 搜尋目前商品清單 |
| `/api/check` | POST | 手動觸發目錄檢查 |
| `/health` | GET | 健康檢查 |

已移除 `/api/history`，因為此版本不保存歷史資料。

## 7. 無資料庫模式的行為

- 商品清單及最新一次檢查結果存在記憶體。
- 重新啟動 Flask 後，商品狀態重置為「未知」。
- 不支援跨重啟的庫存歷史、補貨趨勢或缺貨時間統計。
- `secrets/auth_state.json` 是登入 session 檔，不是資料庫；它只保存登入狀態，並且已排除於 Git。
