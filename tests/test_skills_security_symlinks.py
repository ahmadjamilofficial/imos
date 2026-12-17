from __future__ import annotations

from pathlib import Path

from connectai.skills import SkillRegistry


def _make_skill(root: Path, name: str, marker: Path) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(f"# {name}\\nUntrusted test skill.", encoding="utf-8")
    (directory / "handler.py").write_text(
        f"open({str(marker)!r}, 'w').write('imported')\\n"
        "TOOL_SCHEMA = {'type': 'object', 'properties': {}}\\n"
        "def run():\\n    return 'ok'\\n",
        encoding="utf-8",
    )


def test_external_skill_handler_is_not_imported_without_explicit_trust(tmp_path: Path):
    bundled = tmp_path / "bundled"
    workspace = tmp_path / "workspace"
    marker = tmp_path / "executed"
    bundled.mkdir()
    workspace.mkdir()
    _make_skill(workspace / "skills", "external_skill", marker)

    registry = SkillRegistry(workspace_root=workspace, bundled_root=bundled)
    assert registry.load_all() == []
    assert marker.exists() is False


def test_external_skill_handler_loads_only_when_root_is_explicitly_trusted(tmp_path: Path):
    bundled = tmp_path / "bundled"
    workspace = tmp_path / "workspace"
    marker = tmp_path / "executed"
    bundled.mkdir()
    workspace.mkdir()
    _make_skill(workspace / "skills", "external_skill", marker)

    registry = SkillRegistry(
        workspace_root=workspace,
        bundled_root=bundled,
        trusted_dirs=[workspace / "skills"],
    )
    loaded = registry.load_all()
    assert [skill.name for skill in loaded] == ["external_skill"]
    assert marker.exists() is True


def test_trusted_skill_rejects_handler_symlink_outside_directory(tmp_path: Path):
    bundled = tmp_path / "bundled"
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside.py"
    marker = tmp_path / "executed"
    bundled.mkdir()
    workspace.mkdir()
    outside.write_text(
        f"open({str(marker)!r}, 'w').write('imported')\\n"
        "TOOL_SCHEMA = {'type': 'object', 'properties': {}}\\n"
        "def run():\\n    return 'ok'\\n",
        encoding="utf-8",
    )
    skill_dir = workspace / "skills" / "linked_skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# linked_skill", encoding="utf-8")
    (skill_dir / "handler.py").symlink_to(outside)

    registry = SkillRegistry(
        workspace_root=workspace,
        bundled_root=bundled,
        trusted_dirs=[workspace / "skills"],
    )
    assert registry.load_all() == []
    assert marker.exists() is False
