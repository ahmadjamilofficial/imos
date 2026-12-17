from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml


class WorkflowEngine:
    MAX_STEPS = 100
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
        for index, step in enumerate(steps, start=1):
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
            else:
                raise ValueError(f"unsupported workflow step type: {step_type}")
        return data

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

    def _run_workflow(self, workflow: Dict[str, Any], payload: Dict[str, Any], session_id: str = "") -> Dict[str, Any]:
        results: List[Dict[str, Any]] = []
        context: Dict[str, Any] = {
            "payload": payload,
            "session_id": session_id,
            "workflow_name": workflow.get("name", ""),
            "payload_json": json.dumps(payload, ensure_ascii=True),
        }
        for index, step in enumerate(workflow.get("steps", []) or [], start=1):
            step_name = str(step.get("name", f"step_{index}"))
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
            else:
                # _load_yaml validates this, but retain a defensive runtime guard.
                raise ValueError(f"unsupported workflow step type: {step_type}")
            context[step_name] = result
            context[f"step_{index}"] = result
            results.append({"name": step_name, "type": step_type, "result": result})
        return {"ok": True, "workflow": workflow.get("name", ""), "steps": results}
