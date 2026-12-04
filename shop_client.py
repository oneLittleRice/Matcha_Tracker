"""以一般 HTTP session 登入官方帳號並取得頁面（不使用瀏覽器）。

不會繞過 CAPTCHA、封鎖、速率限制或其他存取控制；遇到時直接停止並回報。
密碼只從環境變數或記憶體中的網頁登入工作階段讀取，永遠不會寫入診斷訊息。
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import logging
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import Config, mask_email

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
    def __init__(self, email=None, password=None, diag=None):
        self.email = (email if email is not None else Config.MARUKYU_EMAIL).strip()
        self.password = password if password is not None else Config.MARUKYU_PASSWORD
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": Config.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        if Config.PROXY_URL:
            self.session.proxies.update({
                "http": Config.PROXY_URL,
                "https": Config.PROXY_URL,
            })
        self.diag = diag if diag is not None else []
        self.logged_in = False

    def _note(self, message):
        self.diag.append(message)
        logger.info(message)

    def _request(self, method, url, label, **kwargs):
        self._note(f"→ {method} {label}")

        def _do_call():
            return self.session.request(
                method,
                url,
                timeout=(8, Config.REQUEST_TIMEOUT),
                **kwargs,
            )

        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(_do_call)
        try:
            resp = future.result(timeout=Config.HARD_REQUEST_TIMEOUT)
        except FuturesTimeoutError as exc:
            pool.shutdown(wait=False, cancel_futures=True)
            msg = (
                f"{label}：超過硬性上限 {Config.HARD_REQUEST_TIMEOUT} 秒仍無回應（Render 出站連線可能被官網防火牆丟包或限流）。"
            )
            self._note(f"✖ {msg}")
            raise ShopError(msg) from exc
        except requests.RequestException as exc:
            pool.shutdown(wait=False)
            msg = f"{label}：連線失敗（{type(exc).__name__}）"
            self._note(f"✖ {msg}")
            raise ShopError(msg) from exc
        else:
            pool.shutdown(wait=False)

        self._note(f"← {method} {label} HTTP {resp.status_code}（{len(resp.text)} 字元）")
        self._check_blocked(resp, label)
        return resp

    def get(self, url, label=None):
        return self._request("GET", url, label or url)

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
        if not (self.email and self.password):
            raise ShopError("尚未設定官網帳號或密碼；請先在網頁上方登入。")

        resp = self.get(Config.ACCOUNT_URL, "登入頁")
        soup = BeautifulSoup(resp.text, "html.parser")

        if self._is_logged_in(soup):
            self.logged_in = True
            self._note("✅ 登入頁顯示已是登入狀態")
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
        data[user_node["name"]] = self.email
        data[pw_field] = self.password

        button = form.find(attrs={"name": "login"}) or form.find(
            ["button", "input"], attrs={"type": "submit"}
        )
        if button is not None and button.get("name"):
            data[button["name"]] = button.get("value", "")

        action = urljoin(resp.url, form.get("action") or resp.url)
        if urlparse(action).hostname != urlparse(Config.ACCOUNT_URL).hostname:
            raise ShopError("登入表單送出網址不是官網網域，已停止。")

        self._note(
            f"送出登入表單（帳號 {mask_email(self.email)}，欄位 {sorted(k for k in data if k != pw_field)}）"
        )
        post = self._request(
            "POST",
            action,
            "送出登入",
            data=data,
            headers={"Referer": resp.url},
            allow_redirects=True,
        )

        after = BeautifulSoup(post.text, "html.parser")
        if self._is_logged_in(after):
            self.logged_in = True
            self._note(f"✅ 官網登入成功（最終路徑：{urlparse(post.url).path}）")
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
