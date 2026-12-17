from __future__ import annotations

import asyncio
import sys

from imos.adapters.agents.cli_agent_adapter import CliAgentAdapter
from imos.models import IMOSTask


def test_cli_agent_executes_configured_command_without_shell(tmp_path) -> None:
    adapter = CliAgentAdapter(
        name="python-agent",
        config={
            "command": sys.executable,
            "args": ["-c", "import sys; print('received:' + sys.argv[1])"],
            "workspace": str(tmp_path),
            "timeout_seconds": 10,
        },
    )
    task = IMOSTask(
        task_id="test-task",
        prompt="test",
        subtask_type="delegate_prompt",
        target_adapter="python-agent",
        metadata={"prompt": "hello"},
    )
    result = asyncio.run(adapter.send(task))
    assert result.success is True
    assert "received:hello" in result.output["stdout"]
    assert result.metadata["external_agent"] is True


def test_cli_agent_rejects_missing_executable() -> None:
    adapter = CliAgentAdapter(name="missing", config={"command": "imos-command-that-does-not-exist"})
    assert asyncio.run(adapter.connect()) is False
