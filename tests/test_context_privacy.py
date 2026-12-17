from __future__ import annotations

from imos.models import IMOSResult
from imos.orchestrator import IMOSOrchestrator


def test_persistent_context_records_summaries_not_raw_tool_output() -> None:
    orchestrator = object.__new__(IMOSOrchestrator)
    result = IMOSResult(
        task_id="t1",
        adapter_name="local_os",
        success=True,
        output={"stdout": "private command output", "returncode": 0, "path": "app.py"},
        metadata={},
    )

    records = orchestrator._safe_result_records([result])
    rendered = str(records)

    assert "private command output" not in rendered
    assert records[0]["output_summary"]["stdout_chars"] == len("private command output")
    assert records[0]["output_summary"]["returncode"] == 0


def test_persistent_context_redacts_secret_like_errors() -> None:
    orchestrator = object.__new__(IMOSOrchestrator)
    result = IMOSResult(
        task_id="t2",
        adapter_name="local_os",
        success=False,
        error="request failed: API_KEY=super-secret-value",
        metadata={},
    )

    records = orchestrator._safe_result_records([result])

    assert "super-secret-value" not in str(records)
    assert "[REDACTED]" in records[0]["error"]
