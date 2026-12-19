from __future__ import annotations

import asyncio

import pytest

from imos.adapters.messaging.email_adapter import EmailAdapter


class FakeIMAP:
    def __init__(self):
        self.called = False

    def fetch(self, message_id, parts):
        self.called = True
        return "OK", [(b"1 (BODY[]", b"Subject: Test\n\nHello")]


def test_email_adapter_rejects_non_numeric_imap_message_ids():
    adapter = EmailAdapter(config={"EMAIL_ADDRESS": "user@example.test", "EMAIL_PASSWORD": "test"})
    imap = FakeIMAP()

    with pytest.raises(ValueError, match="numeric IMAP identifiers"):
        adapter._fetch_raw_message(imap, "1\r\nLOGOUT")

    assert imap.called is False


def test_email_adapter_rejects_control_characters_in_search_criteria(monkeypatch):
    adapter = EmailAdapter(config={"EMAIL_ADDRESS": "user@example.test", "EMAIL_PASSWORD": "test"})
    monkeypatch.setattr(adapter, "_connect_imap", lambda: pytest.fail("IMAP must not be opened"))

    with pytest.raises(ValueError, match="control characters"):
        asyncio.run(adapter.search_messages("ALL\r\nLOGOUT"))
