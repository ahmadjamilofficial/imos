from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from gateway_runtime.sessions import SessionManager

from imos.config import IMOS_HOME
from imos.models import OrchestratorResult
from imos.orchestrator import IMOSOrchestrator


class IMOSSessionRuntime:
    def __init__(self, orchestrator: IMOSOrchestrator, root: Path | None = None) -> None:
        self.orchestrator = orchestrator
        self.root = self._resolve_root(root)
        self.sessions = SessionManager(self.root)

    def _resolve_root(self, root: Path | None) -> Path:
        candidate = root or (IMOS_HOME / "sessions")
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except PermissionError:
            fallback = Path.cwd() / ".imos" / "sessions"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback

    def ensure_session(self, name: str = "default", profile: str = "imos") -> str:
        for row in self.sessions.list():
            if row["name"] == name:
                if row.get("status") == "running":
                    try:
                        updated = datetime.fromisoformat(row.get("updated_at", ""))
                        if datetime.now(timezone.utc) - updated > timedelta(minutes=10):
                            self.sessions.set_status(row["id"], "interrupted")
                            self.sessions.append_message(
                                row["id"],
                                "assistant",
                                "[IMOS] A previous run appears to have been interrupted. Recheck the current state before continuing.",
                            )
                    except (TypeError, ValueError):
                        pass
                return row["id"]
        return self.sessions.create(name=name, profile=profile).id

    async def run_turn(
        self,
        prompt: str,
        *,
        session_id: str | None = None,
        session_name: str = "default",
        context: dict[str, Any] | None = None,
    ) -> OrchestratorResult:
        session_id = session_id or self.ensure_session(session_name)
        merged_context = dict(context or {})
        merged_context["session_id"] = session_id
        merged_context.setdefault("session_name", session_name)
        merged_context["session_history"] = self.sessions.history(session_id, limit=30)

        def persist_tool_summary(summary: str) -> None:
            try:
                self.sessions.append_message(session_id, "assistant", summary)
            except Exception:
                # A journal write failure must not cause a completed local action to be repeated.
                return

        merged_context["_on_tool_result"] = persist_tool_summary
        self.sessions.append_message(session_id, "user", prompt)
        self.sessions.set_status(session_id, "running")
        try:
            result = await self.orchestrator.run(prompt, context=merged_context)
            self.sessions.append_message(session_id, "assistant", result.final_response)
            final_status = "idle" if result.metadata.get("completed", True) else "incomplete"
            self.sessions.set_status(session_id, final_status)
            self._record_delegate_sessions(session_id, prompt, result)
            result.metadata["session"] = self.sessions.status(session_id)
            return result
        except Exception as exc:
            try:
                self.sessions.append_message(session_id, "assistant", f"Execution stopped with an error: {exc}")
            finally:
                self.sessions.set_status(session_id, "error")
            raise

    def _record_delegate_sessions(self, parent_id: str, prompt: str, result: OrchestratorResult) -> None:
        delegate_ids: list[str] = []
        for item in result.subtask_results:
            if not item.metadata.get("delegated"):
                continue
            delegate_name = str(item.metadata.get("delegate_name") or item.adapter_name)
            child_name = f"{delegate_name}_worker"
            child = next(
                (
                    row
                    for row in self.sessions.list()
                    if row["parent_id"] == parent_id and row["name"] == child_name
                ),
                None,
            )
            if child is None:
                created = self.sessions.spawn(parent_id, child_name, profile="delegate")
                child_id = created.id
            else:
                child_id = child["id"]
            self.sessions.append_message(child_id, "user", prompt)
            self.sessions.append_message(child_id, "assistant", str(item.output if item.success else item.error or ""))
            self.sessions.set_status(child_id, "idle" if item.success else "error")
            delegate_ids.append(child_id)
        result.metadata["delegate_sessions"] = delegate_ids

    def list_sessions(self) -> list[dict[str, str]]:
        return self.sessions.list()

    def history(self, session_id: str, limit: int = 30) -> list[dict[str, str]]:
        return self.sessions.history(session_id, limit=limit)

    def status(self, session_id: str) -> dict[str, str]:
        return self.sessions.status(session_id)

    def export_session(self, session_id: str) -> dict[str, Any]:
        session = self.sessions.require(session_id)
        payload = asdict(session)
        payload["children"] = [row for row in self.sessions.list() if row.get("parent_id") == session_id]
        return payload
