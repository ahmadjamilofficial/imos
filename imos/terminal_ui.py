"""IMOS terminal presentation: a distinctive, animated, Rich-powered operator console."""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from typing import Iterator

import click
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text
from rich.theme import Theme

THEME = Theme({
    "imos.orange": "bold #ff875f", "imos.peach": "#ffb18d",
    "imos.green": "bold #8bd5a1", "imos.red": "bold #ff6b6b",
    "imos.muted": "#85838a", "imos.white": "#f4eee9", "imos.cyan": "#83d7df",
})
console = Console(theme=THEME, highlight=False, soft_wrap=True)


def supports_color() -> bool:
    return console.is_terminal and not os.getenv("NO_COLOR")


def banner(*, email: str = "", model: str = "", session_id: str = "", dashboard: str = "http://127.0.0.1:7070") -> None:
    from imos.brand import TAGLINE
    logo = Text()
    art = [
        "██╗███╗   ███╗ ██████╗ ███████╗",
        "██║████╗ ████║██╔═══██╗██╔════╝",
        "██║██╔████╔██║██║   ██║███████╗",
        "██║██║╚██╔╝██║██║   ██║╚════██║",
        "██║██║ ╚═╝ ██║╚██████╔╝███████║",
        "╚═╝╚═╝     ╚═╝ ╚═════╝ ╚══════╝",
    ]
    for line in art:
        console.print(f"[bold #ff875f]{line}[/bold #ff875f]")
    logo.append("INTELLIGENT MACHINE OPERATING SYSTEM", style="bold #f4eee9")
    console.print(Panel(logo, border_style="#d97757", padding=(0, 2), expand=False))
    console.print(f"[imos.muted]{TAGLINE}[/imos.muted]")
    metadata = [v for v in (email, model, f"session {session_id[:8]}" if session_id else "", f"dashboard {dashboard}") if v]
    if metadata:
        console.print("  [imos.cyan]" + "  ·  ".join(metadata) + "[/imos.cyan]")
    console.print("[imos.muted]A focused workspace for models, tools, code and connected systems.[/imos.muted]")
    console.print()


def read_user_input() -> str:
    return click.prompt(Text("›", style="bold #ff875f"), prompt_suffix=" ", type=str).strip()


def user_echo(value: str) -> None:
    console.print(f"[imos.muted]YOU[/imos.muted]  {value}")


def assistant(value: str) -> None:
    console.print(Panel(str(value), title="[bold #ff875f]IMOS[/bold #ff875f]", title_align="left", border_style="#a85e48", padding=(1, 2)))
    console.print()


def tool_start(name: str, detail: str = "") -> None:
    suffix = f" [imos.muted]({detail})[/imos.muted]" if detail else ""
    console.print(f"[imos.orange]●[/imos.orange] [imos.white]{name}[/imos.white]{suffix}")


def tool_result(value: str, *, ok: bool = True) -> None:
    style = "imos.green" if ok else "imos.red"
    for line in _truncate_block(value, 12):
        console.print(f"  [imos.muted]↳[/imos.muted] [{style}]{line}[/{style}]")


def tool_end(*, ok: bool = True) -> None:
    console.print("[imos.green]✓ complete[/imos.green]" if ok else "[imos.red]✕ failed[/imos.red]")


def status(value: str) -> None:
    console.print(f"[imos.muted]  {value}[/imos.muted]")


def error(value: str) -> None:
    console.print(f"[imos.red]  {value}[/imos.red]")


def thinking(value: str, *, verbose: bool = False) -> None:
    if verbose:
        console.print(f"[imos.muted]  ◈ {value}[/imos.muted]")


@contextmanager
def loader(message: str, *, success: str | None = None) -> Iterator[None]:
    with console.status(f"[imos.orange]{message}[/imos.orange]", spinner="dots", spinner_style="imos.orange"):
        yield
    if success:
        console.print(f"[imos.green]✓ {success}[/imos.green]")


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
            target.print(Syntax(json.dumps(parsed, indent=2, ensure_ascii=False), "json", theme="monokai", word_wrap=True), end="\n" if nl else "")
            return
    for line in value.splitlines() or [""]:
        if line.startswith(("Error:", "Usage:")):
            target.print(f"[imos.orange]{line}[/imos.orange]", end="\n" if nl else "")
        elif line.startswith(("Added ", "Removed ", "Started ", "Stopped ", "Default model set")):
            target.print(f"[imos.green]✓ {line}[/imos.green]", end="\n" if nl else "")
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
