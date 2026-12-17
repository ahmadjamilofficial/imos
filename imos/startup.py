from __future__ import annotations

import os
import plistlib
import re
import shlex
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def _slug(name: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip()).strip("-").lower()
    if not value:
        raise ValueError("Startup automation name must contain letters or numbers.")
    return value[:48]


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class StartupManager:
    """Create reversible per-user login startup entries without administrator privileges."""

    def __init__(self, home: Path | None = None, platform_name: str | None = None) -> None:
        self.home = Path(home or Path.home()).expanduser()
        self.platform_name = platform_name or sys.platform
        self.windows = os.name == "nt" if platform_name is None else platform_name.startswith("win")
        self.macos = self.platform_name == "darwin"

    def _paths(self, name: str) -> dict[str, Path]:
        slug = _slug(name)
        if self.windows:
            root = self.home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            return {"launcher": root / f"imos-{slug}.cmd", "script": root / f"imos-{slug}.ps1"}
        if self.macos:
            root = self.home / "Library" / "LaunchAgents"
            return {"launcher": root / f"com.imos.startup.{slug}.plist", "script": root / f"imos-startup-{slug}.sh"}
        root = self.home / ".config" / "autostart"
        scripts = self.home / ".local" / "bin"
        return {"launcher": root / f"imos-{slug}.desktop", "script": scripts / f"imos-startup-{slug}.sh"}

    def create(self, name: str, command: str, args: list[str] | None = None, cwd: str | None = None, url: str | None = None, wait_seconds: int = 60) -> dict[str, Any]:
        paths = self._paths(name)
        command = str(command).strip()
        if not command:
            raise ValueError("A startup command is required.")
        arguments = [str(item) for item in (args or [])]
        if url and urlparse(url).scheme not in {"http", "https"}:
            raise ValueError("Startup browser URLs must use http or https.")
        working_path = Path(cwd or Path.cwd()).expanduser().resolve()
        if not working_path.is_dir():
            raise ValueError(f"Startup working directory does not exist: {working_path}")
        working_dir = str(working_path)
        wait_seconds = max(0, min(int(wait_seconds), 300))
        paths["launcher"].parent.mkdir(parents=True, exist_ok=True)
        paths["script"].parent.mkdir(parents=True, exist_ok=True)

        if self.windows:
            ps_args = ", ".join(_ps_quote(item) for item in arguments)
            script = (
                f"$process = Start-Process -FilePath {_ps_quote(command)} "
                f"-ArgumentList @({ps_args}) -WorkingDirectory {_ps_quote(working_dir)} -PassThru\n"
            )
            if url:
                script += (
                    f"$deadline = (Get-Date).AddSeconds({wait_seconds})\n"
                    "do {\n"
                    f"  try {{ Invoke-WebRequest -Uri {_ps_quote(url)} -TimeoutSec 2 | Out-Null; break }} catch {{ Start-Sleep -Milliseconds 500 }}\n"
                    "} while ((Get-Date) -lt $deadline)\n"
                    f"Start-Process {_ps_quote(url)}\n"
                )
            paths["script"].write_text(script, encoding="utf-8")
            paths["launcher"].write_text(
                '@echo off\r\npowershell.exe -NoProfile -File "' + str(paths["script"]) + '"\r\n',
                encoding="utf-8",
            )
        else:
            command_line = shlex.join([command, *arguments])
            log_path = self.home / ".imos" / "logs" / f"startup-{_slug(name)}.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            script = f"#!/bin/sh\nset -e\ncd {shlex.quote(working_dir)}\nnohup {command_line} >> {shlex.quote(str(log_path))} 2>&1 &\n"
            if url:
                opener = "open" if self.macos else "xdg-open"
                script += (
                    "if command -v curl >/dev/null 2>&1; then\n"
                    f"  i=0\n  while [ \"$i\" -lt {wait_seconds} ]; do\n"
                    f"    if curl -fsS --max-time 2 {shlex.quote(url)} >/dev/null 2>&1; then break; fi\n"
                    "    sleep 1\n    i=$((i+1))\n  done\n"
                    "else\n  sleep 3\nfi\n"
                    f"if command -v {opener} >/dev/null 2>&1; then {opener} {shlex.quote(url)} >/dev/null 2>&1 & fi\n"
                )
            paths["script"].write_text(script, encoding="utf-8")
            paths["script"].chmod(0o700)
            if self.macos:
                payload = {
                    "Label": f"com.imos.startup.{_slug(name)}",
                    "ProgramArguments": ["/bin/sh", str(paths["script"])],
                    "RunAtLoad": True,
                    "KeepAlive": False,
                    "StandardOutPath": str(log_path),
                    "StandardErrorPath": str(log_path),
                }
                paths["launcher"].write_bytes(plistlib.dumps(payload))
            else:
                desktop_script = '"' + str(paths["script"]).replace("\\", "\\\\").replace('"', '\\"') + '"'
                desktop = (
                    "[Desktop Entry]\nType=Application\n"
                    f"Name=IMOS startup: {_slug(name)}\n"
                    f"Exec=/bin/sh {desktop_script}\n"
                    "Terminal=false\nX-GNOME-Autostart-enabled=true\n"
                )
                paths["launcher"].write_text(desktop, encoding="utf-8")
        return {"name": _slug(name), "platform": "windows" if self.windows else ("macos" if self.macos else "linux"), "launcher": str(paths["launcher"]), "script": str(paths["script"]), "url": url}

    def remove(self, name: str) -> bool:
        paths = self._paths(name)
        removed = False
        for path in paths.values():
            if path.exists():
                path.unlink()
                removed = True
        return removed

    def list(self) -> list[dict[str, str]]:
        if self.windows:
            root = self.home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            pattern = "imos-*.cmd"
        elif self.macos:
            root = self.home / "Library" / "LaunchAgents"
            pattern = "com.imos.startup.*.plist"
        else:
            root = self.home / ".config" / "autostart"
            pattern = "imos-*.desktop"
        if not root.exists():
            return []
        return [{"name": path.stem.removeprefix("imos-").removeprefix("com.imos.startup."), "launcher": str(path)} for path in sorted(root.glob(pattern))]
