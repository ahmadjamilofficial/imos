from __future__ import annotations

from imos.task_store import TaskJournal


def test_task_journal_persists_progress_and_result_without_raw_prompt(tmp_path) -> None:
    journal = TaskJournal(tmp_path / "tasks.sqlite3")
    task = journal.create("task-1", "session-1", "Build my private app using token=very-secret")
    assert task["status"] == "running"
    assert task["prompt_hash"]
    assert "very-secret" not in repr(task)
    journal.add_progress("task-1", "[IMOS action] inspect succeeded")
    journal.update("task-1", status="incomplete", result={"steps": 3})
    loaded = journal.get("task-1")
    assert loaded["status"] == "incomplete"
    assert loaded["progress"][0]["summary"].endswith("succeeded")
    assert loaded["result"] == {"steps": 3}


def test_task_journal_lists_by_session_and_marks_stale_tasks(tmp_path) -> None:
    journal = TaskJournal(tmp_path / "tasks.sqlite3")
    journal.create("task-a", "session-a", "first")
    journal.create("task-b", "session-b", "second")
    assert [row["task_id"] for row in journal.list(session_id="session-a")] == ["task-a"]
    # A zero-minute cutoff makes the just-created task eligible for recovery.
    assert journal.mark_stale_interrupted(stale_after_minutes=0) == 2
    assert all(row["status"] == "interrupted" for row in journal.list())


def test_task_journal_requests_cancellation_only_for_running_tasks(tmp_path) -> None:
    journal = TaskJournal(tmp_path / "tasks.sqlite3")
    journal.create("active", "session", "work")
    assert journal.request_cancel("active") is True
    assert journal.is_cancel_requested("active") is True
    journal.update("active", status="completed")
    assert journal.request_cancel("active") is False
