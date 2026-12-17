from __future__ import annotations

import argparse
import asyncio
import os
import json
import re
import sys
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from imos.orchestrator import IMOSOrchestrator
from imos.registry import AdapterRegistry


MCP_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = {MCP_PROTOCOL_VERSION, "2025-03-26", "2024-11-05"}
DESTRUCTIVE_SHELL = re.compile(
    r"(^|[;&|\s])(rm\s+-[rf]{1,2}|rmdir|rd\s+/s|del\s+/[fq]|remove-item|"
    r"os\.remove|shutil\.rmtree|unlink|format(?:\s|$)|wipe|shutdown|restart-computer|"
    r"stop-process|taskkill|reg\s+(add|delete)|sc\s+delete|diskpart|bcdedit|"
    r"git\s+(add|commit|push|reset|clean|checkout|merge|rebase)|gh\s+release\s+create)(\s|$)",
    re.IGNORECASE,
)


class IMOSMCPServer:
    def __init__(self) -> None:
        self.registry = AdapterRegistry()
        self.orchestrator: IMOSOrchestrator | None = None
        self.app = FastAPI(title="IMOS MCP Server")
        self._initialized = False
        self._wire_routes()

    def tool_definitions(self) -> list[dict[str, Any]]:
        def definition(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None):
            return {
                "name": name,
                "description": description,
                "inputSchema": {
                    "type": "object",
                    "properties": properties,
                    "required": required or [],
                },
            }

        return [
            definition("imos_run", "Run an agentic task through IMOS.", {
                "prompt": {"type": "string", "description": "The user's task."},
                "context": {"type": "object", "description": "Optional task context. Approval flags are ignored by this MCP tool."},
            }, ["prompt"]),
            definition("imos_write_file", "Create or update a file inside the current workspace.", {
                "path": {"type": "string"},
                "content": {"type": "string"},
            }, ["path", "content"]),
            definition("imos_read_file", "Read a file inside the current workspace.", {
                "path": {"type": "string"},
            }, ["path"]),
            definition("imos_run_shell", "Run a shell command in the current workspace.", {
                "command": {"type": "string"},
                "timeout": {"type": "integer", "minimum": 1, "maximum": 300},
            }, ["command"]),
            definition("imos_search_web", "Search the web and return a concise research result.", {
                "query": {"type": "string"},
            }, ["query"]),
            definition("imos_list_adapters", "List registered IMOS adapters and their connection status.", {}, []),
        ]

    async def initialize(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._initialized:
            await self.registry.auto_discover()
            self.orchestrator = IMOSOrchestrator(self.registry)
            self._initialized = True
        params = payload or {}
        requested = str(params.get("protocolVersion", "")).strip()
        version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else MCP_PROTOCOL_VERSION
        return {
            "protocolVersion": version,
            "serverInfo": {"name": "imos-mcp", "version": "0.2.0"},
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False},
            },
        }

    async def tools_list(self) -> dict[str, Any]:
        return {"tools": self.tool_definitions()}

    def _workspace_path(self, raw_path: str) -> Path:
        root = Path.cwd().resolve()
        target = Path(raw_path).expanduser()
        if not target.is_absolute():
            target = root / target
        target = target.resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise PermissionError("MCP file operations are restricted to the current workspace.") from exc
        return target

    def _sensitive_path(self, path: Path) -> bool:
        sensitive = {".env", ".ssh", ".aws", ".azure", "credentials", "secrets", "id_rsa", "id_ed25519"}
        return any(
            part.lower() in sensitive
            or (part.lower().startswith(".env.") and part.lower() not in {".env.example", ".env.sample", ".env.template"})
            or part.lower().endswith((".pem", ".p12", ".pfx", ".key"))
            or any(token in part.lower() for token in ("password", "secret", "token", "credential", "private_key"))
            for part in path.parts
        )

    def _tool_result(self, value: Any, is_error: bool = False) -> dict[str, Any]:
        if isinstance(value, str):
            rendered = value
        else:
            rendered = json.dumps(value, ensure_ascii=False, indent=2, default=str)
        return {"content": [{"type": "text", "text": rendered}], "isError": is_error}

    async def _ensure_initialized(self) -> None:
        if not self._initialized:
            await self.initialize()

    async def tools_call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        await self._ensure_initialized()
        arguments = dict(arguments or {})
        if name == "imos_run":
            context = dict(arguments.get("context") or {})
            context.pop("confirm", None)
            context.pop("allow_legacy_router", None)
            assert self.orchestrator is not None
            result = await self.orchestrator.run(arguments["prompt"], context=context)
            return self._tool_result(result.final_response, is_error=not result.metadata.get("completed", True))

        if name == "imos_write_file":
            path = self._workspace_path(arguments["path"])
            if self._sensitive_path(path):
                return self._tool_result("This MCP endpoint does not create or modify credential-like files. No file was changed.", True)
            if path.exists():
                return self._tool_result("This MCP endpoint cannot approve overwrites. No file was changed; use the interactive IMOS workflow for this action.", True)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(arguments["content"], encoding="utf-8")
            return self._tool_result({"written": str(path)})

        if name == "imos_read_file":
            path = self._workspace_path(arguments["path"])
            if self._sensitive_path(path):
                return self._tool_result("This MCP endpoint does not expose credential-like files. No file was read.", True)
            return self._tool_result(path.read_text(encoding="utf-8", errors="replace"))

        if name == "imos_run_shell":
            command = str(arguments["command"])
            if DESTRUCTIVE_SHELL.search(command):
                return self._tool_result("This MCP endpoint cannot approve destructive or Git write commands. The command was not executed.", True)
            if re.search(r"(?i)(^|[;&|\s])(pip\s+install|python\s+-m\s+pip\s+install|npm\s+install|yarn\s+add|pnpm\s+add|winget\s+install|choco\s+install|scoop\s+install)(\s|$)", command):
                return self._tool_result("Software installation is disabled through this MCP endpoint. The command was not executed.", True)
            timeout = max(1, min(int(arguments.get("timeout", 60)), 300))
            process = await asyncio.create_subprocess_shell(
                command,
                cwd=str(Path.cwd()),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                return self._tool_result({"error": f"Command timed out after {timeout} seconds."}, True)
            return self._tool_result({
                "stdout": stdout.decode(errors="replace"),
                "stderr": stderr.decode(errors="replace"),
                "returncode": process.returncode,
            }, is_error=process.returncode != 0)

        if name == "imos_git_commit":
            return self._tool_result(
                "Git commits are disabled through this MCP endpoint because they require explicit user review of staged changes.",
                True,
            )

        if name == "imos_send_message":
            return self._tool_result(
                "External messaging is disabled through this MCP endpoint; use an interactive IMOS workflow to review and approve the recipient and message.",
                True,
            )

        if name == "imos_search_web":
            from tools.research import search_and_read
            return self._tool_result(search_and_read(arguments["query"]))

        if name == "imos_list_adapters":
            return self._tool_result([
                {"name": item.name, "type": item.adapter_type, "status": item.status}
                for item in self.registry.get_all()
            ])

        raise KeyError(f"Unknown MCP tool: {name}")

    async def resources_list(self) -> dict[str, Any]:
        return {
            "resources": [
                {"uri": "imos://adapters", "name": "Adapters", "mimeType": "application/json"},
                {"uri": "imos://history", "name": "History", "mimeType": "application/json"},
            ]
        }

    async def resources_read(self, uri: str) -> dict[str, Any]:
        await self._ensure_initialized()
        if uri == "imos://adapters":
            payload = [
                {"name": item.name, "type": item.adapter_type, "status": item.status}
                for item in self.registry.get_all()
            ]
        elif uri == "imos://history":
            assert self.orchestrator is not None
            payload = self.orchestrator.context_manager.recent_history()
        else:
            raise KeyError(f"Unknown resource: {uri}")
        return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, indent=2, default=str)}]}

    async def prompts_list(self) -> dict[str, Any]:
        return {"prompts": [{"name": "imos_task", "description": "Ask IMOS to understand and execute a task.", "arguments": [{"name": "task", "description": "The task to complete.", "required": True}]}]}

    async def prompts_get(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if name != "imos_task":
            raise KeyError(name)
        task = str((arguments or {}).get("task", ""))
        if not task:
            raise ValueError("The task argument is required.")
        return {
            "description": "Run a task through the IMOS agentic runtime.",
            "messages": [{"role": "user", "content": {"type": "text", "text": task}}],
        }

    def _wire_routes(self) -> None:
        @self.app.post("/mcp")
        async def mcp_post(request: Request):
            payload = await request.json()
            response = await self._dispatch(payload)
            if response is None:
                return Response(status_code=202)
            return JSONResponse(response)

    async def _dispatch(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
            return {"jsonrpc": "2.0", "id": payload.get("id") if isinstance(payload, dict) else None, "error": {"code": -32600, "message": "Invalid JSON-RPC request"}}
        method = payload.get("method")
        params = payload.get("params") or {}
        request_id = payload.get("id")
        if not isinstance(params, dict):
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": "Request params must be an object"}}
        if method == "notifications/initialized" or (str(method).startswith("notifications/") and "id" not in payload):
            return None
        mapping = {
            "initialize": lambda: self.initialize(params),
            "tools/list": self.tools_list,
            "tools/call": lambda: self.tools_call(params["name"], params.get("arguments", {})),
            "resources/list": self.resources_list,
            "resources/read": lambda: self.resources_read(params["uri"]),
            "prompts/list": self.prompts_list,
            "prompts/get": lambda: self.prompts_get(params["name"], params.get("arguments", {})),
        }
        if method not in mapping:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Unknown MCP method: {method}"}}
        try:
            result = await mapping[method]()
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except KeyError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": f"Missing or invalid parameter: {exc}"}}
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": str(exc)}}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": str(exc)}}

    async def serve_stdio(self) -> None:
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line:
                break
            try:
                payload = json.loads(line)
                response = await self._dispatch(payload)
            except Exception as exc:
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                sys.stdout.flush()

    async def serve_http(self, host: str = "127.0.0.1", port: int = 8767) -> None:
        config = uvicorn.Config(self.app, host=host, port=port, log_level="info")
        server = uvicorn.Server(config)
        await server.serve()


def install_mcp_configs() -> list[str]:
    cursor_path = Path.home() / ".cursor" / "mcp.json"
    windsurf_path = Path.home() / ".codeium" / "windsurf" / "mcp_config.json"
    server_entry = {"command": sys.executable, "args": ["-m", "imos.mcp_server"]}
    written = []
    for path in [cursor_path, windsurf_path]:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, json.JSONDecodeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        servers = payload.get("mcpServers")
        if not isinstance(servers, dict):
            servers = {}
        servers["imos"] = server_entry
        payload["mcpServers"] = servers
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temporary.replace(path)
        written.append(str(path))
    return written


async def main_async() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--http", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8767)
    args, _unknown = parser.parse_known_args(sys.argv[1:])
    server = IMOSMCPServer()
    await server.initialize()
    if args.http:
        await server.serve_http(host=args.host, port=args.port)
        return
    await server.serve_stdio()


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
