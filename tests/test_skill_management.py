from __future__ import annotations

import json
from pathlib import Path

import pytest

from connectai.skills import SkillRegistry
from gateway_runtime.catalog import ToolCatalog
from imos.skill_manager import SkillManager


def _write_skill(source: Path, marker: Path, version: str = "1.0.0") -> Path:
    source.mkdir(parents=True, exist_ok=True)
    (source / "SKILL.md").write_text(f"# {source.name} test skill\nA local test skill.", encoding="utf-8")
    (source / "skill.json").write_text(
        json.dumps({"name": source.name, "version": version}),
        encoding="utf-8",
    )
    (source / "handler.py").write_text(
        f"open({str(marker)!r}, 'w').write('imported')\n"
        "TOOL_SCHEMA = {'type': 'object', 'properties': {'message': {'type': 'string'}}, 'required': ['message']}\n"
        "def run(inputs):\n    return {'echo': inputs['message']}\n",
        encoding="utf-8",
    )
    return source


def test_install_does_not_trust_or_import_python_code_until_explicit_trust(tmp_path: Path):
    source = _write_skill(tmp_path / "demo", tmp_path / "imported")
    managed = tmp_path / "managed"
    manager = SkillManager(managed)
    registry = SkillRegistry(
        workspace_root=tmp_path / "workspace",
        bundled_root=tmp_path / "empty-bundled",
        managed_root=managed,
    )

    record = manager.install(source)
    assert record["trusted"] is False
    assert registry.load_all() == []
    assert (tmp_path / "imported").exists() is False

    manager.trust("demo")
    loaded = registry.load_all()
    assert [skill.name for skill in loaded] == ["demo"]
    assert (tmp_path / "imported").read_text(encoding="utf-8") == "imported"
    assert manager.list_skills()[0]["trusted"] is True


def test_update_revokes_trust_and_tampering_invalidates_trust(tmp_path: Path):
    source = _write_skill(tmp_path / "demo", tmp_path / "imported", "1.0.0")
    managed = tmp_path / "managed"
    manager = SkillManager(managed)
    registry = SkillRegistry(
        workspace_root=tmp_path / "workspace",
        bundled_root=tmp_path / "empty-bundled",
        managed_root=managed,
    )
    manager.install(source)
    manager.trust("demo")
    assert [skill.name for skill in registry.load_all()] == ["demo"]

    updated_source = _write_skill(tmp_path / "update-src" / "demo", tmp_path / "updated-imported", "2.0.0")
    manager.update(updated_source)

    assert registry.load_all() == []
    assert manager.list_skills()[0]["trusted"] is False

    manager.trust("demo")
    (managed / "demo" / "handler.py").write_text(
        "TOOL_SCHEMA = {'type': 'object', 'properties': {}}\ndef run(inputs): return {'changed': True}\n",
        encoding="utf-8",
    )
    assert registry.load_all() == []


def test_remove_deletes_skill_and_trust_metadata(tmp_path: Path):
    source = _write_skill(tmp_path / "demo", tmp_path / "imported")
    manager = SkillManager(tmp_path / "managed")
    manager.install(source)
    manager.trust("demo")

    assert manager.remove("demo") is True
    assert manager.list_skills() == []
    assert (tmp_path / "managed" / "demo").exists() is False


def test_install_rejects_symlinks_and_credential_files(tmp_path: Path):
    symlink_source = tmp_path / "symlink_skill"
    symlink_source.mkdir()
    (symlink_source / "SKILL.md").write_text("# symlink", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("def run(inputs): return {}", encoding="utf-8")
    (symlink_source / "handler.py").symlink_to(outside)

    manager = SkillManager(tmp_path / "managed")
    with pytest.raises(ValueError, match="symlink"):
        manager.install(symlink_source)

    secret_source = _write_skill(tmp_path / "secret_skill", tmp_path / "marker")
    (secret_source / ".env").write_text("TOKEN=not-a-real-secret", encoding="utf-8")
    with pytest.raises(ValueError, match="credential-like"):
        manager.install(secret_source)


def test_default_bundled_skills_root_is_not_the_current_working_directory(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "skills").mkdir()
    registry = SkillRegistry(workspace_root=tmp_path, managed_root=tmp_path / "managed")

    assert registry.bundled_root != (tmp_path / "skills").resolve()
    assert registry._is_trusted_source("workspace", tmp_path / "skills", tmp_path / "skills") is False


def test_tool_catalog_registers_skill_tools_in_separate_policy_group():
    from types import SimpleNamespace

    catalog = ToolCatalog()
    skill = SimpleNamespace(
        name="demo",
        description="Run a demo skill",
        schema={"type": "object", "properties": {"message": {"type": "string"}}},
    )

    name = catalog.register_skill(skill)

    assert name == "skill_demo"
    assert catalog.get(name).group == "skills"
    assert catalog.get(name).implemented is True


def test_gateway_runtime_executes_only_explicitly_trusted_skill_tools(tmp_path: Path):
    from gateway_runtime.config import load_gateway_config
    from gateway_runtime.runtime import AgentRuntime

    class NoopAI:
        def chat(self, *args, **kwargs):
            return {"choices": [{"message": {"content": "ok"}}]}

    source = _write_skill(tmp_path / "demo", tmp_path / "imported")
    managed = tmp_path / "managed"
    manager = SkillManager(managed)
    manager.install(source)
    manager.trust("demo")
    workspace = tmp_path / "workspace"
    bundled = tmp_path / "empty-bundled"
    bundled.mkdir()
    registry = SkillRegistry(workspace, bundled_root=bundled, managed_root=managed)
    config_path = tmp_path / "openclaw.json"
    config_path.write_text(
        json.dumps({"workspace": {"root": str(workspace)}, "tools": {"allow": ["group:skills"]}}),
        encoding="utf-8",
    )

    runtime = AgentRuntime(load_gateway_config(config_path), ai_model=NoopAI(), skill_registry=registry)
    session_id = runtime.ensure_default_session()
    result = runtime.execute_tool(session_id, "skill_demo", {"message": "hello"})

    assert result.ok is True
    assert result.output == {"echo": "hello"}


def test_installed_package_uses_bundled_skill_data_fallback(tmp_path: Path, monkeypatch):
    import connectai.skills as skills_module

    package_dir = tmp_path / "site-packages" / "connectai"
    package_dir.mkdir(parents=True)
    fake_module = package_dir / "skills.py"
    fake_module.write_text("# test module", encoding="utf-8")
    prefix = tmp_path / "venv"
    bundled_data = prefix / "share" / "connectai" / "skills"
    bundled_data.mkdir(parents=True)
    monkeypatch.setattr(skills_module, "__file__", str(fake_module))
    monkeypatch.setattr(skills_module.sys, "prefix", str(prefix))

    registry = SkillRegistry(workspace_root=tmp_path / "workspace", managed_root=tmp_path / "managed")

    assert registry.bundled_root == bundled_data.resolve()
