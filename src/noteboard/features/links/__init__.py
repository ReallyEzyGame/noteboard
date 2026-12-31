"""Bidirectional Note <-> Task linking feature slice."""

from noteboard.features.links.model import NoteTaskLink
from noteboard.features.links.repository import LinkRepository

__all__ = ["LinkRepository", "NoteTaskLink"]
