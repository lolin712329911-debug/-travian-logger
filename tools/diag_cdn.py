#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_cdn.py：一次性診斷 vendor.js 為什麼載入失敗（ERR_BLOCKED_BY_ORB）。
不要放進每輪流程。只讀、不送任何升級請求、不印 cookie／token。

用法（在你建立 session 與 gateway 的地方呼叫一次）：
    from diag_cdn import run
    run(session, gateway)

session 只需要有 .context 與 .page（Playwright 的 BrowserContext／Page）。
gateway 只用 base_url。
"""
import os
import re
from urllib.parse import urlsplit

TEST_PAGE = "dorf1.php"
FALLBACK_VENDOR = "https://cdn.legends.travian.com/gpack/718.7/js/bundle/vendor.js"


def _clip(text, n=200):
    s = " ".join(str(text).split())
    s = re.sub(r"[A-Za-z0-9_\-+=]{32,}", "…", s)     # 長 token 遮掉
    return s[:n]


def _is_js(ctype):
    c = (ctype or "").lower()
    return "javascript" in c or "ecmascript" in c


def _verdict(status, ctype, head):
    if status >= 400:
        return f"CDN 回 {status}：版本不存在或被拒絕"
    if not _is_js(ctype):
        return "狀態正常但不是 JS：CDN 回了擋頁／錯誤頁（這就是 ORB 的成因）"
    if head.lstrip().startswith("<"):
        return "content-type 說是 JS，但內容像 HTML：可疑"
    return "正常：CDN 對這個連線回了真正的 JS"


# ---------------------------------------------------------------- 1. 環境
def check_env():
    print("== 1. 環境（代理設定）==")
    keys = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
            "http_proxy", "https_proxy", "all_proxy", "no_proxy")
    found = {k: os.environ[k] for k in keys if os.environ.get(k)}
    if not found:
        print("  沒有代理環境變數")
    for k, v in found.items():
        u = urlsplit(v)
        print(f"  {k} = {u.scheme}://{u.hostname}:{u.port}")      # 不印帳密


# ---------------------------------------------------------------- 2. 找出頁面實際引用的腳本
def find_scripts(session, base):
    print("\n== 2. 頁面實際引用的 CDN 腳本 ==")
    url = f"{base}/{TEST_PAGE}"
    html = session.context.request.get(url).text()
    srcs = re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html, flags=re.I)
    cdn = [s for s in srcs if "cdn" in s or "gpack" in s]
    vendor = [s for s in cdn if "vendor" in s]
    if not vendor:
        print(f"  頁面裡找不到 vendor.js，改測寫死的 {FALLBACK_VENDOR}")
        vendor = [FALLBACK_VENDOR]
    for s in cdn:
        print("  ", _clip(s, 160))
    # 補成完整網址
    full = []
    for s in cdn or vendor:
        full.append(("https:" + s) if s.startswith("//") else s)
    if FALLBACK_VENDOR not in full and vendor == [FALLBACK_VENDOR]:
        full.insert(0, FALLBACK_VENDOR)
    return full[:12]


# ---------------------------------------------------------------- 3. 伺服器端抓（不經瀏覽器）
def check_server_side(session, base, urls):
    print("\n== 3. context.request 直接抓（不經瀏覽器，無 ORB）==")
    for plain in (True, False):
        label = "預設標頭" if plain else "模擬瀏覽器載腳本的標頭"
        hdrs = None
        if not plain:
            ua = session.page.evaluate("navigator.userAgent")
            hdrs = {"User-Agent": ua, "Accept": "*/*", "Referer": base + "/",
                    "Sec-Fetch-Dest": "script", "Sec-Fetch-Mode": "no-cors",
                    "Sec-Fetch-Site": "cross-site"}
        print(f"  -- {label} --")
        for u in urls:
            try:
                r = session.context.request.get(u, headers=hdrs) if hdrs else session.context.request.get(u)
                ctype = r.headers.get("content-type", "")
                head = r.text()[:200]
                h = r.headers
                extra = {k: h[k] for k in ("server", "cf-ray", "x-cache", "via") if k in h}
                print(f"  {urlsplit(u).path[-40:]}  狀態={r.status}  type={ctype[:40]}")
                print(f"     開頭：{_clip(head, 120)}")
                if extra:
                    print(f"     標頭：{extra}")
                print(f"     判讀：{_verdict(r.status, ctype, head)}")
            except Exception as exc:  # noqa: BLE001
                print(f"  {urlsplit(u).path[-40:]}  抓取失敗：{type(exc).__name__}（網路層不通？）")


# ---------------------------------------------------------------- 4. 瀏覽器實際看到的
def check_browser_side(session, base):
    print("\n== 4. 瀏覽器重新載入時，CDN 腳本的實際回應 ==")
    page = session.page
    seen, failed, errors = [], [], []

    def on_resp(r):
        if r.request.resource_type == "script" and "cdn" in r.url:
            seen.append((r.url, r.status, r.headers.get("content-type", "")))

    def on_fail(r):
        if r.resource_type == "script":
            failed.append((r.url, r.failure))

    page.on("response", on_resp)
    page.on("requestfailed", on_fail)
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(f"{base}/{TEST_PAGE}", wait_until="networkidle")
        try:
            promises = page.evaluate("typeof (window.Travian && window.Travian.Promises)")
        except Exception:  # noqa: BLE001
            promises = "讀不到"
    finally:
        page.remove_listener("response", on_resp)
        page.remove_listener("requestfailed", on_fail)

    for u, st, ct in seen:
        flag = "" if (st < 400 and _is_js(ct)) else "   <== 有問題"
        print(f"  回應 {st} {ct[:32]:32} {urlsplit(u).path[-42:]}{flag}")
    for u, why in failed:
        print(f"  失敗 {why}  {urlsplit(u).netloc}{urlsplit(u).path[-42:]}")
    for e in errors[:3]:
        print("  JS 錯誤：", _clip(e, 120))
    print(f"  Travian.Promises = {promises}")


# ---------------------------------------------------------------- 5. 用腳本標籤測一次（會經過 route 與 ORB）
def check_script_tag(session, urls):
    print("\n== 5. 在頁面裡動態插入 <script> 測載入（會經過 route 與 ORB）==")
    js = """
    (src) => new Promise(res => {
        const s = document.createElement('script');
        s.src = src + (src.includes('?') ? '&' : '?') + '_t=' + Date.now();
        s.onload = () => { res('load'); s.remove(); };
        s.onerror = () => { res('error'); s.remove(); };
        document.head.appendChild(s);
        setTimeout(() => res('timeout'), 15000);
    })
    """
    for u in [x for x in urls if "vendor" in x][:2]:
        try:
            print(f"  {urlsplit(u).path[-40:]} → {session.page.evaluate(js, u)}")
        except Exception as exc:  # noqa: BLE001
            print(f"  {urlsplit(u).path[-40:]} → 測試失敗 {type(exc).__name__}")


# ---------------------------------------------------------------- 6. 看有沒有 route 在擋
def check_routes(session):
    print("\n== 6. route 設定（有人擋資源的話會在這裡）==")
    found = False
    for name, obj in (("context", session.context), ("page", session.page)):
        for attr in ("_routes", "_route_handlers"):
            handlers = getattr(obj, attr, None)
            if handlers:
                found = True
                print(f"  {name}.{attr}：{len(handlers)} 個")
                for h in list(handlers)[:5]:
                    print("    ", _clip(getattr(h, "matcher", h), 100))
    if not found:
        print("  沒讀到 route（用的是內部屬性，讀不到不代表沒有；請另外在 infra/session 搜 route( 與 abort()")


# ---------------------------------------------------------------- 入口
def _safe(name, fn, *args):
    """單一檢查出錯不影響其他檢查。"""
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001
        print(f"  [{name}] 執行失敗：{type(exc).__name__}：{_clip(exc, 160)}")
        return None


def run(session, gateway):
    base = gateway.base_url
    _safe("env", check_env)
    urls = _safe("scripts", find_scripts, session, base) or [FALLBACK_VENDOR]
    _safe("server_side", check_server_side, session, base, urls)
    _safe("browser_side", check_browser_side, session, base)
    _safe("script_tag", check_script_tag, session, urls)
    _safe("routes", check_routes, session)
    print("\n完成。請把以上輸出整段貼回來（內容已遮掉長 token，不含 cookie）。")
