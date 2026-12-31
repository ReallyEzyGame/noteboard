"""Summary projection model for unified Trash view rendering."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum


class TrashItemType(StrEnum):
    """Discriminator for trashed entities."""

    NOTE = "note"
    TASK = "task"

    @property
    def label(self) -> str:
        return "Note" if self == TrashItemType.NOTE else "Task"


@dataclass(frozen=True, slots=True)
class TrashedItem:
    """Unified projection representing either a trashed Note or a trashed Task."""

    item_type: TrashItemType
    item_id: int
    title: str
    body: str
    deleted_at: datetime
    due_date: date | None = None
    status: str | None = None
    priority: str | None = None
    tags: tuple[str, ...] = ()
