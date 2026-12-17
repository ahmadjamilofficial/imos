from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskJournal:
    """Durable task metadata and progress journal backed by SQLite."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    parent_task_id TEXT,
                    prompt_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    progress_json TEXT NOT NULL DEFAULT '[]',
                    result_json TEXT,
                    error TEXT,
                    cancel_requested INTEGER NOT NULL DEFAULT 0
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)").fetchall()}
            if "cancel_requested" not in columns:
                db.execute("ALTER TABLE tasks ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_session ON tasks(session_id, created_at DESC)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, updated_at DESC)")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def create(self, task_id: str, session_id: str, prompt: str, parent_task_id: str | None = None) -> dict[str, Any]:
        timestamp = _now()
        digest = hashlib.sha256(prompt.encode("utf-8", errors="replace")).hexdigest()
        with self._connect() as db:
            db.execute(
                "INSERT INTO tasks(task_id,session_id,parent_task_id,prompt_hash,status,created_at,updated_at,progress_json) VALUES(?,?,?,?,?,?,?,'[]')",
                (task_id, session_id, parent_task_id, digest, "running", timestamp, timestamp),
            )
        return self.get(task_id) or {}

    def add_progress(self, task_id: str, summary: str) -> None:
        with self._connect() as db:
            row = db.execute("SELECT progress_json FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                return
            progress = json.loads(row["progress_json"] or "[]")
            progress.append({"at": _now(), "summary": str(summary)[:500]})
            db.execute(
                "UPDATE tasks SET progress_json=?, updated_at=? WHERE task_id=?",
                (json.dumps(progress[-200:], ensure_ascii=False), _now(), task_id),
            )

    def update(
        self,
        task_id: str,
        *,
        status: str | None = None,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        allowed = {"queued", "running", "interrupted", "incomplete", "completed", "error", "cancelled"}
        if status is not None and status not in allowed:
            raise ValueError(f"Invalid task status: {status}")
        assignments = ["updated_at=?"]
        values: list[Any] = [_now()]
        if status is not None:
            assignments.append("status=?")
            values.append(status)
        if result is not None:
            assignments.append("result_json=?")
            values.append(json.dumps(result, ensure_ascii=False, default=str))
        if error is not None:
            assignments.append("error=?")
            values.append(str(error)[:1000])
        values.append(task_id)
        with self._connect() as db:
            db.execute(f"UPDATE tasks SET {', '.join(assignments)} WHERE task_id=?", values)

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return self._decode(row) if row else None

    def list(self, limit: int = 50, session_id: str | None = None) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with self._connect() as db:
            if session_id:
                rows = db.execute(
                    "SELECT * FROM tasks WHERE session_id=? ORDER BY created_at DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = db.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode(row) for row in rows]

    def request_cancel(self, task_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE tasks SET cancel_requested=1, updated_at=? WHERE task_id=? AND status='running'",
                (_now(), task_id),
            )
            return cursor.rowcount > 0

    def is_cancel_requested(self, task_id: str) -> bool:
        with self._connect() as db:
            row = db.execute("SELECT cancel_requested FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return bool(row["cancel_requested"]) if row else False

    def mark_stale_interrupted(self, stale_after_minutes: int = 10) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=stale_after_minutes)).isoformat()
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE tasks SET status='interrupted', updated_at=? WHERE status='running' AND updated_at<?",
                (_now(), cutoff),
            )
            return int(cursor.rowcount)

    def _decode(self, row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        value["progress"] = json.loads(value.pop("progress_json") or "[]")
        raw_result = value.pop("result_json")
        value["result"] = json.loads(raw_result) if raw_result else None
        return value
