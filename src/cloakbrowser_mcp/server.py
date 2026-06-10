"""CloakBrowser MCP server.

以隱形 Chromium（繞過 bot 偵測）做網頁檢索，對外暴露四個工具：
  cloak_get_text / cloak_get_html / cloak_screenshot / cloak_interact
"""
from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import _browser as B

mcp = FastMCP("cloakbrowser")


def _opts(
    headless: bool,
    humanize: bool,
    proxy: str | None,
    geoip: bool,
    timezone: str | None,
    locale: str | None,
) -> B.LaunchOpts:
    return B.LaunchOpts(
        headless=headless,
        humanize=humanize,
        proxy=proxy,
        geoip=geoip,
        timezone=timezone,
        locale=locale,
    )


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


@mcp.tool()
async def cloak_get_text(
    url: str,
    selector: str | None = None,
    wait_selector: str | None = None,
    wait_ms: int | None = None,
    wait_until: str = "domcontentloaded",
    timeout_ms: int = 30000,
    max_chars: int = 40000,
    humanize: bool = False,
    headless: bool = True,
    proxy: str | None = None,
    geoip: bool = False,
    timezone: str | None = None,
    locale: str | None = None,
) -> str:
    """用隱形 Chromium 開啟 url 並回傳可見純文字（適合餵給 LLM 分析）。

    會執行 JavaScript，能拿到 SPA / 動態渲染後的內容。需要繞過 Cloudflare /
    reCAPTCHA 時，設定 proxy（住宅代理）+ geoip=True + humanize=True，必要時 headless=False。

    Args:
        url: 目標網址。
        selector: 只取此 CSS selector 的 innerText；省略則取整個 <body>。
        wait_selector: 導航後等待此元素出現再擷取（給動態內容用）。
        wait_ms: 導航後額外固定等待毫秒數。
        wait_until: load | domcontentloaded | networkidle | commit。
        max_chars: 內容上限，超過會截斷並標記 truncated。
        humanize / proxy / geoip / headless / timezone / locale: 反偵測設定。
    """
    res = await B.fetch(
        url,
        _opts(headless, humanize, proxy, geoip, timezone, locale),
        mode="text",
        wait_until=wait_until,  # type: ignore[arg-type]
        timeout_ms=timeout_ms,
        wait_selector=wait_selector,
        wait_ms=wait_ms,
        selector=selector,
        max_chars=max_chars,
    )
    return _dump(res)


@mcp.tool()
async def cloak_screenshot(
    url: str,
    path: str,
    full_page: bool = True,
    selector: str | None = None,
    wait_selector: str | None = None,
    wait_ms: int | None = None,
    wait_until: str = "load",
    timeout_ms: int = 30000,
    humanize: bool = False,
    headless: bool = True,
    proxy: str | None = None,
    geoip: bool = False,
    timezone: str | None = None,
    locale: str | None = None,
) -> str:
    """開啟 url 並截圖存成 PNG 到 path（回傳實際存檔路徑）。

    full_page=True 截整頁；給 selector 則只截該元素。path 請用絕對路徑。
    其餘反偵測參數同 cloak_get_text。
    """
    res = await B.screenshot(
        url,
        path,
        _opts(headless, humanize, proxy, geoip, timezone, locale),
        full_page=full_page,
        selector=selector,
        wait_until=wait_until,  # type: ignore[arg-type]
        timeout_ms=timeout_ms,
        wait_selector=wait_selector,
        wait_ms=wait_ms,
    )
    return _dump(res)


@mcp.tool()
async def cloak_interact(
    actions: list[dict[str, Any]],
    extract: str = "text",
    selector: str | None = None,
    screenshot_path: str | None = None,
    timeout_ms: int = 30000,
    max_chars: int = 40000,
    humanize: bool = False,
    headless: bool = True,
    proxy: str | None = None,
    geoip: bool = False,
    timezone: str | None = None,
    locale: str | None = None,
) -> str:
    """在單一 session 內依序執行多個瀏覽器動作，最後擷取結果。

    actions 是動作清單，第一個通常是 goto。每個動作是一個 dict，type 可為：
      {"type":"goto","url":"...","wait_until":"domcontentloaded"}
      {"type":"click","selector":"button#login"}
      {"type":"fill","selector":"#email","value":"a@b.com"}
      {"type":"type","selector":"#q","value":"hello","delay":40}
      {"type":"press","selector":"#q","keys":"Enter"}
      {"type":"select","selector":"#country","value":"TW"}
      {"type":"scroll","dy":1500}
      {"type":"wait_selector","selector":".results","timeout_ms":15000}
      {"type":"wait_ms","ms":1500}

    extract: text | html | none（最終要回傳的內容形式）。
    selector: extract=text 時只取此元素文字。
    screenshot_path: 給定則動作跑完後再截一張整頁圖。
    其餘反偵測參數同 cloak_get_text；表單 / 登入流程建議 humanize=True。
    """
    res = await B.interact(
        actions,
        _opts(headless, humanize, proxy, geoip, timezone, locale),
        extract=extract,  # type: ignore[arg-type]
        selector=selector,
        screenshot_path=screenshot_path,
        timeout_ms=timeout_ms,
        max_chars=max_chars,
    )
    return _dump(res)


@mcp.tool()
async def cloak_get_html(
    url: str,
    selector: str | None = None,
    wait_selector: str | None = None,
    wait_ms: int | None = None,
    wait_until: str = "domcontentloaded",
    timeout_ms: int = 30000,
    max_chars: int = 60000,
    humanize: bool = False,
    headless: bool = True,
    proxy: str | None = None,
    geoip: bool = False,
    timezone: str | None = None,
    locale: str | None = None,
) -> str:
    """開啟 url 並回傳渲染後的 HTML 原始碼（適合做結構化解析 / 抽取連結）。

    selector 省略時回傳整頁 page.content()；給 selector 則回傳該元素 outerHTML。
    其餘反偵測參數同 cloak_get_text。
    """
    res = await B.fetch(
        url,
        _opts(headless, humanize, proxy, geoip, timezone, locale),
        mode="html",
        wait_until=wait_until,  # type: ignore[arg-type]
        timeout_ms=timeout_ms,
        wait_selector=wait_selector,
        wait_ms=wait_ms,
        selector=selector,
        max_chars=max_chars,
    )
    return _dump(res)


def main() -> None:
    """stdio MCP server 進入點。"""
    mcp.run()


if __name__ == "__main__":
    main()
