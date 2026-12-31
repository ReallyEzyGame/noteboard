"""Note domain entity and filter/sort enumerations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum

from noteboard.features.tags.model import Tag


class NoteDueDateFilter(StrEnum):
    """Due-date filter options for active notes."""

    ALL = "all"
    OVERDUE = "overdue"
    TODAY = "today"
    UPCOMING = "upcoming"
    HAS_DUE_DATE = "has_due_date"
    NO_DUE_DATE = "no_due_date"
    EXACT_DATE = "exact_date"


class NoteSortOrder(StrEnum):
    """Sort orders for active notes."""

    UPDATED_DESC = "updated_desc"
    DUE_DATE_ASC = "due_date_asc"
    TITLE_ASC = "title_asc"
    CREATED_DESC = "created_desc"


@dataclass(slots=True)
class Note:
    """Structured plain-text note entity."""

    title: str
    created_at: datetime
    updated_at: datetime
    note_id: int | None = None
    body: str = ""
    due_date: date | None = None
    deleted_at: datetime | None = None
    tags: tuple[Tag, ...] = field(default_factory=tuple)

    def is_trashed(self) -> bool:
        """Return True if this note has been soft-deleted into Trash."""
        return self.deleted_at is not None
