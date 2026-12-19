from __future__ import annotations

from imos.orchestrator import IMOSOrchestrator
from imos.registry import AdapterRegistry
from imos.session_runtime import IMOSSessionRuntime


async def build_orchestrator() -> IMOSOrchestrator:
    """Build the canonical model-directed runtime registry used by CLI and dashboard."""
    registry = AdapterRegistry()
    await registry.auto_discover()
    return IMOSOrchestrator(registry)


async def build_runtime() -> IMOSSessionRuntime:
    return IMOSSessionRuntime(await build_orchestrator())
