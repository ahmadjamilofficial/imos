from __future__ import annotations

import asyncio
import json
import platform
from pathlib import Path

import pytest

from imos.adapters.os.os_control_adapter import OsControlAdapter
from imos.agent_loop import AgentLoop
from imos.adapters.webapps.browser_adapter import BrowserAdapter
from imos.models import IMOSResult


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows-specific runtime smoke test")
def test_windows_os_adapter_can_inspect_processes_and_run_a_safe_command() -> None:
    adapter = OsControlAdapter(name="windows-smoke")

    processes = asyncio.run(adapter.list_processes())
    assert isinstance(processes, list)

    result = asyncio.run(adapter.run_shell("echo IMOS_WINDOWS_SMOKE", timeout=15))
    assert result["returncode"] == 0
    assert "IMOS_WINDOWS_SMOKE" in result["stdout"]



class WindowsSmokeRegistry:
    def __init__(self, adapter, model, browser=None):
        self.adapter = adapter
        self.model = model
        self.browser = browser

    def get(self, name: str):
        if name == "local_os":
            return self.adapter
        if name == "local_browser":
            return self.browser
        return None

    def get_by_type(self, adapter_type: str):
        if adapter_type == "os":
            return [self.adapter]
        if adapter_type == "model":
            return [self.model]
        return []


class WindowsSmokeModel:
    name = "windows-smoke-model"
    provider_name = "openai"

    def __init__(self):
        self.calls = 0
        self.final_messages = []

    async def send(self, task):
        self.calls += 1
        if self.calls == 1:
            return IMOSResult(
                task_id=task.task_id,
                adapter_name=self.name,
                success=True,
                metadata={
                    "tool_calls": [{
                        "id": "windows-smoke-call",
                        "name": "imos_run_shell",
                        "arguments": json.dumps({"command": "echo IMOS_AGENT_LOOP_WINDOWS"}),
                    }]
                },
            )
        return IMOSResult(task_id=task.task_id, adapter_name=self.name, success=True, output="Windows tool loop verified.")


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows-specific runtime smoke test")
def test_agentic_loop_executes_a_real_safe_windows_tool_call() -> None:
    adapter = OsControlAdapter(name="local_os")
    model = WindowsSmokeModel()
    loop = AgentLoop(WindowsSmokeRegistry(adapter, model), model)

    result = asyncio.run(loop.run("Run a harmless Windows echo command."))

    assert result.metadata["completed"] is True
    assert result.subtask_results[0].success is True
    assert "IMOS_AGENT_LOOP_WINDOWS" in result.subtask_results[0].output["stdout"]



class WindowsBrowserSmokeModel:
    name = "windows-browser-smoke-model"
    provider_name = "openai"
    default_model = "gpt-4o"

    def __init__(self, screenshot_path: Path):
        self.calls = 0
        self.screenshot_path = screenshot_path
        self.final_messages = []

    async def send(self, task):
        self.calls += 1
        if self.calls == 1:
            return IMOSResult(
                task_id=task.task_id,
                adapter_name=self.name,
                success=True,
                metadata={"tool_calls": [{
                    "id": "browser-navigate",
                    "name": "imos_browser_navigate",
                    "arguments": json.dumps({
                        "url": "data:text/html,<html><head><title>IMOS_BROWSER_SMOKE</title></head>"
                               "<body>Browser adapter is operational.</body></html>"
                    }),
                }]},
            )
        if self.calls == 2:
            return IMOSResult(
                task_id=task.task_id,
                adapter_name=self.name,
                success=True,
                metadata={"tool_calls": [{
                    "id": "browser-extract",
                    "name": "imos_browser_extract_text",
                    "arguments": "{}",
                }]},
            )
        if self.calls == 3:
            return IMOSResult(
                task_id=task.task_id,
                adapter_name=self.name,
                success=True,
                metadata={"tool_calls": [{
                    "id": "browser-screenshot",
                    "name": "imos_browser_screenshot",
                    "arguments": json.dumps({"path": str(self.screenshot_path)}),
                }]},
            )
        self.final_messages = list(task.context["messages"])
        return IMOSResult(task_id=task.task_id, adapter_name=self.name, success=True, output="Browser agent loop verified.")


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows-specific browser smoke test")
def test_windows_agentic_loop_uses_browser_adapter(tmp_path) -> None:
    browser = BrowserAdapter(
        name="local_browser",
        config={
            "HEADLESS": "true",
            "session_storage": str(tmp_path / "browser_state.json"),
        },
    )
    os_adapter = OsControlAdapter(name="local_os")
    screenshot_path = tmp_path / "browser.png"
    model = WindowsBrowserSmokeModel(screenshot_path)
    loop = AgentLoop(WindowsSmokeRegistry(os_adapter, model, browser=browser), model)

    async def run_browser_agent():
        try:
            return await loop.run("Open the local smoke page and read its text.")
        finally:
            await browser.disconnect()

    result = asyncio.run(run_browser_agent())
    assert result.metadata["completed"] is True
    assert len(result.subtask_results) == 3
    assert result.subtask_results[0].output["title"] == "IMOS_BROWSER_SMOKE"
    assert "Browser adapter is operational." in result.subtask_results[1].output
    assert screenshot_path.is_file()
    assert any(
        isinstance(message.get("content"), list)
        and any(block.get("type") == "image_url" for block in message["content"] if isinstance(block, dict))
        for message in model.final_messages
    )
    screenshot_path.unlink(missing_ok=True)
