from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests
from jsonschema import validate as validate_json_schema

from connectai.skills import SkillRegistry
from gateway_runtime.legacy_compat import AIModel, AdvancedTools, RequestRouter, UserDataStore
from autonomous_agent import AutonomousAgent, AutonomousToolsWrapper, MemorySystem
from gateway_runtime.auth import ClerkAuthManager
from gateway_runtime.catalog import ToolCatalog
from gateway_runtime.canvas_store import CanvasStore
from gateway_runtime.config import GatewayConfig, resolve_allowed_tool_names
from gateway_runtime.memory_store import MemoryStore
from gateway_runtime.media import OpenAIMediaBackend
from gateway_runtime.messaging import (
    DiscordWebhookConnector,
    SlackBotConnector,
    SlackWebhookConnector,
    TelegramConnector,
    WhatsAppTwilioConnector,
)
from gateway_runtime.node_pairing import NodePairingStore
from gateway_runtime.orchestrator import Orchestrator
from gateway_runtime.scheduler import CronScheduler
from gateway_runtime.sessions import SessionManager
from gateway_runtime.workflow_engine import WorkflowEngine
from gateway_runtime.workspace import WorkspaceLayout


@dataclass
class ToolExecutionResult:
    tool_name: str
    ok: bool
    output: Any


class AgentRuntime:
    def __init__(self, config: GatewayConfig, ai_model: Optional[Any] = None, skill_registry: Optional[SkillRegistry] = None):
        self.config = config
        self.service_state: Dict[str, Dict[str, Any]] = {
            "gateway": {"running": False, "host": config.host, "port": config.port},
            "dashboard": {"running": False, "host": config.dashboard_host, "port": config.dashboard_port},
        }
        self.workspace = WorkspaceLayout(config.workspace_root)
        self.workspace.bootstrap()
        self.media = OpenAIMediaBackend(self.workspace.root)
        self.auth = ClerkAuthManager(self.workspace.root, config.clerk_publishable_key, config.auth_enabled, config.webhook_bearer_token)
        self.sessions = SessionManager(self.workspace.sessions_dir)
        self.memory = MemoryStore(self.workspace.memory_dir)
        self.catalog = ToolCatalog()
        self.skill_registry = skill_registry or SkillRegistry(self.workspace.root)
        self.skill_load_errors = []
        self.skill_handlers = {}
        for loaded_skill in self.skill_registry.load_all():
            try:
                tool_name = self.catalog.register_skill(loaded_skill)
                self.skill_handlers[tool_name] = loaded_skill
            except Exception as exc:
                self.skill_load_errors.append({"skill": loaded_skill.name, "error": str(exc)})
        self.skill_load_errors.extend(self.skill_registry.load_errors)
        self.ai = ai_model or AIModel()
        self.router = RequestRouter()
        self.data_store = UserDataStore()
        self.agent_memory = MemorySystem()
        self.agent = AutonomousAgent(
            ai_model=self.ai,
            tools=AutonomousToolsWrapper(AdvancedTools, self.data_store, self.ai),
            memory=self.agent_memory,
            emit_callback=None,
        )
        self.cron_path = self.workspace.cron_dir / "jobs.json"
        self.canvas = CanvasStore(self.workspace.canvas_dir / "state.json")
        self.nodes = NodePairingStore(self.workspace.nodes_dir / "nodes.json")
        self.orchestrator = Orchestrator(self.workspace.orchestration_dir / "jobs.json", self._handle_job)
        self.orchestrator.start()
        self.scheduler = CronScheduler(self._load_cron_jobs, self._save_cron_jobs, self.orchestrator.submit)
        self.scheduler.start()
        self.workflows = WorkflowEngine(self.workspace.workflows_dir, self._workflow_tool_executor)
        self.telegram: Optional[TelegramConnector] = None
        self.discord: Optional[DiscordWebhookConnector] = None
        self.slack: Optional[SlackWebhookConnector] = None
        self.slack_bot: Optional[SlackBotConnector] = None
        self.whatsapp: Optional[WhatsAppTwilioConnector] = None
        if self.config.provider_default and hasattr(self.ai, "_select_provider"):
            self.ai._select_provider(preferred=self.config.provider_default)
        if self.config.telegram_bot_token:
            self.telegram = TelegramConnector(self.config.telegram_bot_token, self._handle_connector_message)
            self.telegram.start()
        if self.config.discord_webhooks:
            self.discord = DiscordWebhookConnector(self.config.discord_webhooks)
        if self.config.slack_webhooks:
            self.slack = SlackWebhookConnector(self.config.slack_webhooks)
        if self.config.slack_bot_token and self.config.slack_signing_secret:
            self.slack_bot = SlackBotConnector(self.config.slack_bot_token, self.config.slack_signing_secret, self._handle_connector_message)
        if self.config.whatsapp_account_sid and self.config.whatsapp_auth_token and self.config.whatsapp_from_number:
            self.whatsapp = WhatsAppTwilioConnector(
                self.config.whatsapp_account_sid,
                self.config.whatsapp_auth_token,
                self.config.whatsapp_from_number,
                self._handle_connector_message,
            )

    def ensure_default_session(self) -> str:
        existing = self.sessions.list()
        if existing:
            return existing[0]["id"]
        return self.sessions.create(name="default", profile="coding").id

    def _agent_system_prompt(self) -> str:
        parts: List[str] = []
        for name in ["SOUL.md", "AGENTS.md", "TOOLS.md"]:
            path = self.workspace.root / name
            if path.exists():
                parts.append(path.read_text(encoding="utf-8"))
        return "\n\n".join(parts)

    def allowed_tools_for_session(self, session_id: str) -> set[str]:
        session = self.sessions.require(session_id)
        policy = self.config.agent_policy(session.name)
        return resolve_allowed_tool_names(
            profile=session.profile or policy.profile,
            config_allow=self.config.tools_allow,
            config_deny=self.config.tools_deny,
            policy_allow=policy.allow,
            policy_deny=policy.deny,
            known_names=self.catalog.names(),
            group_map=self.catalog.group_map(),
        )

    def run_turn(
        self,
        session_id: str,
        user_text: str,
        max_rounds: int = 4,
        on_chunk: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        session = self.sessions.require(session_id)
        self.sessions.append_message(session.id, "user", user_text)
        self.sessions.set_status(session.id, "running")
        self.memory.remember("user", session.id, user_text, {"role": "user"})
        history = [
            {"role": row["role"], "content": row["content"]}
            for row in self.sessions.history(session.id, limit=20)
            if row.get("role") in {"user", "assistant"}
        ]
        route = self.router.route(user_text, self.ai, history[-6:])

        try:
            if route.mode == "tool":
                result = self.execute_tool(session.id, route.tool_name, route.tool_args)
                if not result.ok:
                    self.sessions.set_status(session.id, "error")
                    return {"ok": False, "error": str(result.output), "tool_name": route.tool_name, "session_id": session.id}
                content = str(result.output)
                self.memory.remember("tool", session.id, f"{route.tool_name}: {content}", {"tool_name": route.tool_name, "ok": True})
            elif route.mode == "agent":
                content = self.agent.execute_goal(user_text)
            else:
                messages: List[Dict[str, Any]] = [{"role": "system", "content": AIModel.SYSTEM_PROMPT}]
                messages.extend(history[-10:])
                content = self.ai.stream_chat(messages, on_chunk=on_chunk) if hasattr(self.ai, "stream_chat") else ""
                if not content or not content.strip():
                    response = self.ai.chat(messages)
                    if response.get("error"):
                        self.sessions.set_status(session.id, "error")
                        return {"ok": False, "error": response["error"], "session_id": session.id}
                    content = str(response.get("choices", [{}])[0].get("message", {}).get("content", "") or "").strip()

            self.sessions.append_message(session.id, "assistant", content)
            self.sessions.set_status(session.id, "idle")
            self.memory.remember("assistant", session.id, content, {"role": "assistant", "route": route.mode})
            return {"ok": True, "session_id": session.id, "content": content, "mode": route.mode}
        except Exception as exc:
            self.sessions.set_status(session.id, "error")
            return {"ok": False, "error": str(exc), "session_id": session.id, "mode": route.mode}

    def run_turn_stream(
        self,
        session_id: str,
        user_text: str,
        max_rounds: int = 4,
        on_chunk: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        return self.run_turn(session_id, user_text, max_rounds=max_rounds, on_chunk=on_chunk)

    def _tool_is_allowed(self, session_id: str, tool_name: str, args: Optional[Dict[str, Any]] = None) -> bool:
        # A local session message is an internal session operation, not an
        # external messaging action. External channel sends remain gated by
        # the messaging group.
        policy_tool_name = tool_name
        if tool_name == "message_send" and str((args or {}).get("target", "")).startswith("session:"):
            policy_tool_name = "sessions_send"
        try:
            session = self.sessions.require(session_id)
        except Exception:
            return False
        configured_agent = next(
            (agent for agent in self.config.agents if agent.name == session.profile),
            None,
        )
        if configured_agent is None:
            configured_agent = next(
                (agent for agent in self.config.agents if agent.name == "default"),
                None,
            )
        policy = configured_agent.tools if configured_agent else None
        profile = (policy.profile if policy else session.profile) or "coding"
        policy_allow = policy.allow if policy else []
        policy_deny = policy.deny if policy else []
        allowed = resolve_allowed_tool_names(
            profile=profile,
            config_allow=self.config.tools_allow,
            config_deny=self.config.tools_deny,
            policy_allow=policy_allow,
            policy_deny=policy_deny,
            known_names=self.catalog.names(),
            group_map=self.catalog.group_map(),
        )
        return policy_tool_name in allowed

    def execute_tool(self, session_id: str, tool_name: str, args: Dict[str, Any]) -> ToolExecutionResult:
        if not self._tool_is_allowed(session_id, tool_name, args):
            return ToolExecutionResult(
                tool_name,
                False,
                f"tool blocked by configured policy: {tool_name}",
            )
        try:
            if tool_name in self.skill_handlers:
                loaded_skill = self.skill_handlers[tool_name]
                skill_args = args or {}
                validate_json_schema(instance=skill_args, schema=loaded_skill.schema)
                skill_output = loaded_skill.handler(skill_args)
                skill_ok = not (isinstance(skill_output, dict) and skill_output.get("ok") is False)
                return ToolExecutionResult(tool_name, skill_ok, skill_output)
            if tool_name == "sessions_list":
                return ToolExecutionResult(tool_name, True, self.sessions.list())
            if tool_name == "sessions_history":
                return ToolExecutionResult(tool_name, True, self.sessions.history(args["session_id"], int(args.get("limit", 30))))
            if tool_name == "sessions_send":
                self.sessions.append_message(args["session_id"], "user", args["content"])
                return ToolExecutionResult(tool_name, True, {"queued": True, "session_id": args["session_id"]})
            if tool_name in {"sessions_spawn", "subagents"}:
                child = self.sessions.spawn(args["parent_id"], args["name"], str(args.get("profile", "coding")))
                return ToolExecutionResult(tool_name, True, {"session_id": child.id, "name": child.name, "profile": child.profile})
            if tool_name == "sessions_yield":
                self.sessions.set_status(args["session_id"], "yielded")
                return ToolExecutionResult(tool_name, True, {"session_id": args["session_id"], "status": "yielded"})
            if tool_name == "session_status":
                return ToolExecutionResult(tool_name, True, self.sessions.status(args["session_id"]))
            if tool_name == "memory_search":
                return ToolExecutionResult(tool_name, True, self.memory.search(args["query"], int(args.get("limit", 8))))
            if tool_name == "memory_get":
                return ToolExecutionResult(tool_name, True, self.memory.get_recent(str(args.get("session_id", "")), int(args.get("limit", 10))))
            if tool_name == "web_fetch":
                response = requests.get(args["url"], timeout=10)
                preview = response.text[:4000] if response.ok else f"http {response.status_code}"
                return ToolExecutionResult(tool_name, response.ok, preview)
            if tool_name == "x_search":
                return ToolExecutionResult(tool_name, False, "X search is not configured in this local build")
            if tool_name == "canvas_present":
                return ToolExecutionResult(tool_name, True, self.canvas.present(args["content"], str(args.get("title", "Canvas Card")), str(args.get("kind", "note"))))
            if tool_name == "canvas_eval":
                return ToolExecutionResult(tool_name, True, self.canvas.evaluate(args["expression"]))
            if tool_name == "canvas_snapshot":
                return ToolExecutionResult(tool_name, True, self.canvas.snapshot())
            if tool_name == "cron_list":
                return ToolExecutionResult(tool_name, True, self._load_cron_jobs())
            if tool_name == "cron_add":
                jobs = self._load_cron_jobs()
                jobs = [job for job in jobs if job.get("name") != args["name"]]
                jobs.append(
                    {
                        "name": args["name"],
                        "schedule": args["schedule"],
                        "prompt": args["prompt"],
                        "session_id": session_id,
                        "created_at": self._now(),
                        "last_run": "",
                        "next_run": "",
                    }
                )
                self._save_cron_jobs(jobs)
                return ToolExecutionResult(tool_name, True, {"saved": True, "name": args["name"]})
            if tool_name == "cron_remove":
                jobs = [job for job in self._load_cron_jobs() if job.get("name") != args["name"]]
                self._save_cron_jobs(jobs)
                return ToolExecutionResult(tool_name, True, {"removed": True, "name": args["name"]})
            if tool_name == "gateway_status":
                return ToolExecutionResult(tool_name, True, self.gateway_status())
            if tool_name == "gateway_restart":
                return ToolExecutionResult(tool_name, True, {"restart_requested": True, "note": "Manual process restart required in local mode"})
            if tool_name == "config_schema_lookup":
                return ToolExecutionResult(tool_name, True, self.config_lookup(args["path"]))
            if tool_name == "workflows_list":
                return ToolExecutionResult(tool_name, True, self.workflows.list_workflows())
            if tool_name == "workflow_run":
                return ToolExecutionResult(tool_name, True, self.workflows.run_named(args["name"], args.get("payload", {}), session_id=session_id))
            if tool_name == "webhook_trigger":
                return ToolExecutionResult(tool_name, True, self.workflows.trigger_webhook(args["name"], args.get("payload", {}), session_id=session_id))
            if tool_name == "nodes_list":
                return ToolExecutionResult(tool_name, True, self.nodes.list_nodes())
            if tool_name == "node_pair":
                return ToolExecutionResult(tool_name, True, self.nodes.create_pairing(str(args.get("label", "mobile"))))
            if tool_name == "node_notify":
                return ToolExecutionResult(tool_name, True, self.nodes.notify(args["node_id"], args["message"]))
            if tool_name == "node_capture_screen":
                return ToolExecutionResult(tool_name, True, {"node_id": args["node_id"], "screen": self.nodes.screen(args["node_id"])})
            if tool_name == "node_capture_camera":
                return ToolExecutionResult(tool_name, True, {"node_id": args["node_id"], "camera": self.nodes.camera(args["node_id"])})
            if tool_name == "node_location":
                return ToolExecutionResult(tool_name, True, self.nodes.location(args["node_id"]))
            if tool_name == "message_send":
                return ToolExecutionResult(tool_name, True, self._send_message(args["target"], args["content"]))
            if tool_name == "image_generate":
                return ToolExecutionResult(tool_name, True, self.media.generate_image(args["prompt"], args.get("size", "1024x1024")))
            if tool_name == "image_analyze":
                return ToolExecutionResult(tool_name, True, self.media.analyze_image(args["path"], args.get("prompt", "Describe this image.")))
            if tool_name == "tts":
                return ToolExecutionResult(tool_name, True, self.media.text_to_speech(args["text"], args.get("voice", "marin")))
            if tool_name in {"music_generate", "video_generate"}:
                return ToolExecutionResult(tool_name, False, f"{tool_name} requires a configured media provider; no compatible provider is configured yet")
            normalized_args = self._normalize_tool_args(tool_name, args)
            return ToolExecutionResult(tool_name, True, AdvancedTools.execute_tracked(tool_name, normalized_args, ai_model=self.ai))
        except Exception as exc:
            return ToolExecutionResult(tool_name, False, str(exc))

    def gateway_status(self) -> Dict[str, Any]:
        recent_memory = self.memory.get_recent(limit=20)
        tool_rows = self.catalog.list()
        stubbed_tools = [row["name"] for row in tool_rows if not row.get("implemented", False)]
        return {
            "workspace_root": str(self.workspace.root),
            "deployment_mode": self.config.deployment_mode,
            "auth_required": self.auth.requires_auth(self.config.deployment_mode),
            "signed_in": self.auth.is_signed_in(),
            "current_user": self.auth.current_user(),
            "session_count": len(self.sessions.list()),
            "provider": getattr(self.ai, "provider", ""),
            "provider_error": getattr(self.ai, "_provider_error", ""),
            "tool_count": len(self.catalog.names()),
            "implemented_tool_count": len([row for row in tool_rows if row.get("implemented", False)]),
            "stubbed_tool_count": len(stubbed_tools),
            "stubbed_tools": stubbed_tools,
            "memory_entries": len(recent_memory),
            "recent_memory_kinds": [row.get("kind", "") for row in recent_memory[-5:]],
            "node_count": len(self.nodes.list_nodes()),
            "canvas_cards": len(self.canvas.snapshot().get("cards", [])),
            "job_count": len(self.orchestrator.jobs()),
            "telegram_enabled": bool(self.telegram),
            "discord_enabled": bool(self.discord),
            "slack_enabled": bool(self.slack),
            "slack_bot_enabled": bool(self.slack_bot),
            "whatsapp_enabled": bool(self.whatsapp),
            "cron_count": len(self._load_cron_jobs()),
            "workflow_count": len(self.workflows.list_workflows()),
            "services": self.service_state,
        }

    def integration_snapshot(self) -> Dict[str, Any]:
        return {
            "github": {"connected": bool(Path(self.config.config_path).resolve().parent.joinpath(".env").exists() and os.getenv("GITHUB_TOKEN", "").strip())},
            "telegram": {"connected": bool(self.config.telegram_bot_token), "default_chat_id": self.config.telegram_default_chat_id},
            "slack_webhooks": {"connected": bool(self.config.slack_webhooks), "names": list(self.config.slack_webhooks.keys())},
            "slack_bot": {"connected": bool(self.config.slack_bot_token and self.config.slack_signing_secret)},
            "discord": {"connected": bool(self.config.discord_webhooks), "names": list(self.config.discord_webhooks.keys())},
            "whatsapp": {"connected": bool(self.config.whatsapp_account_sid and self.config.whatsapp_auth_token and self.config.whatsapp_from_number)},
        }

    def provider_snapshot(self) -> Dict[str, Any]:
        items = self.ai.get_provider_status() if hasattr(self.ai, "get_provider_status") else []
        selected = next((item for item in items if item.get("selected") == "yes"), None)
        return {
            "items": items,
            "selected_provider": getattr(self.ai, "provider", "") or "",
            "selected_model": getattr(self.ai, "model_name", "") or "",
            "provider_error": getattr(self.ai, "_provider_error", "") or "",
            "default_provider": self.config.provider_default or os.getenv("AI_PROVIDER", "").strip().lower(),
            "selected": selected or {},
        }

    def save_provider_config(self, provider_name: str, api_key: str = "", model: str = "") -> Dict[str, Any]:
        provider_name = str(provider_name or "").strip().lower()
        settings = getattr(self.ai, "PROVIDER_SETTINGS", {}).get(provider_name, {})
        if not settings:
            raise RuntimeError(f"unknown provider: {provider_name}")
        updates: Dict[str, str] = {"AI_PROVIDER": provider_name}
        env_key = str(settings.get("env_key", "")).strip()
        model_attr = str(settings.get("model_attr", "")).strip()
        if env_key and api_key:
            updates[env_key] = api_key
        if model_attr and model:
            updates[model_attr] = model
        if hasattr(self.ai, "_write_env_values"):
            self.ai._write_env_values(updates)
        for key, value in updates.items():
            os.environ[key] = value
        if hasattr(self.ai, "_select_provider"):
            self.ai._select_provider(preferred=provider_name, allow_fallback=False)
        if self.ai.provider != provider_name:
            raise RuntimeError(self.ai._provider_error or f"provider {provider_name} is not ready")
        self.config.provider_default = provider_name
        return {"ok": True, "provider": self.ai.provider, "model": self.ai.model_name}

    def save_integration(self, kind: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        config_data: Dict[str, Any] = {}
        if self.config.config_path.exists():
            try:
                config_data = json.loads(self.config.config_path.read_text(encoding="utf-8"))
            except Exception:
                config_data = {}
        messaging = config_data.setdefault("messaging", {})

        if kind == "telegram":
            messaging["telegram_bot_token"] = str(payload.get("bot_token", "")).strip()
            messaging["telegram_default_chat_id"] = str(payload.get("default_chat_id", "")).strip()
        elif kind == "slack_webhook":
            hooks = messaging.setdefault("slack_webhooks", {})
            hooks[str(payload.get("name", "default")).strip() or "default"] = str(payload.get("webhook_url", "")).strip()
        elif kind == "slack_bot":
            messaging["slack_bot_token"] = str(payload.get("bot_token", "")).strip()
            messaging["slack_signing_secret"] = str(payload.get("signing_secret", "")).strip()
        elif kind == "discord":
            hooks = messaging.setdefault("discord_webhooks", {})
            hooks[str(payload.get("name", "default")).strip() or "default"] = str(payload.get("webhook_url", "")).strip()
        elif kind == "whatsapp":
            messaging["whatsapp_account_sid"] = str(payload.get("account_sid", "")).strip()
            messaging["whatsapp_auth_token"] = str(payload.get("auth_token", "")).strip()
            messaging["whatsapp_from_number"] = str(payload.get("from_number", "")).strip()
        elif kind == "github":
            env_path = Path(self.config.config_path).resolve().parent / ".env"
            token = str(payload.get("token", "")).strip()
            lines: List[str] = []
            if env_path.exists():
                lines = env_path.read_text(encoding="utf-8").splitlines()
            updated = False
            output: List[str] = []
            for line in lines:
                if line.startswith("GITHUB_TOKEN="):
                    output.append(f"GITHUB_TOKEN={token}")
                    updated = True
                else:
                    output.append(line)
            if not updated:
                output.append(f"GITHUB_TOKEN={token}")
            env_path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
            os.environ["GITHUB_TOKEN"] = token
            return {"ok": True, "kind": kind, "saved": True}
        else:
            raise RuntimeError(f"unsupported integration kind: {kind}")

        self.config.config_path.write_text(json.dumps(config_data, indent=2), encoding="utf-8")
        self._refresh_integration_runtime(config_data)
        return {"ok": True, "kind": kind, "saved": True}

    def _refresh_integration_runtime(self, config_data: Dict[str, Any]):
        messaging = config_data.get("messaging", {}) if isinstance(config_data.get("messaging"), dict) else {}
        self.config.telegram_bot_token = str(messaging.get("telegram_bot_token", "")).strip()
        self.config.telegram_default_chat_id = str(messaging.get("telegram_default_chat_id", "")).strip()
        self.config.discord_webhooks = {
            str(key): str(value)
            for key, value in (messaging.get("discord_webhooks", {}) or {}).items()
            if str(key).strip() and str(value).strip()
        }
        self.config.slack_webhooks = {
            str(key): str(value)
            for key, value in (messaging.get("slack_webhooks", {}) or {}).items()
            if str(key).strip() and str(value).strip()
        }
        self.config.slack_bot_token = str(messaging.get("slack_bot_token", "")).strip()
        self.config.slack_signing_secret = str(messaging.get("slack_signing_secret", "")).strip()
        self.config.whatsapp_account_sid = str(messaging.get("whatsapp_account_sid", "")).strip()
        self.config.whatsapp_auth_token = str(messaging.get("whatsapp_auth_token", "")).strip()
        self.config.whatsapp_from_number = str(messaging.get("whatsapp_from_number", "")).strip()
        if self.telegram:
            self.telegram.stop()
        self.telegram = None
        self.discord = DiscordWebhookConnector(self.config.discord_webhooks) if self.config.discord_webhooks else None
        self.slack = SlackWebhookConnector(self.config.slack_webhooks) if self.config.slack_webhooks else None
        self.slack_bot = (
            SlackBotConnector(self.config.slack_bot_token, self.config.slack_signing_secret, self._handle_connector_message)
            if self.config.slack_bot_token and self.config.slack_signing_secret
            else None
        )
        self.whatsapp = (
            WhatsAppTwilioConnector(
                self.config.whatsapp_account_sid,
                self.config.whatsapp_auth_token,
                self.config.whatsapp_from_number,
                self._handle_connector_message,
            )
            if self.config.whatsapp_account_sid and self.config.whatsapp_auth_token and self.config.whatsapp_from_number
            else None
        )
        if self.config.telegram_bot_token:
            self.telegram = TelegramConnector(self.config.telegram_bot_token, self._handle_connector_message)
            self.telegram.start()

    def config_lookup(self, path: str) -> Any:
        schema = {
            "gateway.host": self.config.host,
            "gateway.port": self.config.port,
            "gateway.dashboard_port": self.config.dashboard_port,
            "workspace.root": str(self.config.workspace_root),
            "provider.default": self.config.provider_default,
            "tools.allow": self.config.tools_allow,
            "tools.deny": self.config.tools_deny,
            "messaging.telegram_bot_token": bool(self.config.telegram_bot_token),
            "messaging.telegram_default_chat_id": self.config.telegram_default_chat_id,
            "messaging.discord_webhooks": list(self.config.discord_webhooks.keys()),
            "messaging.slack_webhooks": list(self.config.slack_webhooks.keys()),
            "messaging.slack_bot_token": bool(self.config.slack_bot_token),
            "messaging.slack_signing_secret": bool(self.config.slack_signing_secret),
            "messaging.whatsapp_account_sid": bool(self.config.whatsapp_account_sid),
            "messaging.whatsapp_from_number": self.config.whatsapp_from_number,
            "workflows.list": [item["name"] for item in self.workflows.list_workflows()],
            "auth.enabled": self.config.auth_enabled,
            "auth.clerk_publishable_key": bool(self.config.clerk_publishable_key),
            "auth.webhook_bearer_token": bool(self.config.webhook_bearer_token),
        }
        return schema.get(path, None)

    def _load_cron_jobs(self) -> List[Dict[str, Any]]:
        if not self.cron_path.exists():
            return []
        try:
            return json.loads(self.cron_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_cron_jobs(self, jobs: List[Dict[str, Any]]):
        self.cron_path.write_text(json.dumps(jobs, indent=2), encoding="utf-8")

    def _now(self) -> str:
        from datetime import datetime

        return datetime.now().isoformat()

    def _normalize_tool_args(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        normalized = dict(args)
        path_keys = {"path", "directory", "source", "destination", "cwd"}
        if tool_name in {
            "read_file",
            "write_file",
            "create_directory",
            "list_directory",
            "search_files",
            "file_operations",
            "observe_environment",
            "run_shell_command",
        }:
            for key in path_keys:
                value = normalized.get(key)
                if isinstance(value, str) and value and not Path(value).is_absolute():
                    normalized[key] = str((self.workspace.root / value).resolve())
        return normalized

    def _send_message(self, target: str, content: str) -> Dict[str, Any]:
        if target.startswith("telegram:"):
            if not self.telegram:
                raise RuntimeError("telegram connector is not configured")
            chat_id = target.split(":", 1)[1]
            return self.telegram.send_message(chat_id, content)
        if target.startswith("discord:"):
            if not self.discord:
                raise RuntimeError("discord connector is not configured")
            webhook_name = target.split(":", 1)[1]
            return self.discord.send_message(webhook_name, content)
        if target.startswith("slack:"):
            channel_or_name = target.split(":", 1)[1]
            if self.slack_bot and (channel_or_name.startswith("C") or channel_or_name.startswith("D")):
                return self.slack_bot.send_message(channel_or_name, content)
            if self.slack:
                return self.slack.send_message(channel_or_name, content)
            raise RuntimeError("slack connector is not configured")
        if target.startswith("whatsapp:"):
            if not self.whatsapp:
                raise RuntimeError("whatsapp connector is not configured")
            number = target.split(":", 1)[1]
            if not number.startswith("whatsapp:"):
                number = f"whatsapp:{number}"
            return self.whatsapp.send_message(number, content)
        if target.startswith("session:"):
            session_id = target.split(":", 1)[1]
            self.sessions.append_message(session_id, "assistant", content)
            return {"delivered": True, "target": target}
        raise RuntimeError(f"unsupported messaging target: {target}")

    def _handle_connector_message(self, payload: Dict[str, Any]):
        connector = payload.get("connector", "connector")
        target_id = payload.get("chat_id") or payload.get("user_id") or "default"
        session_name = f"{connector}_{target_id}"
        session = next((row for row in self.sessions.list() if row["name"] == session_name), None)
        if session:
            session_id = session["id"]
        else:
            session_id = self.sessions.create(name=session_name, profile="messaging", target=f"{connector}:{target_id}").id
        job = self.orchestrator.submit("connector_message", {"session_id": session_id, "text": payload.get("text", ""), "target": f"{connector}:{target_id}"})
        self.memory.remember("connector", session_id, payload.get("text", ""), {"connector": connector, "job_id": job["job_id"]})

    def _handle_job(self, job_type: str, payload: Dict[str, Any]) -> Any:
        if job_type == "connector_message":
            result = self.run_turn(payload["session_id"], payload["text"])
            if result.get("ok") and result.get("content") and payload.get("target"):
                self._send_message(payload["target"], result["content"])
            return result
        if job_type == "run_prompt":
            session_id = payload.get("session_id") or self.ensure_default_session()
            return self.run_turn(session_id, payload["text"])
        if job_type == "workflow_run":
            session_id = payload.get("session_id") or self.ensure_default_session()
            return self.workflows.run_named(payload["name"], payload.get("payload", {}), session_id=session_id)
        raise RuntimeError(f"unknown job type: {job_type}")

    def handle_slack_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.slack_bot:
            raise RuntimeError("slack bot mode is not configured")
        return self.slack_bot.handle_event(payload)

    def handle_whatsapp_inbound(self, form: Dict[str, Any]) -> Dict[str, Any]:
        if not self.whatsapp:
            raise RuntimeError("whatsapp connector is not configured")
        return self.whatsapp.handle_inbound(form)

    def set_service_state(self, name: str, running: bool, host: str = "", port: int = 0):
        row = self.service_state.setdefault(name, {})
        row["running"] = bool(running)
        if host:
            row["host"] = host
        if port:
            row["port"] = int(port)

    def _workflow_tool_executor(self, tool_name: str, args: Dict[str, Any]) -> Any:
        session_id = self.ensure_default_session()
        result = self.execute_tool(session_id, tool_name, args)
        if not result.ok:
            raise RuntimeError(str(result.output))
        return result.output

    def _finalize_assistant_content(
        self,
        messages: List[Dict[str, Any]],
        message: Dict[str, Any],
        on_chunk: Optional[Callable[[str], None]] = None,
    ) -> str:
        fallback = str(message.get("content", "") or "").strip()
        if not on_chunk or not hasattr(self.ai, "stream_chat"):
            return fallback
        try:
            streamed = str(self.ai.stream_chat(messages, on_chunk=on_chunk) or "").strip()
            if streamed:
                return streamed
        except Exception:
            pass
        if fallback:
            on_chunk(fallback)
        return fallback

    def node_manifest(self) -> Dict[str, Any]:
        return {
            "name": "CONNECT Node Contract",
            "version": 1,
            "pairing": {
                "create": "POST /api/node/pair {label}",
                "register": "POST /api/node/register {pair_code,pair_secret,node_name,platform}",
            },
            "updates": {
                "authorization": "Authorization: Bearer <node_token>",
                "screen": "POST /api/node/screen {node_id,screen,node_token}",
                "camera": "POST /api/node/camera {node_id,camera,node_token}",
                "location": "POST /api/node/location {node_id,location,node_token}",
            },
            "security": {
                "pairing_ttl_seconds": 300,
                "pair_secret_storage": "sha256",
                "node_token_storage": "sha256",
                "updates_require_node_token": True,
            },
            "polling": {
                "nodes": "GET /api/nodes",
                "canvas": "GET /api/canvas",
                "status": "GET /api/status",
            },
        }
