"""Tag domain entity shared across notes and tasks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Tag:
    """Case-insensitive shared tag entity."""

    tag_id: int
    name: str
    created_at: datetime
