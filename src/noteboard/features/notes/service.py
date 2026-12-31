"""Note validation, CRUD orchestration, and filtering service."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from noteboard.features.notes.model import Note, NoteDueDateFilter, NoteSortOrder
from noteboard.features.notes.repository import NoteRepository
from noteboard.features.tags.repository import TagRepository
from noteboard.features.tags.service import normalize_tag_names
from noteboard.platform.clock import Clock
from noteboard.shared.db.connection import DatabaseManager
from noteboard.shared.errors import ValidationError


def _validate_note_title(title: str) -> str:
    cleaned = title.strip()
    if not cleaned:
        raise ValidationError("Note title is required and cannot be blank.", field="title")
    return cleaned


class NoteService:
    """Application service for creating, updating, viewing, and filtering notes."""

    def __init__(
        self,
        db: DatabaseManager,
        note_repo: NoteRepository,
        tag_repo: TagRepository,
        clock: Clock,
    ) -> None:
        self._db = db
        self._note_repo = note_repo
        self._tag_repo = tag_repo
        self._clock = clock

    def create_note(
        self,
        title: str,
        body: str = "",
        tag_names: Sequence[str] = (),
        due_date: date | None = None,
    ) -> Note:
        cleaned_title = _validate_note_title(title)
        normalized_tags = normalize_tag_names(tag_names)
        now = self._clock.utc_now()

        with self._db.transaction():
            note = Note(
                title=cleaned_title,
                body=body,
                due_date=due_date,
                created_at=now,
                updated_at=now,
            )
            note_id = self._note_repo.create(note)
            if normalized_tags:
                tags = [self._tag_repo.get_or_create(name, created_at=now) for name in normalized_tags]
                self._tag_repo.set_note_tags(note_id, [t.tag_id for t in tags])
            else:
                self._tag_repo.set_note_tags(note_id, [])

        hydrated = self._note_repo.get_by_id(note_id)
        assert hydrated is not None
        return hydrated

    def update_note(
        self,
        note: Note,
        tag_names: Sequence[str] | None = None,
    ) -> Note:
        if note.note_id is None:
            raise ValueError("Note must have a note_id to be updated")
        return self.update_note_fields(
            note_id=note.note_id,
            title=note.title,
            body=note.body,
            tag_names=[t.name for t in note.tags] if tag_names is None else tag_names,
            due_date=note.due_date,
        )

    def update_note_fields(
        self,
        note_id: int,
        title: str,
        body: str = "",
        tag_names: Sequence[str] = (),
        due_date: date | None = None,
    ) -> Note:
        cleaned_title = _validate_note_title(title)
        normalized_tags = normalize_tag_names(tag_names)
        now = self._clock.utc_now()

        with self._db.transaction():
            existing = self._note_repo.get_by_id(note_id)
            if existing is None:
                raise LookupError(f"Note {note_id} not found")
            if existing.is_trashed():
                raise ValidationError(
                    "Cannot edit a trashed note; restore it from Trash first."
                )

            existing.title = cleaned_title
            existing.body = body
            existing.due_date = due_date
            existing.updated_at = now
            self._note_repo.update(existing)

            tags = [self._tag_repo.get_or_create(name, created_at=now) for name in normalized_tags]
            self._tag_repo.set_note_tags(note_id, [t.tag_id for t in tags])

        hydrated = self._note_repo.get_by_id(note_id)
        assert hydrated is not None
        return hydrated

    def get_note(self, note_id: int) -> Note | None:
        return self._note_repo.get_by_id(note_id)

    def search_notes(
        self,
        keyword: str | None = None,
        tag_id: int | None = None,
        due_date: date | None = None,
        *,
        due_filter: NoteDueDateFilter = NoteDueDateFilter.ALL,
        sort_by: NoteSortOrder = NoteSortOrder.UPDATED_DESC,
    ) -> list[Note]:
        return self._note_repo.list_active(
            keyword=keyword,
            tag_id=tag_id,
            due_date=due_date,
            due_filter=due_filter,
            reference_today=self._clock.local_today(),
            sort_by=sort_by,
        )
