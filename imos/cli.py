from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import webbrowser
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import click
import httpx
from connectai.ops import AuditLogger
from imos.capsule import build_capsule, default_capsule_path, read_capsule, write_capsule, write_handoff
from imos.config import list_configured_adapters, remove_adapter_config, save_adapter_config
from imos.context import IMOSContextManager
from imos.hub import list_connection_catalog, list_connections, upsert_connection
from imos.mcp_server import install_mcp_configs
from imos.models import IMOSTask
from imos.orchestrator import IMOSOrchestrator
from imos.registry import AdapterRegistry
from imos.router import TaskRouter
from imos.session_runtime import IMOSSessionRuntime
from imos.ui import get_ui_config, save_ui_config
from imos.wake_service import _install_autostart_file, start_background as start_wake_service, status as wake_status, stop_background as stop_wake_service, uninstall_autostart


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _is_windows() -> bool:
    return os.name == "nt"


def _is_macos() -> bool:
    return sys.platform == "darwin"


def _remove_path_entry(current_path: str, target: str) -> str:
    normalized_target = target.strip().rstrip("\\/").lower()
    kept: list[str] = []
    for item in current_path.split(os.pathsep):
        cleaned = item.strip()
        if not cleaned:
            continue
        if cleaned.rstrip("\\/").lower() == normalized_target:
            continue
        kept.append(cleaned)
    return os.pathsep.join(kept)


def _launch_runtime_in_terminal() -> bool:
    command = "imos"
    if _is_windows():
        creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        subprocess.Popen(["powershell", "-NoExit", "-Command", command], creationflags=creationflags)
        return True
    if _is_macos():
        script = f'tell application "Terminal" to do script "{command}"'
        subprocess.Popen(["osascript", "-e", script])
        return True
    for args in (
        ["x-terminal-emulator", "-e", command],
        ["gnome-terminal", "--", command],
        ["konsole", "-e", command],
        ["xfce4-terminal", "-e", command],
        ["xterm", "-e", command],
    ):
        try:
            subprocess.Popen(args)
            return True
        except Exception:
            continue
    return False


def _remove_windows_user_path_entry(target: Path) -> bool:
    if not _is_windows():
        return False
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Environment",
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        try:
            current_path, reg_type = winreg.QueryValueEx(key, "PATH")
        except FileNotFoundError:
            winreg.CloseKey(key)
            return False
        updated_path = _remove_path_entry(str(current_path), str(target))
        if updated_path == current_path:
            winreg.CloseKey(key)
            return False
        winreg.SetValueEx(key, "PATH", 0, reg_type, updated_path)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


def _remove_cli_launchers() -> list[str]:
    removed: list[str] = []
    executable_dir = Path(sys.executable).resolve().parent
    targets = [Path.home() / "imos-bin" / "imos.cmd"]
    if _is_windows():
        targets.extend(
            [
                executable_dir / "imos.bat",
                executable_dir / "imos.exe",
                executable_dir / "imos-script.py",
            ]
        )
    else:
        targets.append(Path.home() / ".local" / "bin" / "imos")
    for path in targets:
        try:
            if path.exists():
                path.unlink()
                removed.append(str(path))
        except Exception:
            continue
    return removed


def _run_pip_uninstall() -> dict[str, object]:
    result = subprocess.run(
        [sys.executable, "-m", "pip", "uninstall", "-y", "connectai"],
        capture_output=True,
        text=True,
        check=False,
    )
    stdout = result.stdout.strip()
    stderr = result.stderr.strip()
    details = stdout or stderr or f"pip exited with code {result.returncode}"
    return {"ok": result.returncode == 0, "details": details}


async def _build_orchestrator() -> IMOSOrchestrator:
    from imos.runtime_factory import build_orchestrator

    return await build_orchestrator()


async def _build_runtime() -> IMOSSessionRuntime:
    return IMOSSessionRuntime(await _build_orchestrator())


def _runtime_audit_logger() -> AuditLogger:
    for root in (Path.home() / ".imos" / "logs", Path.cwd() / ".imos" / "logs"):
        try:
            return AuditLogger(root)
        except Exception:
            continue
    return AuditLogger(Path.cwd() / ".imos" / "logs")


def _session_runtime_for_cli() -> IMOSSessionRuntime:
    return asyncio.run(_build_runtime())


def _workspace_from_connections() -> str:
    for row in list_configured_adapters():
        if row.get("adapter_type") == "ide" and row.get("workspace"):
            return str(row["workspace"])
    return str(Path.cwd())


def _export_capsule(session_name: str, out_path: str | None = None) -> dict[str, object]:
    runtime = _session_runtime_for_cli()
    session_id = runtime.ensure_session(session_name)
    session = runtime.status(session_id)
    history = runtime.history(session_id, limit=200)
    context_manager = IMOSContextManager()
    capsule = build_capsule(
        session,
        history,
        workspace=_workspace_from_connections(),
        context_history=context_manager.recent_history(50),
    )
    path = write_capsule(capsule, out_path or default_capsule_path(session_name))
    return {"path": str(path), "session_id": session_id, "session_name": session_name, "message_count": len(history)}


def _import_source_payload(source: str, project: str | None = None, repo: str | None = None, file_name: str | None = None) -> dict[str, object]:
    source_name = str(source or "generic").strip().lower()
    workspace = Path.cwd()
    if source_name == "cursor":
        for row in list_configured_adapters():
            if str(row.get("provider", "")).strip().lower() == "cursor" and row.get("workspace"):
                workspace = Path(str(row["workspace"])).resolve()
                break
    name = project or file_name or repo or workspace.name
    payload = {
        "version": "1.0",
        "created": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "source": source_name,
        "project": {"name": name, "rootPath": str(workspace)},
        "session": {"id": "", "name": f"{source_name}-import", "status": "imported", "profile": source_name},
        "goal": f"Imported context from {source_name}",
        "latest_response": "",
        "decisions": [],
        "models_used": [],
        "messages": [],
        "context_history": [],
        "tests": {},
        "connectors": {source_name: {"synced": True, "project": name}},
        "audit": [],
    }
    path = write_capsule(payload)
    return {"path": str(path), "source": source_name, "project": name}


def _print_connect_catalog() -> None:
    rows = []
    for item in list_connection_catalog():
        rows.append(
            {
                "provider": item["provider"],
                "name": item["name"],
                "category": item["category"],
                "fields": [field["key"] for field in item.get("fields", [])],
            }
        )
    click.echo(json.dumps(rows, indent=2))


def _launch_legacy_shell() -> None:
    try:
        from imos.operator_shell import run

        run()
    except Exception as exc:
        if exc.__class__.__name__ != "NoConsoleScreenBufferError":
            raise
        _interactive_shell("default")

def _request_action_approval(capability: str, reason: str, arguments: dict[str, Any]) -> bool:
    click.echo(f"\nIMOS approval request: {capability}")
    click.echo(f"Reason: {reason}")
    task = arguments.get("prompt")
    if task:
        click.echo(f"Task: {str(task)[:320]}")
    else:
        details = {
            key: arguments[key]
            for key in ("path", "action", "x", "y", "pid", "name")
            if key in arguments
        }
        if details:
            click.echo(f"Target: {json.dumps(details, ensure_ascii=False)}")
    return click.confirm("Allow this action?", default=False)


def _interactive_shell(session_name: str, beast_mode: bool = False) -> None:
    from imos.terminal_ui import assistant, banner, loader, read_user_input, user_echo

    async def _run() -> None:
        with loader("Warming up the IMOS runtime", success="Runtime ready"):
            runtime = await _build_runtime()
        session_id = runtime.ensure_session(session_name)
        banner(session_id=session_id)
        while True:
            try:
                prompt = read_user_input()
            except (EOFError, KeyboardInterrupt):
                click.echo("\\n[session closed]")
                break
            if prompt.strip().lower() in {"exit", "quit"}:
                break
            if not prompt:
                continue
            user_echo(prompt)
            with loader("Thinking through your request"):
                result = await runtime.run_turn(prompt, session_id=session_id, session_name=session_name, context={"beast_mode": beast_mode, "_request_confirmation": _request_action_approval})
            assistant(result.final_response)

    asyncio.run(_run())


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        _interactive_shell("default")


@cli.command()
@click.option("--workspace", default=None, help="Workspace path for first-run setup")
def init(workspace: str | None) -> None:
    from setup.wizard import force_run_setup_wizard

    force_run_setup_wizard(_project_root(), workspace or str(Path.cwd()))


@cli.command()
@click.option("--add", "add_provider", default=None, help="Add a connector by provider id")
@click.option("--name", default=None, help="Optional connection name override")
def connect(add_provider: str | None, name: str | None) -> None:
    if not add_provider:
        _print_connect_catalog()
        return
    provider = str(add_provider).strip().lower()
    entry = next((item for item in list_connection_catalog() if item["provider"] == provider), None)
    if entry is None:
        raise click.ClickException(f"Unknown connector provider: {provider}")
    values: dict[str, str] = {}
    for field in entry.get("fields", []):
        default = str(field.get("default", "") or "")
        label = str(field.get("label", field["key"]))
        if field.get("secret"):
            value = click.prompt(label, default=default, hide_input=True, show_default=bool(default))
        else:
            value = click.prompt(label, default=default, show_default=bool(default))
        values[field["key"]] = value
    saved = upsert_connection({"provider": provider, "name": name or entry["name"], "values": values})
    click.echo(json.dumps(saved, indent=2))


@cli.command()
@click.option("--session", "session_name", default="default", help="Session name")
@click.option("--beast", "beast_mode", is_flag=True, help="Enable broader multi-model analysis and specialist delegation")
def chat(session_name: str, beast_mode: bool) -> None:
    _interactive_shell(session_name, beast_mode=beast_mode)


@cli.command()
@click.option("--no-browser", is_flag=True, help="Start the IMOS dashboard server without opening a browser")
def start(no_browser: bool) -> None:
    if no_browser:
        subprocess.Popen([sys.executable, str(_project_root() / "imos_server.py"), "--no-browser"])
        click.echo("Started IMOS runtime")
        return
    dashboard.callback()


@cli.command()
@click.option("--session", "session_name", default="default", help="Session name")
@click.option("--beast", "beast_mode", is_flag=True, help="Fan the prompt out to all configured model and IDE adapters")
def shell(session_name: str, beast_mode: bool) -> None:
    _interactive_shell(session_name, beast_mode=beast_mode)


@cli.command("legacy-shell")
def legacy_shell() -> None:
    _launch_legacy_shell()


@cli.command()
@click.argument("prompt")
@click.option("--adapters", default="", help="Comma-separated adapter targets")
@click.option("--session", "session_name", default="default", help="Persistent session name")
@click.option("--beast", "beast_mode", is_flag=True, help="Allow specialist delegation to other configured models")
def run(prompt: str, adapters: str, session_name: str, beast_mode: bool) -> None:
    async def _run():
        runtime = await _build_runtime()
        context = {
            "target_adapters": [item.strip() for item in adapters.split(",") if item.strip()],
            "beast_mode": beast_mode,
            "_request_confirmation": _request_action_approval,
        }
        result = await runtime.run_turn(prompt, session_name=session_name, context=context)
        click.echo(result.final_response)

    asyncio.run(_run())


@cli.group(invoke_without_command=True)
@click.pass_context
def adapters(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@adapters.command("list")
def adapters_list() -> None:
    async def _list():
        orchestrator = await _build_orchestrator()
        rows = [{"name": item.name, "type": item.adapter_type, "status": item.status} for item in orchestrator.registry.get_all()]
        click.echo(json.dumps(rows, indent=2))

    asyncio.run(_list())


@adapters.command("add")
@click.argument("adapter_type")
@click.argument("name")
@click.option("--provider", default=None, help="Provider or adapter kind")
@click.option("--model", default=None, help="Model name when applicable")
@click.option("--api-key", default=None, help="API key when applicable")
@click.option("--base-url", default=None, help="Base URL when applicable")
def adapters_add(adapter_type: str, name: str, provider: str | None, model: str | None, api_key: str | None, base_url: str | None) -> None:
    provider = provider or click.prompt("Provider/kind", default=name)
    model = model if model is not None else click.prompt("Model (optional)", default="", show_default=False)
    api_key = api_key if api_key is not None else click.prompt("API key (optional)", default="", hide_input=True, show_default=False)
    base_url = base_url if base_url is not None else click.prompt("Base URL (optional)", default="", show_default=False)
    if adapter_type == "model":
        from imos.model_providers import add_model_connection
        try:
            saved = add_model_connection(
                name=name,
                provider=provider,
                model=model,
                base_url=base_url,
                api_key=api_key,
            )
        except (RuntimeError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(json.dumps(saved, indent=2))
        return
    config = {"name": name, "adapter_type": adapter_type, "provider": provider}
    if model:
        config["model"] = model
    if api_key:
        raise click.ClickException("Secrets are not stored in adapter YAML. Configure credentials through the OS keychain or an environment variable.")
    if base_url:
        config["base_url"] = base_url
    save_adapter_config(name, config)
    click.echo(f"Added adapter {name}")


@adapters.command("test")
@click.argument("name")
def adapters_test(name: str) -> None:
    async def _test():
        orchestrator = await _build_orchestrator()
        adapter = orchestrator.registry.get(name)
        if not adapter:
            click.echo(f"Adapter not found: {name}")
            return
        click.echo(json.dumps({"name": name, "healthy": await adapter.health_check()}, indent=2))

    asyncio.run(_test())


@adapters.command("remove")
@click.argument("name")
def adapters_remove(name: str) -> None:
    remove_adapter_config(name)
    click.echo(f"Removed adapter {name}")


@cli.group("model", invoke_without_command=True)
@click.pass_context
def model_group(ctx: click.Context) -> None:
    """Manage primary, specialist, hosted, and local AI model connections."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@model_group.command("add")
@click.argument("name")
@click.option("--provider", default="custom", help="Provider preset: openai, anthropic, groq, openrouter, deepseek, gemini, ollama, lmstudio, vllm, custom.")
@click.option("--model", "model_id", default=None, help="Exact model/deployment ID.")
@click.option("--base-url", default=None, help="API endpoint for compatible or self-hosted servers.")
@click.option("--api-key-env", default="", help="Environment variable containing the API key.")
@click.option("--api-key", default=None, help="Avoid this option in shell history; interactive hidden prompt is safer.")
@click.option("--default", "set_default", is_flag=True, help="Use this model as IMOS's default reasoning/synthesis model.")
def model_add(name: str, provider: str, model_id: str | None, base_url: str | None, api_key_env: str, api_key: str | None, set_default: bool) -> None:
    from imos.model_providers import PROVIDER_PRESETS, add_model_connection
    preset = PROVIDER_PRESETS.get(provider.strip().lower(), PROVIDER_PRESETS["custom"])
    selected_model = model_id or click.prompt("Model ID", default=preset["model"] or "")
    endpoint = base_url if base_url is not None else preset["base_url"]
    if preset["adapter"] == "openai_compatible" and not endpoint:
        endpoint = click.prompt("API base URL")
    selected_key = api_key
    if selected_key is None and provider not in {"ollama", "lmstudio", "vllm"} and not api_key_env:
        selected_key = click.prompt("API key (leave blank to use the configured environment variable)", default="", hide_input=True, show_default=False)
    try:
        saved = add_model_connection(name, provider, selected_model, endpoint, selected_key or "", api_key_env, set_default)
    except (RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(saved, indent=2))


@model_group.command("list")
def model_list() -> None:
    from imos.model_providers import model_connection_status
    click.echo(json.dumps(model_connection_status(), indent=2))


@model_group.command("test")
@click.argument("name")
def model_test(name: str) -> None:
    async def _test():
        registry = AdapterRegistry()
        await registry.auto_discover()
        adapter = registry.get(name)
        if adapter is None:
            raise click.ClickException(f"Model connection not found: {name}")
        healthy = await adapter.health_check()
        click.echo(json.dumps({"name": name, "provider": getattr(adapter, "provider_name", ""), "model": adapter.config.get("model"), "healthy": healthy}, indent=2))
        if not healthy:
            raise click.ClickException("Model connection test failed. Check the endpoint, model ID, credentials, and provider availability.")
    asyncio.run(_test())


@model_group.command("use")
@click.argument("name")
def model_use(name: str) -> None:
    from imos.config import load_connections_config, save_settings
    if not any(row.get("name") == name and row.get("adapter_type") == "model" for row in list_configured_adapters()):
        raise click.ClickException(f"Configured model not found: {name}")
    settings = load_connections_config().get("settings", {})
    settings["default_model"] = name
    settings["result_synthesis_model"] = name
    save_settings(settings)
    click.echo(f"Default model set to {name}")


@model_group.command("remove")
@click.argument("name")
def model_remove(name: str) -> None:
    from imos.model_providers import model_connection_status
    if not any(row.get("name") == name for row in model_connection_status()):
        raise click.ClickException(f"Configured model not found: {name}")
    remove_adapter_config(name)
    try:
        import keyring
        keyring.delete_password("imos.model", name)
    except Exception:
        pass
    click.echo(f"Removed model connection {name}")


@cli.command()
def history() -> None:
    async def _history():
        orchestrator = await _build_orchestrator()
        click.echo(json.dumps(orchestrator.context_manager.recent_history(50), indent=2))

    asyncio.run(_history())


@cli.group("tasks", invoke_without_command=True)
@click.pass_context
def tasks_group(ctx: click.Context) -> None:
    """Inspect and resume persistent IMOS tasks."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@tasks_group.command("list")
@click.option("--limit", default=30, type=click.IntRange(1, 200))
@click.option("--session", "session_id", default=None)
def tasks_list(limit: int, session_id: str | None) -> None:
    async def _list():
        runtime = await _build_runtime()
        click.echo(json.dumps(runtime.list_tasks(limit=limit, session_id=session_id), indent=2, default=str))
    asyncio.run(_list())


@tasks_group.command("show")
@click.argument("task_id")
def tasks_show(task_id: str) -> None:
    async def _show():
        runtime = await _build_runtime()
        result = runtime.task_status(task_id)
        if result is None:
            raise click.ClickException(f"Task not found: {task_id}")
        click.echo(json.dumps(result, indent=2, default=str))
    asyncio.run(_show())


@tasks_group.command("cancel")
@click.argument("task_id")
def tasks_cancel(task_id: str) -> None:
    from imos.config import IMOS_HOME
    from imos.task_store import TaskJournal
    journal = TaskJournal(IMOS_HOME / "tasks.sqlite3")
    if not journal.request_cancel(task_id):
        raise click.ClickException("Task is not running or does not exist.")
    click.echo(f"Cancellation requested for task {task_id}. The active agent will stop at its next safe checkpoint.")


@tasks_group.command("resume")
@click.argument("task_id")
def tasks_resume(task_id: str) -> None:
    async def _resume():
        runtime = await _build_runtime()
        result = await runtime.resume_task(task_id, context={"_request_confirmation": _request_action_approval})
        click.echo(result.final_response)
        if result.metadata.get("task_id"):
            click.echo(f"New task record: {result.metadata['task_id']}")
    try:
        asyncio.run(_resume())
    except (KeyError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc


@cli.group(invoke_without_command=True)
@click.pass_context
def sessions(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@sessions.command("list")
def sessions_list() -> None:
    async def _list():
        runtime = await _build_runtime()
        click.echo(json.dumps(runtime.list_sessions(), indent=2))

    asyncio.run(_list())


@sessions.command("history")
@click.argument("session_id")
@click.option("--limit", default=30, type=int, help="History limit")
def sessions_history(session_id: str, limit: int) -> None:
    async def _history():
        runtime = await _build_runtime()
        click.echo(json.dumps(runtime.history(session_id, limit=limit), indent=2))

    asyncio.run(_history())


@sessions.command("status")
@click.argument("session_id")
def sessions_status(session_id: str) -> None:
    async def _status():
        runtime = await _build_runtime()
        click.echo(json.dumps(runtime.status(session_id), indent=2))

    asyncio.run(_status())


@sessions.command("export")
@click.argument("session_id")
def sessions_export(session_id: str) -> None:
    async def _export():
        runtime = await _build_runtime()
        click.echo(json.dumps(runtime.export_session(session_id), indent=2))

    asyncio.run(_export())


@cli.command()
def status() -> None:
    async def _status():
        orchestrator = await _build_orchestrator()
        click.echo(
            json.dumps(
                {
                    "configured_adapters": list_configured_adapters(),
                    "loaded_adapters": [{"name": item.name, "status": item.status} for item in orchestrator.registry.get_all()],
                },
                indent=2,
            )
        )

    asyncio.run(_status())


@cli.command()
def models() -> None:
    rows = [item for item in list_connections() if str(item.get("category", "")).startswith("model")]
    builtin = []
    for entry in list_configured_adapters():
        if entry.get("adapter_type") == "model":
            builtin.append({"name": entry.get("name"), "provider": entry.get("provider"), "model": entry.get("model", "")})
    click.echo(json.dumps({"connections": rows, "adapters": builtin}, indent=2))


@cli.command()
def tools() -> None:
    async def _tools():
        orchestrator = await _build_orchestrator()
        loaded = [{"name": item.name, "type": item.adapter_type, "status": item.status} for item in orchestrator.registry.get_all()]
        click.echo(json.dumps({"loaded": loaded, "catalog": orchestrator.registry.available_catalog()}, indent=2))

    asyncio.run(_tools())


@cli.command()
@click.option("--limit", default=40, type=int, help="Audit rows to show")
def audit(limit: int) -> None:
    click.echo(json.dumps(_runtime_audit_logger().tail(limit), indent=2))


@cli.group("memory", invoke_without_command=True)
@click.option("--limit", default=20, type=int, help="Recent conversation history items to show")
@click.pass_context
def memory_group(ctx: click.Context, limit: int) -> None:
    """Inspect and manage user-approved persistent memories."""
    if ctx.invoked_subcommand is None:
        click.echo(json.dumps(IMOSContextManager().recent_history(limit), indent=2))


@memory_group.command("list")
def memory_list() -> None:
    click.echo(json.dumps(IMOSContextManager().list_memories(), indent=2))


@memory_group.command("get")
@click.argument("key")
def memory_get(key: str) -> None:
    value = IMOSContextManager().get_memory(key)
    if value is None:
        raise click.ClickException(f"Memory not found: {key}")
    click.echo(json.dumps({"key": key, **value}, indent=2))


@memory_group.command("set")
@click.argument("key")
@click.argument("value")
def memory_set(key: str, value: str) -> None:
    try:
        result = IMOSContextManager().set_memory(key, value)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2))


@memory_group.command("delete")
@click.argument("key")
def memory_delete(key: str) -> None:
    if not click.confirm(f"Delete saved memory '{key}'?", default=False):
        raise click.ClickException("No memory was deleted.")
    if not IMOSContextManager().delete_memory(key):
        raise click.ClickException(f"Memory not found: {key}")
    click.echo(f"Deleted memory: {key}")


@memory_group.command("history")
@click.option("--limit", default=20, type=click.IntRange(1, 200))
def memory_history(limit: int) -> None:
    click.echo(json.dumps(IMOSContextManager().recent_history(limit), indent=2))


@cli.command("self-test")
def self_test() -> None:
    async def _self_test():
        orchestrator = await _build_orchestrator()
        runtime = IMOSSessionRuntime(orchestrator)
        router = TaskRouter(orchestrator.registry, orchestrator.settings, synthesis_adapter=orchestrator.synthesis_adapter)
        report: dict[str, object] = {"checks": []}

        def add_check(name: str, ok: bool, details: object) -> None:
            report["checks"].append({"name": name, "ok": ok, "details": details})

        adapters = orchestrator.registry.get_all()
        add_check(
            "adapter_registry",
            True,
            [{"name": item.name, "type": item.adapter_type, "status": item.status} for item in adapters],
        )

        scan_task = router._heuristic_decompose("scan my pc for unwanted files")[0].subtasks[0]
        add_check(
            "router_scan_unwanted_files",
            scan_task.subtask_type == "search_files" and scan_task.metadata.get("action") == "scan_unwanted_files",
            {"subtask_type": scan_task.subtask_type, "action": scan_task.metadata.get("action")},
        )

        cleanup_task = router._heuristic_decompose("remove all unwanted files from my pc")[0].subtasks[0]
        add_check(
            "router_delete_unwanted_files",
            cleanup_task.subtask_type == "cleanup_files" and cleanup_task.metadata.get("action") == "delete_unwanted_files",
            {"subtask_type": cleanup_task.subtask_type, "action": cleanup_task.metadata.get("action"), "params": cleanup_task.metadata.get("params", {})},
        )

        os_adapter = orchestrator.registry.get("local_os")
        if os_adapter is not None:
            system_info = await os_adapter.send(
                IMOSTask(
                    task_id="selftest-system-info",
                    prompt="show system info",
                    subtask_type="system_info",
                    target_adapter=os_adapter.name,
                    metadata={"action": "system_info"},
                )
            )
            add_check("local_os_system_info", system_info.success, system_info.output if system_info.success else system_info.error)

            scan_result = await os_adapter.send(
                IMOSTask(
                    task_id="selftest-scan",
                    prompt="scan my pc for unwanted files",
                    subtask_type="search_files",
                    target_adapter=os_adapter.name,
                    metadata={"action": "scan_unwanted_files", "params": {}},
                )
            )
            add_check(
                "local_os_scan_unwanted_files",
                scan_result.success and isinstance(scan_result.output, dict) and "matches" in scan_result.output,
                scan_result.output if scan_result.success else scan_result.error,
            )

            cleanup_root = Path.cwd() / ".imos_selftest_cleanup"
            if cleanup_root.exists():
                shutil.rmtree(cleanup_root, ignore_errors=True)
            cleanup_root.mkdir(parents=True, exist_ok=True)
            junk = cleanup_root / "junk.tmp"
            keep = cleanup_root / "keep.txt"
            junk.write_text("junk", encoding="utf-8")
            keep.write_text("keep", encoding="utf-8")
            try:
                cleanup_result = await os_adapter.send(
                    IMOSTask(
                        task_id="selftest-cleanup",
                        prompt="remove all unwanted files from my pc",
                        subtask_type="cleanup_files",
                        target_adapter=os_adapter.name,
                        metadata={"action": "delete_unwanted_files", "params": {"root": str(cleanup_root), "confirm": True}},
                    )
                )
                ok = (
                    cleanup_result.success
                    and isinstance(cleanup_result.output, dict)
                    and cleanup_result.output.get("deleted_count") == 1
                    and keep.exists()
                    and not junk.exists()
                )
                add_check("local_os_delete_unwanted_files", ok, cleanup_result.output if cleanup_result.success else cleanup_result.error)
            finally:
                shutil.rmtree(cleanup_root, ignore_errors=True)

        ide_adapter = orchestrator.registry.get("local_ide")
        if ide_adapter is not None:
            ide_root = Path.cwd() / ".imos_selftest_ide"
            if ide_root.exists():
                shutil.rmtree(ide_root, ignore_errors=True)
            ide_root.mkdir(parents=True, exist_ok=True)
            original_workspace = getattr(ide_adapter, "workspace", None)
            try:
                ide_adapter.workspace = ide_root
                delegated = await ide_adapter.send(
                    IMOSTask(
                        task_id="selftest-ide-delegate",
                        prompt="write a sample file",
                        subtask_type="code_generation",
                        target_adapter=ide_adapter.name,
                        metadata={"action": "delegate_prompt", "params": {"prompt": "write a sample file"}},
                    )
                )
                delegated_path = None
                if delegated.success and isinstance(delegated.output, dict):
                    delegated_path = delegated.output.get("inbox_path")
                add_check("local_ide_delegate_prompt", delegated.success and bool(delegated_path) and Path(str(delegated_path)).exists(), delegated.output if delegated.success else delegated.error)
            finally:
                if original_workspace is not None:
                    ide_adapter.workspace = original_workspace
                shutil.rmtree(ide_root, ignore_errors=True)

        model_adapter = orchestrator.registry.get("default_model")
        if model_adapter is not None:
            healthy = await model_adapter.health_check()
            add_check("default_model_health", healthy and model_adapter.status == "connected", {"status": model_adapter.status})

        browser_adapter = orchestrator.registry.get("local_browser")
        if browser_adapter is not None:
            healthy = await browser_adapter.health_check()
            add_check("local_browser_health", healthy and browser_adapter.status == "connected", {"status": browser_adapter.status})

        session_id = runtime.ensure_session("self-test")
        add_check("session_runtime", bool(session_id), {"session_id": session_id})

        click.echo(json.dumps(report, indent=2))

    asyncio.run(_self_test())


@cli.group(invoke_without_command=True)
@click.pass_context
def context(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@context.command("export")
@click.option("--session", "session_name", default="default", help="Session name to export")
@click.option("--out", "out_path", default=None, help="Output .imos file path")
def context_export(session_name: str, out_path: str | None) -> None:
    click.echo(json.dumps(_export_capsule(session_name, out_path), indent=2))


@context.command("load")
@click.argument("path")
def context_load(path: str) -> None:
    payload = read_capsule(path)
    manager = IMOSContextManager()
    manager.set_project_context(**payload.get("project", {}))
    manager.add_entry(
        f"Loaded capsule {Path(path).name}",
        [{"source": payload.get("source", "imos"), "session": payload.get("session", {})}],
        {"capsule_path": str(Path(path).resolve())},
    )
    click.echo(json.dumps({"loaded": str(Path(path).resolve()), "project": payload.get("project", {})}, indent=2))


@context.command("import")
@click.argument("path", required=False)
@click.option("--from", "source_name", default=None, help="Import from a named source like cursor or github")
@click.option("--project", default=None, help="Source project name")
@click.option("--repo", default=None, help="Repository name for github imports")
@click.option("--type", "import_type", default=None, help="Optional import type")
@click.option("--file", "file_name", default=None, help="Source file or app name")
def context_import(path: str | None, source_name: str | None, project: str | None, repo: str | None, import_type: str | None, file_name: str | None) -> None:
    if path:
        source_path = Path(path)
        payload = read_capsule(source_path) if source_path.suffix == ".imos" else {
            "version": "1.0",
            "created": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "source": import_type or "file",
            "project": {"name": source_path.stem, "rootPath": str(Path.cwd())},
            "session": {"id": "", "name": source_path.stem, "status": "imported", "profile": str(import_type or "file")},
            "goal": f"Imported context from {source_path.name}",
            "latest_response": "",
            "decisions": [],
            "models_used": [],
            "messages": [{"role": "system", "content": source_path.read_text(encoding='utf-8', errors='replace')[:12000]}],
            "context_history": [],
            "tests": {},
            "connectors": {},
            "audit": [],
        }
        target = write_capsule(payload)
        click.echo(json.dumps({"path": str(target), "source": payload.get("source", "file")}, indent=2))
        return
    if not source_name:
        raise click.ClickException("Provide a path or use --from <source>.")
    click.echo(json.dumps(_import_source_payload(source_name, project=project, repo=repo, file_name=file_name), indent=2))


@context.command("handoff")
@click.option("--to", "target", required=True, help="Target tool name")
@click.option("--session", "session_name", default="default", help="Session name to hand off")
@click.option("--context", "context_path", default=None, help="Existing capsule path")
def context_handoff(target: str, session_name: str, context_path: str | None) -> None:
    capsule_path = Path(context_path) if context_path else Path(str(_export_capsule(session_name)["path"]))
    capsule = read_capsule(capsule_path)
    handoff_path = write_handoff(capsule, target, workspace=_workspace_from_connections())
    click.echo(json.dumps({"target": target, "capsule": str(capsule_path), "handoff_path": str(handoff_path)}, indent=2))


@cli.group("automation", invoke_without_command=True)
@click.pass_context
def automation_group(ctx: click.Context) -> None:
    """Manage persistent, user-level automations."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@automation_group.group("startup", invoke_without_command=True)
@click.pass_context
def startup_group(ctx: click.Context) -> None:
    """Manage applications launched at user login."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@startup_group.command("add")
@click.argument("name")
@click.option("--command", "command_name", required=True)
@click.option("--arg", "args", multiple=True)
@click.option("--cwd", default=None)
@click.option("--url", default=None, help="Optional HTTP(S) URL to open after the app responds.")
@click.option("--wait-seconds", default=60, type=click.IntRange(0, 300))
def startup_add(name: str, command_name: str, args: tuple[str, ...], cwd: str | None, url: str | None, wait_seconds: int) -> None:
    from imos.startup import StartupManager
    if not click.confirm("Create a user-level login startup entry for this command?", default=False):
        raise click.ClickException("No startup entry was created.")
    try:
        result = StartupManager().create(name, command_name, list(args), cwd=cwd, url=url, wait_seconds=wait_seconds)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2))


@startup_group.command("list")
def startup_list() -> None:
    from imos.startup import StartupManager
    click.echo(json.dumps(StartupManager().list(), indent=2))


@startup_group.command("remove")
@click.argument("name")
def startup_remove(name: str) -> None:
    from imos.startup import StartupManager
    if not click.confirm(f"Remove the user-level startup entry '{name}'?", default=False):
        raise click.ClickException("No startup entry was removed.")
    if not StartupManager().remove(name):
        raise click.ClickException(f"Startup entry not found: {name}")
    click.echo(f"Removed startup entry: {name}")


@cli.group("agents", invoke_without_command=True)
@click.pass_context
def agents_group(ctx: click.Context) -> None:
    """Configure external AI agent command-line integrations."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@agents_group.command("add")
@click.argument("name")
@click.option("--command", "command_name", required=True, help="Agent executable, for example claude or agent.")
@click.option("--arg", "args", multiple=True, help="Fixed argument passed before the task prompt; repeat as needed.")
@click.option("--workspace", default=".", show_default=True)
@click.option("--prompt-mode", type=click.Choice(["argument", "stdin"]), default="argument")
@click.option("--timeout", "timeout_seconds", default=300, type=click.IntRange(10, 1800))
@click.option("--env", "env_refs", multiple=True, help="Map CHILD_NAME=EXISTING_ENV_VAR; secrets are not inherited automatically.")
@click.option("--trusted", is_flag=True, help="Allow this configured CLI to execute delegated tasks without per-task approval.")
def agents_add(name: str, command_name: str, args: tuple[str, ...], workspace: str, prompt_mode: str, timeout_seconds: int, env_refs: tuple[str, ...], trusted: bool) -> None:
    env_mapping = {}
    for value in env_refs:
        if "=" not in value:
            raise click.ClickException("Environment mappings must use CHILD_NAME=EXISTING_ENV_VAR.")
        child_name, env_name = value.split("=", 1)
        env_mapping[child_name.strip()] = env_name.strip()
    from imos.process_env import build_child_environment
    try:
        build_child_environment(env_mapping)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    save_adapter_config(name, {
        "name": name,
        "adapter_type": "agent",
        "provider": "generic_cli",
        "module": "imos.adapters.agents.cli_agent_adapter",
        "class_name": "CliAgentAdapter",
        "command": command_name,
        "args": list(args),
        "workspace": str(Path(workspace).expanduser().resolve()),
        "prompt_mode": prompt_mode,
        "timeout_seconds": timeout_seconds,
        "env": env_mapping,
        "trusted": trusted,
        "auto_connect": True,
    })
    click.echo(json.dumps({
        "name": name,
        "command": command_name,
        "workspace": str(Path(workspace).expanduser().resolve()),
        "trusted": trusted,
        "approval_required": not trusted,
    }, indent=2))


@agents_group.command("list")
def agents_list() -> None:
    rows = [
        {key: value for key, value in item.items() if key not in {"env", "api_key"}}
        for item in list_configured_adapters()
        if item.get("adapter_type") == "agent"
    ]
    click.echo(json.dumps(rows, indent=2))


@agents_group.command("test")
@click.argument("name")
def agents_test(name: str) -> None:
    async def _test():
        registry = AdapterRegistry()
        await registry.auto_discover()
        adapter = registry.get(name)
        if adapter is None or adapter.adapter_type != "agent":
            raise click.ClickException(f"Configured external agent not found: {name}")
        healthy = await adapter.health_check()
        click.echo(json.dumps({"name": name, "command": adapter.command, "installed": healthy, "workspace": adapter.workspace}, indent=2))
        if not healthy:
            raise click.ClickException("Agent CLI executable was not found on PATH.")
    asyncio.run(_test())


@agents_group.command("remove")
@click.argument("name")
def agents_remove(name: str) -> None:
    rows = [item for item in list_configured_adapters() if item.get("name") == name and item.get("adapter_type") == "agent"]
    if not rows:
        raise click.ClickException(f"Configured external agent not found: {name}")
    remove_adapter_config(name)
    click.echo(f"Removed external agent configuration: {name}")


@cli.group("browser", invoke_without_command=True)
@click.pass_context
def browser_group(ctx: click.Context) -> None:
    """Manage the authorized local browser connection."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@browser_group.command("attach")
@click.option("--cdp-url", default="http://127.0.0.1:9222", show_default=True)
def browser_attach(cdp_url: str) -> None:
    from imos.adapters.webapps.browser_adapter import BrowserAdapter
    try:
        BrowserAdapter._validate_cdp_endpoint(cdp_url)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    save_adapter_config("local_browser", {
        "name": "local_browser",
        "adapter_type": "webapp",
        "provider": "browser",
        "module": "imos.adapters.webapps.browser_adapter",
        "class_name": "BrowserAdapter",
        "cdp_url": cdp_url,
        "BROWSER_TYPE": "chromium",
        "auto_connect": False,
    })
    click.echo(json.dumps({"configured": True, "cdp_url": cdp_url, "note": "The endpoint must be a local Chromium debugging port. The browser must be started with remote debugging enabled."}, indent=2))


@browser_group.command("detach")
def browser_detach() -> None:
    remove_adapter_config("local_browser")
    click.echo("Removed the local browser attachment configuration. The default IMOS-managed browser will be used.")


@browser_group.command("tabs")
def browser_tabs() -> None:
    async def _tabs():
        registry = AdapterRegistry()
        await registry.auto_discover()
        adapter = registry.get("local_browser")
        if adapter is None:
            raise click.ClickException("Browser adapter is unavailable.")
        try:
            result = await adapter.list_tabs()
            click.echo(json.dumps(result, indent=2))
        finally:
            await adapter.disconnect()
    asyncio.run(_tabs())


@cli.group(invoke_without_command=True)
@click.pass_context
def skill(ctx: click.Context) -> None:
    """Install, inspect, trust, update, and remove local agent skills."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@skill.command("list")
def skill_list() -> None:
    from imos.skill_manager import SkillManager
    click.echo(json.dumps(SkillManager().list_skills(), indent=2))


@skill.command("install")
@click.argument("source_path", type=click.Path(exists=True, file_okay=False, path_type=Path))
def skill_install(source_path: Path) -> None:
    from imos.skill_manager import SkillManager
    try:
        record = SkillManager().install(source_path)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(record, indent=2))
    click.echo(f"Installed but not trusted. Review the code, then run: imos skill trust {record['name']}")


@skill.command("update")
@click.argument("source_path", type=click.Path(exists=True, file_okay=False, path_type=Path))
def skill_update(source_path: Path) -> None:
    from imos.skill_manager import SkillManager
    try:
        record = SkillManager().update(source_path)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(record, indent=2))
    click.echo(f"Updated {record['name']}; previous trust was revoked. Review it before trusting again.")


@skill.command("trust")
@click.argument("name")
@click.option("--yes", is_flag=True, help="Confirm that you reviewed this Python code and accept its process-level permissions.")
def skill_trust(name: str, yes: bool) -> None:
    from imos.skill_manager import SkillManager
    if not yes and not click.confirm(
        "This skill runs Python code with IMOS's process privileges. Have you reviewed the entire handler and its dependencies?",
        default=False,
    ):
        raise click.Abort()
    try:
        record = SkillManager().trust(name)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(record, indent=2))


@skill.command("untrust")
@click.argument("name")
def skill_untrust(name: str) -> None:
    from imos.skill_manager import SkillManager
    try:
        changed = SkillManager().untrust(name)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Skill trust revoked." if changed else "Skill was not trusted.")


@skill.command("remove")
@click.argument("name")
@click.option("--yes", is_flag=True, help="Skip the removal confirmation.")
def skill_remove(name: str, yes: bool) -> None:
    from imos.skill_manager import SkillManager
    if not yes and not click.confirm(f"Remove installed skill '{name}'?", default=False):
        raise click.Abort()
    try:
        removed = SkillManager().remove(name)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    if not removed:
        raise click.ClickException(f"Installed skill not found: {name}")
    click.echo(f"Removed skill {name}.")


@cli.group(invoke_without_command=True)
@click.pass_context
def mcp(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@mcp.command("install")
def mcp_install() -> None:
    click.echo(json.dumps(install_mcp_configs(), indent=2))


@mcp.command("add")
@click.argument("name")
@click.option("--transport", type=click.Choice(["stdio", "http"]), default="stdio", show_default=True)
@click.option("--command", "command_name", default=None, help="Executable for a stdio server.")
@click.option("--arg", "args", multiple=True, help="Argument for a stdio server; repeat as needed.")
@click.option("--url", default=None, help="URL for a Streamable HTTP MCP server.")
@click.option("--cwd", default=None, help="Working directory for a stdio server.")
@click.option("--env", "env_refs", multiple=True, help="Pass NAME=ENV_VAR to map a child-process variable to an existing environment variable.")
@click.option("--header-env", "header_refs", multiple=True, help="Pass HEADER=ENV_VAR for HTTP authentication without storing the secret.")
@click.option("--trusted", is_flag=True, help="Trust this MCP server; annotated read-only tools may run without per-call approval.")
def mcp_add(name: str, transport: str, command_name: str | None, args: tuple[str, ...], url: str | None, cwd: str | None, env_refs: tuple[str, ...], header_refs: tuple[str, ...], trusted: bool) -> None:
    from imos.mcp_client import save_mcp_server
    def parse_refs(values: tuple[str, ...]) -> dict[str, str]:
        output = {}
        for value in values:
            if "=" not in value:
                raise click.ClickException("Environment mappings must use NAME=ENV_VAR.")
            key, env_name = value.split("=", 1)
            if not key.strip() or not env_name.strip():
                raise click.ClickException("Environment mappings must contain both names.")
            output[key.strip()] = env_name.strip()
        return output
    config = {"name": name, "transport": transport, "command": command_name, "args": list(args), "url": url, "cwd": cwd, "env": parse_refs(env_refs), "headers_env": parse_refs(header_refs), "trusted": trusted}
    try:
        saved = save_mcp_server(config)
    except (ValueError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(saved, indent=2))


@mcp.command("list")
def mcp_list() -> None:
    from imos.mcp_client import load_mcp_servers
    rows = []
    for item in load_mcp_servers():
        rows.append({key: value for key, value in item.items() if key not in {"env", "headers", "headers_env"}} | {
            "credential_env_refs": sorted(set((item.get("env") or {}).values()) | set((item.get("headers_env") or {}).values()))
        })
    click.echo(json.dumps(rows, indent=2))


@mcp.command("remove")
@click.argument("name")
def mcp_remove(name: str) -> None:
    from imos.mcp_client import remove_mcp_server
    if not remove_mcp_server(name):
        raise click.ClickException(f"MCP server not found: {name}")
    click.echo(f"Removed MCP server configuration: {name}")


@mcp.command("test")
@click.argument("name")
def mcp_test(name: str) -> None:
    from imos.mcp_client import MCPClientManager, load_mcp_servers
    config = next((row for row in load_mcp_servers() if row.get("name") == name), None)
    if config is None:
        raise click.ClickException(f"MCP server not found: {name}")
    async def _test():
        async with MCPClientManager(configs=[config]) as manager:
            status = next((row for row in manager.list_status() if row["name"] == name), {"name": name, "connected": False, "error": "No status returned"})
            click.echo(json.dumps(status, indent=2))
            if not status.get("connected"):
                raise click.ClickException(f"MCP connection failed: {status.get('error', 'unknown error')}")
    asyncio.run(_test())


@mcp.command("tools")
@click.argument("name", required=False)
def mcp_tools(name: str | None) -> None:
    from imos.mcp_client import MCPClientManager, load_mcp_servers
    configs = [row for row in load_mcp_servers() if not name or row.get("name") == name]
    async def _list():
        async with MCPClientManager(configs=configs) as manager:
            click.echo(json.dumps([
                {"server": item["server"], "name": item["name"], "description": item["description"], "input_schema": item["input_schema"]}
                for item in manager.tools.values()
            ], indent=2))
            if name and not any(row.get("name") == name and row.get("connected") for row in manager.list_status()):
                raise click.ClickException(f"No tools discovered; check the connection for {name}.")
    asyncio.run(_list())


@cli.command()
def login() -> None:
    from imos import auth

    sys.exit(0 if auth.cmd_login() else 1)


@cli.command()
def logout() -> None:
    from imos import auth

    auth.cmd_logout()


@cli.command()
def whoami() -> None:
    from imos import auth

    auth.cmd_whoami_clerk()


@cli.command()
def dashboard() -> None:
    port = 7070
    try:
        from config.config import load_config

        port = int(load_config().get("dashboard", {}).get("port", 7070) or 7070)
    except Exception:
        port = 7070
    dashboard_url = f"http://127.0.0.1:{port}/"
    healthy = False
    try:
        response = httpx.get(f"{dashboard_url}api/status", timeout=2.0)
        healthy = response.status_code < 500
    except Exception:
        healthy = False

    if not healthy:
        launched_terminal = _launch_runtime_in_terminal()
        if not launched_terminal:
            subprocess.Popen(
                [sys.executable, str(_project_root() / "imos_server.py"), "--no-browser"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        for _ in range(20):
            try:
                response = httpx.get(f"{dashboard_url}api/status", timeout=2.0)
                if response.status_code < 500:
                    healthy = True
                    break
            except Exception:
                time.sleep(0.5)
    webbrowser.open(dashboard_url)
    if healthy:
        click.echo("Opened IMOS dashboard")
    elif _is_windows():
        click.echo("Opened IMOS dashboard and launched the runtime in a new terminal window")
    else:
        click.echo("Started IMOS dashboard and opened browser")


@cli.group(invoke_without_command=True)
@click.pass_context
def wake(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@wake.command("start")
def wake_start() -> None:
    click.echo(start_wake_service())


@wake.command("stop")
def wake_stop() -> None:
    click.echo(stop_wake_service())


@wake.command("status")
def wake_status_command() -> None:
    click.echo(json.dumps(wake_status(), indent=2))


@wake.command("install")
def wake_install() -> None:
    path = _install_autostart_file()
    result = start_wake_service()
    click.echo(json.dumps({"autostart": str(path), "service": result}, indent=2))


@wake.command("uninstall")
def wake_uninstall() -> None:
    removed = [str(path) for path in uninstall_autostart()]
    stopped = stop_wake_service()
    click.echo(json.dumps({"removed": removed, "service": stopped}, indent=2))


@cli.group(invoke_without_command=True)
@click.pass_context
def install(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@install.command("wake")
def install_wake_alias() -> None:
    path = _install_autostart_file()
    result = start_wake_service()
    click.echo(json.dumps({"autostart": str(path), "service": result}, indent=2))


@install.command("mcp")
def install_mcp_alias() -> None:
    click.echo(json.dumps(install_mcp_configs(), indent=2))


@cli.command()
def uninstall() -> None:
    removed_autostart = [str(path) for path in uninstall_autostart()]
    wake_result = stop_wake_service()
    removed_launchers = _remove_cli_launchers()
    removed_path = False
    if _is_windows():
        removed_path = _remove_windows_user_path_entry(Path.home() / "imos-bin")
    pip_result = _run_pip_uninstall()
    report = {
        "wake_service": wake_result,
        "removed_autostart": removed_autostart,
        "removed_launchers": removed_launchers,
        "removed_path_entry": removed_path,
        "pip_uninstall": pip_result,
        "repository_root": str(_project_root()),
        "note": "Local repo files and ~/.imos data were left in place.",
    }
    click.echo(json.dumps(report, indent=2))


@cli.group(invoke_without_command=True)
@click.pass_context
def palette(ctx: click.Context) -> None:
    if ctx.invoked_subcommand is None:
        click.echo(json.dumps(get_ui_config(), indent=2))


@palette.command("list")
def palette_list() -> None:
    click.echo(json.dumps(get_ui_config(), indent=2))


@palette.command("set")
@click.option("--shell", "shell_palette", default=None, help="Shell palette name")
@click.option("--dashboard", "dashboard_palette", default=None, help="Dashboard palette name")
def palette_set(shell_palette: str | None, dashboard_palette: str | None) -> None:
    updated = save_ui_config(shell_palette=shell_palette, dashboard_palette=dashboard_palette)
    click.echo(json.dumps(updated, indent=2))


def main(argv: list[str] | None = None) -> None:
    from imos.terminal_ui import install_click_theme

    install_click_theme()
    cli.main(args=argv, prog_name="imos", standalone_mode=False)


if __name__ == "__main__":
    main()
