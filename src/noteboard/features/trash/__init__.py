"""Trash soft-delete and recovery feature slice."""

from noteboard.features.trash.model import TrashedItem, TrashItemType

__all__ = ["TrashItemType", "TrashedItem"]
