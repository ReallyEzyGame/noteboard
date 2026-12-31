"""Shared tagging feature slice."""

from noteboard.features.tags.model import Tag
from noteboard.features.tags.repository import TagRepository

__all__ = ["Tag", "TagRepository"]
