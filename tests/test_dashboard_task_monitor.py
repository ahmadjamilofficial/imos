from pathlib import Path


def test_dashboard_has_a_distinct_live_task_monitor_and_workflow_loader():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")

    assert 'id="task-monitor-grid"' in html
    assert "async function loadTaskMonitor()" in html
    assert "await loadTaskMonitor();" in html
    assert html.count("async function loadWorkflows()") == 1
    assert "if (activePanel === 'workflows') loadTaskMonitor();" in html


def test_dashboard_task_monitor_exposes_cooperative_cancel_and_safe_resume():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")

    assert "cancelAgentTask" in html
    assert "resumeAgentTask" in html
    assert "/resume" in html
    assert "Resume safely" in html
