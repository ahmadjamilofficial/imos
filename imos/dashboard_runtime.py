from __future__ import annotations

import asyncio
import inspect
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from imos.runtime_factory import build_runtime


_SECRET_KEY = re.compile(r"(?:api[_-]?key|token|password|secret|authorization|cookie|credential)", re.I)


def _redact(value: Any, key: str = "") -> Any:
    if _SECRET_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): _redact(v, str(k)) for k, v in list(value.items())[:40]}
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value[:40]]
    if isinstance(value, str):
        value = re.sub(
            r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*",
            r"\1[REDACTED]",
            value,
        )
        value = re.sub(
            r"(?i)(api[_-]?key|token|password|secret|authorization|cookie|credential)(\s*[:=]\s*)[^\s,;]+",
            r"\1\2[REDACTED]",
            value,
        )
        return value[:1200]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:300]


class ApprovalManager:
    """Thread-safe, expiring approvals surfaced to the dashboard; no self-approval path."""

    def __init__(self, timeout_seconds: int = 300) -> None:
        self.timeout_seconds = timeout_seconds
        self._lock = threading.RLock()
        self._pending: dict[str, dict[str, Any]] = {}

    async def request(self, capability: str, reason: str, arguments: Any) -> bool:
        approval_id = uuid.uuid4().hex
        event = threading.Event()
        item = {
            "id": approval_id,
            "capability": str(capability)[:160],
            "reason": _redact(str(reason))[:1000],
            "arguments": _redact(arguments),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "approved": False,
            "resolved": False,
        }
        with self._lock:
            self._pending[approval_id] = item
        try:
            completed = await asyncio.to_thread(event.wait, self.timeout_seconds)
            return bool(completed and item["resolved"] and item["approved"])
        finally:
            with self._lock:
                self._pending.pop(approval_id, None)

    def list_pending(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {key: value for key, value in item.items() if key != "event"}
                for item in self._pending.values()
                if not item["resolved"]
            ]

    def resolve(self, approval_id: str, approved: bool) -> bool:
        with self._lock:
            item = self._pending.get(str(approval_id))
            if item is None or item["resolved"]:
                return False
            item["approved"] = bool(approved)
            item["resolved"] = True
            item["event"].set()
            return True


class DashboardRuntimeService:
    """Owns one long-lived asyncio loop and the same AgentLoop runtime used by the CLI."""

    def __init__(self, startup_timeout: int = 180) -> None:
        self.startup_timeout = startup_timeout
        self.approvals = ApprovalManager()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runtime: Any = None
        self._ready = threading.Event()
        self._error: str | None = None
        self._start_lock = threading.Lock()

    def start(self) -> None:
        with self._start_lock:
            if self._thread and self._thread.is_alive():
                pass
            else:
                self._thread = threading.Thread(target=self._serve, name="imos-dashboard-agent-loop", daemon=True)
                self._thread.start()
        if not self._ready.wait(self.startup_timeout):
            raise TimeoutError("IMOS agent runtime did not initialize before the startup deadline.")
        if self._error:
            raise RuntimeError(f"IMOS agent runtime initialization failed: {self._error}")

    def _serve(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            self._runtime = loop.run_until_complete(build_runtime())
        except Exception as exc:
            self._error = str(exc)
            self._ready.set()
            loop.close()
            return
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            adapters = self._runtime.orchestrator.registry.get_all()
            async def disconnect_all() -> None:
                async def disconnect(adapter: Any) -> None:
                    try:
                        result = adapter.disconnect()
                        if inspect.isawaitable(result):
                            await result
                    except Exception:
                        return
                await asyncio.gather(*(disconnect(adapter) for adapter in adapters))
            loop.run_until_complete(disconnect_all())
            loop.close()

    def _submit(self, coroutine: Any, timeout: int = 3600) -> Any:
        self.start()
        if self._loop is None:
            raise RuntimeError("IMOS runtime event loop is unavailable.")
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        return future.result(timeout=timeout)

    def ensure_session(self, session_id: str | None = None, name: str = "dashboard-default") -> str:
        self.start()
        if session_id:
            existing = self._runtime.sessions.get(session_id)
            if existing is not None:
                return session_id
            name = session_id
        return self._runtime.ensure_session(session_name=name)

    def create_session(self, name: str) -> dict[str, Any]:
        session_id = self.ensure_session(name=name)
        return self._runtime.status(session_id)

    def list_sessions(self) -> list[dict[str, Any]]:
        self.start()
        return self._runtime.sessions.list()

    def history(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        self.start()
        return self._runtime.history(session_id, limit=limit)

    def run_turn(self, prompt: str, session_id: str | None = None, session_name: str = "dashboard-default") -> Any:
        self.start()
        selected_session = self.ensure_session(session_id, session_name)
        return self._submit(
            self._runtime.run_turn(
                prompt,
                session_id=selected_session,
                session_name=session_name,
                context={"_request_confirmation": self.approvals.request},
            )
        )

    def list_tasks(self, limit: int = 100) -> list[dict[str, Any]]:
        self.start()
        return self._runtime.list_tasks(limit=limit)

    def cancel_task(self, task_id: str) -> bool:
        self.start()
        return bool(self._runtime.tasks.request_cancel(task_id))

    def resume_task(self, task_id: str) -> Any:
        self.start()
        return self._submit(
            self._runtime.resume_task(task_id, context={"_request_confirmation": self.approvals.request})
        )

    def shutdown(self) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=10)
