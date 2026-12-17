from __future__ import annotations

import asyncio

from imos.models import OrchestratorResult
from imos.orchestrator import IMOSOrchestrator


class FakeAudit:
    def append(self, *args, **kwargs):
        return None


class FakeContext:
    def add_entry(self, *args, **kwargs):
        return None


class UnsupportedModel:
    name = "gemini-main"
    provider_name = "gemini"
    config = {"model": "gemini-pro"}


class FakeOS:
    name = "local_os"
    adapter_type = "os"
    capabilities = []


class FakeRegistry:
    def __init__(self):
        self.os = FakeOS()
        self.model = UnsupportedModel()

    def get(self, name: str):
        return self.os if name == "local_os" else None

    def get_by_type(self, adapter_type: str):
        if adapter_type == "os":
            return [self.os]
        if adapter_type == "model":
            return [self.model]
        return []


class ForbiddenLegacyRouter:
    async def decompose(self, *args, **kwargs):
        raise AssertionError("The fixed-plan router must not run implicitly.")


def test_orchestrator_fails_closed_instead_of_using_fixed_plan_for_unsupported_provider() -> None:
    orchestrator = object.__new__(IMOSOrchestrator)
    orchestrator.registry = FakeRegistry()
    orchestrator.synthesis_adapter = orchestrator.registry.model
    orchestrator.settings = {}
    orchestrator.audit = FakeAudit()
    orchestrator.context_manager = FakeContext()
    orchestrator.router = ForbiddenLegacyRouter()

    result = asyncio.run(orchestrator.run("Create a dashboard."))

    assert result.metadata["completed"] is False
    assert result.metadata["reason"] == "unsupported_tool_calling_provider"
    assert "fixed-plan legacy router was not used" in result.final_response



def test_orchestrator_honors_requested_model_adapter(monkeypatch) -> None:
    primary = type("Model", (), {"name": "primary", "provider_name": "openai", "config": {}})()
    secondary = type("Model", (), {"name": "secondary", "provider_name": "anthropic", "config": {}})()

    class Registry:
        def get_by_type(self, adapter_type: str):
            return [primary, secondary] if adapter_type == "model" else []

    selected = {}

    class CapturingLoop:
        def __init__(self, registry, model):
            selected["model"] = model

        @property
        def supported(self):
            return True

        async def run(self, prompt, context=None):
            return OrchestratorResult(
                final_response="completed",
                subtask_results=[],
                metadata={"completed": True, "steps": 1},
            )

    import imos.agent_loop
    monkeypatch.setattr(imos.agent_loop, "AgentLoop", CapturingLoop)

    orchestrator = object.__new__(IMOSOrchestrator)
    orchestrator.registry = Registry()
    orchestrator.synthesis_adapter = primary
    orchestrator.settings = {}
    orchestrator.audit = FakeAudit()
    orchestrator.context_manager = FakeContext()
    orchestrator.router = ForbiddenLegacyRouter()

    asyncio.run(orchestrator.run("Inspect the project.", context={"target_adapters": ["secondary"]}))

    assert selected["model"] is secondary



def test_orchestrator_prompts_for_high_risk_task_confirmation(monkeypatch) -> None:
    model = type("Model", (), {"name": "primary", "provider_name": "openai", "config": {}})()

    class Registry:
        def get_by_type(self, adapter_type: str):
            return [model] if adapter_type == "model" else []

    observed = {}

    class ApprovalLoop:
        def __init__(self, registry, selected_model):
            observed["model"] = selected_model

        @property
        def supported(self):
            return True

        async def run(self, prompt, context=None):
            observed["confirmed"] = context.get("confirm", False)
            observed["prompt_confirmed"] = context.get("_prompt_confirmed")
            return OrchestratorResult(final_response="approved and completed", metadata={"completed": True})

    import imos.agent_loop
    monkeypatch.setattr(imos.agent_loop, "AgentLoop", ApprovalLoop)

    orchestrator = object.__new__(IMOSOrchestrator)
    orchestrator.registry = Registry()
    orchestrator.synthesis_adapter = model
    orchestrator.settings = {}
    orchestrator.audit = FakeAudit()
    orchestrator.context_manager = FakeContext()
    orchestrator.router = ForbiddenLegacyRouter()
    approvals = []

    def approve(capability, reason, arguments):
        approvals.append((capability, reason))
        return True

    result = asyncio.run(orchestrator.run(
        "Delete the old temporary file.",
        context={"_request_confirmation": approve},
    ))

    assert approvals and approvals[0][0] == "agent task"
    assert observed["confirmed"] is False
    assert observed["prompt_confirmed"] is True
    assert result.final_response == "approved and completed"
