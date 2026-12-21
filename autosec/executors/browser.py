"""Browser executor (Playwright, async).

This replaces the manual "paste JS into the console, copy the output back"
loop. A single long-lived browser/context/page is held for the MCP session so
state (cookies, auth, storage) persists across tool calls. Every ``evaluate``
returns the result plus any console messages and network traffic observed since
the previous call, so the agent sees the side effects of what it ran.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from .. import util


class BrowserSession:
    def __init__(self) -> None:
        self._pw = None
        self.browser = None
        self.context = None
        self.page = None
        self.console_log: list[dict] = []
        self.network_log: list[dict] = []
        self._console_cursor = 0
        self._network_cursor = 0

    # ---- lifecycle -----------------------------------------------------
    async def launch(self, headful: bool = True, ignore_https_errors: bool = True) -> dict:
        if self.page is not None:
            return {"status": "already-running", "url": self.page.url}
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()
        self.browser = await self._pw.chromium.launch(headless=not headful)
        self.context = await self.browser.new_context(ignore_https_errors=ignore_https_errors)
        self.page = await self.context.new_page()
        self._wire(self.page)
        return {"status": "launched", "headful": headful}

    async def close(self) -> dict:
        try:
            if self.context:
                await self.context.close()
            if self.browser:
                await self.browser.close()
            if self._pw:
                await self._pw.stop()
        finally:
            self._pw = self.browser = self.context = self.page = None
        return {"status": "closed"}

    def _wire(self, page) -> None:
        page.on("console", lambda m: self.console_log.append(
            {"ts": time.time(), "type": m.type, "text": m.text}))
        page.on("pageerror", lambda e: self.console_log.append(
            {"ts": time.time(), "type": "pageerror", "text": str(e)}))
        page.on("request", lambda r: self.network_log.append(
            {"ts": time.time(), "kind": "request", "method": r.method, "url": r.url,
             "resource_type": r.resource_type,
             "post_data": util.truncate(r.post_data or "", 2000),
             "headers": util.redact_headers(r.headers)}))
        page.on("response", lambda r: self.network_log.append(
            {"ts": time.time(), "kind": "response", "status": r.status, "url": r.url,
             "headers": util.redact_headers(r.headers)}))

    # ---- observation drains -------------------------------------------
    def _drain_console(self) -> list[dict]:
        new = self.console_log[self._console_cursor:]
        self._console_cursor = len(self.console_log)
        return new

    def _drain_network(self) -> list[dict]:
        new = self.network_log[self._network_cursor:]
        self._network_cursor = len(self.network_log)
        return new

    async def _ensure(self) -> None:
        if self.page is None:
            await self.launch()

    # ---- actions -------------------------------------------------------
    async def navigate(self, url: str) -> dict:
        await self._ensure()
        resp = await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return {
            "url": self.page.url,
            "status": resp.status if resp else None,
            "title": await self.page.title(),
            "console": self._drain_console(),
            "network": self._drain_network(),
        }

    async def evaluate(self, js: str) -> dict:
        """Run a JS snippet as the body of an async function in the page.

        Use ``return <value>`` to get a result back. The snippet has full access
        to the page's DOM, globals, cookies (non-HttpOnly), localStorage, etc.
        """
        await self._ensure()
        wrapped = "async () => {\n" + js + "\n}"
        result: Any = None
        error: Optional[str] = None
        try:
            result = await self.page.evaluate(wrapped)
        except Exception as e:  # surface as data, let the agent adapt
            error = f"{type(e).__name__}: {e}"
        return {
            "result": result,
            "error": error,
            "console": self._drain_console(),
            "network": self._drain_network(),
            "url": self.page.url,
        }

    async def fill(self, selector: str, value: str) -> dict:
        await self._ensure()
        await self.page.fill(selector, value)
        return {"filled": selector}

    async def click(self, selector: str) -> dict:
        await self._ensure()
        await self.page.click(selector)
        return {"clicked": selector, "url": self.page.url,
                "network": self._drain_network()}

    async def login(self, username: str, password: str, username_selector: str,
                     password_selector: str, submit_selector: str,
                     login_url: Optional[str] = None) -> dict:
        """Fill credentials and submit. The password is injected here and is
        never returned in the response or logged."""
        await self._ensure()
        if login_url:
            await self.navigate(login_url)
        await self.page.fill(username_selector, username)
        await self.page.fill(password_selector, password)
        await self.page.click(submit_selector)
        try:
            await self.page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass
        return {
            "url": self.page.url,
            "title": await self.page.title(),
            "network": self._drain_network(),
        }

    async def storage(self) -> dict:
        await self._ensure()
        cookies = await self.context.cookies()
        cookie_view = [
            {"name": c.get("name"), "domain": c.get("domain"), "path": c.get("path"),
             "httpOnly": c.get("httpOnly"), "secure": c.get("secure"),
             "sameSite": c.get("sameSite"), "value": f"<redacted: {len(str(c.get('value','')))} chars>"}
            for c in cookies
        ]
        local = await self.page.evaluate("() => ({...localStorage})")
        session = await self.page.evaluate("() => ({...sessionStorage})")
        return {"cookies": cookie_view, "localStorage": local, "sessionStorage": session}

    async def screenshot(self, path: Path, full_page: bool = True) -> dict:
        await self._ensure()
        await self.page.screenshot(path=str(path), full_page=full_page)
        return {"saved": str(path)}
