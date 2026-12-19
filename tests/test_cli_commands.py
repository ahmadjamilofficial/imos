from __future__ import annotations

import click
from click.testing import CliRunner

from imos.cli import cli


def _assert_command_help(runner: CliRunner, path: list[str], command: click.Command) -> None:
    result = runner.invoke(cli, [*path, "--help"])
    assert result.exit_code == 0, (
        f"Help failed for {' '.join(path)}: exit={result.exit_code}\n"
        f"output:\n{result.output}\nexception: {result.exception!r}"
    )
    assert "Usage:" in result.output

    if isinstance(command, click.Group):
        for child_name, child_command in command.commands.items():
            _assert_command_help(runner, [*path, child_name], child_command)


def test_every_registered_cli_command_and_subcommand_has_working_help() -> None:
    runner = CliRunner()
    root_help = runner.invoke(cli, ["--help"])

    assert root_help.exit_code == 0, (
        f"Root CLI help failed: {root_help.output}\n{root_help.exception!r}"
    )
    assert "Usage:" in root_help.output
    assert cli.commands

    for command_name, command in cli.commands.items():
        _assert_command_help(runner, [command_name], command)


def test_cli_help_is_available_through_all_public_entrypoint_names() -> None:
    # These are the console-script aliases declared by setup.py.
    runner = CliRunner()
    for executable_name in ("imos", "connect", "connectai"):
        result = runner.invoke(cli, ["--help"], prog_name=executable_name)
        assert result.exit_code == 0, (
            f"{executable_name} --help failed: {result.output}\n"
            f"{result.exception!r}"
        )
