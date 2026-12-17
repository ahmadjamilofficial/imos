from __future__ import annotations

import asyncio
import base64
import os
import platform
import shutil
import time
import uuid
from typing import Any

from imos.adapters.base import IMOSAdapter
from imos.models import IMOSResult, IMOSTask


class CliAgentAdapter(IMOSAdapter):
    """Run an explicitly configured external coding/research agent CLI without a shell."""

    def __init__(self, name: str = "external_agent", config: dict[str, Any] | None = None) -> None:
        values = dict(config or {})
        super().__init__(
            name=name,
            adapter_type="agent",
            capabilities=["delegate_prompt"],
            config=values,
        )
        self.command = str(values.get("command") or "").strip()
        self.args = [str(item) for item in values.get("args", [])]
        self.workspace = str(values.get("workspace") or os.getcwd())
        self.timeout = max(10, min(int(values.get("timeout_seconds", 300)), 1800))
        self.prompt_mode = str(values.get("prompt_mode") or "argument")
        self.env_refs = dict(values.get("env") or {})

    async def connect(self) -> bool:
        if not self.command or shutil.which(self.command) is None:
            self.status = "error"
            return False
        self.status = "connected"
        return True

    async def disconnect(self) -> None:
        self.status = "disconnected"

    async def health_check(self) -> bool:
        return bool(self.command and shutil.which(self.command))

    async def get_capabilities(self) -> list[str]:
        return list(self.capabilities)

    @staticmethod
    def _powershell_command(executable: str, arguments: list[str], read_stdin: bool = False) -> list[str]:
        def quote(value: str) -> str:
            return "'" + value.replace("'", "''") + "'"
        args = ", ".join(quote(value) for value in arguments)
        script = f"$exe = {quote(executable)}\n$args = @({args})\n"
        if read_stdin:
            script += "$prompt = [Console]::In.ReadToEnd()\n$args += $prompt\n"
        script += "& $exe @args\nexit $LASTEXITCODE\n"
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        shell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
        if not shell:
            raise RuntimeError("PowerShell is required to launch a Windows .cmd/.bat agent CLI safely.")
        return [shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]

    async def send(self, task: IMOSTask) -> IMOSResult:
        started = time.perf_counter()
        prompt = str(task.metadata.get("prompt") or task.prompt).strip()
        if not prompt:
            return IMOSResult(task.task_id, self.name, False, error="Delegated task cannot be empty.")
        if shutil.which(self.command) is None:
            return IMOSResult(task.task_id, self.name, False, error=f"Agent CLI is not installed or not on PATH: {self.command}")
        executable = shutil.which(self.command) or self.command
        if self.prompt_mode == "argument":
            arguments = [*self.args, prompt]
            stdin_data = None
        elif self.prompt_mode == "stdin":
            arguments = list(self.args)
            stdin_data = prompt.encode("utf-8")
        else:
            return IMOSResult(task.task_id, self.name, False, error="prompt_mode must be 'argument' or 'stdin'.")
        if platform.system() == "Windows" and os.path.splitext(executable)[1].lower() in {".cmd", ".bat"}:
            try:
                command = self._powershell_command(executable, arguments, read_stdin=self.prompt_mode == "stdin")
            except RuntimeError as exc:
                return IMOSResult(task.task_id, self.name, False, error=str(exc))
        else:
            command = [executable, *arguments]
        from imos.process_env import build_child_environment
        env = build_child_environment(self.env_refs)
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=self.workspace,
                env=env,
                stdin=asyncio.subprocess.PIPE if stdin_data is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(stdin_data), timeout=self.timeout)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise TimeoutError(f"External agent exceeded its {self.timeout}-second timeout.")
            output = stdout.decode("utf-8", errors="replace")
            error = stderr.decode("utf-8", errors="replace")
            success = process.returncode == 0
            return IMOSResult(
                task.task_id,
                self.name,
                success,
                output={"stdout": output[-30000:], "stderr": error[-8000:], "returncode": process.returncode},
                error=None if success else (error[-2000:] or f"Agent exited with code {process.returncode}"),
                duration_ms=int((time.perf_counter() - started) * 1000),
                metadata={"external_agent": True, "command": self.command, "workspace": self.workspace},
            )
        except asyncio.CancelledError:
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
            raise
        except Exception as exc:
            return IMOSResult(
                task.task_id,
                self.name,
                False,
                error=str(exc),
                duration_ms=int((time.perf_counter() - started) * 1000),
                metadata={"external_agent": True, "command": self.command},
            )
