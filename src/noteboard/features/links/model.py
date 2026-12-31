"""NoteTaskLink domain association entity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class NoteTaskLink:
    """Many-to-many bidirectional association between a Note and a Task."""

    note_id: int
    task_id: int
    created_at: datetime
