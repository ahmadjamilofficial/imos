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


def test_cli_agent_receives_only_explicitly_mapped_secret_environment(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "explicit-token")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    adapter = CliAgentAdapter(
        name="env-agent",
        config={
            "command": sys.executable,
            "args": ["-c", "import os; print(os.getenv('GITHUB_TOKEN', 'missing')); print(os.getenv('OPENAI_API_KEY', 'not-inherited'))"],
            "workspace": str(tmp_path),
            "env": {"GITHUB_TOKEN": "GITHUB_TOKEN"},
        },
    )
    task = IMOSTask(
        task_id="env-task",
        prompt="test",
        subtask_type="delegate_prompt",
        target_adapter="env-agent",
        metadata={"prompt": "hello"},
    )
    result = asyncio.run(adapter.send(task))
    assert result.success is True
    assert "explicit-token" in result.output["stdout"]
    assert "not-inherited" in result.output["stdout"]
    assert "must-not-leak" not in result.output["stdout"]


def test_windows_cmd_agent_invocation_uses_encoded_powershell_without_shell_string_interpolation(monkeypatch) -> None:
    import base64
    monkeypatch.setattr("imos.adapters.agents.cli_agent_adapter.shutil.which", lambda name: "powershell.exe" if name == "powershell.exe" else None)

    command = CliAgentAdapter._powershell_command(
        r"C:\Program Files\Claude\claude.cmd",
        ["-p", "review this; Write-Host 'not a second command'"],
    )
    assert command[-2] == "-EncodedCommand"
    script = base64.b64decode(command[-1]).decode("utf-16le")
    assert "$exe = 'C:\\Program Files\\Claude\\claude.cmd'" in script
    assert "review this; Write-Host ''not a second command''" in script
    assert "& $exe @args" in script
