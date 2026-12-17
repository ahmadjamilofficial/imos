from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from imos.config import IMOS_HOME


class IMOSContextManager:
    def __init__(self) -> None:
        self.path = IMOS_HOME / "context.json"
        if not self.path.parent.exists():
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            except PermissionError:
                self.path = Path.cwd() / ".imos" / "context.json"
                self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"history": [], "project_context": {}, "memories": {}, "current_ide": "", "open_repo": ""}

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        except PermissionError:
            self.path = Path.cwd() / ".imos" / "context.json"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    def add_entry(self, prompt: str, results: list[dict[str, Any]], context: dict[str, Any] | None = None) -> None:
        self.state.setdefault("history", []).append({"prompt": prompt, "results": results, "context": context or {}})
        self.state["history"] = self.state["history"][-100:]
        self.save()

    def set_project_context(self, **kwargs) -> None:
        self.state.setdefault("project_context", {}).update(kwargs)
        self.save()

    def list_memories(self) -> list[dict[str, Any]]:
        memories = self.state.get("memories", {})
        if not isinstance(memories, dict):
            return []
        return [
            {"key": key, **(value if isinstance(value, dict) else {"value": str(value)})}
            for key, value in sorted(memories.items())
        ]

    def get_memory(self, key: str) -> dict[str, Any] | None:
        value = self.state.get("memories", {}).get(key)
        if value is None:
            return None
        return dict(value) if isinstance(value, dict) else {"value": str(value)}

    def set_memory(self, key: str, value: str) -> dict[str, Any]:
        normalized = " ".join(str(key).strip().split())
        content = str(value).strip()
        if not normalized or not content:
            raise ValueError("Memory key and value are required.")
        if len(normalized) > 120 or len(content) > 4000:
            raise ValueError("Memory key or value exceeds the allowed length.")
        sensitive_key = re.search(r"(?i)(password|api[_-]?key|secret|credential|access[_-]?token|private[_-]?key)", normalized)
        sensitive_value = re.search(r"(?i)(bearer\s+[a-z0-9._-]{12,}|sk-[a-z0-9_-]{20,}|gh[pousr]_[a-z0-9]{20,}|xox[baprs]-[a-z0-9-]{15,}|api[_-]?key\s*[:=]|password\s*[:=]|secret\s*[:=]|token\s*[:=])", content)
        if sensitive_key or sensitive_value:
            raise ValueError("Credentials and authentication secrets must not be stored as memories.")
        item = {"value": content, "updated_at": datetime.now(timezone.utc).isoformat()}
        self.state.setdefault("memories", {})[normalized] = item
        self.save()
        return {"key": normalized, **item}

    def delete_memory(self, key: str) -> bool:
        memories = self.state.setdefault("memories", {})
        if key not in memories:
            return False
        del memories[key]
        self.save()
        return True

    def retrieve_memories(self, prompt: str, limit: int = 8) -> list[dict[str, Any]]:
        words = set(re.findall(r"[a-z0-9]{3,}", str(prompt).lower()))
        stop_words = {"the", "and", "for", "with", "from", "this", "that", "please", "could", "would", "make", "help"}
        words -= stop_words
        scored = []
        for item in self.list_memories():
            text = f"{item.get('key', '')} {item.get('value', '')}".lower()
            terms = set(re.findall(r"[a-z0-9]{3,}", text)) - stop_words
            score = len(words & terms)
            if score:
                scored.append((score, item))
        scored.sort(key=lambda pair: (-pair[0], pair[1].get("key", "")))
        return [item for _, item in scored[:max(1, min(limit, 20))]]

    def recent_history(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.state.get("history", [])[-limit:]
