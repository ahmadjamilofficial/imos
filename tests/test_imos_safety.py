from __future__ import annotations

import pytest

from imos.adapters.os.os_control_adapter import OsControlAdapter
from imos.orchestrator import IMOSOrchestrator


def test_cleanup_deletion_is_classified_as_high_risk() -> None:
    orchestrator = object.__new__(IMOSOrchestrator)
    prompt = "scan my PC for unwanted files and remove all matches"
    assert orchestrator._is_high_risk(prompt) is True


def test_scan_without_deletion_is_not_high_risk() -> None:
    orchestrator = object.__new__(IMOSOrchestrator)
    assert orchestrator._is_high_risk("scan my Downloads folder for temporary files") is False


def test_registry_write_requires_explicit_confirmation() -> None:
    adapter = OsControlAdapter()
    with pytest.raises(PermissionError):
        adapter._check_policy("registry_write")
    adapter._check_policy("registry_write", confirm=True)
