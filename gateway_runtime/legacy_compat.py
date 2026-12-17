"""Compatibility shims for the retired CONNECT gateway runtime.

The supported IMOS CLI uses imos.session_runtime and imos.orchestrator.
These shims keep legacy gateway tests/imports isolated without pretending that
the removed CONNECT AI classes are still available.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class LegacyRoute:
    mode: str = "chat"
    tool_name: str = ""
    tool_args: dict[str, Any] | None = None


class AIModel:
    SYSTEM_PROMPT = "You are a helpful assistant. Be accurate and honest."

    def __init__(self) -> None:
        raise RuntimeError(
            "The legacy CONNECT AIModel was removed. Configure and inject an AI "
            "client, or use the supported IMOS runtime."
        )


class RequestRouter:
    def route(self, user_text: str, ai_model: Any, history: list[dict[str, Any]]) -> LegacyRoute:
        should_delegate = getattr(ai_model, "should_use_autonomous_agent", None)
        if callable(should_delegate) and should_delegate(user_text, history):
            return LegacyRoute(mode="agent", tool_args={})
        lowered = user_text.strip().lower()
        if lowered.startswith("search for ") or lowered.startswith("search the web for "):
            query = user_text.strip().split(" ", 2)[-1]
            return LegacyRoute(mode="tool", tool_name="search_web", tool_args={"query": query})
        return LegacyRoute(mode="chat", tool_args={})


class UserDataStore:
    """Minimal placeholder accepted by the legacy autonomous-tools wrapper."""


class AdvancedTools:
    @staticmethod
    def get_definitions() -> list[dict[str, Any]]:
        return []

    @staticmethod
    def get_agent_definitions() -> list[dict[str, Any]]:
        return []

    @staticmethod
    def execute_tracked(*args: Any, **kwargs: Any) -> str:
        return "Legacy CONNECT tools are unavailable; use the supported IMOS adapter runtime."
