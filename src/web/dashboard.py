"""
========================================
web/dashboard.py — 仪表板页面 + 静态资源 + 健康检查
========================================

承载根路径仪表板、前端静态资源（icon/favicon/manifest/字体）、/favicon.ico 跳转、
以及 /health 健康检查。

对外暴露：register(mcp)。
========================================
"""

import os
import re

from starlette.requests import Request
from starlette.responses import Response

from . import _shared as sh

# 她画的图：两套团子 sticker-(her|his)-<1~10>、限定日 sticker-day-<MMDD>（12.24 小苹果、12.25 圣诞）、
# 季节装饰 deco-<名字>（雪花、月份标题两边的小装饰）。只认这些格式，拼不出别的路径。
_STICKER_RE = re.compile(r"^(sticker-(her|his|both)-(10|[1-9])|sticker-day-(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])|deco-[a-z0-9]+(-[a-z0-9]+){0,3})\.png$")
_ICON_ASSETS = ("icon.svg", "favicon.svg", "favicon-64.png", "apple-touch-icon.png")


def _bust_static(html: str, names) -> str:
    """给 /static/<name> 加 ?v=<文件内容指纹>。

    以前用的是版本号：换了图标但版本号没变（3.6.14 → 3.6.14），URL 一模一样，
    Safari 就一直显示缓存里的旧图标。改成按文件内容算，文件一变 URL 就变。
    """
    import hashlib

    for name in names:
        try:
            with open(os.path.join(sh.repo_root, "frontend", name), "rb") as f:
                ver = hashlib.sha256(f.read()).hexdigest()[:10]
        except FileNotFoundError:
            ver = sh.version
        html = html.replace(f"/static/{name}", f"/static/{name}?v={ver}")
    return html


def register(mcp) -> None:

    @mcp.custom_route("/", methods=["GET"])
    async def root_dashboard(request: Request) -> Response:
        """Serve dashboard HTML directly at root.

        历史上 / 会 307 → /dashboard，但叠加 Cloudflare Tunnel 的 Always Use HTTPS /
        Page Rule 时容易触发 ERR_TOO_MANY_REDIRECTS。直接返回 HTML，少一次跳转，
        既能修复回环，也省一个 RTT。
        """
        from starlette.responses import HTMLResponse
        dashboard_path = os.path.join(sh.repo_root, "frontend", "dashboard.html")
        try:
            with open(dashboard_path, "r", encoding="utf-8") as f:
                html = f.read()
            # U-09 fix: cache-bust static icon assets so logo updates are visible
            # without manual hard-refresh after upgrade. 只动字面量 /static/ URL。
            html = _bust_static(html, _ICON_ASSETS)
            # 别让浏览器缓存仪表板 HTML：否则改了 dashboard.html 重新下发后，
            # 用户看到的还是旧版面（U-09 只 cache-bust 了 SVG，HTML 本身没设）。
            # HTML 很小、又是每次从磁盘读，禁缓存代价可忽略，省掉「为什么改了没生效」。
            return HTMLResponse(
                html,
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        except FileNotFoundError:
            # 走到这里 = 部署目录里缺 frontend/dashboard.html。它本应随仓库一起下发
            # （已纳入 git，未被 .gitignore 排除），最常见原因是克隆/部署了旧版本。
            return HTMLResponse(
                "<h1>dashboard.html not found</h1>"
                "<p>The packaged frontend asset is missing.</p>"
                "<p>This file ships with the repo (it is committed and NOT git-ignored). "
                "A missing file almost always means an outdated checkout — "
                "run <code>git pull origin main</code> / re-clone, or rebuild your Docker image, "
                "then restart.</p>",
                status_code=404,
            )

    # 家用版：只管翻记忆、搜记忆、改记忆的手机优先页面。完整后台仍在 /。
    # 页面本身不含任何数据；所有数据都走已有的、要求登录的 /api/* 端点。
    @mcp.custom_route("/home", methods=["GET"])
    async def home_page(request: Request) -> Response:
        from starlette.responses import HTMLResponse
        home_path = os.path.join(sh.repo_root, "frontend", "home.html")
        try:
            with open(home_path, "r", encoding="utf-8") as f:
                html = f.read()
        except FileNotFoundError:
            return HTMLResponse(
                "<h1>home.html not found</h1><p>Update the checkout and restart.</p>",
                status_code=404,
            )
        html = _bust_static(html, _ICON_ASSETS + ("manifest.json",))
        return HTMLResponse(
            html,
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    # iter 1.7 §C/§H: serve frontend static assets (icon.svg, favicon.svg, manifest.json)
    # 安全要点：必须白名单过滤文件名，绝不能让 request 直接拼路径，
    # 否则会被 ?name=../../etc/passwd 这种「目录穿越」攻击拿走任意文件。
    @mcp.custom_route("/static/{name}", methods=["GET"])
    async def static_asset(request: Request) -> Response:
        from starlette.responses import Response as _Resp, JSONResponse
        name = request.path_params.get("name", "")
        allowed = {
            "icon.svg": "image/svg+xml",
            "favicon.svg": "image/svg+xml",
            # iPhone 主屏幕图标只认 PNG；manifest 也给 PNG（白画的猫猫月月）
            "apple-touch-icon.png": "image/png",
            "favicon-64.png": "image/png",
            "icon-192.png": "image/png",
            "icon-512.png": "image/png",
            "manifest.json": "application/manifest+json",
            "RRPL.ttf": "font/truetype",
            # 标题 Bai&Luar 用的 Cormorant Garamond 斜体（SIL OFL 1.1，许可证见 title-font-OFL.txt）
            "title-font.woff2": "font/woff2",
            "title-font-OFL.txt": "text/plain; charset=utf-8",
            # 小记年月用的 Nunito ExtraBold Italic（倾斜的圆体，SIL OFL 1.1，许可证见 month-font-OFL.txt）
            "month-font.woff2": "font/woff2",
            "month-font-OFL.txt": "text/plain; charset=utf-8",
        }
        # 小记的团子和装饰图，都放在 frontend/stickers/（格式见 _STICKER_RE）。
        if _STICKER_RE.match(name):
            path = os.path.join(sh.repo_root, "frontend", "stickers", name)
            try:
                with open(path, "rb") as f:
                    return _Resp(f.read(), media_type="image/png",
                                 headers={"Cache-Control": "public, max-age=3600"})
            except FileNotFoundError:
                return JSONResponse({"error": "not found"}, status_code=404)
        if name not in allowed:
            return JSONResponse({"error": "not found"}, status_code=404)
        path = os.path.join(sh.repo_root, "frontend", name)
        try:
            with open(path, "rb") as f:
                return _Resp(f.read(), media_type=allowed[name])
        except FileNotFoundError:
            return JSONResponse({"error": "not found"}, status_code=404)

    # 浏览器打开任意页都会自动请求 /favicon.ico，301 永久重定向到 SVG 版本。
    @mcp.custom_route("/favicon.ico", methods=["GET"])
    async def favicon_redirect(request: Request) -> Response:
        # 以前是 301 永久跳到 favicon.svg：Safari 不认 SVG 图标，而且 301 会被永久缓存。
        # 现在直接给 PNG，短缓存，换图标后很快就能看到。
        from starlette.responses import Response as _Resp, JSONResponse
        try:
            with open(os.path.join(sh.repo_root, "frontend", "favicon-64.png"), "rb") as f:
                return _Resp(f.read(), media_type="image/png",
                             headers={"Cache-Control": "public, max-age=3600"})
        except FileNotFoundError:
            return JSONResponse({"error": "not found"}, status_code=404)

    @mcp.custom_route("/health", methods=["GET"])
    async def health_check(request: Request) -> Response:
        from starlette.responses import JSONResponse
        # Public infrastructure probes must be O(1) and reveal no vault size,
        # engine state, filesystem path, or raw exception.  Authenticated
        # /api/status and /api/system/diagnostics own detailed health checks.
        return JSONResponse(
            {"status": "ok"},
            headers={"Cache-Control": "no-store"},
        )
