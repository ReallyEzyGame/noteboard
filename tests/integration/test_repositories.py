"""Integration tests for repositories: filtering, sorting, LIKE escaping, and performance."""

from __future__ import annotations

import time
import unittest
from datetime import UTC, date, datetime

from noteboard.features.links.repository import LinkRepository
from noteboard.features.notes.model import Note, NoteDueDateFilter, NoteSortOrder
from noteboard.features.notes.repository import NoteRepository
from noteboard.features.tags.repository import TagRepository
from noteboard.features.tasks.model import (
    Task,
    TaskDueDateFilter,
    TaskPriority,
    TaskSortOrder,
    TaskStatus,
)
from noteboard.features.tasks.repository import TaskRepository
from noteboard.platform.xdg import XDGPaths
from noteboard.shared.db.connection import DatabaseManager
from noteboard.shared.db.migrations import MigrationRunner


class TestRepositoriesIntegration(unittest.TestCase):
    """Verifies repository SQL filtering, priority sorting, and < 100 ms responsiveness."""

    def setUp(self) -> None:
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        MigrationRunner(self.db).apply_pending(XDGPaths.get_migrations_dir())

        self.tag_repo = TagRepository(self.db)
        self.note_repo = NoteRepository(self.db, tag_repo=self.tag_repo)
        self.task_repo = TaskRepository(self.db, tag_repo=self.tag_repo)
        self.link_repo = LinkRepository(self.db, tag_repo=self.tag_repo)
        self.now = datetime(2026, 12, 31, 12, 0, 0, tzinfo=UTC)
        self.today = date(2026, 12, 31)

    def tearDown(self) -> None:
        self.db.close()

    def test_keyword_like_wildcard_escaping_and_due_filters(self) -> None:
        n1_id = self.note_repo.create(
            Note(
                title="100% Tax_Refund Checklist",
                body="Keep receipts safe",
                due_date=date(2026, 12, 25),  # Overdue
                created_at=self.now,
                updated_at=self.now,
            )
        )
        self.note_repo.create(
            Note(
                title="1000 TaxXRefund Draft",
                body="Other note",
                due_date=date(2026, 12, 31),  # Today
                created_at=self.now,
                updated_at=self.now,
            )
        )

        # Literal % and _ must only match n1, not n2!
        pct_matches = self.note_repo.list_active(keyword="100%")
        self.assertEqual([n.note_id for n in pct_matches], [n1_id])

        underscore_matches = self.note_repo.list_active(keyword="Tax_Refund")
        self.assertEqual([n.note_id for n in underscore_matches], [n1_id])

        overdue = self.note_repo.list_active(
            due_filter=NoteDueDateFilter.OVERDUE,
            reference_today=self.today,
        )
        self.assertEqual([n.note_id for n in overdue], [n1_id])

        due_today = self.note_repo.list_active(
            due_filter=NoteDueDateFilter.TODAY,
            reference_today=self.today,
        )
        self.assertEqual(len(due_today), 1)
        self.assertEqual(due_today[0].title, "1000 TaxXRefund Draft")

    def test_task_multi_status_filter_and_priority_sorting(self) -> None:
        # Scenario 4: filter by To-Do & Doing, sort by priority & due date
        home_tag = self.tag_repo.get_or_create("home", created_at=self.now)

        low_id = self.task_repo.create(
            Task(
                title="Organize closet",
                status=TaskStatus.TODO,
                priority=TaskPriority.LOW,
                due_date=date(2027, 1, 2),
                created_at=self.now,
                updated_at=self.now,
            )
        )
        high_id = self.task_repo.create(
            Task(
                title="Fix kitchen leak",
                status=TaskStatus.DOING,
                priority=TaskPriority.HIGH,
                due_date=date(2027, 1, 2),
                created_at=self.now,
                updated_at=self.now,
            )
        )
        done_id = self.task_repo.create(
            Task(
                title="Pay water bill",
                status=TaskStatus.DONE,
                priority=TaskPriority.HIGH,
                due_date=date(2026, 12, 20),
                completed_at=self.now,
                created_at=self.now,
                updated_at=self.now,
            )
        )
        self.tag_repo.set_task_tags(low_id, [home_tag.tag_id])
        self.tag_repo.set_task_tags(high_id, [home_tag.tag_id])
        self.tag_repo.set_task_tags(done_id, [home_tag.tag_id])

        active_open = self.task_repo.list_active(
            statuses=[TaskStatus.TODO, TaskStatus.DOING],
            tag_id=home_tag.tag_id,
            sort_by=TaskSortOrder.DUE_DATE_AND_PRIORITY,
            reference_today=self.today,
        )
        # Same due date -> High priority comes before Low priority, Done excluded
        self.assertEqual([t.task_id for t in active_open], [high_id, low_id])

        by_priority = self.task_repo.list_active(
            sort_by=TaskSortOrder.PRIORITY_DESC,
            reference_today=self.today,
        )
        # Active tasks precede Done tasks, ordered High -> Low
        self.assertEqual([t.task_id for t in by_priority], [high_id, low_id, done_id])

    def test_query_responsiveness_on_1000_items(self) -> None:
        """Verify filtering & sorting stays well below the 100 ms target (NFR 6.1)."""
        with self.db.transaction():
            tag = self.tag_repo.get_or_create("personal", created_at=self.now)
            for idx in range(500):
                nid = self.note_repo.create(
                    Note(
                        title=f"Personal Note #{idx}",
                        body="Reference body with groceries and study notes",
                        due_date=date(2027, 1, (idx % 28) + 1),
                        created_at=self.now,
                        updated_at=self.now,
                    )
                )
                self.tag_repo.set_note_tags(nid, [tag.tag_id])

                tid = self.task_repo.create(
                    Task(
                        title=f"Personal Task #{idx}",
                        body="Errand details and monthly bill reminder",
                        status=TaskStatus.TODO if idx % 2 == 0 else TaskStatus.DOING,
                        priority=TaskPriority.HIGH if idx % 3 == 0 else TaskPriority.MEDIUM,
                        due_date=date(2027, 1, (idx % 28) + 1),
                        created_at=self.now,
                        updated_at=self.now,
                    )
                )
                self.tag_repo.set_task_tags(tid, [tag.tag_id])

        start = time.perf_counter()
        matched_tasks = self.task_repo.list_active(
            keyword="bill",
            statuses=[TaskStatus.TODO, TaskStatus.DOING],
            tag_id=tag.tag_id,
            due_filter=TaskDueDateFilter.UPCOMING,
            reference_today=self.today,
            sort_by=TaskSortOrder.DUE_DATE_AND_PRIORITY,
        )
        matched_notes = self.note_repo.list_active(
            keyword="groceries",
            tag_id=tag.tag_id,
            sort_by=NoteSortOrder.DUE_DATE_ASC,
            reference_today=self.today,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        self.assertEqual(len(matched_tasks), 500)
        self.assertEqual(len(matched_notes), 500)
        self.assertLess(elapsed_ms, 100.0, f"Filtering took {elapsed_ms:.2f} ms (> 100 ms)")


if __name__ == "__main__":
    unittest.main()
