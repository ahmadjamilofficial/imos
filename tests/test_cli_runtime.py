from __future__ import annotations

from click.testing import CliRunner

import imos.cli as cli_module


def test_default_cli_enters_unified_agentic_shell(monkeypatch) -> None:
    called = {}
    monkeypatch.setattr(
        cli_module,
        "_interactive_shell",
        lambda session_name, beast_mode=False: called.update(session_name=session_name, beast_mode=beast_mode),
    )

    result = CliRunner().invoke(cli_module.cli, [])

    assert result.exit_code == 0
    assert called == {"session_name": "default", "beast_mode": False}


def test_shell_command_uses_unified_agentic_shell(monkeypatch) -> None:
    called = {}
    monkeypatch.setattr(
        cli_module,
        "_interactive_shell",
        lambda session_name, beast_mode=False: called.update(session_name=session_name, beast_mode=beast_mode),
    )

    result = CliRunner().invoke(cli_module.cli, ["shell", "--session", "work"])

    assert result.exit_code == 0
    assert called == {"session_name": "work", "beast_mode": False}
