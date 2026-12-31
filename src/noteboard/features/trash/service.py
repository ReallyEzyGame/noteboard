"""Soft-delete, restore, and confirmed permanent deletion service."""

from __future__ import annotations

from noteboard.features.notes.repository import NoteRepository
from noteboard.features.tasks.repository import TaskRepository
from noteboard.features.trash.model import TrashedItem, TrashItemType
from noteboard.platform.clock import Clock
from noteboard.shared.db.connection import DatabaseManager


class TrashService:
    """Manages soft-deleting items to Trash, restoring them, and permanent erasure."""

    def __init__(
        self,
        db: DatabaseManager,
        note_repo: NoteRepository,
        task_repo: TaskRepository,
        clock: Clock,
    ) -> None:
        self._db = db
        self._note_repo = note_repo
        self._task_repo = task_repo
        self._clock = clock

    def soft_delete_note(self, note_id: int) -> bool:
        return self._note_repo.set_deleted_at(note_id, self._clock.utc_now())

    def soft_delete_task(self, task_id: int) -> bool:
        return self._task_repo.set_deleted_at(task_id, self._clock.utc_now())

    def restore_note(self, note_id: int) -> bool:
        return self._note_repo.set_deleted_at(note_id, None)

    def restore_task(self, task_id: int) -> bool:
        return self._task_repo.set_deleted_at(task_id, None)

    def permanently_delete_note(self, note_id: int) -> bool:
        return self._note_repo.delete_permanently(note_id)

    def permanently_delete_task(self, task_id: int) -> bool:
        return self._task_repo.delete_permanently(task_id)

    def restore_item(self, item_type: TrashItemType, item_id: int) -> bool:
        if item_type == TrashItemType.NOTE:
            return self.restore_note(item_id)
        return self.restore_task(item_id)

    def permanently_delete_item(self, item_type: TrashItemType, item_id: int) -> bool:
        if item_type == TrashItemType.NOTE:
            return self.permanently_delete_note(item_id)
        return self.permanently_delete_task(item_id)

    def empty_trash(self) -> int:
        """Permanently delete all currently trashed notes and tasks atomically."""
        removed = 0
        with self._db.transaction():
            for note in self._note_repo.list_trashed():
                if note.note_id is not None and self._note_repo.delete_permanently(note.note_id):
                    removed += 1
            for task in self._task_repo.list_trashed():
                if task.task_id is not None and self._task_repo.delete_permanently(task.task_id):
                    removed += 1
        return removed

    def list_trashed_items(
        self,
        keyword: str | None = None,
        item_type: TrashItemType | None = None,
    ) -> list[TrashedItem]:
        """Return trashed notes and/or tasks unified and ordered by deleted_at DESC."""
        items: list[TrashedItem] = []

        if item_type in (None, TrashItemType.NOTE):
            for note in self._note_repo.list_trashed(keyword=keyword):
                if note.note_id is None or note.deleted_at is None:
                    continue
                items.append(
                    TrashedItem(
                        item_type=TrashItemType.NOTE,
                        item_id=note.note_id,
                        title=note.title,
                        body=note.body,
                        deleted_at=note.deleted_at,
                        due_date=note.due_date,
                        tags=tuple(t.name for t in note.tags),
                    )
                )

        if item_type in (None, TrashItemType.TASK):
            for task in self._task_repo.list_trashed(keyword=keyword):
                if task.task_id is None or task.deleted_at is None:
                    continue
                items.append(
                    TrashedItem(
                        item_type=TrashItemType.TASK,
                        item_id=task.task_id,
                        title=task.title,
                        body=task.body,
                        deleted_at=task.deleted_at,
                        due_date=task.due_date,
                        status=task.status.label,
                        priority=task.priority.label,
                        tags=tuple(t.name for t in task.tags),
                    )
                )

        items.sort(key=lambda it: (it.deleted_at, it.item_id), reverse=True)
        return items
