from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml


class WorkflowEngine:
    MAX_STEPS = 100
    MAX_NESTING_DEPTH = 8
    MAX_FILE_BYTES = 256 * 1024

    def __init__(self, workflows_dir: Path, executor: Callable[[str, Dict[str, Any]], Any]):
        self.workflows_dir = Path(workflows_dir)
        self.executor = executor

    def _confine_path(self, path: Path) -> Path:
        root = self.workflows_dir.resolve()
        resolved = Path(path).resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError("workflow path escapes the configured workflows directory") from exc
        return resolved

    def list_workflows(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not self.workflows_dir.exists():
            return items
        paths = sorted(self.workflows_dir.glob("*.yml")) + sorted(self.workflows_dir.glob("*.yaml"))
        for path in paths:
            try:
                safe_path = self._confine_path(path)
                if not safe_path.is_file():
                    continue
                items.append(self._summary(safe_path))
            except (OSError, ValueError, yaml.YAMLError):
                # Invalid or symlink-escaping workflow files are not discoverable.
                continue
        return items

    def webhook_map(self) -> Dict[str, Dict[str, Any]]:
        mapping: Dict[str, Dict[str, Any]] = {}
        for item in self.list_workflows():
            trigger = item.get("trigger")
            if trigger:
                mapping[str(trigger)] = item
        return mapping

    def run_named(self, name: str, payload: Optional[Dict[str, Any]] = None, session_id: str = "") -> Dict[str, Any]:
        if payload is not None and not isinstance(payload, dict):
            raise ValueError("workflow payload must be a mapping")
        path = self._resolve_workflow_path(name)
        workflow = self._load_yaml(path)
        return self._run_workflow(workflow, payload or {}, session_id=session_id)

    def trigger_webhook(self, webhook_name: str, payload: Dict[str, Any], session_id: str = "") -> Dict[str, Any]:
        if not isinstance(webhook_name, str) or not webhook_name.strip():
            raise ValueError("webhook name is required")
        if not isinstance(payload, dict):
            raise ValueError("webhook payload must be a mapping")
        for item in self.list_workflows():
            if item.get("trigger") == webhook_name:
                return self.run_named(item["name"], payload=payload, session_id=session_id)
        raise KeyError(f"unknown webhook trigger: {webhook_name}")

    def _resolve_workflow_path(self, name: str) -> Path:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("workflow name is required")
        direct = self.workflows_dir / name
        candidates = [direct] if direct.suffix else [
            direct.with_suffix(".yaml"),
            direct.with_suffix(".yml"),
        ]
        for candidate in candidates:
            if candidate.exists():
                safe_path = self._confine_path(candidate)
                if not safe_path.is_file():
                    raise FileNotFoundError(f"workflow not found: {name}")
                return safe_path
        # Resolve existing paths even when their suffix is unusual so an
        # explicit traversal attempt is rejected rather than reported missing.
        if direct.exists():
            self._confine_path(direct)
        raise FileNotFoundError(f"workflow not found: {name}")

    def _summary(self, path: Path) -> Dict[str, Any]:
        workflow = self._load_yaml(path)
        triggers = workflow.get("triggers") or {}
        return {
            "name": str(workflow.get("name") or path.stem),
            "path": str(path),
            "trigger": triggers.get("webhook", "") if isinstance(triggers, dict) else "",
            "step_count": len(workflow.get("steps", []) or []),
        }

    def _load_yaml(self, path: Path) -> Dict[str, Any]:
        safe_path = self._confine_path(path)
        if safe_path.stat().st_size > self.MAX_FILE_BYTES:
            raise ValueError("workflow file exceeds the 256 KiB size limit")
        data = yaml.safe_load(safe_path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ValueError(f"workflow must be a mapping: {safe_path}")
        data.setdefault("name", safe_path.stem)
        data.setdefault("steps", [])
        steps = data["steps"]
        if not isinstance(steps, list):
            raise ValueError("workflow steps must be a list")
        if len(steps) > self.MAX_STEPS:
            raise ValueError(f"workflow exceeds the {self.MAX_STEPS}-step limit")
        triggers = data.get("triggers", {})
        if triggers is not None and not isinstance(triggers, dict):
            raise ValueError("workflow triggers must be a mapping")
        self._validate_steps(steps)
        return data

    def _validate_steps(self, steps: List[Any], counter: Optional[List[int]] = None, depth: int = 0):
        if counter is None:
            counter = [0]
        if depth > self.MAX_NESTING_DEPTH:
            raise ValueError(f"workflow nesting exceeds the {self.MAX_NESTING_DEPTH}-level limit")
        if not isinstance(steps, list):
            raise ValueError("workflow branch steps must be a list")
        for index, step in enumerate(steps, start=1):
            counter[0] += 1
            if counter[0] > self.MAX_STEPS:
                raise ValueError(f"workflow exceeds the {self.MAX_STEPS}-step limit")
            if not isinstance(step, dict):
                raise ValueError(f"workflow step {index} must be a mapping")
            step_type = str(step.get("type", "tool"))
            if step_type == "tool":
                if not str(step.get("tool", "")).strip():
                    raise ValueError(f"workflow step {index} requires a tool name")
                if not isinstance(step.get("args", {}) or {}, dict):
                    raise ValueError(f"workflow step {index} args must be a mapping")
            elif step_type == "message":
                if not isinstance(step.get("target"), str) or not step.get("target", "").strip():
                    raise ValueError(f"workflow step {index} requires a message target")
                if not isinstance(step.get("content"), str):
                    raise ValueError(f"workflow step {index} content must be text")
            elif step_type == "prompt":
                if not isinstance(step.get("content"), str):
                    raise ValueError(f"workflow step {index} prompt content must be text")
            elif step_type == "condition":
                condition = step.get("condition")
                if not isinstance(condition, dict) or not isinstance(condition.get("path"), str) or not condition.get("path", "").strip():
                    raise ValueError(f"workflow condition step {index} requires a condition path")
                operators = [name for name in ("equals", "not_equals", "in", "contains", "exists") if name in condition]
                if len(operators) != 1:
                    raise ValueError(f"workflow condition step {index} requires exactly one supported operator")
                operator = operators[0]
                if operator == "in" and not isinstance(condition[operator], list):
                    raise ValueError(f"workflow condition step {index} 'in' operand must be a list")
                if operator == "exists" and not isinstance(condition[operator], bool):
                    raise ValueError(f"workflow condition step {index} 'exists' operand must be boolean")
                then_steps = step.get("then", [])
                else_steps = step.get("else", [])
                if not isinstance(then_steps, list) or not isinstance(else_steps, list):
                    raise ValueError(f"workflow condition step {index} branches must be lists")
                self._validate_steps(then_steps, counter, depth + 1)
                self._validate_steps(else_steps, counter, depth + 1)
            else:
                raise ValueError(f"unsupported workflow step type: {step_type}")

    def _render(self, value: Any, context: Dict[str, Any]) -> Any:
        if isinstance(value, str):
            try:
                return value.format(**context)
            except (KeyError, IndexError, ValueError, AttributeError):
                return value
        if isinstance(value, list):
            return [self._render(item, context) for item in value]
        if isinstance(value, dict):
            return {key: self._render(item, context) for key, item in value.items()}
        return value

    def _condition_value(self, path: str, context: Dict[str, Any]) -> tuple[bool, Any]:
        current: Any = context
        for part in path.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
                current = current[int(part)]
            else:
                return False, None
        return True, current

    def _evaluate_condition(self, condition: Dict[str, Any], context: Dict[str, Any]) -> bool:
        exists, actual = self._condition_value(str(condition.get("path", "")), context)
        operator = next(name for name in ("equals", "not_equals", "in", "contains", "exists") if name in condition)
        expected = condition[operator]
        if operator == "exists":
            return exists is expected
        if not exists:
            return False
        if operator == "equals":
            return actual == expected
        if operator == "not_equals":
            return actual != expected
        if operator == "in":
            return actual in expected
        if operator == "contains":
            if isinstance(actual, (str, list, tuple, set, dict)):
                return expected in actual
            return False
        return False

    def _run_steps(
        self,
        steps: List[Dict[str, Any]],
        context: Dict[str, Any],
        session_id: str,
        counter: Optional[List[int]] = None,
    ) -> List[Dict[str, Any]]:
        if counter is None:
            counter = [0]
        results: List[Dict[str, Any]] = []
        for step in steps:
            counter[0] += 1
            step_index = counter[0]
            step_name = str(step.get("name", f"step_{step_index}"))
            rendered = self._render(step, context)
            step_type = str(rendered.get("type", "tool"))
            if step_type == "tool":
                tool_name = str(rendered.get("tool", "")).strip()
                args = rendered.get("args", {}) or {}
                result = self.executor(tool_name, args)
            elif step_type == "message":
                # Route messages through the same tool executor as all other
                # side effects so configured tool policies cannot be bypassed.
                result = self.executor(
                    "message_send",
                    {
                        "target": str(rendered.get("target", "")),
                        "content": str(rendered.get("content", "")),
                    },
                )
            elif step_type == "prompt":
                result = {
                    "queued": True,
                    "session_id": rendered.get("session_id") or session_id,
                    "content": rendered.get("content", ""),
                }
            elif step_type == "condition":
                matched = self._evaluate_condition(rendered["condition"], context)
                selected = rendered.get("then", []) if matched else rendered.get("else", [])
                nested = self._run_steps(selected, context, session_id, counter)
                result = {"matched": matched, "steps": nested}
            else:
                raise ValueError(f"unsupported workflow step type: {step_type}")
            context[step_name] = result
            context[f"step_{step_index}"] = result
            results.append({"name": step_name, "type": step_type, "result": result})
        return results

    def _run_workflow(self, workflow: Dict[str, Any], payload: Dict[str, Any], session_id: str = "") -> Dict[str, Any]:
        context: Dict[str, Any] = {
            "payload": payload,
            "session_id": session_id,
            "workflow_name": workflow.get("name", ""),
            "payload_json": json.dumps(payload, ensure_ascii=True),
        }
        results = self._run_steps(workflow.get("steps", []) or [], context, session_id)
        return {"ok": True, "workflow": workflow.get("name", ""), "steps": results}
