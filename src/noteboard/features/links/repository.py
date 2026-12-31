"""SQLite persistence for note_task_link bidirectional associations."""

from __future__ import annotations

from datetime import datetime

from noteboard.features.notes.model import Note
from noteboard.features.notes.repository import row_to_note
from noteboard.features.tags.repository import TagRepository
from noteboard.features.tasks.model import Task
from noteboard.features.tasks.repository import row_to_task
from noteboard.platform.clock import format_utc_iso
from noteboard.shared.db.connection import DatabaseManager


class LinkRepository:
    """Manages bidirectional Note <-> Task links while filtering out trashed items."""

    def __init__(
        self,
        db: DatabaseManager,
        tag_repo: TagRepository | None = None,
    ) -> None:
        self._db = db
        self._tag_repo = tag_repo or TagRepository(db)

    def is_linked(self, note_id: int, task_id: int) -> bool:
        row = self._db.connection.execute(
            "SELECT 1 FROM note_task_link WHERE note_id = ? AND task_id = ?;",
            (note_id, task_id),
        ).fetchone()
        return row is not None

    def link(self, note_id: int, task_id: int, created_at: datetime) -> bool:
        """Create a bidirectional link; returns False if the link already exists."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO note_task_link (note_id, task_id, created_at)
                VALUES (?, ?, ?);
                """,
                (note_id, task_id, format_utc_iso(created_at)),
            )
            return cursor.rowcount > 0

    def unlink(self, note_id: int, task_id: int) -> bool:
        """Remove a bidirectional link without deleting either the note or the task."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM note_task_link WHERE note_id = ? AND task_id = ?;",
                (note_id, task_id),
            )
            return cursor.rowcount > 0

    def list_active_tasks_for_note(self, note_id: int) -> list[Task]:
        """Return all active (non-trashed) tasks linked to note_id."""
        rows = self._db.connection.execute(
            """
            SELECT
                t.task_id,
                t.title,
                t.body,
                t.status,
                t.priority,
                t.due_date,
                t.completed_at,
                t.recurrence_rule_id,
                t.parent_task_id,
                t.created_at,
                t.updated_at,
                t.deleted_at,
                rr.recurrence_rule_id AS rr_id,
                rr.frequency AS rr_frequency,
                rr.interval_value AS rr_interval_value,
                rr.end_date AS rr_end_date,
                rr.created_at AS rr_created_at
            FROM note_task_link AS lnk
            INNER JOIN task AS t ON t.task_id = lnk.task_id
            LEFT JOIN recurrence_rule AS rr ON rr.recurrence_rule_id = t.recurrence_rule_id
            WHERE lnk.note_id = ?
              AND t.deleted_at IS NULL
            ORDER BY lnk.created_at DESC, t.task_id DESC;
            """,
            (note_id,),
        ).fetchall()
        if not rows:
            return []
        task_ids = [int(r["task_id"]) for r in rows]
        tags_map = self._tag_repo.list_for_tasks(task_ids)
        return [row_to_task(r, tags=tags_map.get(int(r["task_id"]), ())) for r in rows]

    def list_active_notes_for_task(self, task_id: int) -> list[Note]:
        """Return all active (non-trashed) notes linked to task_id."""
        rows = self._db.connection.execute(
            """
            SELECT
                n.note_id,
                n.title,
                n.body,
                n.due_date,
                n.created_at,
                n.updated_at,
                n.deleted_at
            FROM note_task_link AS lnk
            INNER JOIN note AS n ON n.note_id = lnk.note_id
            WHERE lnk.task_id = ?
              AND n.deleted_at IS NULL
            ORDER BY lnk.created_at DESC, n.note_id DESC;
            """,
            (task_id,),
        ).fetchall()
        if not rows:
            return []
        note_ids = [int(r["note_id"]) for r in rows]
        tags_map = self._tag_repo.list_for_notes(note_ids)
        return [row_to_note(r, tags=tags_map.get(int(r["note_id"]), ())) for r in rows]
