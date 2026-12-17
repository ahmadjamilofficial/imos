from __future__ import annotations

import asyncio
import json
import platform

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
    def __init__(self, adapter, model):
        self.adapter = adapter
        self.model = model

    def get(self, name: str):
        if name == "local_os":
            return self.adapter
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



@pytest.mark.skipif(platform.system() != "Windows", reason="Windows-specific browser smoke test")
def test_windows_browser_adapter_launches_and_observes_a_page(tmp_path) -> None:
    adapter = BrowserAdapter(
        name="local_browser",
        config={
            "HEADLESS": "true",
            "session_storage": str(tmp_path / "browser_state.json"),
        },
    )

    async def run_browser():
        await adapter.connect()
        try:
            await adapter.navigate(
                "data:text/html,<html><head><title>IMOS_BROWSER_SMOKE</title></head>"
                "<body>Browser adapter is operational.</body></html>"
            )
            text = await adapter.extract_text()
            screenshot_path = tmp_path / "browser.png"
            await adapter.screenshot(str(screenshot_path))
            return text, screenshot_path
        finally:
            await adapter.disconnect()

    page_text, screenshot_path = asyncio.run(run_browser())
    assert "Browser adapter is operational." in page_text
    assert screenshot_path.is_file()
