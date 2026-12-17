from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List


def directory_digest(directory: Path) -> str:
    root = Path(directory).resolve()
    digest = hashlib.sha256()
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise ValueError(f"skill directory contains a symlink: {item}")
        if not item.is_file():
            continue
        relative_path = item.relative_to(root)
        if any(part in {".git", "__pycache__"} for part in relative_path.parts) or item.suffix in {".pyc", ".pyo"}:
            continue
        relative = relative_path.as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\\0")
        digest.update(item.read_bytes())
    return digest.hexdigest()


@dataclass
class LoadedSkill:
    name: str
    description: str
    schema: Dict[str, Any]
    handler: Any
    directory: Path
    source: str

    def to_tool_definition(self) -> Dict[str, Any]:
        return {
            "name": f"skill_{self.name}",
            "description": self.description,
            "input_schema": self.schema,
        }


class SkillRegistry:
    def __init__(
        self,
        workspace_root: Path,
        bundled_root: Path | None = None,
        extra_dirs: Iterable[Path] | None = None,
        trusted_dirs: Iterable[Path] | None = None,
        managed_root: Path | None = None,
    ):
        self.workspace_root = Path(workspace_root).resolve()
        # Never infer trust from the process working directory. Bundled code
        # must live beside the installed IMOS package or be passed explicitly.
        package_skills = Path(__file__).resolve().parents[1] / "skills"
        if not package_skills.is_dir():
            package_skills = Path(sys.prefix) / "share" / "connectai" / "skills"
        self.bundled_root = Path(bundled_root).resolve() if bundled_root else package_skills.resolve()
        self.extra_dirs = [Path(item).resolve() for item in (extra_dirs or [])]
        configured_managed_root = managed_root or os.environ.get("IMOS_SKILLS_DIR")
        self.managed_root = Path(configured_managed_root).expanduser().resolve() if configured_managed_root else (Path.home() / ".connectai" / "skills")
        self.trusted_file = self.managed_root / ".trusted.json"
        self._explicit_trusted_dirs = [Path(item).resolve() for item in (trusted_dirs or [])]
        self.trusted_dirs = list(self._explicit_trusted_dirs)
        self.load_errors: List[Dict[str, str]] = []
        self._load_persisted_trust()

    def _load_persisted_trust(self) -> None:
        try:
            if self.trusted_file.is_symlink():
                return
            payload = json.loads(self.trusted_file.read_text(encoding="utf-8"))
            trusted = payload.get("trusted", {}) if isinstance(payload, dict) else {}
        except (OSError, ValueError, TypeError):
            trusted = {}
        if not isinstance(trusted, dict):
            return
        for name, expected_digest in trusted.items():
            if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,57}", name):
                continue
            candidate = self.managed_root / name
            if candidate.is_symlink() or not candidate.is_dir():
                continue
            if not self._is_within(candidate, self.managed_root):
                continue
            try:
                if directory_digest(candidate) == str(expected_digest):
                    self.trusted_dirs.append(candidate.resolve())
            except (OSError, ValueError):
                continue

    @staticmethod
    def _is_within(path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False

    def _is_trusted_source(self, source: str, root: Path, skill_dir: Path) -> bool:
        if source == "bundled" and root.resolve() == self.bundled_root.resolve():
            return True
        return any(self._is_within(skill_dir, trusted) for trusted in self.trusted_dirs)

    def search_roots(self) -> List[tuple[str, Path]]:
        home = Path.home()
        return [
            *[("extra", path) for path in self.extra_dirs],
            ("bundled", self.bundled_root),
            ("managed", self.managed_root),
            ("personal_agents", home / ".agents" / "skills"),
            ("project_agents", self.workspace_root / ".agents" / "skills"),
            ("workspace", self.workspace_root / "skills"),
        ]

    def _load_handler_module(self, name: str, handler_path: Path):
        digest = directory_digest(handler_path.parent)[:16]
        module_name = f"connectai_skill_{name}_{digest}"
        existing = sys.modules.get(module_name)
        if existing is not None:
            return existing
        spec = importlib.util.spec_from_file_location(module_name, handler_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Unable to load skill handler: {handler_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(module_name, None)
            raise
        return module

    def _load_skill(self, source: str, directory: Path) -> LoadedSkill | None:
        skill_md = directory / "SKILL.md"
        handler_py = directory / "handler.py"
        if not skill_md.is_file() or not handler_py.is_file():
            return None
        if not self._is_within(skill_md, directory) or not self._is_within(handler_py, directory):
            return None
        module = self._load_handler_module(directory.name, handler_py)
        description_text = skill_md.read_text(encoding="utf-8").strip()
        schema = getattr(module, "TOOL_SCHEMA", {"type": "object", "properties": {}})
        handler = getattr(module, "run", None)
        if not isinstance(schema, dict) or not callable(handler):
            return None
        return LoadedSkill(
            name=directory.name,
            description=description_text.splitlines()[0].lstrip("# ").strip() or directory.name,
            schema=schema,
            handler=handler,
            directory=directory,
            source=source,
        )

    def load_all(self) -> List[LoadedSkill]:
        loaded: Dict[str, LoadedSkill] = {}
        self.trusted_dirs = list(self._explicit_trusted_dirs)
        self._load_persisted_trust()
        self.load_errors = []
        for source, root in self.search_roots():
            if not root.exists() or not root.is_dir():
                continue
            for directory in sorted(root.iterdir()):
                if not self._is_within(directory, root) or not directory.is_dir():
                    continue
                if not self._is_trusted_source(source, root, directory):
                    continue
                try:
                    skill = self._load_skill(source, directory)
                except Exception as exc:
                    self.load_errors.append({"skill": directory.name, "error": str(exc)})
                    continue
                if skill is not None:
                    loaded[skill.name] = skill
        return sorted(loaded.values(), key=lambda item: item.name)
