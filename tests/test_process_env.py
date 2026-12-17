from __future__ import annotations

import os

import pytest

from imos.process_env import build_child_environment


def test_child_environment_excludes_unrequested_secrets(monkeypatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    env = build_child_environment()
    assert env["PATH"] == "/usr/bin"
    assert "OPENAI_API_KEY" not in env


def test_child_environment_includes_only_explicit_secret_references(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "explicit-secret")
    monkeypatch.setenv("OTHER_SECRET", "unrequested-secret")
    env = build_child_environment({"GITHUB_TOKEN": "GITHUB_TOKEN"})
    assert env["GITHUB_TOKEN"] == "explicit-secret"
    assert "OTHER_SECRET" not in env


def test_child_environment_rejects_literal_secret_values(monkeypatch) -> None:
    with pytest.raises(ValueError, match="environment-variable name"):
        build_child_environment({"TOKEN": "literal-secret-value"})
