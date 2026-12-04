"""以一般 HTTP session 登入官方帳號並取得頁面（不使用瀏覽器）。

不會繞過 CAPTCHA、封鎖、速率限制或其他存取控制；遇到時直接停止並回報。
密碼只從環境變數讀取，永遠不會寫入診斷訊息。
"""
import logging
import re
import threading
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import Config

logger = logging.getLogger(__name__)

BLOCK_TERMS = (
    "verify you are human", "access denied", "temporarily blocked",
    "attention required", "just a moment", "unusual traffic",
)
CAPTCHA_MARKERS = ("g-recaptcha", "h-captcha", "cf-turnstile", "data-sitekey")


class ShopError(RuntimeError):
    pass


def credentials_configured():
    return bool(Config.MARUKYU_EMAIL and Config.MARUKYU_PASSWORD)


def _snippet(html, limit=200):
    text = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
    return " ".join(text.split())[:limit]


class ShopClient:
    def __init__(self, diag=None):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": Config.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        self.diag = diag if diag is not None else []

    # ---- 基礎 ----
    def _note(self, message):
        self.diag.append(message)
        logger.info(message)

    def _request(self, method, url, label, **kwargs):
        """在背景執行緒送出請求並設硬性期限。

        requests 的 timeout 只管單次連線 / 單次讀取，擋不住 DNS 卡住或對方慢慢滴流資料，
        所以這裡另外限制整體時間，保證一定會回報而不是無限等待。
        """
        box = {}

        def run():
            try:
                resp = self.session.request(
                    method, url, timeout=(10, Config.REQUEST_TIMEOUT), **kwargs
                )
                _ = resp.content  # 把整個回應讀完才算完成
                box["resp"] = resp
            except Exception as exc:  # noqa: BLE001
                box["err"] = exc

        self._note(f"→ {method} {label}")
        worker = threading.Thread(target=run, daemon=True, name="shop-request")
        worker.start()
        worker.join(Config.HARD_REQUEST_TIMEOUT)
        if worker.is_alive():
            raise ShopError(
                f"{label}：官網在 {Config.HARD_REQUEST_TIMEOUT} 秒內沒有完整回應。"
                "常見原因是官網或其防護服務不回應 Render 的 IP（資料中心 IP 常被限制）。"
                "程式不會嘗試繞過。"
            )
        if "err" in box:
            raise ShopError(f"{label}：連線失敗（{type(box['err']).__name__}）") from box["err"]
        return box["resp"]

    def get(self, url, label=None):
        label = label or url
        resp = self._request("GET", url, label)
        self._note(f"GET {label} → HTTP {resp.status_code}，{len(resp.text)} 字元")
        self._check_blocked(resp, label)
        return resp

    def _check_blocked(self, resp, label):
        if resp.status_code in (401, 403, 429, 503):
            raise ShopError(
                f"{label} 回應 HTTP {resp.status_code}：官網拒絕或限制了這次請求"
                f"（可能封鎖資料中心 IP 或需要驗證）。程式不會嘗試繞過。"
                f" 頁面內容：{_snippet(resp.text)!r}"
            )
        if resp.status_code >= 400:
            raise ShopError(f"{label} 回應 HTTP {resp.status_code}")
        lower = resp.text[:20000].casefold()
        if any(term in lower for term in BLOCK_TERMS):
            raise ShopError(
                f"{label}：官網要求額外驗證或拒絕自動化存取，已停止（不繞過）。"
                f" 頁面內容：{_snippet(resp.text)!r}"
            )

    # ---- 登入 ----
    @staticmethod
    def _find_login_form(soup):
        best = None
        for form in soup.find_all("form"):
            if not form.find("input", attrs={"type": "password"}):
                continue
            score = 0
            if form.find(attrs={"name": "login"}):
                score += 3
            if form.find("input", attrs={"name": re.compile(r"^(username|email|log|user_email)$")}):
                score += 2
            if form.find("input", attrs={"type": "email"}):
                score += 1
            if form.find("input", attrs={"name": re.compile("confirm|register", re.I)}):
                score -= 3
            if best is None or score > best[0]:
                best = (score, form)
        return best[1] if best else None

    @staticmethod
    def _collect_fields(form):
        data = {}
        for node in form.find_all(["input", "textarea", "select"]):
            name = node.get("name")
            if not name:
                continue
            ftype = (node.get("type") or "text").lower()
            if ftype in {"submit", "button", "image", "file", "reset"}:
                continue
            if ftype in {"checkbox", "radio"} and not node.has_attr("checked"):
                continue
            if node.name == "select":
                option = node.find("option", selected=True) or node.find("option")
                data[name] = option.get("value", "") if option else ""
            elif node.name == "textarea":
                data[name] = node.get_text()
            else:
                data[name] = node.get("value", "")
        return data

    def login(self):
        if not credentials_configured():
            raise ShopError("缺少 MARUKYU_EMAIL 或 MARUKYU_PASSWORD；請在 Render Environment 設定。")

        resp = self.get(Config.ACCOUNT_URL, "登入頁")
        soup = BeautifulSoup(resp.text, "html.parser")

        if self._is_logged_in(soup):
            self._note("登入頁顯示已是登入狀態")
            return

        form = self._find_login_form(soup)
        if form is None:
            raise ShopError(
                "登入頁找不到含密碼欄位的表單；網站結構可能已變更，或頁面需要 JavaScript 才能顯示登入表單。"
                f" 頁面內容：{_snippet(resp.text)!r}"
            )
        if any(marker in str(form) for marker in CAPTCHA_MARKERS):
            raise ShopError("登入表單含有人機驗證（CAPTCHA）；程式不會繞過，因此無法自動登入。")

        data = self._collect_fields(form)
        pw_field = form.find("input", attrs={"type": "password"}).get("name")
        user_node = None
        for cand in form.find_all("input"):
            ftype = (cand.get("type") or "text").lower()
            if ftype in {"email", "text"} and cand.get("name"):
                user_node = cand
                break
        if not pw_field or user_node is None:
            raise ShopError("登入表單缺少帳號或密碼欄位名稱。")
        data[user_node["name"]] = Config.MARUKYU_EMAIL
        data[pw_field] = Config.MARUKYU_PASSWORD

        button = form.find(attrs={"name": "login"}) or form.find(
            ["button", "input"], attrs={"type": "submit"}
        )
        if button is not None and button.get("name"):
            data[button["name"]] = button.get("value", "")

        action = urljoin(resp.url, form.get("action") or resp.url)
        if urlparse(action).hostname != urlparse(Config.ACCOUNT_URL).hostname:
            raise ShopError("登入表單送出網址不是官網網域，已停止。")
        self._note(f"送出登入表單（欄位 {sorted(k for k in data if k != pw_field)}）")
        post = self._request(
            "POST", action, "登入送出", data=data,
            headers={"Referer": resp.url}, allow_redirects=True,
        )
        self._note(f"POST 登入 → HTTP {post.status_code}，最終網址 {urlparse(post.url).path}")
        self._check_blocked(post, "登入結果")

        after = BeautifulSoup(post.text, "html.parser")
        if self._is_logged_in(after):
            self._note(f"✅ 官網登入成功（最終網址：{post.url}）")
            logger.info("官網登入成功：account=%s final_url=%s", _mask_email(Config.MARUKYU_EMAIL), post.url)
            return
        err = after.select_one(".woocommerce-error, .login-error, .notice-error, [role=alert]")
        if err:
            raise ShopError(f"官網登入失敗：{err.get_text(' ', strip=True)[:300]}")
        raise ShopError(
            "送出登入後仍沒有看到登入成功的跡象；請確認帳密，或官網登入流程已變更。"
            f" 頁面內容：{_snippet(post.text)!r}"
        )

    @staticmethod
    def _is_logged_in(soup):
        if soup.select_one('a[href*="logout"], a[href*="customer-logout"], .woocommerce-MyAccount-navigation'):
            return True
        return False
