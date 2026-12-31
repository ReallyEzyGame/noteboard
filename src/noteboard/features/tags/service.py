"""Tag normalization and assignment service."""

from __future__ import annotations

from collections.abc import Iterable

from noteboard.features.tags.model import Tag
from noteboard.features.tags.repository import TagRepository
from noteboard.platform.clock import Clock
from noteboard.shared.db.connection import DatabaseManager


def normalize_tag_names(raw_names: Iterable[str]) -> list[str]:
    """Trim whitespace, strip optional leading '#', and deduplicate case-insensitively."""
    result: list[str] = []
    seen_lower: set[str] = set()
    for raw in raw_names:
        cleaned = raw.strip().lstrip("#").strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen_lower:
            continue
        seen_lower.add(key)
        result.append(cleaned)
    return result


def parse_tag_input(raw_text: str) -> list[str]:
    """Parse a comma-separated tag string into normalized tag names."""
    if not raw_text or not raw_text.strip():
        return []
    return normalize_tag_names(raw_text.split(","))


class TagService:
    """Coordinates shared case-insensitive tags across notes and tasks."""

    def __init__(
        self,
        db: DatabaseManager,
        tag_repo: TagRepository,
        clock: Clock,
    ) -> None:
        self._db = db
        self._tag_repo = tag_repo
        self._clock = clock

    def list_all_tags(self) -> list[Tag]:
        return self._tag_repo.list_all()

    def resolve_tags(self, tag_names: Iterable[str]) -> tuple[Tag, ...]:
        normalized = normalize_tag_names(tag_names)
        if not normalized:
            return ()
        now = self._clock.utc_now()
        with self._db.transaction():
            tags = [self._tag_repo.get_or_create(name, created_at=now) for name in normalized]
        return tuple(tags)

    def assign_note_tags(self, note_id: int, tag_names: Iterable[str]) -> tuple[Tag, ...]:
        with self._db.transaction():
            tags = self.resolve_tags(tag_names)
            self._tag_repo.set_note_tags(note_id, [t.tag_id for t in tags])
        return tuple(self._tag_repo.list_for_note(note_id))

    def assign_task_tags(self, task_id: int, tag_names: Iterable[str]) -> tuple[Tag, ...]:
        with self._db.transaction():
            tags = self.resolve_tags(tag_names)
            self._tag_repo.set_task_tags(task_id, [t.tag_id for t in tags])
        return tuple(self._tag_repo.list_for_task(task_id))
