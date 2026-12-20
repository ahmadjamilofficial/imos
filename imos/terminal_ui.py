"""IMOS terminal interface: a minimal, focused, Rich-powered agent workspace."""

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
    "imos.orange": "bold #ff6a00",
    "imos.white": "#ffffff",
    "imos.muted": "#8a8a8a",
})def banner(*, email: str = "", model: str = "", session_id: str = "", dashboard: str = "http://127.0.0.1:7070") -> None:
    from imos.brand import TAGLINE

    console.print()
    console.print("[bold #ff6a00] IMOS[/bold #ff6a00] [imos.muted]· Intelligent Machine Operating System[/imos.muted]")
    console.print(f"[imos.muted]{TAGLINE}[/imos.muted]")
    metadata = [v for v in (email, model, f"session {session_id[:8]}" if session_id else "") if v]
    if metadata:
        console.print("[imos.muted]  " + "  ·  ".join(metadata) + "[/imos.muted]")
    console.print()
def assistant(value: str) -> None:
    console.print()
    console.print("[bold #ff6a00]IMOS[/bold #ff6a00]")
    console.print(str(value))
    console.print()

