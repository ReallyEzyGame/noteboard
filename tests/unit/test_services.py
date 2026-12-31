"""Unit tests for feature services using in-memory SQLite and a deterministic FakeClock."""

from __future__ import annotations

import ast
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from noteboard.features.links.repository import LinkRepository
from noteboard.features.links.service import LinkService
from noteboard.features.notes.repository import NoteRepository
from noteboard.features.notes.service import NoteService
from noteboard.features.tags.repository import TagRepository
from noteboard.features.tags.service import TagService
from noteboard.features.tasks.model import (
    RecurrenceFrequency,
    RecurrenceRule,
    TaskPriority,
    TaskStatus,
)
from noteboard.features.tasks.recurrence import RecurrenceEngine
from noteboard.features.tasks.repository import TaskRepository
from noteboard.features.tasks.service import TaskService
from noteboard.features.trash.model import TrashItemType
from noteboard.features.trash.service import TrashService
from noteboard.platform.xdg import XDGPaths
from noteboard.shared.db.connection import DatabaseManager
from noteboard.shared.db.migrations import MigrationRunner
from noteboard.shared.errors import ValidationError


class FakeClock:
    """Deterministic test clock."""

    def __init__(self, now: datetime, today: date) -> None:
        self._now = now
        self._today = today

    def advance(self, seconds: int = 10, days: int = 0) -> None:
        self._now = self._now + timedelta(seconds=seconds, days=days)
        self._today = self._today + timedelta(days=days)

    def utc_now(self) -> datetime:
        return self._now

    def local_today(self) -> date:
        return self._today


class TestFeatureServices(unittest.TestCase):
    """Tests UC-01 through UC-07 and architecture package dependency rules."""

    def setUp(self) -> None:
        self.clock = FakeClock(
            now=datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC),
            today=date(2026, 12, 31),
        )
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        MigrationRunner(self.db).apply_pending(XDGPaths.get_migrations_dir())

        self.tag_repo = TagRepository(self.db)
        self.note_repo = NoteRepository(self.db, tag_repo=self.tag_repo)
        self.task_repo = TaskRepository(self.db, tag_repo=self.tag_repo)
        self.link_repo = LinkRepository(self.db, tag_repo=self.tag_repo)
        self.recurrence = RecurrenceEngine()

        self.tag_service = TagService(self.db, self.tag_repo, self.clock)
        self.note_service = NoteService(self.db, self.note_repo, self.tag_repo, self.clock)
        self.task_service = TaskService(
            self.db,
            self.task_repo,
            self.tag_repo,
            self.recurrence,
            self.clock,
        )
        self.link_service = LinkService(
            self.db,
            self.link_repo,
            self.note_repo,
            self.task_repo,
            self.clock,
        )
        self.trash_service = TrashService(
            self.db,
            self.note_repo,
            self.task_repo,
            self.clock,
        )

    def tearDown(self) -> None:
        self.db.close()

    def test_note_crud_validation_and_shared_case_insensitive_tags(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            self.note_service.create_note(title="   ", body="No title")
        self.assertEqual(ctx.exception.field, "title")

        note = self.note_service.create_note(
            title="Annual Motorcycle Maintenance",
            body="Garage contact: 555-0142",
            tag_names=["Vehicle", "errands", "VEHICLE"],
            due_date=date(2027, 1, 3),
        )
        self.assertIsNotNone(note.note_id)
        self.assertEqual([t.name for t in note.tags], ["errands", "Vehicle"])

        # Task using lowercase "vehicle" reuses the exact same tag row (FR-15)
        task = self.task_service.create_task(
            title="Change engine oil and brake fluid",
            priority=TaskPriority.HIGH,
            tag_names=["vehicle"],
        )
        self.assertEqual(len(self.tag_service.list_all_tags()), 2)
        self.assertEqual(task.tags[0].tag_id, note.tags[1].tag_id)

        self.clock.advance(seconds=60)
        assert note.note_id is not None
        updated = self.note_service.update_note_fields(
            note_id=note.note_id,
            title="Annual Motorcycle Maintenance (Updated)",
            body="Brake fluid DOT 4",
            tag_names=["vehicle", "maintenance"],
            due_date=None,
        )
        self.assertEqual(updated.title, "Annual Motorcycle Maintenance (Updated)")
        self.assertIsNone(updated.due_date)
        self.assertEqual([t.name for t in updated.tags], ["maintenance", "Vehicle"])

    def test_task_lifecycle_and_recurring_completion_spawns_next_occurrence(self) -> None:
        # Scenario 2: Monthly bill on the 5th
        rule = RecurrenceRule(frequency=RecurrenceFrequency.MONTHLY, interval_value=1)
        bill = self.task_service.create_task(
            title="Pay monthly electricity bill",
            body="Account #9910",
            priority=TaskPriority.HIGH,
            due_date=date(2027, 1, 5),
            rule=rule,
            tag_names=["bills", "home"],
        )
        assert bill.task_id is not None
        self.assertEqual(bill.status, TaskStatus.TODO)
        self.assertIsNone(bill.completed_at)

        # Move to Doing
        doing_task, spawned = self.task_service.set_task_status(bill.task_id, TaskStatus.DOING)
        self.assertEqual(doing_task.status, TaskStatus.DOING)
        self.assertIsNone(spawned)

        # Complete recurring task -> marks Done AND spawns next To-Do occurrence (FR-09)
        self.clock.advance(seconds=120)
        completed, next_occ = self.task_service.complete_task(bill.task_id)
        self.assertEqual(completed.status, TaskStatus.DONE)
        self.assertEqual(completed.completed_at, self.clock.utc_now())

        self.assertIsNotNone(next_occ)
        assert next_occ is not None
        self.assertNotEqual(next_occ.task_id, completed.task_id)
        self.assertEqual(next_occ.status, TaskStatus.TODO)
        self.assertIsNone(next_occ.completed_at)
        self.assertEqual(next_occ.due_date, date(2027, 2, 5))
        self.assertEqual(next_occ.parent_task_id, completed.task_id)
        self.assertEqual(next_occ.recurrence_rule_id, completed.recurrence_rule_id)
        self.assertEqual([t.name for t in next_occ.tags], ["bills", "home"])

        # Reopening completed task clears completed_at
        reopened, _ = self.task_service.set_task_status(completed.task_id, TaskStatus.TODO)  # type: ignore[arg-type]
        self.assertEqual(reopened.status, TaskStatus.TODO)
        self.assertIsNone(reopened.completed_at)

    def test_recurring_task_without_due_date_uses_completion_local_today(self) -> None:
        # UC-03 2a: Recurrence rule has no base due date -> relative to completion date
        weekly = RecurrenceRule(frequency=RecurrenceFrequency.WEEKLY, interval_value=1)
        task = self.task_service.create_task(
            title="Water indoor plants",
            due_date=None,
            rule=weekly,
        )
        assert task.task_id is not None
        _, next_occ = self.task_service.complete_task(task.task_id)
        self.assertIsNotNone(next_occ)
        assert next_occ is not None
        self.assertEqual(next_occ.due_date, date(2027, 1, 7))

    def test_recurring_task_past_end_date_does_not_spawn(self) -> None:
        rule = RecurrenceRule(
            frequency=RecurrenceFrequency.MONTHLY,
            interval_value=1,
            end_date=date(2027, 1, 31),
        )
        task = self.task_service.create_task(
            title="Short subscription check",
            due_date=date(2027, 1, 15),
            rule=rule,
        )
        assert task.task_id is not None
        completed, next_occ = self.task_service.complete_task(task.task_id)
        self.assertEqual(completed.status, TaskStatus.DONE)
        self.assertIsNone(next_occ)

    def test_bidirectional_linking_quick_create_and_trash_recovery(self) -> None:
        # Scenario 1 & Scenario 3
        lease_note = self.note_service.create_note(title="Apartment Lease Notes")
        renew_task = self.task_service.create_task(title="Renew lease agreement")
        assert lease_note.note_id is not None and renew_task.task_id is not None

        self.assertTrue(self.link_service.link_note_and_task(lease_note.note_id, renew_task.task_id))
        # Duplicate link prevented cleanly (UC-04 3a)
        self.assertFalse(
            self.link_service.link_note_and_task(lease_note.note_id, renew_task.task_id)
        )

        self.assertEqual(
            [t.task_id for t in self.link_service.list_active_tasks_for_note(lease_note.note_id)],
            [renew_task.task_id],
        )
        self.assertEqual(
            [n.note_id for n in self.link_service.list_active_notes_for_task(renew_task.task_id)],
            [lease_note.note_id],
        )

        # Soft-delete note -> disappears from active Notes AND task's linked notes list (FR-19)
        self.trash_service.soft_delete_note(lease_note.note_id)
        self.assertEqual(self.note_service.search_notes(), [])
        self.assertEqual(
            self.link_service.list_active_notes_for_task(renew_task.task_id),
            [],
        )
        trashed = self.trash_service.list_trashed_items()
        self.assertEqual(len(trashed), 1)
        self.assertEqual(trashed[0].item_type, TrashItemType.NOTE)

        # Restore note -> active again AND bidirectional link reappears (FR-20, Scenario 3)
        self.trash_service.restore_note(lease_note.note_id)
        self.assertEqual(len(self.note_service.search_notes()), 1)
        self.assertEqual(
            [n.note_id for n in self.link_service.list_active_notes_for_task(renew_task.task_id)],
            [lease_note.note_id],
        )

        # Right-click task -> Create New Note (FR-10, Sequence 3)
        receipt_note = self.link_service.create_linked_note_for_task(renew_task.task_id)
        assert receipt_note.note_id is not None
        linked_note_ids = {
            n.note_id for n in self.link_service.list_active_notes_for_task(renew_task.task_id)
        }
        self.assertEqual(linked_note_ids, {lease_note.note_id, receipt_note.note_id})

        # Unlink one note without deleting either item (FR-14)
        self.assertTrue(
            self.link_service.unlink_note_and_task(lease_note.note_id, renew_task.task_id)
        )
        self.assertIsNotNone(self.note_service.get_note(lease_note.note_id))
        self.assertIsNotNone(self.task_service.get_task(renew_task.task_id))

        # Permanent delete cascades remaining link cleanly (FR-21)
        self.trash_service.soft_delete_note(receipt_note.note_id)
        self.assertTrue(self.trash_service.permanently_delete_note(receipt_note.note_id))
        self.assertIsNone(self.note_service.get_note(receipt_note.note_id))
        self.assertEqual(
            self.link_service.list_active_notes_for_task(renew_task.task_id),
            [],
        )

    def test_package_dependency_boundaries(self) -> None:
        """Enforce acyclic package dependency rules from architect_and_imple_design.md §3.2."""
        src_pkg = Path(__file__).resolve().parents[2] / "src" / "noteboard"

        forbidden_prefixes: list[tuple[Path, tuple[str, ...]]] = [
            (
                src_pkg / "platform",
                ("noteboard.features", "noteboard.shared", "noteboard.app"),
            ),
            (
                src_pkg / "shared" / "db",
                ("noteboard.features", "noteboard.app", "gi"),
            ),
            (
                src_pkg / "shared" / "ui",
                ("noteboard.features", "noteboard.shared.db", "noteboard.app"),
            ),
            (
                src_pkg / "features" / "tags",
                (
                    "noteboard.features.notes",
                    "noteboard.features.tasks",
                    "noteboard.features.links",
                    "noteboard.features.trash",
                    "noteboard.app",
                ),
            ),
            (
                src_pkg / "features" / "notes",
                (
                    "noteboard.features.tasks.repository",
                    "noteboard.features.tasks.view",
                    "noteboard.app",
                ),
            ),
            (
                src_pkg / "features" / "tasks",
                (
                    "noteboard.features.notes.repository",
                    "noteboard.features.notes.view",
                    "noteboard.app",
                ),
            ),
            (src_pkg / "features" / "links", ("noteboard.app",)),
            (src_pkg / "features" / "trash", ("noteboard.app",)),
        ]

        for folder, disallowed in forbidden_prefixes:
            for py_file in folder.rglob("*.py"):
                tree = ast.parse(py_file.read_text(encoding="utf-8"))
                imported_modules: list[str] = []
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        imported_modules.extend(a.name for a in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        imported_modules.append(node.module)
                for mod in imported_modules:
                    for bad in disallowed:
                        self.assertFalse(
                            mod == bad or mod.startswith(f"{bad}."),
                            f"{py_file} imports forbidden module {mod!r} (rule: {bad!r})",
                        )


if __name__ == "__main__":
    unittest.main()
