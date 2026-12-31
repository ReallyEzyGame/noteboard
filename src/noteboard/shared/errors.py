"""Domain validation errors shared across services and UI forms."""

from __future__ import annotations


class ValidationError(ValueError):
    """Raised when user input violates domain validation constraints."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field
