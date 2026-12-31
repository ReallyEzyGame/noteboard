"""Task and RecurrenceRule domain models and enumerations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum

from noteboard.features.tags.model import Tag


class TaskStatus(StrEnum):
    """Lifecycle status of an active task."""

    TODO = "todo"
    DOING = "doing"
    DONE = "done"

    @property
    def label(self) -> str:
        return {
            TaskStatus.TODO: "To-Do",
            TaskStatus.DOING: "Doing",
            TaskStatus.DONE: "Done",
        }[self]


class TaskPriority(StrEnum):
    """Visual priority scale for tasks (OD-2)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def label(self) -> str:
        return {
            TaskPriority.LOW: "Low",
            TaskPriority.MEDIUM: "Medium",
            TaskPriority.HIGH: "High",
        }[self]


class RecurrenceFrequency(StrEnum):
    """Supported calendar recurrence frequencies."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"

    @property
    def label(self) -> str:
        return {
            RecurrenceFrequency.DAILY: "Daily",
            RecurrenceFrequency.WEEKLY: "Weekly",
            RecurrenceFrequency.MONTHLY: "Monthly",
            RecurrenceFrequency.YEARLY: "Yearly",
        }[self]

    @property
    def plural_unit(self) -> str:
        return {
            RecurrenceFrequency.DAILY: "days",
            RecurrenceFrequency.WEEKLY: "weeks",
            RecurrenceFrequency.MONTHLY: "months",
            RecurrenceFrequency.YEARLY: "years",
        }[self]


class TaskDueDateFilter(StrEnum):
    """Due-date filter options for active tasks."""

    ALL = "all"
    OVERDUE = "overdue"
    TODAY = "today"
    UPCOMING = "upcoming"
    HAS_DUE_DATE = "has_due_date"
    NO_DUE_DATE = "no_due_date"
    EXACT_DATE = "exact_date"


class TaskSortOrder(StrEnum):
    """Sort orders for active tasks."""

    DUE_DATE_AND_PRIORITY = "due_date_and_priority"
    PRIORITY_DESC = "priority_desc"
    DUE_DATE_ASC = "due_date_asc"
    UPDATED_DESC = "updated_desc"
    TITLE_ASC = "title_asc"


@dataclass(slots=True)
class RecurrenceRule:
    """Normalized recurrence definition shared across spawned task occurrences."""

    frequency: RecurrenceFrequency
    interval_value: int = 1
    end_date: date | None = None
    recurrence_rule_id: int | None = None
    created_at: datetime | None = None

    def describe(self) -> str:
        """Return a concise human-readable description of this recurrence rule."""
        if self.interval_value == 1:
            base = self.frequency.label
        else:
            base = f"Every {self.interval_value} {self.frequency.plural_unit}"
        if self.end_date is not None:
            return f"{base} (until {self.end_date.isoformat()})"
        return base


@dataclass(slots=True)
class Task:
    """Actionable personal task entity."""

    title: str
    created_at: datetime
    updated_at: datetime
    task_id: int | None = None
    body: str = ""
    status: TaskStatus = TaskStatus.TODO
    priority: TaskPriority = TaskPriority.MEDIUM
    due_date: date | None = None
    completed_at: datetime | None = None
    recurrence_rule_id: int | None = None
    parent_task_id: int | None = None
    deleted_at: datetime | None = None
    tags: tuple[Tag, ...] = field(default_factory=tuple)
    recurrence_rule: RecurrenceRule | None = None

    def is_trashed(self) -> bool:
        """Return True if this task has been soft-deleted into Trash."""
        return self.deleted_at is not None

    def is_recurring(self) -> bool:
        """Return True if this task has an associated recurrence rule."""
        return self.recurrence_rule_id is not None or self.recurrence_rule is not None
