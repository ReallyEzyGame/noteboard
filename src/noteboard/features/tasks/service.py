"""Task workflow, validation, filtering, and recurring occurrence spawning service."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from noteboard.features.tags.repository import TagRepository
from noteboard.features.tags.service import normalize_tag_names
from noteboard.features.tasks.model import (
    RecurrenceRule,
    Task,
    TaskDueDateFilter,
    TaskPriority,
    TaskSortOrder,
    TaskStatus,
)
from noteboard.features.tasks.recurrence import RecurrenceEngine
from noteboard.features.tasks.repository import TaskRepository
from noteboard.platform.clock import Clock
from noteboard.shared.db.connection import DatabaseManager
from noteboard.shared.errors import ValidationError


def _validate_task_inputs(
    title: str,
    due_date: date | None,
    rule: RecurrenceRule | None,
) -> str:
    cleaned_title = title.strip()
    if not cleaned_title:
        raise ValidationError("Task title is required and cannot be blank.", field="title")

    if rule is not None:
        if rule.interval_value < 1:
            raise ValidationError(
                "Recurrence interval must be at least 1.",
                field="recurrence_interval",
            )
        if due_date is not None and rule.end_date is not None and rule.end_date < due_date:
            raise ValidationError(
                "Recurrence end date cannot be earlier than the task due date.",
                field="recurrence_end_date",
            )

    return cleaned_title


class TaskService:
    """Application service for managing tasks and spawning recurring occurrences."""

    def __init__(
        self,
        db: DatabaseManager,
        task_repo: TaskRepository,
        tag_repo: TagRepository,
        recurrence: RecurrenceEngine,
        clock: Clock,
    ) -> None:
        self._db = db
        self._task_repo = task_repo
        self._tag_repo = tag_repo
        self._recurrence = recurrence
        self._clock = clock

    def create_task(
        self,
        title: str,
        body: str = "",
        priority: TaskPriority = TaskPriority.MEDIUM,
        due_date: date | None = None,
        rule: RecurrenceRule | None = None,
        tag_names: Sequence[str] = (),
        status: TaskStatus = TaskStatus.TODO,
    ) -> Task:
        cleaned_title = _validate_task_inputs(title, due_date, rule)
        normalized_tags = normalize_tag_names(tag_names)
        now = self._clock.utc_now()

        with self._db.transaction():
            rule_id: int | None = None
            if rule is not None:
                new_rule = RecurrenceRule(
                    frequency=rule.frequency,
                    interval_value=rule.interval_value,
                    end_date=rule.end_date,
                    created_at=now,
                )
                rule_id = self._task_repo.create_recurrence_rule(new_rule, created_at=now)

            completed_at = now if status == TaskStatus.DONE else None
            task = Task(
                title=cleaned_title,
                body=body,
                status=status,
                priority=priority,
                due_date=due_date,
                completed_at=completed_at,
                recurrence_rule_id=rule_id,
                parent_task_id=None,
                created_at=now,
                updated_at=now,
            )
            task_id = self._task_repo.create(task)

            if normalized_tags:
                tags = [self._tag_repo.get_or_create(name, created_at=now) for name in normalized_tags]
                self._tag_repo.set_task_tags(task_id, [t.tag_id for t in tags])
            else:
                self._tag_repo.set_task_tags(task_id, [])

        hydrated = self._task_repo.get_by_id(task_id)
        assert hydrated is not None
        return hydrated

    def complete_task(self, task_id: int) -> tuple[Task, Task | None]:
        """Mark task Done and atomically spawn the next occurrence if recurring (FR-09)."""
        now = self._clock.utc_now()
        today = self._clock.local_today()

        with self._db.transaction():
            task = self._task_repo.get_by_id(task_id)
            if task is None:
                raise LookupError(f"Task {task_id} not found")
            if task.is_trashed():
                raise ValidationError(
                    "Cannot complete a trashed task; restore it from Trash first."
                )

            if task.status == TaskStatus.DONE:
                return (task, None)

            rule = task.recurrence_rule
            if rule is None and task.recurrence_rule_id is not None:
                rule = self._task_repo.get_recurrence_rule(task.recurrence_rule_id)

            task.status = TaskStatus.DONE
            task.completed_at = now
            task.updated_at = now
            self._task_repo.update(task)

            spawned_task_id: int | None = None
            if rule is not None:
                base_date = task.due_date if task.due_date is not None else today
                next_due_date = self._recurrence.compute_next_due_date(base_date, rule)
                if next_due_date is not None:
                    next_occurrence = Task(
                        title=task.title,
                        body=task.body,
                        status=TaskStatus.TODO,
                        priority=task.priority,
                        due_date=next_due_date,
                        completed_at=None,
                        recurrence_rule_id=rule.recurrence_rule_id,
                        parent_task_id=task_id,
                        created_at=now,
                        updated_at=now,
                    )
                    spawned_task_id = self._task_repo.create(next_occurrence)
                    self._tag_repo.copy_task_tags(task_id, spawned_task_id)

        completed_hydrated = self._task_repo.get_by_id(task_id)
        assert completed_hydrated is not None
        spawned_hydrated = (
            self._task_repo.get_by_id(spawned_task_id) if spawned_task_id is not None else None
        )
        return (completed_hydrated, spawned_hydrated)

    def set_task_status(self, task_id: int, new_status: TaskStatus) -> tuple[Task, Task | None]:
        """Transition task status; entering DONE triggers recurrence evaluation."""
        if new_status == TaskStatus.DONE:
            return self.complete_task(task_id)

        now = self._clock.utc_now()
        with self._db.transaction():
            task = self._task_repo.get_by_id(task_id)
            if task is None:
                raise LookupError(f"Task {task_id} not found")
            if task.is_trashed():
                raise ValidationError(
                    "Cannot update status of a trashed task; restore it from Trash first."
                )

            task.status = new_status
            task.completed_at = None
            task.updated_at = now
            self._task_repo.update(task)

        hydrated = self._task_repo.get_by_id(task_id)
        assert hydrated is not None
        return (hydrated, None)

    def update_task_fields(
        self,
        task_id: int,
        title: str,
        body: str = "",
        status: TaskStatus = TaskStatus.TODO,
        priority: TaskPriority = TaskPriority.MEDIUM,
        due_date: date | None = None,
        rule: RecurrenceRule | None = None,
        tag_names: Sequence[str] = (),
    ) -> tuple[Task, Task | None]:
        """Update all editable task fields; entering DONE spawns next recurring occurrence."""
        cleaned_title = _validate_task_inputs(title, due_date, rule)
        normalized_tags = normalize_tag_names(tag_names)
        now = self._clock.utc_now()

        with self._db.transaction():
            existing = self._task_repo.get_by_id(task_id)
            if existing is None:
                raise LookupError(f"Task {task_id} not found")
            if existing.is_trashed():
                raise ValidationError(
                    "Cannot edit a trashed task; restore it from Trash first."
                )

            old_rule_id = existing.recurrence_rule_id
            if rule is None:
                new_rule_id = None
            elif old_rule_id is not None:
                updated_rule = RecurrenceRule(
                    recurrence_rule_id=old_rule_id,
                    frequency=rule.frequency,
                    interval_value=rule.interval_value,
                    end_date=rule.end_date,
                )
                self._task_repo.update_recurrence_rule(updated_rule)
                new_rule_id = old_rule_id
            else:
                created_rule = RecurrenceRule(
                    frequency=rule.frequency,
                    interval_value=rule.interval_value,
                    end_date=rule.end_date,
                    created_at=now,
                )
                new_rule_id = self._task_repo.create_recurrence_rule(created_rule, created_at=now)

            transitioning_to_done = (
                existing.status != TaskStatus.DONE and status == TaskStatus.DONE
            )

            existing.title = cleaned_title
            existing.body = body
            existing.priority = priority
            existing.due_date = due_date
            existing.recurrence_rule_id = new_rule_id
            existing.updated_at = now

            if not transitioning_to_done:
                existing.status = status
                if status == TaskStatus.DONE:
                    existing.completed_at = existing.completed_at or now
                else:
                    existing.completed_at = None

            self._task_repo.update(existing)

            if old_rule_id is not None and new_rule_id is None:
                self._task_repo.delete_recurrence_rule_if_unreferenced(old_rule_id)

            tags = [self._tag_repo.get_or_create(name, created_at=now) for name in normalized_tags]
            self._tag_repo.set_task_tags(task_id, [t.tag_id for t in tags])

            if transitioning_to_done:
                return self.complete_task(task_id)

        hydrated = self._task_repo.get_by_id(task_id)
        assert hydrated is not None
        return (hydrated, None)

    def get_task(self, task_id: int) -> Task | None:
        return self._task_repo.get_by_id(task_id)

    def search_tasks(
        self,
        keyword: str | None = None,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        tag_id: int | None = None,
        *,
        statuses: Sequence[TaskStatus] | None = None,
        due_date: date | None = None,
        due_filter: TaskDueDateFilter = TaskDueDateFilter.ALL,
        sort_by: TaskSortOrder = TaskSortOrder.DUE_DATE_AND_PRIORITY,
    ) -> list[Task]:
        return self._task_repo.list_active(
            keyword=keyword,
            status=status,
            priority=priority,
            tag_id=tag_id,
            statuses=statuses,
            due_date=due_date,
            due_filter=due_filter,
            reference_today=self._clock.local_today(),
            sort_by=sort_by,
        )
