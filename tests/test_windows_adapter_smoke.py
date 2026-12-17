from __future__ import annotations

import asyncio
import platform

import pytest

from imos.adapters.os.os_control_adapter import OsControlAdapter


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows-specific runtime smoke test")
def test_windows_os_adapter_can_inspect_processes_and_run_a_safe_command() -> None:
    adapter = OsControlAdapter(name="windows-smoke")

    processes = asyncio.run(adapter.list_processes())
    assert isinstance(processes, list)

    result = asyncio.run(adapter.run_shell("echo IMOS_WINDOWS_SMOKE", timeout=15))
    assert result["returncode"] == 0
    assert "IMOS_WINDOWS_SMOKE" in result["stdout"]
