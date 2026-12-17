from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from imos.session_runtime import IMOSSessionRuntime


def test_session_runtime_does_not_create_workers_for_ordinary_tool_calls(tmp_path) -> None:
    runtime = IMOSSessionRuntime(orchestrator=object(), root=tmp_path)
    parent_id = runtime.ensure_session("parent")
    result = SimpleNamespace(
        subtask_results=[
            SimpleNamespace(
                metadata={},
                adapter_name="local_os",
                success=True,
                output={"path": "app.py"},
                error=None,
            )
        ],
        metadata={},
    )

    runtime._record_delegate_sessions(parent_id, "Create an app.", result)

    assert result.metadata["delegate_sessions"] == []
    assert len(runtime.list_sessions()) == 1


def test_session_runtime_records_real_model_delegations(tmp_path) -> None:
    runtime = IMOSSessionRuntime(orchestrator=object(), root=tmp_path)
    parent_id = runtime.ensure_session("parent")
    result = SimpleNamespace(
        subtask_results=[
            SimpleNamespace(
                metadata={"delegated": True, "delegate_name": "reviewer-model"},
                adapter_name="reviewer-model",
                success=True,
                output={"analysis": "Review complete."},
                error=None,
            )
        ],
        metadata={},
    )

    runtime._record_delegate_sessions(parent_id, "Review the design.", result)

    assert len(result.metadata["delegate_sessions"]) == 1
    child = runtime.sessions.require(result.metadata["delegate_sessions"][0])
    assert child.parent_id == parent_id
    assert child.name == "reviewer-model_worker"
    assert child.messages[-1]["content"] == "{'analysis': 'Review complete.'}"



class InterruptedOrchestrator:
    async def run(self, prompt: str, context: dict):
        context["_on_tool_result"]("[IMOS action] write_file succeeded (path=app.py)")
        return SimpleNamespace(
            final_response="Execution reached its step limit; continue from the recorded progress.",
            metadata={"completed": False},
            subtask_results=[],
        )


def test_session_runtime_persists_progress_and_marks_incomplete_turn(tmp_path) -> None:
    runtime = IMOSSessionRuntime(orchestrator=InterruptedOrchestrator(), root=tmp_path)
    result = asyncio.run(runtime.run_turn("Build a dashboard.", session_name="resume-test"))
    session_id = result.metadata["session"]["id"]

    assert result.metadata["session"]["status"] == "incomplete"
    history = runtime.history(session_id)
    assert any("IMOS action" in row["content"] for row in history)
    assert history[-1]["content"] == result.final_response



def test_session_runtime_marks_stale_running_session_interrupted(tmp_path) -> None:
    runtime = IMOSSessionRuntime(orchestrator=object(), root=tmp_path)
    session_id = runtime.ensure_session("parent")
    runtime.sessions.set_status(session_id, "running")
    session = runtime.sessions.require(session_id)
    session.updated_at = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    runtime.sessions._write(session)

    assert runtime.ensure_session("parent") == session_id
    assert runtime.sessions.status(session_id)["status"] == "interrupted"
    assert "interrupted" in runtime.history(session_id)[-1]["content"].lower()
