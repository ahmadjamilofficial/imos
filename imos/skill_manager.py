from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from connectai.skills import directory_digest


MANAGED_SKILLS_ROOT = Path.home() / ".connectai" / "skills"
REGISTRY_FILE = MANAGED_SKILLS_ROOT / ".registry.json"
TRUST_FILE = MANAGED_SKILLS_ROOT / ".trusted.json"
MAX_FILES = 200
MAX_TOTAL_BYTES = 10 * 1024 * 1024
MAX_SKILL_MD_BYTES = 200 * 1024
MAX_HANDLER_BYTES = 500 * 1024
SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,57}$")


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    try:
        if path.is_symlink():
            return default.copy()
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else default.copy()
    except (OSError, ValueError, TypeError):
        return default.copy()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError(f"refusing to write through a symlink: {path}")
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


class SkillManager:
    """Install local skills without trusting or executing them automatically."""

    def __init__(self, managed_root: Path | None = None):
        configured_root = managed_root or os.environ.get("IMOS_SKILLS_DIR") or MANAGED_SKILLS_ROOT
        self.managed_root = Path(configured_root).expanduser().resolve()
        self.registry_file = self.managed_root / ".registry.json"
        self.trust_file = self.managed_root / ".trusted.json"

    def _validate_name(self, name: str) -> str:
        value = str(name or "").strip().lower()
        if not SKILL_NAME_RE.fullmatch(value):
            raise ValueError("skill name must use 1-58 lowercase letters, numbers, underscores, or hyphens")
        return value

    def _validate_source(self, source_path: str | Path) -> tuple[Path, str, dict[str, Any]]:
        raw = Path(source_path).expanduser()
        if raw.is_symlink():
            raise ValueError("skill source directory must not be a symlink")
        source = raw.resolve(strict=True)
        if not source.is_dir():
            raise ValueError("skill source must be a directory")
        name = self._validate_name(source.name)
        skill_md = source / "SKILL.md"
        handler = source / "handler.py"
        if skill_md.is_symlink() or handler.is_symlink():
            raise ValueError("SKILL.md and handler.py must not be symlinks")
        if not skill_md.is_file() or not handler.is_file():
            raise ValueError("skill source must contain SKILL.md and handler.py")
        if skill_md.stat().st_size > MAX_SKILL_MD_BYTES:
            raise ValueError("SKILL.md exceeds the 200 KiB limit")
        if not skill_md.read_text(encoding="utf-8").strip():
            raise ValueError("SKILL.md must contain a non-empty description")
        if handler.stat().st_size > MAX_HANDLER_BYTES:
            raise ValueError("handler.py exceeds the 500 KiB limit")
        ast.parse(handler.read_text(encoding="utf-8"), filename=str(handler))

        manifest: dict[str, Any] = {}
        manifest_path = source / "skill.json"
        if manifest_path.is_symlink():
            raise ValueError("skill.json must not be a symlink")
        if manifest_path.exists():
            if manifest_path.stat().st_size > 64 * 1024:
                raise ValueError("skill.json exceeds the 64 KiB limit")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("skill.json must contain a JSON object")
            manifest_name = str(manifest.get("name") or name).lower()
            if manifest_name != name:
                raise ValueError("skill.json name must match the source directory name")
            version = manifest.get("version", "0.0.0")
            if not isinstance(version, str) or not version.strip() or len(version) > 64:
                raise ValueError("skill.json version must be a non-empty string of at most 64 characters")
        else:
            manifest = {"name": name, "version": "0.0.0"}

        file_count = 0
        total_bytes = 0
        for item in source.rglob("*"):
            if item.is_symlink():
                raise ValueError(f"skill source contains a symlink: {item.relative_to(source)}")
            if not item.is_file():
                continue
            relative = item.relative_to(source)
            if any(part in {".git", "__pycache__"} for part in relative.parts):
                continue
            if item.name.lower() in {".env", ".env.local", "id_rsa", "id_ed25519"} or item.suffix.lower() in {".pem", ".p12", ".pfx", ".key"}:
                raise ValueError(f"skill source contains a credential-like file: {relative}")
            file_count += 1
            total_bytes += item.stat().st_size
            if file_count > MAX_FILES:
                raise ValueError(f"skill exceeds the {MAX_FILES}-file limit")
            if total_bytes > MAX_TOTAL_BYTES:
                raise ValueError(f"skill exceeds the {MAX_TOTAL_BYTES // (1024 * 1024)} MiB size limit")
        return source, name, manifest

    def _registry(self) -> dict[str, Any]:
        payload = _read_json(self.registry_file, {"version": 1, "skills": {}})
        if not isinstance(payload.get("skills"), dict):
            payload["skills"] = {}
        payload["version"] = 1
        return payload

    def _trust(self) -> dict[str, str]:
        payload = _read_json(self.trust_file, {"version": 1, "trusted": {}})
        trusted = payload.get("trusted", {})
        return trusted if isinstance(trusted, dict) else {}

    def _save_registry(self, payload: dict[str, Any]) -> None:
        _write_json(self.registry_file, payload)

    def _save_trust(self, trusted: dict[str, str]) -> None:
        _write_json(self.trust_file, {"version": 1, "trusted": trusted})

    def _target(self, name: str) -> Path:
        safe_name = self._validate_name(name)
        target = self.managed_root / safe_name
        if target.is_symlink():
            raise ValueError("refusing to operate on a symlinked managed skill")
        if target.parent.resolve() != self.managed_root:
            raise ValueError("skill path escapes the managed skills directory")
        return target

    def _copy_skill(self, source: Path, target: Path) -> None:
        temporary = self.managed_root / f".{target.name}.install-{uuid.uuid4().hex}"
        try:
            shutil.copytree(
                source,
                temporary,
                ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"),
                symlinks=False,
            )
        except Exception:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        if target.exists():
            backup = self.managed_root / f".{target.name}.backup-{uuid.uuid4().hex}"
            target.rename(backup)
            try:
                temporary.rename(target)
            except Exception:
                backup.rename(target)
                raise
            shutil.rmtree(backup, ignore_errors=True)
        else:
            temporary.rename(target)

    def install(self, source_path: str | Path) -> dict[str, Any]:
        source, name, manifest = self._validate_source(source_path)
        self.managed_root.mkdir(parents=True, exist_ok=True)
        target = self._target(name)
        if target.exists():
            raise FileExistsError(f"skill already installed: {name}; use 'imos skill update'")
        self._copy_skill(source, target)
        digest = directory_digest(target)
        record = {
            "name": name,
            "version": str(manifest.get("version", "0.0.0")),
            "description": (target / "SKILL.md").read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip(),
            "sha256": digest,
            "source": str(source),
            "installed_at": datetime.now(timezone.utc).isoformat(),
            "trusted": False,
        }
        registry = self._registry()
        registry["skills"][name] = record
        self._save_registry(registry)
        return record

    def update(self, source_path: str | Path) -> dict[str, Any]:
        source, name, manifest = self._validate_source(source_path)
        self.managed_root.mkdir(parents=True, exist_ok=True)
        target = self._target(name)
        if not target.is_dir():
            raise FileNotFoundError(f"skill is not installed: {name}")
        self._copy_skill(source, target)
        digest = directory_digest(target)
        registry = self._registry()
        previous = registry["skills"].get(name, {})
        record = {
            "name": name,
            "version": str(manifest.get("version", "0.0.0")),
            "description": (target / "SKILL.md").read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip(),
            "sha256": digest,
            "source": str(source),
            "installed_at": previous.get("installed_at", datetime.now(timezone.utc).isoformat()),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "trusted": False,
        }
        registry["skills"][name] = record
        self._save_registry(registry)
        trusted = self._trust()
        trusted.pop(name, None)
        self._save_trust(trusted)
        return record

    def trust(self, name: str) -> dict[str, Any]:
        safe_name = self._validate_name(name)
        target = self._target(safe_name)
        if not target.is_dir():
            raise FileNotFoundError(f"skill is not installed: {safe_name}")
        digest = directory_digest(target)
        trusted = self._trust()
        trusted[safe_name] = digest
        self._save_trust(trusted)
        registry = self._registry()
        record = registry["skills"].setdefault(safe_name, {"name": safe_name})
        record["sha256"] = digest
        record["trusted"] = True
        record["trusted_at"] = datetime.now(timezone.utc).isoformat()
        self._save_registry(registry)
        return record

    def untrust(self, name: str) -> bool:
        safe_name = self._validate_name(name)
        trusted = self._trust()
        existed = safe_name in trusted
        trusted.pop(safe_name, None)
        self._save_trust(trusted)
        registry = self._registry()
        if safe_name in registry["skills"]:
            registry["skills"][safe_name]["trusted"] = False
            self._save_registry(registry)
        return existed

    def remove(self, name: str) -> bool:
        safe_name = self._validate_name(name)
        target = self._target(safe_name)
        if not target.exists():
            return False
        if target.is_symlink():
            raise ValueError("refusing to remove a symlinked skill directory")
        shutil.rmtree(target)
        registry = self._registry()
        registry["skills"].pop(safe_name, None)
        self._save_registry(registry)
        trusted = self._trust()
        trusted.pop(safe_name, None)
        self._save_trust(trusted)
        return True

    def list_skills(self) -> list[dict[str, Any]]:
        registry = self._registry()
        trusted = self._trust()
        rows = []
        for name, record in sorted(registry["skills"].items()):
            if not isinstance(record, dict):
                continue
            try:
                target = self._target(name)
                digest_matches = target.is_dir() and trusted.get(name) == directory_digest(target)
            except (OSError, ValueError):
                digest_matches = False
            rows.append({**record, "trusted": bool(digest_matches)})
        return rows
