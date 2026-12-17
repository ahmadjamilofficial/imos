from __future__ import annotations

import asyncio
import inspect
import re
import time
from pathlib import Path
from typing import Any

from connectai.ops import AuditLogger

from imos.config import merged_settings
from imos.context import IMOSContextManager
from imos.models import IMOSResult, IMOSTask, OrchestratorResult
from imos.registry import AdapterRegistry
from imos.router import TaskRouter
from imos.synthesizer import ResultSynthesizer


class IMOSOrchestrator:
    def __init__(self, registry: AdapterRegistry | None = None) -> None:
        self.registry = registry or AdapterRegistry()
        self.settings = merged_settings()
        self.audit = self._build_audit_logger()
        self.context_manager = IMOSContextManager()
        synthesis_name = self.settings.get("result_synthesis_model")
        self.synthesis_adapter = self.registry.get(synthesis_name) if synthesis_name and synthesis_name != "auto" else None
        if self.synthesis_adapter is None:
            models = self.registry.get_by_type("model")
            self.synthesis_adapter = models[0] if models else None
        self.router = TaskRouter(self.registry, self.settings, synthesis_adapter=self.synthesis_adapter)
        self.synthesizer = ResultSynthesizer(self.synthesis_adapter)

    def _build_audit_logger(self) -> AuditLogger:
        for root in (Path.home() / ".imos" / "logs", Path.cwd() / ".imos" / "logs"):
            try:
                logger = AuditLogger(root)
                logger.append("imos_bootstrap", "audit_ready", {})
                return logger
            except Exception:
                continue
        return AuditLogger(Path.cwd() / "imos_logs")

    async def run(self, user_prompt: str, context: dict | None = None) -> OrchestratorResult:
        started = time.perf_counter()
        context = dict(context or {})
        persisted_context = {
            key: value for key, value in context.items()
            if not key.startswith("_") and not callable(value)
        }
        memory_retriever = getattr(self.context_manager, "retrieve_memories", None)
        relevant_memories = memory_retriever(user_prompt) if callable(memory_retriever) else []
        context["_memory_manager"] = self.context_manager
        if relevant_memories:
            context["user_memories"] = relevant_memories
        self.audit.append("imos_prompt", user_prompt, {"context": persisted_context})
        if self._is_high_risk(user_prompt) and not context.get("confirm"):
            approval_callback = context.get("_request_confirmation")
            approved = False
            if callable(approval_callback):
                approval = approval_callback(
                    "agent task",
                    "the request may delete data, change system settings, or perform another high-impact action",
                    {"prompt": user_prompt},
                )
                if inspect.isawaitable(approval):
                    approval = await approval
                approved = bool(approval)
            if not approved:
                raise PermissionError("High-risk IMOS task requires explicit user confirmation.")
            context["_prompt_confirmed"] = True

        from imos.agent_loop import AgentLoop

        selected_model = self.synthesis_adapter
        model_adapters = self.registry.get_by_type("model")
        requested_targets = context.get("target_adapters", [])
        if isinstance(requested_targets, str):
            requested_targets = [item.strip() for item in requested_targets.split(",") if item.strip()]
        requested_model = context.get("model_adapter") or context.get("model")
        if requested_model:
            selected_model = next(
                (
                    adapter for adapter in model_adapters
                    if adapter.name == requested_model
                    or str(getattr(adapter, "config", {}).get("model", "")) == requested_model
                    or getattr(adapter, "provider_name", "") == requested_model
                ),
                selected_model,
            )
        elif requested_targets:
            selected_model = next(
                (adapter for adapter in model_adapters if adapter.name in requested_targets),
                selected_model,
            )
        agent_loop = AgentLoop(self.registry, selected_model) if selected_model else None
        if agent_loop is not None and agent_loop.supported:
            agent_result = await agent_loop.run(user_prompt, context=context)
            self.audit.append(
                "imos_agent_result",
                agent_result.final_response,
                {
                    "adapters": agent_result.adapters_used,
                    "steps": agent_result.metadata.get("steps", 0),
                    "completed": agent_result.metadata.get("completed", False),
                },
            )
            self.context_manager.add_entry(user_prompt, self._safe_result_records(agent_result.subtask_results), persisted_context)
            if self.settings.get("auto_notify"):
                await self._fan_out_notifications(agent_result.final_response)
            return agent_result

        if not context.get("allow_legacy_router"):
            provider = getattr(selected_model, "provider_name", "none") if selected_model else "none"
            reason = "no_model" if selected_model is None else "unsupported_tool_calling_provider"
            message = (
                "IMOS needs a configured tool-calling model adapter for the dynamic agent runtime. "
                f"Current provider: {provider}. Configure OpenAI, Groq, Anthropic, or a supported OpenAI-compatible adapter. "
                "The fixed-plan legacy router was not used."
            )
            self.audit.append("imos_agent_unavailable", message, {"provider": provider, "reason": reason})
            self.context_manager.add_entry(user_prompt, [], persisted_context)
            return OrchestratorResult(
                final_response=message,
                subtask_results=[],
                duration_ms=int((time.perf_counter() - started) * 1000),
                adapters_used=[selected_model.name] if selected_model else [],
                metadata={"completed": False, "reason": reason},
            )

        routed_groups = await self.router.decompose(user_prompt, context=persisted_context)
        ordered_tasks = [task for group in routed_groups for task in group.subtasks]
        results: list[IMOSResult] = []
        completed: dict[str, IMOSResult] = {}

        remaining = list(ordered_tasks)
        while remaining:
            ready = [task for task in remaining if all(dep in completed for dep in task.metadata.get("depends_on", []))]
            if not ready:
                ready = [remaining[0]]
            parallel = [task for task in ready if task.metadata.get("can_run_parallel")]
            sequential = [task for task in ready if not task.metadata.get("can_run_parallel")]
            if parallel:
                batch_results = await asyncio.gather(*(self._execute_task(task, completed) for task in parallel))
                for task, result in zip(parallel, batch_results):
                    results.append(result)
                    completed[task.task_id] = result
                    remaining.remove(task)
            for task in sequential:
                result = await self._execute_task(task, completed)
                results.append(result)
                completed[task.task_id] = result
                remaining.remove(task)

        final_response = await self.synthesizer.synthesize_results(results)
        self.audit.append("imos_result", final_response, {"adapters": sorted({item.adapter_name for item in results})})
        self.context_manager.add_entry(user_prompt, self._safe_result_records(results), persisted_context)
        if self.settings.get("auto_notify"):
            await self._fan_out_notifications(final_response)
        return OrchestratorResult(
            final_response=final_response,
            subtask_results=results,
            duration_ms=int((time.perf_counter() - started) * 1000),
            adapters_used=sorted({result.adapter_name for result in results}),
        )

    async def _execute_task(self, task: IMOSTask, completed: dict[str, IMOSResult]) -> IMOSResult:
        adapter = self.registry.get(task.target_adapter)
        if adapter is None:
            resolved_name = self.router.resolve_target_adapter(task.target_adapter, task.subtask_type, task.prompt)
            adapter = self.registry.get(resolved_name)
            if adapter is None:
                return IMOSResult(task.task_id, task.target_adapter, False, error=f"Adapter not found: {task.target_adapter}")
            task.target_adapter = adapter.name
        merged_context = dict(task.context)
        merged_context["dependency_results"] = {key: value.output for key, value in completed.items()}
        task.context = merged_context
        return await adapter.send(task)

    def _safe_result_records(self, results: list[IMOSResult]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for item in results:
            output = item.output
            summary: dict[str, Any] | None
            if isinstance(output, dict):
                allowed = ("path", "url", "title", "returncode", "status", "pid", "port", "exists", "count")
                summary = {key: output[key] for key in allowed if key in output}
                if "stdout" in output:
                    summary["stdout_chars"] = len(str(output["stdout"]))
                if "stderr" in output:
                    summary["stderr_chars"] = len(str(output["stderr"]))
            elif isinstance(output, str):
                summary = {"text_chars": len(output)}
            elif output is None:
                summary = None
            else:
                summary = {"type": type(output).__name__}
            error = item.error
            if error:
                error = re.sub(
                    r"(?i)(api[_-]?key|token|password|secret|authorization|bearer|cookie|session)\s*[:=]\s*[^\s,;]+",
                    r"\1=[REDACTED]",
                    str(error),
                )[:300]
            metadata = {
                key: item.metadata[key]
                for key in ("delegated", "delegate_name")
                if key in item.metadata
            }
            records.append({
                "task_id": item.task_id,
                "adapter_name": item.adapter_name,
                "success": item.success,
                "duration_ms": item.duration_ms,
                "output_summary": summary,
                "error": error,
                "metadata": metadata,
            })
        return records

    def _is_high_risk(self, prompt: str) -> bool:
        lowered = prompt.lower()
        return any(token in lowered for token in ["delete", "remove all matches", "remove unwanted files", "remove junk files", "remove temporary files", "clean my pc", "shutdown", "restart", "charge", "pay", "kill process", "registry"])

    async def _fan_out_notifications(self, message: str) -> None:
        outputs = self.registry.get_by_type("messaging")
        for adapter in outputs:
            await adapter.send(
                IMOSTask(
                    task_id=f"notify-{int(time.time()*1000)}",
                    prompt=message,
                    subtask_type="send_message",
                    target_adapter=adapter.name,
                    metadata={"action": "send_message"},
                )
            )
