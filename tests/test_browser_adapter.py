from __future__ import annotations

import asyncio
import sys
from types import ModuleType

import pytest

from imos.adapters.webapps.browser_adapter import BrowserAdapter


def test_cdp_attachment_is_restricted_to_loopback() -> None:
    assert BrowserAdapter._validate_cdp_endpoint("http://127.0.0.1:9222")
    assert BrowserAdapter._validate_cdp_endpoint("http://localhost:9222")
    with pytest.raises(ValueError, match="loopback"):
        BrowserAdapter._validate_cdp_endpoint("http://192.168.1.10:9222")


def test_browser_adapter_attaches_without_closing_existing_browser(monkeypatch) -> None:
    class Page:
        url = "https://example.test"
        async def title(self):
            return "Existing tab"
        def is_closed(self):
            return False
        async def bring_to_front(self):
            return None

    page = Page()

    class Context:
        pages = [page]
        closed = False
        async def new_page(self):
            self.pages.append(Page())
            return self.pages[-1]
        async def storage_state(self, path):
            raise AssertionError("Attached sessions must not export cookies.")
        async def close(self):
            self.closed = True

    context = Context()

    class Browser:
        contexts = [context]
        closed = False
        async def close(self):
            self.closed = True

    browser = Browser()

    class Chromium:
        async def connect_over_cdp(self, endpoint):
            assert endpoint == "http://127.0.0.1:9222"
            return browser

    class Playwright:
        chromium = Chromium()
        async def stop(self):
            return None

    class Manager:
        async def start(self):
            return Playwright()

    module = ModuleType("playwright.async_api")
    module.async_playwright = lambda: Manager()
    monkeypatch.setitem(sys.modules, "playwright.async_api", module)

    async def exercise():
        adapter = BrowserAdapter(config={"cdp_url": "http://127.0.0.1:9222"})
        await adapter.connect()
        tabs = await adapter.list_tabs()
        assert tabs["attached_to_existing_browser"] is True
        assert tabs["tabs"][0]["title"] == "Existing tab"
        assert tabs["tabs"][0]["selected_by_imos"] is True
        await adapter.disconnect()
        assert browser.closed is False
        assert context.closed is False

    asyncio.run(exercise())
