import os
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, render_template_string
import requests
from bs4 import BeautifulSoup

app = Flask(__name__)

TARGET_URL = "https://marukyu-koyamaen.co.jp"
CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "180"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()

state = {
    "last_checked": None,
    "in_stock": [],
    "out_of_stock_count": 0,
    "error": None,
}


def check_stock():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        resp = requests.get(TARGET_URL, headers=headers, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        in_stock_items = []
        out_count = 0

        for item in soup.select("ul.products li.product, .product-item, li.type-product"):
            title_el = item.select_one("h2, h3, h4, .woocommerce-loop-product__title")
            if not title_el:
                continue
            name = title_el.get_text(strip=True)
            link_el = item.select_one("a[href]")
            link = link_el["href"] if link_el else TARGET_URL

            text_lower = item.get_text(" ", strip=True).lower()
            is_sold_out = (
                "out of stock" in text_lower
                or "sold out" in text_lower
                or item.select_one(".outofstock, .sold-out") is not None
            )

            if is_sold_out:
                out_count += 1
            else:
                in_stock_items.append({"name": name, "url": link})

        prev_names = {x["name"] for x in state["in_stock"]}
        new_items = [x for x in in_stock_items if x["name"] not in prev_names]

        state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state["in_stock"] = in_stock_items
        state["out_of_stock_count"] = out_count
        state["error"] = None

        if new_items and WEBHOOK_URL:
            msg = "丸久小山園補貨通知：\n" + "\n".join(f"- {x['name']}: {x['url']}" for x in new_items)
            try:
                requests.post(WEBHOOK_URL, data=msg.encode("utf-8"), timeout=10)
            except Exception:
                pass

    except Exception as e:
        state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state["error"] = str(e)


def background_loop():
    while True:
        check_stock()
        time.sleep(CHECK_INTERVAL)


HTML_PAGE = """
<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>丸久小山園 抹茶補貨網頁通知</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 720px; margin: 40px auto; padding: 0 20px; background: #f6f8f5; color: #222; }
    .card { background: #fff; border-radius: 12px; padding: 24px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); margin-bottom: 20px; }
    h1 { font-size: 1.4rem; color: #2d5a27; margin-top: 0; }
    button { background: #2d5a27; color: #fff; border: none; padding: 10px 18px; border-radius: 8px; font-size: 1rem; cursor: pointer; margin-right: 10px; }
    button.secondary { background: #5c7059; }
    button:disabled { background: #aaa; cursor: default; }
    .status { font-size: 0.92rem; color: #555; margin-top: 12px; }
    .badge { display: inline-block; padding: 4px 10px; border-radius: 99px; font-size: 0.85rem; font-weight: bold; }
    .badge.ok { background: #e3f5e1; color: #1e6b18; }
    .badge.warn { background: #fff3cd; color: #856404; }
    ul { padding-left: 20px; }
    li { margin: 8px 0; }
    a { color: #2d5a27; font-weight: 600; text-decoration: none; }
    a:hover { text-decoration: underline; }
  </style>
</head>
<body>
  <div class="card">
    <h1>🍵 丸久小山園 抹茶庫存監控</h1>
    <button id="notifyBtn" onclick="enableNotify()">🔔 開啟網頁桌面通知</button>
    <button class="secondary" onclick="testNotify()">🔊 測試通知音效</button>
    <button class="secondary" onclick="manualCheck()">🔄 立即檢查</button>
    <div class="status" id="permStatus">通知狀態：尚未開啟（請點擊上方按鈕授權瀏覽器通知）</div>
    <div class="status" id="lastCheck">最後檢查時間：載入中...</div>
  </div>

  <div class="card">
    <h2>目前有貨商品 (<span id="stockCount">0</span>)</h2>
    <div id="stockList">讀取中...</div>
  </div>

  <script>
    let knownItems = new Set();
    let firstLoad = true;

    function playBeep() {
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(880, ctx.currentTime);
        gain.gain.setValueAtTime(0.2, ctx.currentTime);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.35);
      } catch (e) {}
    }

    function updatePermText() {
      const el = document.getElementById("permStatus");
      const btn = document.getElementById("notifyBtn");
      if (!("Notification" in window)) {
        el.innerHTML = '通知狀態：<span class="badge warn">此瀏覽器不支援桌面通知（仍會有提示音）</span>';
        return;
      }
      if (Notification.permission === "granted") {
        el.innerHTML = '通知狀態：<span class="badge ok">已開啟（保持此分頁開啟即可接收補貨通知）</span>';
        btn.disabled = true;
        btn.textContent = "✅ 網頁通知已啟用";
      } else if (Notification.permission === "denied") {
        el.innerHTML = '通知狀態：<span class="badge warn">已被瀏覽器封鎖，請從網址列左側重新允許通知</span>';
      }
    }

    async function enableNotify() {
      if ("Notification" in window) {
        await Notification.requestPermission();
        updatePermText();
      }
      playBeep();
    }

    function testNotify() {
      playBeep();
      if ("Notification" in window && Notification.permission === "granted") {
        new Notification("🍵 測試通知成功", {
          body: "當丸久小山園抹茶補貨時，你會看到這個彈窗！",
        });
      } else {
        alert("提示音已播放！若要看桌面彈窗，請先點「開啟網頁桌面通知」。");
      }
    }

    async function fetchStatus() {
      try {
        const res = await fetch("/api/status");
        const data = await res.json();
        document.getElementById("lastCheck").textContent =
          `最後檢查時間：${data.last_checked || "檢查中"}（缺貨商品數：${data.out_of_stock_count}）`;
        document.getElementById("stockCount").textContent = data.in_stock.length;

        const listEl = document.getElementById("stockList");
        if (data.error) {
          listEl.innerHTML = `<p style="color:red;">抓取錯誤：${data.error}</p>`;
          return;
        }

        if (data.in_stock.length === 0) {
          listEl.innerHTML = "<p>目前頁面所有抹茶皆顯示缺貨中。</p>";
        } else {
          listEl.innerHTML = "<ul>" + data.in_stock.map(
            item => `<li><a href="${item.url}" target="_blank">${item.name}</a></li>`
          ).join("") + "</ul>";
        }

        const newlyAvailable = data.in_stock.filter(item => !knownItems.has(item.name));
        if (!firstLoad && newlyAvailable.length > 0) {
          playBeep();
          const names = newlyAvailable.map(x => x.name).join("、");
          if ("Notification" in window && Notification.permission === "granted") {
            const n = new Notification("🍵 丸久小山園抹茶補貨啦！", {
              body: `新上架/補貨：${names}`,
            });
            n.onclick = () => window.open(newlyAvailable[0].url, "_blank");
          }
        }

        knownItems = new Set(data.in_stock.map(x => x.name));
        firstLoad = false;
      } catch (e) {}
    }

    async function manualCheck() {
      document.getElementById("lastCheck").textContent = "正在立即檢查官方網站...";
      await fetch("/check");
      await fetchStatus();
    }

    updatePermText();
    fetchStatus();
    setInterval(fetchStatus, 30000);
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_PAGE)


@app.route("/api/status")
def api_status():
    return jsonify(state)


@app.route("/check")
def trigger_check():
    check_stock()
    return jsonify(state)


threading.Thread(target=background_loop, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
