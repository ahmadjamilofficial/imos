from __future__ import annotations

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
