"""SQLite persistence for tag, note_tag, and task_tag tables."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from noteboard.features.tags.model import Tag
from noteboard.platform.clock import format_utc_iso, parse_utc_iso
from noteboard.shared.db.connection import DatabaseManager

_BATCH_CHUNK_SIZE = 500


def _row_to_tag(row: sqlite3.Row) -> Tag:
    return Tag(
        tag_id=int(row["tag_id"]),
        name=str(row["name"]),
        created_at=parse_utc_iso(str(row["created_at"])),
    )


class TagRepository:
    """Manages shared tags and note/task tag junction records."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get_by_id(self, tag_id: int) -> Tag | None:
        row = self._db.connection.execute(
            "SELECT tag_id, name, created_at FROM tag WHERE tag_id = ?;",
            (tag_id,),
        ).fetchone()
        return _row_to_tag(row) if row is not None else None

    def get_by_name(self, name: str) -> Tag | None:
        cleaned = name.strip()
        if not cleaned:
            return None
        row = self._db.connection.execute(
            "SELECT tag_id, name, created_at FROM tag WHERE name = ? COLLATE NOCASE;",
            (cleaned,),
        ).fetchone()
        return _row_to_tag(row) if row is not None else None

    def get_or_create(self, name: str, created_at: datetime | None = None) -> Tag:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Tag name must not be blank")

        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT tag_id, name, created_at FROM tag WHERE name = ? COLLATE NOCASE;",
                (cleaned,),
            ).fetchone()
            if existing is not None:
                return _row_to_tag(existing)

            ts = format_utc_iso(created_at) if created_at is not None else format_utc_iso(
                datetime.now().astimezone()
            )
            cursor = conn.execute(
                "INSERT INTO tag (name, created_at) VALUES (?, ?);",
                (cleaned, ts),
            )
            tag_id = int(cursor.lastrowid)
            created_row = conn.execute(
                "SELECT tag_id, name, created_at FROM tag WHERE tag_id = ?;",
                (tag_id,),
            ).fetchone()
            assert created_row is not None
            return _row_to_tag(created_row)

    def list_all(self) -> list[Tag]:
        rows = self._db.connection.execute(
            "SELECT tag_id, name, created_at FROM tag ORDER BY name COLLATE NOCASE ASC;"
        ).fetchall()
        return [_row_to_tag(r) for r in rows]

    def list_for_note(self, note_id: int) -> list[Tag]:
        rows = self._db.connection.execute(
            """
            SELECT t.tag_id, t.name, t.created_at
            FROM tag AS t
            INNER JOIN note_tag AS nt ON nt.tag_id = t.tag_id
            WHERE nt.note_id = ?
            ORDER BY t.name COLLATE NOCASE ASC;
            """,
            (note_id,),
        ).fetchall()
        return [_row_to_tag(r) for r in rows]

    def list_for_notes(self, note_ids: Sequence[int]) -> dict[int, tuple[Tag, ...]]:
        if not note_ids:
            return {}
        grouped: dict[int, list[Tag]] = {nid: [] for nid in note_ids}
        unique_ids = list(dict.fromkeys(note_ids))
        conn = self._db.connection

        for idx in range(0, len(unique_ids), _BATCH_CHUNK_SIZE):
            chunk = unique_ids[idx : idx + _BATCH_CHUNK_SIZE]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT nt.note_id, t.tag_id, t.name, t.created_at
                FROM note_tag AS nt
                INNER JOIN tag AS t ON t.tag_id = nt.tag_id
                WHERE nt.note_id IN ({placeholders})
                ORDER BY t.name COLLATE NOCASE ASC;
                """,
                tuple(chunk),
            ).fetchall()
            for r in rows:
                grouped[int(r["note_id"])].append(_row_to_tag(r))

        return {nid: tuple(tags) for nid, tags in grouped.items()}

    def list_for_task(self, task_id: int) -> list[Tag]:
        rows = self._db.connection.execute(
            """
            SELECT t.tag_id, t.name, t.created_at
            FROM tag AS t
            INNER JOIN task_tag AS tt ON tt.tag_id = t.tag_id
            WHERE tt.task_id = ?
            ORDER BY t.name COLLATE NOCASE ASC;
            """,
            (task_id,),
        ).fetchall()
        return [_row_to_tag(r) for r in rows]

    def list_for_tasks(self, task_ids: Sequence[int]) -> dict[int, tuple[Tag, ...]]:
        if not task_ids:
            return {}
        grouped: dict[int, list[Tag]] = {tid: [] for tid in task_ids}
        unique_ids = list(dict.fromkeys(task_ids))
        conn = self._db.connection

        for idx in range(0, len(unique_ids), _BATCH_CHUNK_SIZE):
            chunk = unique_ids[idx : idx + _BATCH_CHUNK_SIZE]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT tt.task_id, t.tag_id, t.name, t.created_at
                FROM task_tag AS tt
                INNER JOIN tag AS t ON t.tag_id = tt.tag_id
                WHERE tt.task_id IN ({placeholders})
                ORDER BY t.name COLLATE NOCASE ASC;
                """,
                tuple(chunk),
            ).fetchall()
            for r in rows:
                grouped[int(r["task_id"])].append(_row_to_tag(r))

        return {tid: tuple(tags) for tid, tags in grouped.items()}

    def set_note_tags(self, note_id: int, tag_ids: Sequence[int]) -> None:
        unique_tag_ids = list(dict.fromkeys(tag_ids))
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM note_tag WHERE note_id = ?;", (note_id,))
            if unique_tag_ids:
                conn.executemany(
                    "INSERT INTO note_tag (note_id, tag_id) VALUES (?, ?);",
                    [(note_id, tid) for tid in unique_tag_ids],
                )

    def set_task_tags(self, task_id: int, tag_ids: Sequence[int]) -> None:
        unique_tag_ids = list(dict.fromkeys(tag_ids))
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM task_tag WHERE task_id = ?;", (task_id,))
            if unique_tag_ids:
                conn.executemany(
                    "INSERT INTO task_tag (task_id, tag_id) VALUES (?, ?);",
                    [(task_id, tid) for tid in unique_tag_ids],
                )

    def copy_task_tags(self, source_task_id: int, target_task_id: int) -> None:
        """Copy all tag assignments from source_task_id to target_task_id."""
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO task_tag (task_id, tag_id)
                SELECT ?, tag_id FROM task_tag WHERE task_id = ?;
                """,
                (target_task_id, source_task_id),
            )
