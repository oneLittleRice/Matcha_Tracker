import logging
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import Config, mask_email, sanitize_log_text

logger = logging.getLogger("matcha_killer.client")


class ShopError(Exception):
    def __init__(self, message: str, step: str = "unknown", diag: list[dict] | None = None):
        super().__init__(message)
        self.step = step
        self.diag = diag or []


def _snippet(html_text: str, max_len: int = 240) -> str:
    if not html_text:
        return ""
    soup = BeautifulSoup(html_text, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())
    return text[:max_len]


class ShopClient:
    def __init__(self, diag_list: list[dict] | None = None):
        self.session = requests.Session()
        self.diag = diag_list if diag_list is not None else []
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8,en-US;q=0.7,en;q=0.6",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        })

    def record_step(self, step_name: str, ok: bool, detail: str, extra: dict | None = None):
        safe_detail = sanitize_log_text(detail)
        entry = {
            "time": time.strftime("%H:%M:%S"),
            "step": step_name,
            "ok": ok,
            "detail": safe_detail,
        }
        if extra:
            entry.update(extra)
        self.diag.append(entry)
        if ok:
            logger.info("[步驟成功][%s] %s", step_name, safe_detail)
        else:
            logger.warning("[步驟失敗][%s] %s", step_name, safe_detail)

    def get(self, url: str, step_label: str = "GET請求", timeout: int = 20) -> requests.Response:
        try:
            resp = self.session.get(url, timeout=timeout, allow_redirects=True)
            self.record_step(
                step_label,
                resp.status_code < 400,
                f"HTTP {resp.status_code} | URL={resp.url} | 長度={len(resp.text)}",
                {"status_code": resp.status_code, "url": resp.url},
            )
            if resp.status_code in (403, 429, 503):
                raise ShopError(
                    f"[{step_label}] 官網回傳 HTTP {resp.status_code}，可能遭到防火牆或雲端 IP 封鎖（建議改用本機住宅 IP 代理模式）。",
                    step=step_label,
                    diag=self.diag,
                )
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            msg = f"[{step_label}] 網路連線異常: {type(exc).__name__} - {exc}"
            self.record_step(step_label, False, msg)
            raise ShopError(msg, step=step_label, diag=self.diag) from exc

    def _detect_protections(self, html: str, headers: dict) -> list[str]:
        lower = html.lower()
        issues = []
        if "cf-ray" in {k.lower() for k in headers} and ("just a moment" in lower or "cf-turnstile" in lower):
            issues.append("Cloudflare 盾牌/Turnstile 驗證攔截")
        if "g-recaptcha" in lower:
            issues.append("Google reCAPTCHA 驗證")
        if "h-captcha" in lower:
            issues.append("hCaptcha 驗證")
        if "access denied" in lower or "waf" in lower:
            issues.append("WAF 存取拒絕")
        return issues

    def login(self, email: str, password: str) -> bool:
        """
        完整分步登入流程，每一步都會留下詳細診斷紀錄，方便精準定位卡在哪一關：
        Step 1: 連線登入頁面並取得初始 Session Cookie
        Step 2: 解析 HTML <form>、隱藏欄位 (CSRF/Token) 與帳號密碼欄位名稱
        Step 3: 送出 POST 登入表單並檢查回應狀態
        Step 4: 驗證最終頁面是否出現「登出 / My Account / 會員中心」等已登入標記
        """
        if not email or not password:
            raise ShopError("帳號或密碼為空，無法執行登入", step="參數防呆", diag=self.diag)

        # Step 1: GET 登入頁
        login_url = Config.ACCOUNT_URL
        resp = self.get(login_url, "1.取得登入頁面")
        html = resp.text

        protections = self._detect_protections(html, dict(resp.headers))
        if protections:
            reason = "、".join(protections)
            self.record_step("1.5.安全驗證偵測", False, f"偵測到反爬蟲驗證：{reason}")
            raise ShopError(
                f"登入頁存在 {reason}，純伺服器端自動登入受阻。請使用「本機住宅 IP 瀏覽器/代理腳本」登入後同步至 Render！",
                step="1.5.安全驗證偵測",
                diag=self.diag,
            )

        # Step 2: 解析登入表單與隱藏欄位
        soup = BeautifulSoup(html, "html.parser")
        target_form = None
        for form in soup.find_all("form"):
            if form.find("input", {"type": "password"}):
                target_form = form
                break

        if not target_form:
            snippet = _snippet(html, 200)
            self.record_step(
                "2.解析登入表單",
                False,
                f"在 {resp.url} 找不到包含密碼框 (<input type='password'>) 的表單！頁面摘要：{snippet}",
            )
            raise ShopError(
                f"找不到登入表單（可能網址不正確或被導向驗證頁）。頁面摘要：{snippet}",
                step="2.解析登入表單",
                diag=self.diag,
            )

        action_raw = target_form.get("action") or resp.url
        post_url = urljoin(resp.url, action_raw)

        payload = {}
        email_field_name = None
        pass_field_name = None

        for inp in target_form.find_all("input"):
            name = inp.get("name")
            if not name:
                continue
            itype = (inp.get("type") or "text").lower()
            val = inp.get("value", "")

            if itype == "password":
                pass_field_name = name
            elif itype in ("email", "text") and any(
                k in name.lower() for k in ("mail", "user", "login", "id", "account")
            ):
                if not email_field_name:
                    email_field_name = name
            elif itype in ("hidden", "submit"):
                payload[name] = val

        # 備援預設欄位名稱
        if not email_field_name:
            email_field_name = "email"
        if not pass_field_name:
            pass_field_name = "password"

        payload[email_field_name] = email
        payload[pass_field_name] = password
        # 補上 LiveCommerce 圖片登入按鈕的點擊座標，模擬真人點擊
        payload["x"] = "42"
        payload["y"] = "16"

        hidden_keys = [k for k in payload.keys() if k not in (email_field_name, pass_field_name)]
        self.record_step(
            "2.解析登入表單",
            True,
            f"目標POST={post_url} | 帳號欄位='{email_field_name}' | 密碼欄位='{pass_field_name}' | 隱藏欄位={hidden_keys}",
        )

        # Step 3: 送出 POST 登入請求
        post_headers = {
            "Referer": resp.url,
            "Origin": Config.BASE_URL,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            post_resp = self.session.post(
                post_url,
                data=payload,
                headers=post_headers,
                timeout=20,
                allow_redirects=True,
            )
        except requests.RequestException as exc:
            msg = f"送出登入表單時網路錯誤: {type(exc).__name__} - {exc}"
            self.record_step("3.送出登入請求", False, msg)
            raise ShopError(msg, step="3.送出登入請求", diag=self.diag) from exc

        cookies_names = list(self.session.cookies.keys())
        self.record_step(
            "3.送出登入請求",
            post_resp.status_code < 400,
            f"HTTP {post_resp.status_code} | 跳轉後URL={post_resp.url} | Cookies={cookies_names}",
        )

        # Step 4: 驗證登入是否成功
        post_html = post_resp.text
        post_lower = post_html.lower()
        post_soup = BeautifulSoup(post_html, "html.parser")

        # 檢查常見錯誤訊息提示
        error_selectors = [".alert-danger", ".error", ".err", ".message-error", "#error", ".alert"]
        found_errors = []
        for sel in error_selectors:
            for el in post_soup.select(sel):
                txt = " ".join(el.get_text(" ", strip=True).split())
                if txt and len(txt) < 180:
                    found_errors.append(txt)

        logged_in_markers = ["logout", "sign out", "登出", "ログアウト", "マイページ", "my account", "我的账户", "我的帳戶"]
        has_logged_in_marker = any(m in post_lower for m in logged_in_markers)
        still_has_password_box = bool(post_soup.find("input", {"type": "password"}))

        if has_logged_in_marker and not still_has_password_box:
            self.record_step(
                "4.驗證登入狀態",
                True,
                f"帳號 {mask_email(email)} 登入成功！已偵測到會員中心/登出標記。",
            )
            return True

        # 失敗原因精準診斷
        err_hint = "；".join(dict.fromkeys(found_errors)) if found_errors else _snippet(post_html, 180)
        fail_reason = (
            f"登入未通過驗證 (URL={post_resp.url}, 仍有密碼框={still_has_password_box})。"
            f"網頁提示訊息：{err_hint}"
        )
        self.record_step("4.驗證登入狀態", False, fail_reason)
        raise ShopError(fail_reason, step="4.驗證登入狀態", diag=self.diag)
