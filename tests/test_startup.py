from __future__ import annotations

import plistlib

import pytest

from imos.startup import StartupManager


def test_linux_startup_automation_creates_and_removes_user_level_entry(tmp_path) -> None:
    manager = StartupManager(home=tmp_path, platform_name="linux")
    project = tmp_path / "project"
    project.mkdir()
    result = manager.create(
        "dashboard",
        "python",
        ["app.py"],
        cwd=str(project),
        url="http://127.0.0.1:8000",
        wait_seconds=15,
    )
    assert result["platform"] == "linux"
    assert (tmp_path / ".config" / "autostart" / "imos-dashboard.desktop").exists()
    script = (tmp_path / ".local" / "bin" / "imos-startup-dashboard.sh").read_text(encoding="utf-8")
    assert "python app.py" in script
    assert "xdg-open" in script
    assert manager.list()[0]["name"] == "dashboard"
    assert manager.remove("dashboard") is True
    assert manager.list() == []


def test_startup_automation_rejects_empty_commands(tmp_path) -> None:
    manager = StartupManager(home=tmp_path, platform_name="linux")
    try:
        manager.create("bad", "")
    except ValueError as exc:
        assert "command" in str(exc)
    else:
        raise AssertionError("empty startup command should be rejected")


def test_windows_startup_entry_uses_powershell_script_and_user_startup_folder(tmp_path) -> None:
    manager = StartupManager(home=tmp_path, platform_name="win32")
    result = manager.create("worker", "python.exe", ["worker.py"], cwd=str(tmp_path))
    assert result["platform"] == "windows"
    assert result["launcher"].endswith("imos-worker.cmd")
    assert "Start-Process" in open(result["script"], encoding="utf-8").read()


def test_os_adapter_startup_tool_requires_confirmation(tmp_path, monkeypatch) -> None:
    from imos.adapters.os.os_control_adapter import OsControlAdapter

    monkeypatch.setattr("imos.startup.Path.home", lambda: tmp_path)
    adapter = OsControlAdapter()
    denied = None
    try:
        denied = __import__("asyncio").run(adapter.startup_automation(
            action="create",
            name="dashboard",
            command="python",
            args=["app.py"],
        ))
    except PermissionError:
        pass
    assert denied is None
    result = __import__("asyncio").run(adapter.startup_automation(
        action="create",
        name="dashboard",
        command="python",
        args=["app.py"],
        confirm=True,
    ))
    assert result["name"] == "dashboard"
    assert __import__("asyncio").run(adapter.startup_automation(action="list"))["entries"]


def test_macos_startup_uses_launch_agent_and_native_open_command(tmp_path) -> None:
    manager = StartupManager(home=tmp_path, platform_name="darwin")
    result = manager.create("dashboard", "python", ["app.py"], cwd=str(tmp_path), url="http://127.0.0.1:8000")
    payload = plistlib.loads((tmp_path / "Library" / "LaunchAgents" / "com.imos.startup.dashboard.plist").read_bytes())
    script = (tmp_path / "Library" / "LaunchAgents" / "imos-startup-dashboard.sh").read_text(encoding="utf-8")
    assert payload["RunAtLoad"] is True
    assert "command -v open" in script
    assert "xdg-open" not in script
    assert result["platform"] == "macos"


def test_startup_automation_rejects_non_http_browser_urls(tmp_path) -> None:
    manager = StartupManager(home=tmp_path, platform_name="linux")
    with pytest.raises(ValueError, match="http or https"):
        manager.create("bad-url", "python", url="file:///etc/passwd")
