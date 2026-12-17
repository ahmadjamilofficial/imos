from __future__ import annotations

import json
from pathlib import Path

import pytest

from gateway_runtime.config import load_gateway_config
from gateway_runtime.runtime import AgentRuntime
from gateway_runtime.workflow_engine import WorkflowEngine


class NoopAI:
    def chat(self, *args, **kwargs):
        return {"choices": [{"message": {"content": "ok"}}]}

    def stream_chat(self, *args, **kwargs):
        return "ok"


def test_workflow_path_traversal_is_rejected(tmp_path: Path):
    workflows = tmp_path / "workspace" / "workflows"
    workflows.mkdir(parents=True)
    outside = tmp_path / "outside.yaml"
    outside.write_text("name: outside\nsteps: []\n", encoding="utf-8")
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    with pytest.raises(ValueError, match="escapes"):
        engine.run_named("../../outside.yaml")


def test_workflow_listing_ignores_symlink_escaping_workflow_root(tmp_path: Path):
    workflows = tmp_path / "workspace" / "workflows"
    workflows.mkdir(parents=True)
    outside = tmp_path / "outside.yaml"
    outside.write_text("name: outside\nsteps: []\n", encoding="utf-8")
    (workflows / "linked.yaml").symlink_to(outside)
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    assert engine.list_workflows() == []


def test_workflow_rejects_invalid_or_excessive_step_definitions(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    (workflows / "bad.yaml").write_text("name: bad\nsteps: not-a-list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="steps must be a list"):
        engine.run_named("bad")

    (workflows / "too-many.yaml").write_text(
        "name: too-many\nsteps:\n" + "  - type: prompt\n    content: x\n" * 101,
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="100-step limit"):
        engine.run_named("too-many")


def test_message_steps_use_the_permissioned_tool_executor(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    (workflows / "notify.yaml").write_text(
        "name: notify\nsteps:\n  - type: message\n    target: session:abc\n    content: hello\n",
        encoding="utf-8",
    )
    calls = []
    engine = WorkflowEngine(workflows, lambda name, args: calls.append((name, args)) or {"delivered": True})

    result = engine.run_named("notify", session_id="abc")

    assert result["ok"] is True
    assert calls == [("message_send", {"target": "session:abc", "content": "hello"})]


def test_runtime_tool_policy_blocks_explicitly_denied_tools(tmp_path: Path):
    workspace = tmp_path / "workspace"
    config_path = tmp_path / "openclaw.json"
    config_path.write_text(
        json.dumps({"workspace": {"root": str(workspace)}, "tools": {"deny": ["sessions_list"]}}),
        encoding="utf-8",
    )
    runtime = AgentRuntime(load_gateway_config(config_path), ai_model=NoopAI())
    session_id = runtime.ensure_default_session()

    result = runtime.execute_tool(session_id, "sessions_list", {})

    assert result.ok is False
    assert "blocked by configured policy" in str(result.output)


def test_workflow_message_step_cannot_bypass_messaging_policy(tmp_path: Path):
    workspace = tmp_path / "workspace"
    config_path = tmp_path / "openclaw.json"
    config_path.write_text(json.dumps({"workspace": {"root": str(workspace)}}), encoding="utf-8")
    runtime = AgentRuntime(load_gateway_config(config_path), ai_model=NoopAI())
    session_id = runtime.ensure_default_session()
    workflow_path = workspace / "workflows" / "notify.yaml"
    workflow_path.parent.mkdir(parents=True, exist_ok=True)
    workflow_path.write_text(
        "name: notify\nsteps:\n  - type: message\n    target: session:" + session_id + "\n    content: blocked\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="blocked by configured policy"):
        runtime.workflows.run_named("notify", session_id=session_id)

    assert runtime.sessions.history(session_id) == []
