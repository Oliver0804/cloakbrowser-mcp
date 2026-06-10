"""CloakBrowser 操作 helper：封裝 launch / navigate / action 序列 / 擷取。

每個對外操作都採「開瀏覽器 → 做事 → 關閉」的無狀態模式，
避免跨 MCP 呼叫管理 browser 生命週期的複雜度。
"""
from __future__ import annotations

import dataclasses
from typing import Any, Literal

import cloakbrowser as cb

WaitUntil = Literal["load", "domcontentloaded", "networkidle", "commit"]


@dataclasses.dataclass
class LaunchOpts:
    """所有工具共用的反偵測 / 啟動設定。"""

    headless: bool = True
    humanize: bool = False
    proxy: str | None = None
    geoip: bool = False
    timezone: str | None = None
    locale: str | None = None

    def kwargs(self) -> dict[str, Any]:
        kw: dict[str, Any] = {
            "headless": self.headless,
            "humanize": self.humanize,
            "geoip": self.geoip,
        }
        if self.proxy:
            kw["proxy"] = self.proxy
        if self.timezone:
            kw["timezone"] = self.timezone
        if self.locale:
            kw["locale"] = self.locale
        return kw


async def _goto(page, url: str, wait_until: WaitUntil, timeout_ms: int):
    """導航並回傳 response（容忍 networkidle 逾時）。"""
    try:
        return await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
    except Exception:
        # networkidle 在長輪詢頁面易逾時；退回 domcontentloaded 再續跑
        return await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)


async def _settle(page, wait_selector: str | None, wait_ms: int | None, timeout_ms: int):
    """導航後的額外等待：等特定元素 / 固定毫秒。"""
    if wait_selector:
        await page.wait_for_selector(wait_selector, timeout=timeout_ms)
    if wait_ms:
        await page.wait_for_timeout(wait_ms)


def _truncate(text: str, max_chars: int) -> tuple[str, bool]:
    if max_chars and len(text) > max_chars:
        return text[:max_chars], True
    return text, False


async def fetch(
    url: str,
    opts: LaunchOpts,
    mode: Literal["text", "html"],
    wait_until: WaitUntil = "domcontentloaded",
    timeout_ms: int = 30000,
    wait_selector: str | None = None,
    wait_ms: int | None = None,
    selector: str | None = None,
    max_chars: int = 40000,
) -> dict[str, Any]:
    """導航到 url，回傳純文字（innerText）或 HTML。"""
    browser = await cb.launch_async(**opts.kwargs())
    try:
        page = await browser.new_page()
        resp = await _goto(page, url, wait_until, timeout_ms)
        await _settle(page, wait_selector, wait_ms, timeout_ms)

        if mode == "text":
            if selector:
                node = await page.query_selector(selector)
                content = (await node.inner_text()) if node else ""
            else:
                content = await page.inner_text("body")
        else:  # html
            if selector:
                node = await page.query_selector(selector)
                content = (await node.evaluate("e => e.outerHTML")) if node else ""
            else:
                content = await page.content()

        content, truncated = _truncate(content, max_chars)
        return {
            "url": page.url,
            "title": await page.title(),
            "status": resp.status if resp else None,
            "mode": mode,
            "truncated": truncated,
            "content": content,
        }
    finally:
        await browser.close()


async def screenshot(
    url: str,
    path: str,
    opts: LaunchOpts,
    full_page: bool = True,
    selector: str | None = None,
    wait_until: WaitUntil = "load",
    timeout_ms: int = 30000,
    wait_selector: str | None = None,
    wait_ms: int | None = None,
) -> dict[str, Any]:
    """導航到 url 並截圖存到 path（PNG）。"""
    browser = await cb.launch_async(**opts.kwargs())
    try:
        page = await browser.new_page()
        resp = await _goto(page, url, wait_until, timeout_ms)
        await _settle(page, wait_selector, wait_ms, timeout_ms)

        if selector:
            node = await page.wait_for_selector(selector, timeout=timeout_ms)
            await node.screenshot(path=path)
        else:
            await page.screenshot(path=path, full_page=full_page)

        return {
            "url": page.url,
            "title": await page.title(),
            "status": resp.status if resp else None,
            "path": path,
        }
    finally:
        await browser.close()


async def _run_action(page, act: dict[str, Any], timeout_ms: int) -> str:
    """執行單一 action，回傳簡短結果描述。"""
    t = act.get("type")
    sel = act.get("selector")
    if t == "goto":
        await _goto(page, act["url"], act.get("wait_until", "domcontentloaded"), timeout_ms)
        return f"goto {act['url']}"
    if t == "click":
        await page.click(sel, timeout=timeout_ms)
        return f"click {sel}"
    if t == "fill":
        await page.fill(sel, act.get("value", ""), timeout=timeout_ms)
        return f"fill {sel}"
    if t == "type":
        await page.type(sel, act.get("value", ""), delay=act.get("delay", 30))
        return f"type {sel}"
    if t == "press":
        await page.press(sel or "body", act.get("keys", "Enter"))
        return f"press {act.get('keys', 'Enter')}"
    if t == "select":
        await page.select_option(sel, act.get("value"))
        return f"select {sel}"
    if t == "scroll":
        await page.mouse.wheel(0, act.get("dy", 1200))
        return f"scroll {act.get('dy', 1200)}"
    if t == "wait_selector":
        await page.wait_for_selector(sel, timeout=act.get("timeout_ms", timeout_ms))
        return f"wait_selector {sel}"
    if t == "wait_ms":
        await page.wait_for_timeout(act.get("ms", 1000))
        return f"wait_ms {act.get('ms', 1000)}"
    raise ValueError(f"unknown action type: {t!r}")


async def interact(
    actions: list[dict[str, Any]],
    opts: LaunchOpts,
    extract: Literal["text", "html", "none"] = "text",
    selector: str | None = None,
    screenshot_path: str | None = None,
    timeout_ms: int = 30000,
    max_chars: int = 40000,
) -> dict[str, Any]:
    """依序執行 action 清單，最後擷取頁面文字 / HTML / 截圖。

    第一個 action 通常是 {"type": "goto", "url": ...}。
    """
    browser = await cb.launch_async(**opts.kwargs())
    log: list[str] = []
    try:
        page = await browser.new_page()
        for act in actions:
            log.append(await _run_action(page, act, timeout_ms))

        result: dict[str, Any] = {
            "url": page.url,
            "title": await page.title(),
            "actions": log,
        }
        if extract == "text":
            content = (
                await (await page.query_selector(selector)).inner_text()
                if selector
                else await page.inner_text("body")
            )
            result["content"], result["truncated"] = _truncate(content, max_chars)
        elif extract == "html":
            content = await page.content()
            result["content"], result["truncated"] = _truncate(content, max_chars)
        if screenshot_path:
            await page.screenshot(path=screenshot_path, full_page=True)
            result["path"] = screenshot_path
        return result
    finally:
        await browser.close()
