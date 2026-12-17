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
    assert saved["trusted"] is False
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


def test_real_stdio_mcp_server_discovery_and_tool_invocation(tmp_path) -> None:
    import asyncio
    import sys

    server_program = """
from mcp.server.fastmcp import FastMCP
server = FastMCP("imos-test-server")
@server.tool()
def add_numbers(a: int, b: int) -> int:
    return a + b
@server.resource("test://greeting")
def greeting() -> str:
    return "hello from MCP"
@server.prompt()
def summarize(text: str) -> str:
    return "Summarize this: " + text
server.run(transport="stdio")
"""

    async def exercise() -> None:
        manager = mcp_client.MCPClientManager(configs=[{
            "name": "test_server",
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-c", server_program],
            "cwd": str(tmp_path),
            "enabled": True,
        }])
        async with manager:
            status = manager.list_status()
            assert status and status[0]["connected"] is True
            assert "mcp__test_server__add_numbers" in manager.tools
            result = await manager.call_tool("test_server", "add_numbers", {"a": 2, "b": 3})
            assert result["isError"] is False
            assert any("5" in item.get("text", "") for item in result["content"])
            assert manager.resources["test_server"][0]["uri"] == "test://greeting"
            assert manager.prompts["test_server"][0]["name"] == "summarize"

    asyncio.run(exercise())


def test_mcp_config_rejects_literal_secrets_in_env_references(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(mcp_client, "MCP_CONFIG_PATH", tmp_path / "mcp.yaml")
    with pytest.raises(ValueError, match="environment-variable names"):
        mcp_client.save_mcp_server({
            "name": "bad",
            "transport": "stdio",
            "command": "python",
            "env": {"API_TOKEN": "this-is-a-literal-secret"},
        })
    with pytest.raises(ValueError, match="literal secret fields"):
        mcp_client.save_mcp_server({
            "name": "bad-http",
            "transport": "http",
            "url": "https://example.test/mcp",
            "headers": {"Authorization": "Bearer secret"},
        })


def test_real_streamable_http_mcp_server_discovery_and_tool_invocation() -> None:
    import asyncio
    import socket

    import uvicorn
    from mcp.server.fastmcp import FastMCP

    async def exercise() -> None:
        server_app = FastMCP("imos-http-test")

        @server_app.tool()
        def multiply(a: int, b: int) -> int:
            return a * b

        app = server_app.streamable_http_app()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical"))
        server_task = asyncio.create_task(server.serve())
        try:
            for _ in range(100):
                if server.started:
                    break
                await asyncio.sleep(0.05)
            assert server.started is True
            manager = mcp_client.MCPClientManager(configs=[{
                "name": "http_test",
                "transport": "http",
                "url": f"http://127.0.0.1:{port}/mcp",
                "enabled": True,
            }])
            async with manager:
                status = manager.list_status()
                assert status and status[0]["connected"] is True
                assert "mcp__http_test__multiply" in manager.tools
                result = await manager.call_tool("http_test", "multiply", {"a": 6, "b": 7})
                assert result["isError"] is False
                assert any("42" in item.get("text", "") for item in result["content"])
        finally:
            server.should_exit = True
            await server_task

    asyncio.run(exercise())


def test_mcp_server_trust_requires_explicit_opt_in(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(mcp_client, "MCP_CONFIG_PATH", tmp_path / "mcp.yaml")
    mcp_client.save_mcp_server({"name": "untrusted", "transport": "stdio", "command": "python"})
    mcp_client.save_mcp_server({"name": "trusted", "transport": "stdio", "command": "python", "trusted": True})
    rows = {row["name"]: row for row in mcp_client.load_mcp_servers()}
    assert rows["untrusted"]["trusted"] is False
    assert rows["trusted"]["trusted"] is True
