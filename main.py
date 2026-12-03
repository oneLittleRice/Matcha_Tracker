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
    "products": [],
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

        parsed_products = []
        seen_names = set()

        for item in soup.select("ul.products li.product, .product-item, li.type-product"):
            title_el = item.select_one("h2, h3, h4, .woocommerce-loop-product__title")
            if not title_el:
                continue
            name = title_el.get_text(strip=True)
            if not name or name in seen_names:
                continue
            seen_names.add(name)

            link_el = item.select_one("a[href]")
            link = link_el["href"] if link_el else TARGET_URL

            price_el = item.select_one(".price")
            price = price_el.get_text(" ", strip=True) if price_el else ""

            text_lower = item.get_text(" ", strip=True).lower()
            is_sold_out = (
                "out of stock" in text_lower
                or "sold out" in text_lower
                or item.select_one(".outofstock, .sold-out") is not None
            )

            parsed_products.append({
                "name": name,
                "url": link,
                "price": price,
                "in_stock": not is_sold_out,
            })

        prev_in_stock = {p["name"] for p in state["products"] if p["in_stock"]}
        newly_restocked = [
            p for p in parsed_products
            if p["in_stock"] and p["name"] not in prev_in_stock
        ]

        state["last_checked"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state["products"] = parsed_products
        state["error"] = None

        if newly_restocked and WEBHOOK_URL:
            msg = "🍵 丸久小山園補貨通知：\n" + "\n".join(
                f"- {p['name']}: {p['url']}" for p in newly_restocked
            )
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
  <title>丸久小山園 目標抹茶監控系統</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 860px; margin: 30px auto; padding: 0 16px; background: #f4f7f2; color: #222; }
    .card { background: #fff; border-radius: 12px; padding: 22px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); margin-bottom: 18px; }
    h1 { font-size: 1.4rem; color: #2d5a27; margin: 0 0 14px 0; }
    h2 { font-size: 1.15rem; color: #2d5a27; margin: 0 0 12px 0; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
    button { background: #2d5a27; color: #fff; border: none; padding: 9px 15px; border-radius: 8px; font-size: 0.95rem; cursor: pointer; font-weight: 600; }
    button.secondary { background: #5a6e57; }
    button.outline { background: #fff; color: #2d5a27; border: 1.5px solid #2d5a27; }
    button:disabled { background: #9db09a; cursor: default; }
    .status { font-size: 0.9rem; color: #555; margin-top: 6px; }
    .badge { display: inline-block; padding: 3px 10px; border-radius: 99px; font-size: 0.82rem; font-weight: bold; }
    .badge.ok { background: #dcfce7; color: #166534; }
    .badge.warn { background: #fef3c7; color: #92400e; }
    .badge.out { background: #fee2e2; color: #991b1b; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }
    input[type="text"] { flex: 1; min-width: 200px; padding: 8px 12px; border: 1px solid #ccc; border-radius: 8px; font-size: 0.95rem; }
    .product-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 10px; max-height: 520px; overflow-y: auto; padding-right: 4px; }
    .item { display: flex; align-items: flex-start; gap: 10px; padding: 10px 12px; border: 1.5px solid #e5e7eb; border-radius: 10px; cursor: pointer; transition: 0.15s; background: #fafafa; }
    .item:hover { border-color: #2d5a27; background: #f0f7ef; }
    .item.selected { border-color: #2d5a27; background: #eaf5e8; }
    .item input[type="checkbox"] { width: 18px; height: 18px; margin-top: 2px; accent-color: #2d5a27; cursor: pointer; }
    .item-info { flex: 1; }
    .item-name { font-weight: 600; font-size: 0.95rem; display: block; margin-bottom: 4px; }
    .item-meta { display: flex; justify-content: space-between; align-items: center; font-size: 0.82rem; color: #666; }
    .target-alert { background: #ecfdf5; border: 1.5px solid #10b981; border-radius: 10px; padding: 14px; margin-bottom: 16px; }
    .target-alert h3 { margin: 0 0 8px 0; color: #065f46; font-size: 1.05rem; }
    .target-alert a { color: #047857; font-weight: bold; text-decoration: underline; }
  </style>
</head>
<body>
  <div class="card">
    <h1>🍵 丸久小山園 目標抹茶補貨監控</h1>
    <div class="btn-row">
      <button id="notifyBtn" onclick="enableNotify()">🔔 開啟網頁桌面通知</button>
      <button class="secondary" onclick="testNotify()">🔊 測試通知彈窗與音效</button>
      <button class="secondary" onclick="manualCheck()">🔄 立即檢查庫存</button>
    </div>
    <div class="status" id="permStatus">通知狀態：尚未開啟（請點擊上方按鈕授權瀏覽器通知）</div>
    <div class="status" id="lastCheck">最後檢查時間：載入中...</div>
  </div>

  <div id="inStockAlertBox" class="target-alert" style="display:none;">
    <h3>🎉 你監控的目標商品目前有貨！</h3>
    <ul id="inStockTargetList" style="margin:0; padding-left:20px;"></ul>
  </div>

  <div class="card">
    <h2>🎯 選擇你要監控的目標商品（已選 <span id="selectedCount">0</span> 項）</h2>
    <div class="toolbar">
      <input type="text" id="searchInput" placeholder="搜尋商品名稱（例如：Wako、Unkaku、Isuzu、Aoarashi...）" oninput="renderProducts()">
      <button class="outline" onclick="selectPopular()">⭐ 一鍵勾選熱門款</button>
      <button class="outline" onclick="clearTargets()">清空選擇</button>
    </div>
    <div id="productContainer" class="product-grid">正在從官網載入商品清單...</div>
  </div>

  <script>
    const POPULAR_KEYWORDS = ["Unkaku", "Wako", "Kinrin", "Yugen", "Chigi no Shiro", "Isuzu", "Aoarashi", "Wakatake", "Choan", "Eiju"];
    let allProducts = [];
    let targetSet = new Set(JSON.parse(localStorage.getItem("matcha_targets") || "[]"));
    let prevInStockTargets = new Set();
    let firstLoad = true;

    function saveTargets() {
      localStorage.setItem("matcha_targets", JSON.stringify([...targetSet]));
      document.getElementById("selectedCount").textContent = targetSet.size;
      updateTargetAlert();
    }

    function toggleTarget(name) {
      if (targetSet.has(name)) {
        targetSet.delete(name);
      } else {
        targetSet.add(name);
      }
      saveTargets();
      renderProducts();
    }

    function selectPopular() {
      allProducts.forEach(p => {
        if (POPULAR_KEYWORDS.some(k => p.name.toLowerCase().includes(k.toLowerCase()))) {
          targetSet.add(p.name);
        }
      });
      saveTargets();
      renderProducts();
    }

    function clearTargets() {
      targetSet.clear();
      saveTargets();
      renderProducts();
    }

    function playBeep() {
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        [880, 1174].forEach((freq, idx) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = "sine";
          osc.frequency.setValueAtTime(freq, ctx.currentTime + idx * 0.18);
          gain.gain.setValueAtTime(0.22, ctx.currentTime + idx * 0.18);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(ctx.currentTime + idx * 0.18);
          osc.stop(ctx.currentTime + idx * 0.18 + 0.25);
        });
      } catch (e) {}
    }

    function updatePermText() {
      const el = document.getElementById("permStatus");
      const btn = document.getElementById("notifyBtn");
      if (!("Notification" in window)) {
        el.innerHTML = '通知狀態：<span class="badge warn">此瀏覽器不支援桌面彈窗（仍會播放雙音提示聲）</span>';
        return;
      }
      if (Notification.permission === "granted") {
        el.innerHTML = '通知狀態：<span class="badge ok">已開啟（僅針對已勾選的目標商品發送補貨通知）</span>';
        btn.disabled = true;
        btn.textContent = "✅ 網頁通知已啟用";
      } else if (Notification.permission === "denied") {
        el.innerHTML = '通知狀態：<span class="badge out">已被瀏覽器封鎖，請從網址列左側重新允許通知</span>';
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
        new Notification("🍵 目標抹茶通知測試成功", {
          body: "當你勾選的目標抹茶補貨時，會立刻跳出此視窗！",
        });
      } else {
        alert("提示音已播放！若要看桌面彈窗，請先點「開啟網頁桌面通知」。");
      }
    }

    function updateTargetAlert() {
      const box = document.getElementById("inStockAlertBox");
      const list = document.getElementById("inStockTargetList");
