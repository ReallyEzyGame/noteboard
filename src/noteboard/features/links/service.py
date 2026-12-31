"""Bidirectional linking service and quick linked-note creation from a task."""

from __future__ import annotations

from collections.abc import Sequence

from noteboard.features.links.repository import LinkRepository
from noteboard.features.notes.model import Note
from noteboard.features.notes.repository import NoteRepository
from noteboard.features.tasks.model import Task
from noteboard.features.tasks.repository import TaskRepository
from noteboard.platform.clock import Clock
from noteboard.shared.db.connection import DatabaseManager
from noteboard.shared.errors import ValidationError


class LinkService:
    """Manages bidirectional links between active notes and active tasks."""

    def __init__(
        self,
        db: DatabaseManager,
        link_repo: LinkRepository,
        note_repo: NoteRepository,
        task_repo: TaskRepository,
        clock: Clock,
    ) -> None:
        self._db = db
        self._link_repo = link_repo
        self._note_repo = note_repo
        self._task_repo = task_repo
        self._clock = clock

    def _ensure_active_note(self, note_id: int) -> Note:
        note = self._note_repo.get_by_id(note_id)
        if note is None:
            raise LookupError(f"Note {note_id} not found")
        if note.is_trashed():
            raise ValidationError("Cannot link a trashed note.")
        return note

    def _ensure_active_task(self, task_id: int) -> Task:
        task = self._task_repo.get_by_id(task_id)
        if task is None:
            raise LookupError(f"Task {task_id} not found")
        if task.is_trashed():
            raise ValidationError("Cannot link a trashed task.")
        return task

    def link_note_and_task(self, note_id: int, task_id: int) -> bool:
        """Link an active note and an active task; returns False if already linked."""
        now = self._clock.utc_now()
        with self._db.transaction():
            self._ensure_active_note(note_id)
            self._ensure_active_task(task_id)
            return self._link_repo.link(note_id, task_id, created_at=now)

    def link_note_to_tasks(self, note_id: int, task_ids: Sequence[int]) -> int:
        """Link one active note to multiple active tasks atomically."""
        if not task_ids:
            return 0
        now = self._clock.utc_now()
        added = 0
        with self._db.transaction():
            self._ensure_active_note(note_id)
            for tid in dict.fromkeys(task_ids):
                self._ensure_active_task(tid)
                if self._link_repo.link(note_id, tid, created_at=now):
                    added += 1
        return added

    def link_task_to_notes(self, task_id: int, note_ids: Sequence[int]) -> int:
        """Link one active task to multiple active notes atomically."""
        if not note_ids:
            return 0
        now = self._clock.utc_now()
        added = 0
        with self._db.transaction():
            self._ensure_active_task(task_id)
            for nid in dict.fromkeys(note_ids):
                self._ensure_active_note(nid)
                if self._link_repo.link(nid, task_id, created_at=now):
                    added += 1
        return added

    def unlink_note_and_task(self, note_id: int, task_id: int) -> bool:
        """Remove the association between note_id and task_id without deleting either."""
        return self._link_repo.unlink(note_id, task_id)

    def list_active_tasks_for_note(self, note_id: int) -> list[Task]:
        return self._link_repo.list_active_tasks_for_note(note_id)

    def list_active_notes_for_task(self, task_id: int) -> list[Note]:
        return self._link_repo.list_active_notes_for_task(task_id)

    def list_linkable_tasks_for_note(
        self,
        note_id: int,
        keyword: str | None = None,
    ) -> list[Task]:
        """Return active tasks that are not yet linked to note_id."""
        already_linked_ids = {
            t.task_id for t in self._link_repo.list_active_tasks_for_note(note_id) if t.task_id
        }
        candidates = self._task_repo.list_active(
            keyword=keyword,
            reference_today=self._clock.local_today(),
        )
        return [t for t in candidates if t.task_id not in already_linked_ids]

    def list_linkable_notes_for_task(
        self,
        task_id: int,
        keyword: str | None = None,
    ) -> list[Note]:
        """Return active notes that are not yet linked to task_id."""
        already_linked_ids = {
            n.note_id for n in self._link_repo.list_active_notes_for_task(task_id) if n.note_id
        }
        candidates = self._note_repo.list_active(
            keyword=keyword,
            reference_today=self._clock.local_today(),
        )
        return [n for n in candidates if n.note_id not in already_linked_ids]

    def create_linked_note_for_task(
        self,
        task_id: int,
        title: str | None = None,
        body: str = "",
    ) -> Note:
        """Atomically create a new note and link it to task_id (FR-10, Sequence 3)."""
        now = self._clock.utc_now()
        with self._db.transaction():
            task = self._ensure_active_task(task_id)
            resolved_title = (title or "").strip() or f"Note: {task.title}"
            note = Note(
                title=resolved_title,
                body=body,
                due_date=None,
                created_at=now,
                updated_at=now,
            )
            new_note_id = self._note_repo.create(note)
            self._link_repo.link(new_note_id, task_id, created_at=now)

        hydrated = self._note_repo.get_by_id(new_note_id)
        assert hydrated is not None
        return hydrated
