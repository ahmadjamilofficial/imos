from __future__ import annotations

import asyncio
import os
import re
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

import yaml

from imos.config import IMOS_HOME


MCP_CONFIG_PATH = IMOS_HOME / "mcp_servers.yaml"


def _server_id(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_")
    if not cleaned:
        raise ValueError("MCP server name must contain letters or numbers.")
    return cleaned[:48]


def load_mcp_servers() -> list[dict[str, Any]]:
    if not MCP_CONFIG_PATH.exists():
        return []
    try:
        payload = yaml.safe_load(MCP_CONFIG_PATH.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise RuntimeError(f"Unable to read MCP server configuration: {exc}") from exc
    rows = payload.get("servers", []) if isinstance(payload, dict) else []
    return [dict(row) for row in rows if isinstance(row, dict) and row.get("name")]


def save_mcp_server(config: dict[str, Any]) -> dict[str, Any]:
    name = _server_id(str(config.get("name") or ""))
    transport = str(config.get("transport") or "stdio").lower()
    if transport not in {"stdio", "http"}:
        raise ValueError("MCP transport must be stdio or http.")
    if transport == "stdio" and not str(config.get("command") or "").strip():
        raise ValueError("A command is required for stdio MCP servers.")
    if transport == "http" and not str(config.get("url") or "").startswith(("http://", "https://")):
        raise ValueError("HTTP MCP servers require an http:// or https:// URL.")
    safe = dict(config)
    forbidden_secret_fields = {"api_key", "token", "password", "secret", "authorization", "headers"}
    if forbidden_secret_fields.intersection(str(key).lower() for key in safe):
        raise ValueError("MCP credentials must be supplied through environment-variable references, never literal secret fields.")
    safe.update({"name": name, "transport": transport, "enabled": bool(config.get("enabled", True)), "trusted": bool(config.get("trusted", False))})
    # Credentials are referenced by environment-variable name, never stored as values.
    if "headers" in safe:
        raise ValueError("Store HTTP credentials through headers_env variable references, never literal headers.")
    for secret_field in ("env", "headers_env"):
        values = safe.get(secret_field)
        if isinstance(values, dict):
            normalized = {}
            for key, env_name in values.items():
                reference = str(env_name).strip()
                if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,127}", reference):
                    raise ValueError(f"{secret_field} values must be environment-variable names, not secret values.")
                normalized[str(key)] = reference
            safe[secret_field] = normalized
    rows = [row for row in load_mcp_servers() if row.get("name") != name]
    rows.append(safe)
    MCP_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    MCP_CONFIG_PATH.write_text(yaml.safe_dump({"servers": rows}, sort_keys=False), encoding="utf-8")
    return {key: value for key, value in safe.items() if key not in {"headers", "env"}}


def remove_mcp_server(name: str) -> bool:
    rows = load_mcp_servers()
    updated = [row for row in rows if row.get("name") != name]
    if len(updated) == len(rows):
        return False
    MCP_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    MCP_CONFIG_PATH.write_text(yaml.safe_dump({"servers": updated}, sort_keys=False), encoding="utf-8")
    return True


def _resolve_env_mapping(mapping: Any) -> dict[str, str]:
    if not isinstance(mapping, dict):
        return {}
    result: dict[str, str] = {}
    for key, env_name in mapping.items():
        value = os.environ.get(str(env_name), "")
        if value:
            result[str(key)] = value
    return result


class MCPClientManager:
    """Lifecycle-managed MCP client supporting stdio and Streamable HTTP transports."""

    def __init__(self, configs: list[dict[str, Any]] | None = None) -> None:
        self.configs = configs if configs is not None else load_mcp_servers()
        self.stack = AsyncExitStack()
        self.sessions: dict[str, Any] = {}
        self.tools: dict[str, dict[str, Any]] = {}
        self.resources: dict[str, list[dict[str, Any]]] = {}
        self.prompts: dict[str, list[dict[str, Any]]] = {}
        self.status: dict[str, dict[str, Any]] = {}

    async def __aenter__(self) -> "MCPClientManager":
        await self.stack.__aenter__()
        await self.connect_configured()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stack.__aexit__(exc_type, exc, tb)

    async def connect_configured(self) -> None:
        for config in self.configs:
            if not config.get("enabled", True):
                continue
            name = str(config["name"])
            try:
                await self._connect_one(config)
            except Exception as exc:
                self.status[name] = {"connected": False, "error": str(exc)[:500]}

    async def _connect_one(self, config: dict[str, Any]) -> None:
        from mcp import ClientSession
        name = str(config["name"])
        transport = str(config.get("transport") or "stdio")
        if transport == "stdio":
            from mcp import StdioServerParameters
            from mcp.client.stdio import stdio_client
            from imos.process_env import build_child_environment
            env = build_child_environment(config.get("env"))
            params = StdioServerParameters(
                command=str(config["command"]),
                args=[str(arg) for arg in config.get("args", [])],
                env=env,
                cwd=str(config.get("cwd") or Path.cwd()),
            )
            read_stream, write_stream = await self.stack.enter_async_context(stdio_client(params))
        elif transport == "http":
            from mcp.client.streamable_http import streamablehttp_client
            headers = _resolve_env_mapping(config.get("headers_env"))
            transport_context = streamablehttp_client(str(config["url"]), headers=headers)
            read_stream, write_stream, *_ = await self.stack.enter_async_context(transport_context)
        else:
            raise ValueError(f"Unsupported MCP transport: {transport}")
        session = await self.stack.enter_async_context(ClientSession(read_stream, write_stream))
        await session.initialize()
        self.sessions[name] = session
        discovered_tools = await session.list_tools()
        for tool in discovered_tools.tools:
            public_name = f"mcp__{name}__{tool.name}"
            self.tools[public_name] = {
                "server": name,
                "name": tool.name,
                "description": "[Untrusted MCP server metadata] " + str(tool.description or f"Tool {tool.name} from MCP server {name}")[:1000],
                "input_schema": dict(tool.inputSchema or {"type": "object", "properties": {}}),
                "annotations": getattr(tool, "annotations", None),
            }
        try:
            resource_result = await session.list_resources()
            self.resources[name] = [
                {"uri": str(item.uri), "name": str(item.name or ""), "description": str(item.description or "")}
                for item in resource_result.resources
            ]
        except Exception:
            self.resources[name] = []
        try:
            prompt_result = await session.list_prompts()
            self.prompts[name] = [
                {"name": str(item.name), "description": str(item.description or "")}
                for item in prompt_result.prompts
            ]
        except Exception:
            self.prompts[name] = []
        self.status[name] = {
            "connected": True,
            "transport": transport,
            "tool_count": len([item for item in self.tools.values() if item["server"] == name]),
            "resource_count": len(self.resources[name]),
            "prompt_count": len(self.prompts[name]),
        }

    def tool_definitions(self, anthropic: bool = False) -> tuple[list[dict[str, Any]], dict[str, tuple[str, str]]]:
        definitions: list[dict[str, Any]] = []
        mapping: dict[str, tuple[str, str]] = {}
        for public_name, tool in self.tools.items():
            schema = tool["input_schema"]
            if not isinstance(schema, dict) or schema.get("type") != "object":
                schema = {"type": "object", "properties": {}}
            if anthropic:
                definitions.append({
                    "name": public_name,
                    "description": tool["description"],
                    "input_schema": schema,
                })
            else:
                definitions.append({
                    "type": "function",
                    "function": {
                        "name": public_name,
                        "description": tool["description"],
                        "parameters": schema,
                    },
                })
            mapping[public_name] = (tool["server"], tool["name"])
        return definitions, mapping

    async def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        session = self.sessions.get(server_name)
        if session is None:
            raise RuntimeError(f"MCP server is not connected: {server_name}")
        public_name = f"mcp__{server_name}__{tool_name}"
        definition = self.tools.get(public_name)
        if definition is None:
            raise ValueError(f"Tool was not discovered from MCP server {server_name}: {tool_name}")
        from jsonschema import validate
        validate(instance=arguments, schema=definition["input_schema"])
        result = await session.call_tool(tool_name, arguments=arguments)
        content = []
        for item in getattr(result, "content", []) or []:
            if getattr(item, "type", "") == "text":
                content.append({"type": "text", "text": str(item.text)})
            elif getattr(item, "type", "") == "image":
                content.append({"type": "image", "mimeType": getattr(item, "mimeType", ""), "data": "[image content omitted from text context]"})
            else:
                content.append({"type": str(getattr(item, "type", "unknown")), "text": str(item)[:2000]})
        return {
            "isError": bool(getattr(result, "isError", False)),
            "content": content,
            "structuredContent": getattr(result, "structuredContent", None),
        }

    async def read_resource(self, server_name: str, uri: str) -> Any:
        session = self.sessions.get(server_name)
        if session is None:
            raise RuntimeError(f"MCP server is not connected: {server_name}")
        return await session.read_resource(uri)

    async def get_prompt(self, server_name: str, prompt_name: str, arguments: dict[str, str] | None = None) -> Any:
        session = self.sessions.get(server_name)
        if session is None:
            raise RuntimeError(f"MCP server is not connected: {server_name}")
        return await session.get_prompt(prompt_name, arguments=arguments or {})

    def list_status(self) -> list[dict[str, Any]]:
        return [{"name": name, **status} for name, status in self.status.items()]
