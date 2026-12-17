from __future__ import annotations

from pathlib import Path

import pytest

from imos import mcp_client


def test_mcp_server_config_validates_transport_and_keeps_env_references(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(mcp_client, "MCP_CONFIG_PATH", tmp_path / "mcp.yaml")
    saved = mcp_client.save_mcp_server({
        "name": "GitHub MCP",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-github"],
        "env": {"GITHUB_TOKEN": "GITHUB_TOKEN"},
    })
    assert saved["name"] == "GitHub_MCP"
    assert "env" not in saved
    payload = (tmp_path / "mcp.yaml").read_text(encoding="utf-8")
    assert "GITHUB_TOKEN" in payload
    assert "secret-value" not in payload


def test_mcp_server_config_rejects_http_without_url(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(mcp_client, "MCP_CONFIG_PATH", tmp_path / "mcp.yaml")
    with pytest.raises(ValueError, match="URL"):
        mcp_client.save_mcp_server({"name": "remote", "transport": "http"})


def test_mcp_server_remove(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(mcp_client, "MCP_CONFIG_PATH", tmp_path / "mcp.yaml")
    mcp_client.save_mcp_server({"name": "local", "command": "python"})
    assert mcp_client.remove_mcp_server("local")
    assert not mcp_client.remove_mcp_server("local")


def test_mcp_tool_schemas_are_discovered_dynamically() -> None:
    manager = mcp_client.MCPClientManager(configs=[])
    manager.tools["mcp__github__create_issue"] = {
        "server": "github",
        "name": "create_issue",
        "description": "Create a GitHub issue.",
        "input_schema": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]},
    }
    openai, mapping = manager.tool_definitions()
    anthropic, _ = manager.tool_definitions(anthropic=True)
    assert openai[0]["function"]["name"] == "mcp__github__create_issue"
    assert anthropic[0]["name"] == "mcp__github__create_issue"
    assert mapping["mcp__github__create_issue"] == ("github", "create_issue")
