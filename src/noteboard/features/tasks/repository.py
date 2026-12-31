"""SQLite persistence for task and recurrence_rule tables."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date, datetime

from noteboard.features.tags.model import Tag
from noteboard.features.tags.repository import TagRepository
from noteboard.features.tasks.model import (
    RecurrenceFrequency,
    RecurrenceRule,
    Task,
    TaskDueDateFilter,
    TaskPriority,
    TaskSortOrder,
    TaskStatus,
)
from noteboard.platform.clock import (
    format_iso_date,
    format_utc_iso,
    parse_iso_date,
    parse_utc_iso,
)
from noteboard.shared.db.connection import DatabaseManager


def _escape_like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def row_to_recurrence_rule(row: sqlite3.Row) -> RecurrenceRule:
    end_raw = row["rr_end_date"] if "rr_end_date" in row.keys() else row["end_date"]
    created_raw = row["rr_created_at"] if "rr_created_at" in row.keys() else row["created_at"]
    freq_raw = row["rr_frequency"] if "rr_frequency" in row.keys() else row["frequency"]
    interval_raw = (
        row["rr_interval_value"] if "rr_interval_value" in row.keys() else row["interval_value"]
    )
    rule_id_raw = (
        row["rr_id"] if "rr_id" in row.keys() else row["recurrence_rule_id"]
    )
    return RecurrenceRule(
        recurrence_rule_id=int(rule_id_raw),
        frequency=RecurrenceFrequency(str(freq_raw)),
        interval_value=int(interval_raw),
        end_date=parse_iso_date(str(end_raw)) if end_raw is not None else None,
        created_at=parse_utc_iso(str(created_raw)),
    )


def row_to_task(
    row: sqlite3.Row,
    tags: tuple[Tag, ...] = (),
    recurrence_rule: RecurrenceRule | None = None,
) -> Task:
    keys = row.keys()
    if recurrence_rule is None and "rr_id" in keys and row["rr_id"] is not None:
        recurrence_rule = row_to_recurrence_rule(row)

    due_raw = row["due_date"]
    completed_raw = row["completed_at"]
    deleted_raw = row["deleted_at"]
    rr_id_raw = row["recurrence_rule_id"]
    parent_raw = row["parent_task_id"]

    return Task(
        task_id=int(row["task_id"]),
        title=str(row["title"]),
        body=str(row["body"]),
        status=TaskStatus(str(row["status"])),
        priority=TaskPriority(str(row["priority"])),
        due_date=parse_iso_date(str(due_raw)) if due_raw is not None else None,
        completed_at=parse_utc_iso(str(completed_raw)) if completed_raw is not None else None,
        recurrence_rule_id=int(rr_id_raw) if rr_id_raw is not None else None,
        parent_task_id=int(parent_raw) if parent_raw is not None else None,
        created_at=parse_utc_iso(str(row["created_at"])),
        updated_at=parse_utc_iso(str(row["updated_at"])),
        deleted_at=parse_utc_iso(str(deleted_raw)) if deleted_raw is not None else None,
        tags=tags,
        recurrence_rule=recurrence_rule,
    )


_TASK_JOIN_SELECT = """
    SELECT
        t.task_id,
        t.title,
        t.body,
        t.status,
        t.priority,
        t.due_date,
        t.completed_at,
        t.recurrence_rule_id,
        t.parent_task_id,
        t.created_at,
        t.updated_at,
        t.deleted_at,
        rr.recurrence_rule_id AS rr_id,
        rr.frequency AS rr_frequency,
        rr.interval_value AS rr_interval_value,
        rr.end_date AS rr_end_date,
        rr.created_at AS rr_created_at
    FROM task AS t
    LEFT JOIN recurrence_rule AS rr
        ON rr.recurrence_rule_id = t.recurrence_rule_id
"""


class TaskRepository:
    """Persistence and query execution for task and recurrence_rule tables."""

    def __init__(
        self,
        db: DatabaseManager,
        tag_repo: TagRepository | None = None,
    ) -> None:
        self._db = db
        self._tag_repo = tag_repo or TagRepository(db)

    def create_recurrence_rule(self, rule: RecurrenceRule, created_at: datetime) -> int:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recurrence_rule (frequency, interval_value, end_date, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (
                    rule.frequency.value,
                    rule.interval_value,
                    format_iso_date(rule.end_date) if rule.end_date is not None else None,
                    format_utc_iso(rule.created_at or created_at),
                ),
            )
            rule_id = int(cursor.lastrowid)
            rule.recurrence_rule_id = rule_id
            if rule.created_at is None:
                rule.created_at = created_at
            return rule_id

    def update_recurrence_rule(self, rule: RecurrenceRule) -> None:
        if rule.recurrence_rule_id is None:
            raise ValueError("Cannot update RecurrenceRule without recurrence_rule_id")
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE recurrence_rule
                SET frequency = ?, interval_value = ?, end_date = ?
                WHERE recurrence_rule_id = ?;
                """,
                (
                    rule.frequency.value,
                    rule.interval_value,
                    format_iso_date(rule.end_date) if rule.end_date is not None else None,
                    rule.recurrence_rule_id,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"RecurrenceRule {rule.recurrence_rule_id} does not exist")

    def get_recurrence_rule(self, recurrence_rule_id: int) -> RecurrenceRule | None:
        row = self._db.connection.execute(
            """
            SELECT recurrence_rule_id, frequency, interval_value, end_date, created_at
            FROM recurrence_rule
            WHERE recurrence_rule_id = ?;
            """,
            (recurrence_rule_id,),
        ).fetchone()
        return row_to_recurrence_rule(row) if row is not None else None

    def delete_recurrence_rule_if_unreferenced(self, recurrence_rule_id: int) -> bool:
        """Delete a recurrence_rule row only if no task references it."""
        with self._db.transaction() as conn:
            ref_row = conn.execute(
                "SELECT 1 FROM task WHERE recurrence_rule_id = ? LIMIT 1;",
                (recurrence_rule_id,),
            ).fetchone()
            if ref_row is not None:
                return False
            cursor = conn.execute(
                "DELETE FROM recurrence_rule WHERE recurrence_rule_id = ?;",
                (recurrence_rule_id,),
            )
            return cursor.rowcount > 0

    def create(self, task: Task) -> int:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO task (
                    title,
                    body,
                    status,
                    priority,
                    due_date,
                    completed_at,
                    recurrence_rule_id,
                    parent_task_id,
                    created_at,
                    updated_at,
                    deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    task.title,
                    task.body,
                    task.status.value,
                    task.priority.value,
                    format_iso_date(task.due_date) if task.due_date is not None else None,
                    format_utc_iso(task.completed_at) if task.completed_at is not None else None,
                    task.recurrence_rule_id,
                    task.parent_task_id,
                    format_utc_iso(task.created_at),
                    format_utc_iso(task.updated_at),
                    format_utc_iso(task.deleted_at) if task.deleted_at is not None else None,
                ),
            )
            task_id = int(cursor.lastrowid)
            task.task_id = task_id
            return task_id

    def update(self, task: Task) -> None:
        if task.task_id is None:
            raise ValueError("Cannot update Task without task_id")
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE task
                SET
                    title = ?,
                    body = ?,
                    status = ?,
                    priority = ?,
                    due_date = ?,
                    completed_at = ?,
                    recurrence_rule_id = ?,
                    parent_task_id = ?,
                    updated_at = ?,
                    deleted_at = ?
                WHERE task_id = ?;
                """,
                (
                    task.title,
                    task.body,
                    task.status.value,
                    task.priority.value,
                    format_iso_date(task.due_date) if task.due_date is not None else None,
                    format_utc_iso(task.completed_at) if task.completed_at is not None else None,
                    task.recurrence_rule_id,
                    task.parent_task_id,
                    format_utc_iso(task.updated_at),
                    format_utc_iso(task.deleted_at) if task.deleted_at is not None else None,
                    task.task_id,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Task {task.task_id} does not exist")

    def get_by_id(self, task_id: int) -> Task | None:
        row = self._db.connection.execute(
            f"{_TASK_JOIN_SELECT} WHERE t.task_id = ?;",
            (task_id,),
        ).fetchone()
        if row is None:
            return None
        tags = tuple(self._tag_repo.list_for_task(task_id))
        return row_to_task(row, tags=tags)

    def _hydrate_rows(self, rows: list[sqlite3.Row]) -> list[Task]:
        if not rows:
            return []
        task_ids = [int(r["task_id"]) for r in rows]
        tags_map = self._tag_repo.list_for_tasks(task_ids)
        return [row_to_task(r, tags=tags_map.get(int(r["task_id"]), ())) for r in rows]

    def list_active(
        self,
        keyword: str | None = None,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        tag_id: int | None = None,
        *,
        statuses: Sequence[TaskStatus] | None = None,
        due_date: date | None = None,
        due_filter: TaskDueDateFilter = TaskDueDateFilter.ALL,
        reference_today: date | None = None,
        sort_by: TaskSortOrder = TaskSortOrder.DUE_DATE_AND_PRIORITY,
    ) -> list[Task]:
        clauses: list[str] = ["t.deleted_at IS NULL"]
        params: list[object] = []

        if status is not None:
            clauses.append("t.status = ?")
            params.append(status.value)
        elif statuses:
            unique_statuses = [s.value for s in dict.fromkeys(statuses)]
            placeholders = ",".join("?" for _ in unique_statuses)
            clauses.append(f"t.status IN ({placeholders})")
            params.extend(unique_statuses)

        if priority is not None:
            clauses.append("t.priority = ?")
            params.append(priority.value)

        if tag_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM task_tag AS tt "
                "WHERE tt.task_id = t.task_id AND tt.tag_id = ?)"
            )
            params.append(tag_id)

        if keyword is not None and keyword.strip():
            like_pattern = _escape_like(keyword.strip())
            clauses.append(
                "(t.title LIKE ? COLLATE NOCASE ESCAPE '\\' "
                "OR t.body LIKE ? COLLATE NOCASE ESCAPE '\\')"
            )
            params.extend([like_pattern, like_pattern])

        today_iso = format_iso_date(reference_today or date.today())
        if due_date is not None and (
            due_filter in (TaskDueDateFilter.ALL, TaskDueDateFilter.EXACT_DATE)
        ):
            clauses.append("t.due_date = ?")
            params.append(format_iso_date(due_date))
        elif due_filter == TaskDueDateFilter.OVERDUE:
            clauses.append("t.due_date IS NOT NULL AND t.due_date < ? AND t.status <> 'done'")
            params.append(today_iso)
        elif due_filter == TaskDueDateFilter.TODAY:
            clauses.append("t.due_date = ?")
            params.append(today_iso)
        elif due_filter == TaskDueDateFilter.UPCOMING:
            clauses.append("t.due_date IS NOT NULL AND t.due_date > ?")
            params.append(today_iso)
        elif due_filter == TaskDueDateFilter.HAS_DUE_DATE:
            clauses.append("t.due_date IS NOT NULL")
        elif due_filter == TaskDueDateFilter.NO_DUE_DATE:
            clauses.append("t.due_date IS NULL")

        priority_case = "CASE t.priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"
        status_active_first = "CASE WHEN t.status = 'done' THEN 1 ELSE 0 END"
        due_null_last = "CASE WHEN t.due_date IS NULL THEN 1 ELSE 0 END"

        order_sql_map: dict[TaskSortOrder, str] = {
            TaskSortOrder.DUE_DATE_AND_PRIORITY: (
                f"{status_active_first} ASC, {due_null_last} ASC, "
                f"t.due_date ASC, {priority_case} ASC, t.updated_at DESC, t.task_id DESC"
            ),
            TaskSortOrder.PRIORITY_DESC: (
                f"{status_active_first} ASC, {priority_case} ASC, "
                f"{due_null_last} ASC, t.due_date ASC, t.updated_at DESC, t.task_id DESC"
            ),
            TaskSortOrder.DUE_DATE_ASC: (
                f"{due_null_last} ASC, t.due_date ASC, "
                f"{priority_case} ASC, t.updated_at DESC, t.task_id DESC"
            ),
            TaskSortOrder.UPDATED_DESC: "t.updated_at DESC, t.task_id DESC",
            TaskSortOrder.TITLE_ASC: "t.title COLLATE NOCASE ASC, t.updated_at DESC",
        }
        order_sql = order_sql_map.get(sort_by, order_sql_map[TaskSortOrder.DUE_DATE_AND_PRIORITY])

        where_sql = " AND ".join(clauses)
        query = f"{_TASK_JOIN_SELECT} WHERE {where_sql} ORDER BY {order_sql};"
        rows = self._db.connection.execute(query, tuple(params)).fetchall()
        return self._hydrate_rows(rows)

    def list_trashed(self, keyword: str | None = None) -> list[Task]:
        clauses = ["t.deleted_at IS NOT NULL"]
        params: list[object] = []

        if keyword is not None and keyword.strip():
            like_pattern = _escape_like(keyword.strip())
            clauses.append(
                "(t.title LIKE ? COLLATE NOCASE ESCAPE '\\' "
                "OR t.body LIKE ? COLLATE NOCASE ESCAPE '\\')"
            )
            params.extend([like_pattern, like_pattern])

        where_sql = " AND ".join(clauses)
        rows = self._db.connection.execute(
            f"{_TASK_JOIN_SELECT} WHERE {where_sql} ORDER BY t.deleted_at DESC, t.task_id DESC;",
            tuple(params),
        ).fetchall()
        return self._hydrate_rows(rows)

    def set_deleted_at(self, task_id: int, ts: datetime | None) -> bool:
        deleted_val = format_utc_iso(ts) if ts is not None else None
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE task SET deleted_at = ? WHERE task_id = ?;",
                (deleted_val, task_id),
            )
            return cursor.rowcount > 0

    def delete_permanently(self, task_id: int) -> bool:
        with self._db.transaction() as conn:
            rr_row = conn.execute(
                "SELECT recurrence_rule_id FROM task WHERE task_id = ?;",
                (task_id,),
            ).fetchone()
            cursor = conn.execute("DELETE FROM task WHERE task_id = ?;", (task_id,))
            deleted = cursor.rowcount > 0
            if deleted and rr_row is not None and rr_row["recurrence_rule_id"] is not None:
                self.delete_recurrence_rule_if_unreferenced(int(rr_row["recurrence_rule_id"]))
            return deleted
