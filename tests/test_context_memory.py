from __future__ import annotations

import pytest

from imos.context import IMOSContextManager


def test_user_memories_can_be_created_retrieved_ranked_and_deleted(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("imos.context.IMOS_HOME", tmp_path)
    manager = IMOSContextManager()
    manager.set_memory("preferred_language", "Use concise English with occasional Urdu explanations.")
    manager.set_memory("project", "IMOS is a model-agnostic desktop agent with MCP support.")
    retrieved = manager.retrieve_memories("How should IMOS handle MCP tools?")
    assert retrieved[0]["key"] == "project"
    assert manager.get_memory("preferred_language")["value"].startswith("Use concise English")
    assert len(manager.list_memories()) == 2
    assert manager.delete_memory("project") is True
    assert manager.delete_memory("project") is False


def test_user_memories_reject_credential_like_content(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("imos.context.IMOS_HOME", tmp_path)
    manager = IMOSContextManager()
    with pytest.raises(ValueError, match="Credentials"):
        manager.set_memory("api_key", "do not store this")
    with pytest.raises(ValueError, match="Credentials"):
        manager.set_memory("notes", "Bearer abcdefghijklmnopqrstuvwxyz")
    with pytest.raises(ValueError, match="Credentials"):
        manager.set_memory("notes", "sk-proj-abcdefghijklmnopqrstuvwxyz123456")
