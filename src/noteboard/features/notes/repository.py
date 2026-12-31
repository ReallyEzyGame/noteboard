"""SQLite repository for structured notes, keyword filtering, and Trash states."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from noteboard.features.notes.model import Note, NoteDueDateFilter, NoteSortOrder
from noteboard.features.tags.model import Tag
from noteboard.features.tags.repository import TagRepository
from noteboard.platform.clock import (
    format_iso_date,
    format_utc_iso,
    parse_iso_date,
    parse_utc_iso,
)
from noteboard.shared.db.connection import DatabaseManager


def _escape_like(term: str) -> str:
    """Escape SQLite LIKE wildcards so literal % and _ match accurately."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def row_to_note(row: sqlite3.Row, tags: tuple[Tag, ...] = ()) -> Note:
    due_raw = row["due_date"]
    deleted_raw = row["deleted_at"]
    return Note(
        note_id=int(row["note_id"]),
        title=str(row["title"]),
        body=str(row["body"]),
        due_date=parse_iso_date(str(due_raw)) if due_raw is not None else None,
        created_at=parse_utc_iso(str(row["created_at"])),
        updated_at=parse_utc_iso(str(row["updated_at"])),
        deleted_at=parse_utc_iso(str(deleted_raw)) if deleted_raw is not None else None,
        tags=tags,
    )


class NoteRepository:
    """Persistence and query execution for the note table."""

    def __init__(
        self,
        db: DatabaseManager,
        tag_repo: TagRepository | None = None,
    ) -> None:
        self._db = db
        self._tag_repo = tag_repo or TagRepository(db)

    def create(self, note: Note) -> int:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO note (title, body, due_date, created_at, updated_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    note.title,
                    note.body,
                    format_iso_date(note.due_date) if note.due_date is not None else None,
                    format_utc_iso(note.created_at),
                    format_utc_iso(note.updated_at),
                    format_utc_iso(note.deleted_at) if note.deleted_at is not None else None,
                ),
            )
            note_id = int(cursor.lastrowid)
            note.note_id = note_id
            return note_id

    def update(self, note: Note) -> None:
        if note.note_id is None:
            raise ValueError("Cannot update a Note without note_id")
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE note
                SET title = ?, body = ?, due_date = ?, updated_at = ?, deleted_at = ?
                WHERE note_id = ?;
                """,
                (
                    note.title,
                    note.body,
                    format_iso_date(note.due_date) if note.due_date is not None else None,
                    format_utc_iso(note.updated_at),
                    format_utc_iso(note.deleted_at) if note.deleted_at is not None else None,
                    note.note_id,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Note {note.note_id} does not exist")

    def get_by_id(self, note_id: int) -> Note | None:
        row = self._db.connection.execute(
            """
            SELECT note_id, title, body, due_date, created_at, updated_at, deleted_at
            FROM note
            WHERE note_id = ?;
            """,
            (note_id,),
        ).fetchone()
        if row is None:
            return None
        tags = tuple(self._tag_repo.list_for_note(note_id))
        return row_to_note(row, tags=tags)

    def _hydrate_rows(self, rows: list[sqlite3.Row]) -> list[Note]:
        if not rows:
            return []
        note_ids = [int(r["note_id"]) for r in rows]
        tags_map = self._tag_repo.list_for_notes(note_ids)
        return [row_to_note(r, tags=tags_map.get(int(r["note_id"]), ())) for r in rows]

    def list_active(
        self,
        keyword: str | None = None,
        tag_id: int | None = None,
        due_date: date | None = None,
        *,
        due_filter: NoteDueDateFilter = NoteDueDateFilter.ALL,
        reference_today: date | None = None,
        sort_by: NoteSortOrder = NoteSortOrder.UPDATED_DESC,
    ) -> list[Note]:
        clauses: list[str] = ["n.deleted_at IS NULL"]
        params: list[object] = []

        if tag_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM note_tag AS nt "
                "WHERE nt.note_id = n.note_id AND nt.tag_id = ?)"
            )
            params.append(tag_id)

        if keyword is not None and keyword.strip():
            like_pattern = _escape_like(keyword.strip())
            clauses.append(
                "(n.title LIKE ? COLLATE NOCASE ESCAPE '\\' "
                "OR n.body LIKE ? COLLATE NOCASE ESCAPE '\\')"
            )
            params.extend([like_pattern, like_pattern])

        today_iso = format_iso_date(reference_today or date.today())
        if due_date is not None and (
            due_filter in (NoteDueDateFilter.ALL, NoteDueDateFilter.EXACT_DATE)
        ):
            clauses.append("n.due_date = ?")
            params.append(format_iso_date(due_date))
        elif due_filter == NoteDueDateFilter.OVERDUE:
            clauses.append("n.due_date IS NOT NULL AND n.due_date < ?")
            params.append(today_iso)
        elif due_filter == NoteDueDateFilter.TODAY:
            clauses.append("n.due_date = ?")
            params.append(today_iso)
        elif due_filter == NoteDueDateFilter.UPCOMING:
            clauses.append("n.due_date IS NOT NULL AND n.due_date > ?")
            params.append(today_iso)
        elif due_filter == NoteDueDateFilter.HAS_DUE_DATE:
            clauses.append("n.due_date IS NOT NULL")
        elif due_filter == NoteDueDateFilter.NO_DUE_DATE:
            clauses.append("n.due_date IS NULL")

        order_sql_map: dict[NoteSortOrder, str] = {
            NoteSortOrder.UPDATED_DESC: "n.updated_at DESC, n.note_id DESC",
            NoteSortOrder.DUE_DATE_ASC: (
                "CASE WHEN n.due_date IS NULL THEN 1 ELSE 0 END ASC, "
                "n.due_date ASC, n.updated_at DESC, n.note_id DESC"
            ),
            NoteSortOrder.TITLE_ASC: "n.title COLLATE NOCASE ASC, n.updated_at DESC",
            NoteSortOrder.CREATED_DESC: "n.created_at DESC, n.note_id DESC",
        }
        order_sql = order_sql_map.get(sort_by, order_sql_map[NoteSortOrder.UPDATED_DESC])

        where_sql = " AND ".join(clauses)
        query = f"""
            SELECT n.note_id, n.title, n.body, n.due_date, n.created_at, n.updated_at, n.deleted_at
            FROM note AS n
            WHERE {where_sql}
            ORDER BY {order_sql};
        """
        rows = self._db.connection.execute(query, tuple(params)).fetchall()
        return self._hydrate_rows(rows)

    def list_trashed(self, keyword: str | None = None) -> list[Note]:
        clauses = ["n.deleted_at IS NOT NULL"]
        params: list[object] = []

        if keyword is not None and keyword.strip():
            like_pattern = _escape_like(keyword.strip())
            clauses.append(
                "(n.title LIKE ? COLLATE NOCASE ESCAPE '\\' "
                "OR n.body LIKE ? COLLATE NOCASE ESCAPE '\\')"
            )
            params.extend([like_pattern, like_pattern])

        where_sql = " AND ".join(clauses)
        rows = self._db.connection.execute(
            f"""
            SELECT n.note_id, n.title, n.body, n.due_date, n.created_at, n.updated_at, n.deleted_at
            FROM note AS n
            WHERE {where_sql}
            ORDER BY n.deleted_at DESC, n.note_id DESC;
            """,
            tuple(params),
        ).fetchall()
        return self._hydrate_rows(rows)

    def set_deleted_at(self, note_id: int, ts: datetime | None) -> bool:
        deleted_val = format_utc_iso(ts) if ts is not None else None
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE note SET deleted_at = ? WHERE note_id = ?;",
                (deleted_val, note_id),
            )
            return cursor.rowcount > 0

    def delete_permanently(self, note_id: int) -> bool:
        with self._db.transaction() as conn:
            cursor = conn.execute("DELETE FROM note WHERE note_id = ?;", (note_id,))
            return cursor.rowcount > 0
