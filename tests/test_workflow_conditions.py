from __future__ import annotations

from pathlib import Path

import pytest

from gateway_runtime.workflow_engine import WorkflowEngine


def test_conditional_workflow_executes_only_the_matching_branch(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    (workflows / "branch.yaml").write_text(
        """
name: branch
steps:
  - name: priority_check
    type: condition
    condition:
      path: payload.priority
      equals: critical
    then:
      - name: notify_ops
        type: tool
        tool: notify
        args:
          message: urgent
    else:
      - name: routine
        type: prompt
        content: routine path
""".strip(),
        encoding="utf-8",
    )
    calls = []
    engine = WorkflowEngine(workflows, lambda name, args: calls.append((name, args)) or {"ok": True})

    result = engine.run_named("branch", {"priority": "critical"})

    assert result["ok"] is True
    branch = result["steps"][0]["result"]
    assert branch["matched"] is True
    assert [item["name"] for item in branch["steps"]] == ["notify_ops"]
    assert calls == [("notify", {"message": "urgent"})]


def test_conditional_workflow_supports_safe_membership_and_missing_path_checks(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    (workflows / "membership.yaml").write_text(
        """
name: membership
steps:
  - name: contains_role
    type: condition
    condition:
      path: payload.roles
      contains: admin
    then:
      - type: prompt
        content: admin branch
  - name: missing_field
    type: condition
    condition:
      path: payload.optional
      exists: false
    then:
      - type: prompt
        content: absent branch
""".strip(),
        encoding="utf-8",
    )
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    result = engine.run_named("membership", {"roles": ["reader", "admin"]})

    assert result["steps"][0]["result"]["matched"] is True
    assert result["steps"][1]["result"]["matched"] is True
    assert result["steps"][1]["result"]["steps"][0]["result"]["content"] == "absent branch"


def test_conditional_workflow_does_not_evaluate_executable_expressions(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    (workflows / "no-eval.yaml").write_text(
        """
name: no-eval
steps:
  - type: condition
    condition:
      path: "__import__('os').system('echo unsafe')"
      equals: 0
    then:
      - type: prompt
        content: should not run
""".strip(),
        encoding="utf-8",
    )
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    result = engine.run_named("no-eval", {})

    assert result["steps"][0]["result"]["matched"] is False
    assert result["steps"][0]["result"]["steps"] == []


def test_conditional_workflow_counts_nested_steps_toward_global_limit(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    nested = "      - type: prompt\n        content: nested\n"
    steps = "name: too-many\nsteps:\n  - type: condition\n    condition:\n      path: payload.flag\n      equals: true\n    then:\n" + nested * 100
    (workflows / "too-many.yaml").write_text(steps, encoding="utf-8")
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    with pytest.raises(ValueError, match="100-step limit"):
        engine.run_named("too-many", {"flag": True})


def test_conditional_workflow_rejects_excessive_nesting(tmp_path: Path):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    lines = ["name: deep", "steps:"]
    indent = 2
    for _ in range(10):
        lines.extend([
            " " * indent + "- type: condition",
            " " * (indent + 2) + "condition:",
            " " * (indent + 4) + "path: payload.flag",
            " " * (indent + 4) + "equals: true",
            " " * (indent + 2) + "then:",
        ])
        indent += 4
    lines.extend([
        " " * indent + "- type: prompt",
        " " * (indent + 2) + "content: deep",
    ])
    content = "\n".join(lines)
    (workflows / "deep.yaml").write_text(content, encoding="utf-8")
    engine = WorkflowEngine(workflows, lambda name, args: {"ok": True})

    with pytest.raises(ValueError, match="nesting exceeds"):
        engine.run_named("deep", {"flag": True})
