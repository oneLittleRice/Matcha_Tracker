"""用本機模擬官網（WooCommerce 風格）測試登入、目錄、規格解析與錯誤情境。"""
import html
import json
import threading

import pytest
from flask import Flask, redirect, request, session
from werkzeug.serving import make_server

from config import Config
from scraper import (detect_stock_status, extract_price, parse_product_page,
                     parse_products, scrape_catalog)
from shop_client import ShopError

BASE = "/english/shop"


def build_fake_shop(mode="ok"):
    app = Flask(__name__)
    app.secret_key = "x"

    def logged():
        return session.get("in")

    @app.route(f"{BASE}/account/", methods=["GET", "POST"])
    def account():
        if mode == "hang":
            import time
            time.sleep(8)
        if mode == "blocked":
            return "Forbidden", 403
        if request.method == "POST":
            ok = (request.form.get("username") == "me@example.com"
                  and request.form.get("password") == "pw"
                  and request.form.get("woocommerce-login-nonce") == "NONCE123")
            if ok:
                session["in"] = True
                return redirect(f"{BASE}/account/")
            return '<ul class="woocommerce-error"><li>Incorrect password</li></ul><form><input type="password" name="password"></form>'
        if logged():
            return '<nav class="woocommerce-MyAccount-navigation"><a href="/x/customer-logout">Logout</a></nav>'
        captcha = '<div class="g-recaptcha" data-sitekey="k"></div>' if mode == "captcha" else ""
        return f'''<form class="woocommerce-form-login" method="post">
          <input type="text" name="username"><input type="password" name="password">
          <input type="hidden" name="woocommerce-login-nonce" value="NONCE123">
          <input type="hidden" name="_wp_http_referer" value="/account/">{captcha}
          <button type="submit" name="login" value="Log in">Log in</button></form>
          <form><input type="password" name="reg_pw"><input name="register_confirm"></form>'''

    @app.route(f"{BASE}/products/catalog/matcha")
    def catalog():
        return f'''<ul class="products">
          <li class="product instock"><a href="{BASE}/products/aaa/"><h2 class="woocommerce-loop-product__title">Wako 20g</h2></a><span>¥1,200</span></li>
          <li class="product outofstock"><a href="{BASE}/products/bbb/"><h2 class="woocommerce-loop-product__title">Isuzu 100g</h2></a><span>¥3,000</span></li>
          <li class="product"><a href="{BASE}/products/ccc/"><h2 class="woocommerce-loop-product__title">Aoarashi</h2></a></li></ul>'''

    def variations():
        return html.escape(json.dumps([
            {"attributes": {"attribute_size": "30g"}, "is_in_stock": True, "display_price": 1500, "sku": "A30"},
            {"attributes": {"attribute_size": "100g"}, "is_in_stock": False, "display_price": 4000, "sku": "A100"},
        ]), quote=True)

    @app.route(f"{BASE}/products/aaa/")
    def aaa():
        if not logged():
            return "<body>You must register and login to shop</body>"
        return f'<div class="product type-product"><h1>Wako</h1><form class="variations_form" data-product_variations="{variations()}"></form></div>'

    @app.route(f"{BASE}/products/bbb/")
    def bbb():
        return '<div class="product type-product outofstock"><h1>Isuzu</h1><p class="stock out-of-stock">Out of stock</p><p>¥3,000</p></div>'

    @app.route(f"{BASE}/products/ccc/")
    def ccc():
        return '<div class="product type-product"><h1>Aoarashi</h1><p>¥900</p><button class="single_add_to_cart_button">Add to cart</button></div>'

    return app


@pytest.fixture
def shop(monkeypatch):
    servers = []

    def start(mode="ok", email="me@example.com", password="pw"):
        srv = make_server("127.0.0.1", 0, build_fake_shop(mode), threaded=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        root = f"http://127.0.0.1:{srv.server_port}{BASE}"
        monkeypatch.setattr(Config, "ACCOUNT_URL", f"{root}/account/")
        monkeypatch.setattr(Config, "CATALOG_URL", f"{root}/products/catalog/matcha")
        monkeypatch.setattr(Config, "MARUKYU_EMAIL", email)
        monkeypatch.setattr(Config, "MARUKYU_PASSWORD", password)
        monkeypatch.setattr(Config, "PRODUCT_PAGE_DELAY_SECONDS", 0)
        return root

    yield start
    for s in servers:
        s.shutdown()


def test_helpers():
    assert detect_stock_status("Sold out") == "out_of_stock"
    assert detect_stock_status("Add to cart") == "in_stock"
    assert detect_stock_status("nothing") == "unknown"
    assert extract_price("Price ¥12,600") == "¥12,600"


def test_full_flow(shop):
    shop()
    seen = []
    result, diag = scrape_catalog(on_progress=lambda p, n: seen.append((n, len(p))))
    by_name = {p["name"]: p for p in result["products"]}
    assert seen[0] == ("catalog", 3)                       # 目錄解析完成就先回報
    assert by_name["Wako"]["stock_status"] == "in_stock"   # 規格 JSON：30g 有貨
    assert [v["stock_status"] for v in by_name["Wako"]["variants"]] == ["in_stock", "out_of_stock"]
    assert by_name["Wako"]["variants"][1]["price"] == "¥4,000"
    assert by_name["Isuzu"]["stock_status"] == "out_of_stock"
    assert by_name["Aoarashi"]["stock_status"] == "in_stock"
    assert by_name["Aoarashi"]["price"] == "¥900"
    assert any("登入成功" in d for d in diag)
    assert "pw" not in " ".join(diag).replace("password", "")  # 診斷不含密碼


def test_catalog_card_status_from_class():
    page = open_catalog_html()
    items = {p["name"]: p for p in parse_products(page, "https://x.test/")}
    assert items["Wako 20g"]["stock_status"] == "in_stock"
    assert items["Isuzu 100g"]["stock_status"] == "out_of_stock"
    assert items["Isuzu 100g"]["price"] == "¥3,000"
    assert items["Aoarashi"]["stock_status"] == "unknown"   # 不猜測


def open_catalog_html():
    return f'''<div class="wrap"><ul>
      <li class="product instock"><a href="{BASE}/products/aaa/"><h2>Wako 20g</h2></a>¥1,200</li>
      <li class="product outofstock"><a href="{BASE}/products/bbb/"><h2>Isuzu 100g</h2></a>¥3,000</li>
      <li class="product"><a href="{BASE}/products/ccc/"><h2>Aoarashi</h2></a></li></ul></div>'''


def test_wrong_password(shop):
    shop(password="bad")
    with pytest.raises(ShopError, match="登入失敗|Incorrect"):
        scrape_catalog()


def test_captcha_is_not_bypassed(shop):
    shop("captcha")
    with pytest.raises(ShopError, match="CAPTCHA"):
        scrape_catalog()


def test_blocked_403_reports_clearly(shop):
    shop("blocked")
    with pytest.raises(ShopError, match="403"):
        scrape_catalog()


def test_missing_credentials(shop):
    shop(email="", password="")
    with pytest.raises(ShopError, match="MARUKYU_EMAIL"):
        scrape_catalog()


def test_not_logged_in_product_page():
    with pytest.raises(ShopError, match="尚未登入"):
        parse_product_page("<body>You must register and login to shop</body>", {"name": "x"})


def test_unresponsive_site_times_out(shop, monkeypatch):
    import time
    shop("hang")
    monkeypatch.setattr(Config, "HARD_REQUEST_TIMEOUT", 2)
    started = time.time()
    with pytest.raises(ShopError, match="沒有完整回應"):
        scrape_catalog()
    assert time.time() - started < 5
