from __future__ import annotations

from connectai.ops import TaskManager


class FakeAudit:
    def __init__(self):
        self.events = []

    def append(self, *args, **kwargs):
        self.events.append((args, kwargs))


def test_task_manager_tracks_active_agent_and_verified_step_status(tmp_path):
    manager = TaskManager(tmp_path / "tasks", FakeAudit())
    task = manager.create("Build a small application", "session-1")

    manager.begin_step(task, "project_operator")
    running = manager.list()[0]
    assert running["active_agent"] == "project_operator"
    assert running["plan"][0]["status"] == "running"

    manager.finish_step(task, {"ok": True, "path": "workspace/app"})
    completed = manager.list()[0]
    assert completed["active_agent"] == ""
    assert completed["plan"][0]["status"] == "completed"
    assert completed["plan"][0]["result_type"] == "object"
    assert "path" not in completed["plan"][0]

    manager.begin_step(task, "run_shell")
    manager.finish_step(task, {"ok": False, "error": "test command failed"})
    failed = manager.list()[0]
    assert failed["active_agent"] == ""
    assert failed["plan"][1]["status"] == "failed"
    assert "test command failed" not in str(failed["plan"])

    manager.complete(task, "partial_failure", [])
    final = manager.list()[0]
    assert final["status"] == "partial_failure"
    assert final["active_agent"] == ""
