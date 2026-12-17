from __future__ import annotations

import asyncio
import json
from pathlib import Path

from imos.mcp_server import IMOSMCPServer


def _server_without_network_discovery() -> IMOSMCPServer:
    server = IMOSMCPServer()

    async def no_discovery():
        return None

    server.registry.auto_discover = no_discovery
    return server


def test_mcp_tools_publish_valid_input_schemas() -> None:
    server = IMOSMCPServer()
    definitions = server.tool_definitions()
    assert definitions
    assert all(isinstance(item.get("inputSchema"), dict) for item in definitions)
    run_tool = next(item for item in definitions if item["name"] == "imos_run")
    assert "prompt" in run_tool["inputSchema"]["required"]


def test_mcp_initialize_negotiates_supported_protocol_version() -> None:
    server = _server_without_network_discovery()
    result = asyncio.run(server._dispatch({
        "jsonrpc": "2.0",
        "id": 7,
        "method": "initialize",
        "params": {"protocolVersion": "2024-11-05"},
    }))
    assert result["id"] == 7
    assert result["result"]["protocolVersion"] == "2024-11-05"
    assert isinstance(result["result"]["capabilities"]["tools"], dict)


def test_mcp_unknown_method_returns_json_rpc_error() -> None:
    server = IMOSMCPServer()
    result = asyncio.run(server._dispatch({"jsonrpc": "2.0", "id": 3, "method": "not/a/method"}))
    assert result["error"]["code"] == -32601
    assert result["id"] == 3


def test_mcp_refuses_destructive_shell_without_execution() -> None:
    server = _server_without_network_discovery()
    for command in ("rm -rf ./important", "git push origin main", "npm install"):
        result = asyncio.run(server.tools_call("imos_run_shell", {"command": command}))
        assert result["isError"] is True
        assert "not executed" in result["content"][0]["text"]


def test_mcp_refuses_overwrite_of_existing_workspace_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "keep.txt"
    target.write_text("original", encoding="utf-8")
    server = _server_without_network_discovery()
    result = asyncio.run(server.tools_call("imos_write_file", {"path": "keep.txt", "content": "changed"}))
    assert result["isError"] is True
    assert target.read_text(encoding="utf-8") == "original"



def test_mcp_installer_merges_existing_client_servers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    cursor = tmp_path / ".cursor" / "mcp.json"
    cursor.parent.mkdir(parents=True)
    cursor.write_text('{"mcpServers":{"other":{"command":"other-tool"}}}', encoding="utf-8")

    from imos.mcp_server import install_mcp_configs
    written = install_mcp_configs()

    assert str(cursor) in written
    payload = json.loads(cursor.read_text(encoding="utf-8"))
    assert payload["mcpServers"]["other"]["command"] == "other-tool"
    assert payload["mcpServers"]["imos"]["args"] == ["-m", "imos.mcp_server"]



def test_mcp_rejects_invalid_json_rpc_envelopes() -> None:
    server = IMOSMCPServer()
    result = asyncio.run(server._dispatch({"jsonrpc": "1.0", "id": 9, "method": "tools/list"}))
    assert result["error"]["code"] == -32600



def test_mcp_refuses_to_create_credential_files(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    server = _server_without_network_discovery()
    result = asyncio.run(server.tools_call("imos_write_file", {"path": ".env", "content": "API_KEY=example"}))
    assert result["isError"] is True
    assert not (tmp_path / ".env").exists()
