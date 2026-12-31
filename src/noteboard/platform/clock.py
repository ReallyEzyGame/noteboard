"""System clock abstraction and ISO-8601 UTC / local calendar date helpers."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Protocol


class Clock(Protocol):
    """Protocol for obtaining current UTC timestamp and local calendar date."""

    def utc_now(self) -> datetime:
        """Return the current UTC-aware timestamp."""
        ...

    def local_today(self) -> date:
        """Return the current local calendar date."""
        ...


class SystemClock:
    """Production OS clock implementation."""

    def utc_now(self) -> datetime:
        return datetime.now(UTC).replace(microsecond=0)

    def local_today(self) -> date:
        return datetime.now().astimezone().date()


def format_utc_iso(dt: datetime) -> str:
    """Format a datetime as UTC ISO-8601 string YYYY-MM-DDTHH:MM:SSZ."""
    if dt.tzinfo is None:
        utc_dt = dt.replace(tzinfo=UTC)
    else:
        utc_dt = dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(value: str) -> datetime:
    """Parse a UTC ISO-8601 timestamp string into a UTC-aware datetime."""
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def format_iso_date(value: date) -> str:
    """Format a calendar date as YYYY-MM-DD."""
    return value.isoformat()


def parse_iso_date(value: str) -> date:
    """Strictly parse a YYYY-MM-DD calendar date string, rejecting invalid dates."""
    cleaned = value.strip()
    if len(cleaned) != 10 or cleaned[4] != "-" or cleaned[7] != "-":
        raise ValueError(f"Date must be in YYYY-MM-DD format, got {value!r}")
    return date.fromisoformat(cleaned)
