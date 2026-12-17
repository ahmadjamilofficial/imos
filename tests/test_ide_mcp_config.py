from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from imos.adapters.ides.common import MCPServerBase


def test_ide_mcp_install_preserves_other_servers(tmp_path: Path) -> None:
    config_path = tmp_path / ".cursor" / "mcp.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text(json.dumps({
        "mcpServers": {
            "github": {"command": "npx", "args": ["-y", "github-mcp"]},
            "filesystem": {"command": "npx", "args": ["-y", "filesystem-mcp"]},
        },
        "otherSetting": True,
    }), encoding="utf-8")

    async def exercise() -> None:
        adapter = MCPServerBase(
            name="test_ide",
            config={"workspace": str(tmp_path / "workspace")},
            mcp_config_path=config_path,
        )
        try:
            assert await adapter.connect()
        finally:
            await adapter.disconnect()

    asyncio.run(exercise())
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    assert payload["mcpServers"]["github"]["command"] == "npx"
    assert payload["mcpServers"]["filesystem"]["command"] == "npx"
    assert payload["mcpServers"]["imos"]["command"] == sys.executable
    assert payload["otherSetting"] is True
