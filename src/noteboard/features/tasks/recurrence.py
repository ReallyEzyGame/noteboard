"""Pure Python calendar recurrence engine (zero UI or SQLite dependencies).

Designed as a clean pure-domain seam so it can be unit-tested deterministically
and optionally replaced by a native extension in future versions if needed.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from noteboard.features.tasks.model import RecurrenceFrequency, RecurrenceRule


def clamp_day_of_month(year: int, month: int, day: int) -> date:
    """Return a valid calendar date in (year, month), clamping day to month's end."""
    if not 1 <= month <= 12:
        raise ValueError(f"Month must be in 1..12, got {month}")
    if day < 1:
        raise ValueError(f"Day must be >= 1, got {day}")
    _, last_day = calendar.monthrange(year, month)
    return date(year, month, min(day, last_day))


def compute_next_due_date(base_date: date, rule: RecurrenceRule) -> date | None:
    """Compute the next calendar occurrence date from base_date according to rule.

    Returns None when the computed next date exceeds rule.end_date.
    """
    if rule.interval_value < 1:
        raise ValueError(f"Recurrence interval_value must be >= 1, got {rule.interval_value}")

    if rule.frequency == RecurrenceFrequency.DAILY:
        next_date = base_date + timedelta(days=rule.interval_value)
    elif rule.frequency == RecurrenceFrequency.WEEKLY:
        next_date = base_date + timedelta(weeks=rule.interval_value)
    elif rule.frequency == RecurrenceFrequency.MONTHLY:
        total_months = (base_date.year * 12 + (base_date.month - 1)) + rule.interval_value
        target_year, target_month_zero = divmod(total_months, 12)
        next_date = clamp_day_of_month(target_year, target_month_zero + 1, base_date.day)
    elif rule.frequency == RecurrenceFrequency.YEARLY:
        target_year = base_date.year + rule.interval_value
        next_date = clamp_day_of_month(target_year, base_date.month, base_date.day)
    else:
        raise ValueError(f"Unsupported recurrence frequency: {rule.frequency!r}")

    if rule.end_date is not None and next_date > rule.end_date:
        return None

    return next_date


class RecurrenceEngine:
    """Stateless pure domain service for calculating recurring task dates."""

    @staticmethod
    def clamp_day_of_month(year: int, month: int, day: int) -> date:
        return clamp_day_of_month(year, month, day)

    @staticmethod
    def compute_next_due_date(base_date: date, rule: RecurrenceRule) -> date | None:
        return compute_next_due_date(base_date, rule)
