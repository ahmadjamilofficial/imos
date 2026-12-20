"""IMOS terminal interface: a minimal, focused agent workspace."""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from typing import Iterator

import click
from rich.console import Console
from rich.syntax import Syntax
from rich.text import Text
from rich.theme import Theme

THEME = Theme({
    "imos.orange": "bold #ff6a00",
    "imos.white": "white",
    "imos.muted": "dim white",
})
console = Console(theme=THEME, highlight=False, soft_wrap=True)


def supports_color() -> bool:
    return console.is_terminal and not os.getenv("NO_COLOR")


def _pixel_word(word: str) -> list[Text]:
    """Render the IMOS wordmark as chunky terminal pixel art."""
    glyphs = {
        "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
        "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
        "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
        "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    }
    rows = ["" for _ in range(7)]
    for index, character in enumerate(word.upper()):
        pattern = glyphs[character]
        for row, bits in enumerate(pattern):
            rows[row] += bits + ("0" if index < len(word) - 1 else "")
    height, width = 8, len(rows[0]) + 1
    main = {(y, x) for y, line in enumerate(rows) for x, bit in enumerate(line) if bit == "1"}
    shadow = {(y + 1, x + 1) for y, x in main}
    rendered: list[Text] = []
    for y in range(height):
        line = Text()
        for x in range(width):
            if (y, x) in main:
                line.append("█", style="bold #ff6a00")
            elif (y, x) in shadow:
                line.append("▓", style="#71351f")
            else:
                line.append(" ")
        rendered.append(line.rstrip())
    return rendered


def banner(*, email: str = "", model: str = "", session_id: str = "", dashboard: str = "http://127.0.0.1:7070") -> None:
    from imos.brand import TAGLINE

    console.print()
    console.print("[imos.muted]╭─  WELCOME TO IMOS  ─╮[/imos.muted]")
    for line in _pixel_word("IMOS"):
        console.print(line)
    console.print()
    console.print(f"[imos.white]{TAGLINE}[/imos.white]")
    metadata = [value for value in (email, model, f"session {session_id[:8]}" if session_id else "") if value]
    if metadata:
        console.print("[imos.muted]" + "  ·  ".join(metadata) + "[/imos.muted]")
    console.print(f"[imos.muted]{dashboard}[/imos.muted]")
    console.print()


def read_user_input() -> str:
    return click.prompt(Text("›", style="bold #ff6a00"), prompt_suffix=" ", type=str).strip()


def user_echo(value: str) -> None:
    console.print(f"[imos.muted]›[/imos.muted]  {value}")


def assistant(value: str) -> None:
    console.print()
    console.print("[bold #ff6a00]IMOS[/bold #ff6a00]")
    console.print(str(value))
    console.print()


def tool_start(name: str, detail: str = "") -> None:
    suffix = f" [imos.muted]({detail})[/imos.muted]" if detail else ""
    console.print(f"[imos.orange]●[/imos.orange] [imos.white]{name}[/imos.white]{suffix}")


def tool_result(value: str, *, ok: bool = True) -> None:
    for line in _truncate_block(value, 12):
        console.print(f"  [imos.muted]↳[/imos.muted] {line}")


def tool_end(*, ok: bool = True) -> None:
    console.print("[imos.orange]✓ complete[/imos.orange]" if ok else "[imos.orange]✕ failed[/imos.orange]")


def status(value: str) -> None:
    console.print(f"[imos.muted]  {value}[/imos.muted]")


def error(value: str) -> None:
    console.print(f"[imos.orange]  {value}[/imos.orange]")


def thinking(value: str, *, verbose: bool = False) -> None:
    if verbose:
        console.print(f"[imos.muted]  ◈ {value}[/imos.muted]")


@contextmanager
def loader(message: str, *, success: str | None = None) -> Iterator[None]:
    with console.status(f"[imos.white]{message}[/imos.white]", spinner="dots", spinner_style="white"):
        yield
    if success:
        console.print(f"[imos.orange]✓ {success}[/imos.orange]")


def styled_echo(message: object = "", *, err: bool = False, nl: bool = True, **_: object) -> None:
    target = Console(file=sys.stderr if err else sys.stdout, theme=THEME, highlight=False, soft_wrap=True)
    value = "" if message is None else str(message)
    stripped = value.strip()
    if stripped.startswith(("{", "[")):
        try:
            parsed = json.loads(stripped)
        except (ValueError, TypeError):
            parsed = None
        if parsed is not None:
            target.print(Syntax(json.dumps(parsed, indent=2, ensure_ascii=False), "json", theme="ansi_dark", word_wrap=True), end="\n" if nl else "")
            return
    for line in value.splitlines() or [""]:
        if line.startswith(("Error:", "Usage:")):
            target.print(f"[imos.orange]{line}[/imos.orange]", end="\n" if nl else "")
        else:
            target.print(Text(line, style="imos.white"), end="\n" if nl else "")


def install_click_theme() -> None:
    if getattr(click.echo, "_imos_styled", False):
        return
    styled_echo._imos_styled = True  # type: ignore[attr-defined]
    click.echo = styled_echo  # type: ignore[assignment]


def _truncate_block(value: str, max_lines: int) -> list[str]:
    lines = str(value).splitlines() or [str(value)]
    return lines if len(lines) <= max_lines else lines[: max_lines - 1] + ["…"]
