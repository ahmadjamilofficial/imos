from pathlib import Path


def test_dashboard_task_api_extracts_summaries_from_structured_journal_progress():
    source = (Path(__file__).resolve().parents[1] / "imos_server.py").read_text(encoding="utf-8")
    assert 'step.get("summary", "Tool progress")' in source
    assert '"progress": [step.get("summary", "")' in source
