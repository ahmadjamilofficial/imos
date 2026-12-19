from pathlib import Path


def test_dashboard_has_a_distinct_live_task_monitor_and_workflow_loader():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")

    assert 'id="task-monitor-grid"' in html
    assert "async function loadTaskMonitor()" in html
    assert "await loadTaskMonitor();" in html
    assert html.count("async function loadWorkflows()") == 1
    assert "if (activePanel === 'workflows') loadTaskMonitor();" in html
