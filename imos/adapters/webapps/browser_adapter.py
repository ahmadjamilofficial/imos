from __future__ import annotations

import json
from urllib.parse import urlparse
from pathlib import Path
from typing import Any

from imos.adapters.webapps.common import BaseWebAdapter


class BrowserAdapter(BaseWebAdapter):
    def __init__(self, name: str = "browser", config: dict[str, Any] | None = None) -> None:
        super().__init__(
            name=name,
            config=config,
            capabilities=[
                "navigate",
                "list_tabs",
                "switch_tab",
                "new_tab",
                "close_tab",
                "click",
                "fill",
                "submit",
                "screenshot",
                "extract_text",
                "extract_links",
                "wait_for_element",
                "scroll",
                "execute_javascript",
                "download_file",
                "upload_file",
                "cookies",
                "record_actions",
                "replay_actions",
            ],
        )
        self.browser_type = (config or {}).get("BROWSER_TYPE", "chromium")
        self.headless = str((config or {}).get("HEADLESS", "true")).lower() == "true"
        self.storage_path = Path((config or {}).get("session_storage", Path.home() / ".imos" / "browser_state.json"))
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.recorded_actions: list[dict[str, Any]] = []
        self.cdp_url = str((config or {}).get("cdp_url") or (config or {}).get("CDP_URL") or "").strip()
        self._attached_to_existing_browser = False
        self._created_attached_context = False

    @staticmethod
    def _validate_cdp_endpoint(endpoint: str) -> str:
        parsed = urlparse(endpoint)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("CDP attachment is restricted to a loopback browser debugging endpoint.")
        return endpoint

    async def connect(self) -> bool:
        from playwright.async_api import async_playwright

        self.playwright = await async_playwright().start()
        if self.cdp_url:
            self._validate_cdp_endpoint(self.cdp_url)
            if self.browser_type != "chromium":
                raise ValueError("Existing-session attachment is supported only for Chromium-based browsers.")
            self.browser = await self.playwright.chromium.connect_over_cdp(self.cdp_url)
            contexts = self.browser.contexts
            self.context = contexts[0] if contexts else await self.browser.new_context()
            self._created_attached_context = not bool(contexts)
            pages = self.context.pages
            self.page = pages[-1] if pages else await self.context.new_page()
            self._attached_to_existing_browser = True
        else:
            launcher = getattr(self.playwright, self.browser_type)
            self.browser = await launcher.launch(headless=self.headless)
            context_args = {"storage_state": str(self.storage_path)} if self.storage_path.exists() else {}
            self.context = await self.browser.new_context(**context_args)
            self.page = await self.context.new_page()
        self.status = "connected"
        return True

    async def _ensure_ready(self) -> None:
        if self.page is None or self.context is None or self.browser is None or self.playwright is None:
            await self.connect()

    async def disconnect(self) -> None:
        if self.context and (not self._attached_to_existing_browser or self._created_attached_context):
            if not self._attached_to_existing_browser:
                await self.context.storage_state(path=str(self.storage_path))
            await self.context.close()
        if self.browser and not self._attached_to_existing_browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        self.status = "disconnected"
        self._attached_to_existing_browser = False
        self._created_attached_context = False

    async def health_check(self) -> bool:
        return bool(self.browser and self.context and self.page and not self.page.is_closed())

    async def list_tabs(self) -> Any:
        """List open tabs in the attached or IMOS-managed browser context."""
        await self._ensure_ready()
        tabs = []
        for index, page in enumerate(self.context.pages):
            try:
                tabs.append({"index": index, "url": page.url, "title": await page.title(), "selected_by_imos": page is self.page})
            except Exception:
                tabs.append({"index": index, "url": getattr(page, "url", ""), "title": "", "active": page is self.page})
        return {"tabs": tabs, "attached_to_existing_browser": self._attached_to_existing_browser}

    async def switch_tab(self, index: int) -> Any:
        """Switch the active IMOS page to an existing browser tab by its zero-based index."""
        await self._ensure_ready()
        pages = self.context.pages
        if index < 0 or index >= len(pages):
            raise IndexError(f"Tab index out of range: {index}")
        self.page = pages[index]
        await self.page.bring_to_front()
        return {"active_index": index, "url": self.page.url, "title": await self.page.title()}

    async def new_tab(self, url: str = "") -> Any:
        """Open a new tab in the current browser context, optionally navigating to a URL."""
        await self._ensure_ready()
        self.page = await self.context.new_page()
        if url:
            await self.page.goto(url)
        return {"url": self.page.url, "title": await self.page.title(), "tab_count": len(self.context.pages)}

    async def close_tab(self, index: int) -> Any:
        """Close a browser tab by its zero-based index."""
        await self._ensure_ready()
        pages = self.context.pages
        if index < 0 or index >= len(pages):
            raise IndexError(f"Tab index out of range: {index}")
        target = pages[index]
        await target.close()
        remaining = self.context.pages
        self.page = remaining[-1] if remaining else await self.context.new_page()
        return {"closed_index": index, "remaining_tabs": len(self.context.pages)}

    async def navigate(self, url: str) -> Any:
        await self._ensure_ready()
        await self.page.goto(url)
        self.recorded_actions.append({"action": "navigate", "url": url})
        return {"url": self.page.url, "title": await self.page.title()}

    async def search_web(self, query: str) -> Any:
        await self._ensure_ready()
        search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
        await self.page.goto(search_url)
        self.recorded_actions.append({"action": "search_web", "query": query, "url": search_url})
        title = await self.page.title()
        body = await self.page.inner_text("body")
        snippet = body[:1500].strip()
        return {
            "query": query,
            "url": self.page.url,
            "title": title,
            "snippet": snippet,
        }

    async def click(self, selector: str | None = None, text: str | None = None, role: str | None = None) -> Any:
        await self._ensure_ready()
        if selector:
            await self.page.click(selector)
        elif text:
            await self.page.get_by_text(text).click()
        elif role:
            await self.page.get_by_role(role).click()
        self.recorded_actions.append({"action": "click", "selector": selector, "text": text, "role": role})
        return {"status": "clicked"}

    async def fill(self, selector: str, value: str) -> Any:
        await self._ensure_ready()
        await self.page.fill(selector, value)
        self.recorded_actions.append({"action": "fill", "selector": selector, "value": value})
        return {"status": "filled"}

    async def submit(self, selector: str) -> Any:
        await self._ensure_ready()
        await self.page.press(selector, "Enter")
        self.recorded_actions.append({"action": "submit", "selector": selector})
        return {"status": "submitted"}

    async def screenshot(self, path: str) -> Any:
        await self._ensure_ready()
        await self.page.screenshot(path=path, full_page=True)
        return {"path": path}

    async def extract_text(self, selector: str = "body") -> Any:
        await self._ensure_ready()
        return await self.page.inner_text(selector)

    async def extract_links(self) -> Any:
        await self._ensure_ready()
        return await self.page.eval_on_selector_all("a", "els => els.map(el => ({text: el.innerText, href: el.href}))")

    async def wait_for_element(self, selector: str, timeout: int = 30000) -> Any:
        await self._ensure_ready()
        await self.page.wait_for_selector(selector, timeout=timeout)
        return {"selector": selector, "status": "ready"}

    async def scroll(self, amount: int = 800) -> Any:
        await self._ensure_ready()
        await self.page.mouse.wheel(0, amount)
        return {"scrolled": amount}

    async def execute_javascript(self, script: str) -> Any:
        await self._ensure_ready()
        return await self.page.evaluate(script)

    async def download_file(self, trigger_selector: str, path: str) -> Any:
        await self._ensure_ready()
        async with self.page.expect_download() as download_info:
            await self.page.click(trigger_selector)
        download = await download_info.value
        await download.save_as(path)
        return {"path": path}

    async def upload_file(self, selector: str, path: str) -> Any:
        await self._ensure_ready()
        await self.page.set_input_files(selector, path)
        return {"uploaded": path}

    async def cookies(self) -> Any:
        await self._ensure_ready()
        return await self.context.cookies()

    async def record_actions(self) -> Any:
        return list(self.recorded_actions)

    async def replay_actions(self, actions: list[dict[str, Any]] | None = None) -> Any:
        for action in actions or self.recorded_actions:
            name = action["action"]
            if name == "navigate":
                await self.navigate(action["url"])
            elif name == "click":
                await self.click(selector=action.get("selector"), text=action.get("text"), role=action.get("role"))
            elif name == "fill":
                await self.fill(action["selector"], action["value"])
        return {"replayed": len(actions or self.recorded_actions)}
