"""Integration tests for SQLite schema migrations, BCNF constraints, and XDG paths."""

from __future__ import annotations

import os
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from noteboard.platform.xdg import XDGPaths
from noteboard.shared.db.connection import DatabaseManager
from noteboard.shared.db.migrations import MigrationRunner


class TestMigrationsAndSchemaConstraints(unittest.TestCase):
    """Applies 0001_initial_schema.sql and verifies PRAGMAs, tables, and CHECK/FK rules."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_noteboard.db"
        self.db = DatabaseManager(self.db_path)
        self.conn = self.db.connect()
        self.runner = MigrationRunner(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self._tmpdir.cleanup()

    def test_apply_initial_migration_and_idempotency(self) -> None:
        self.assertEqual(self.runner.get_current_version(), 0)
        applied = self.runner.apply_pending(XDGPaths.get_migrations_dir())
        self.assertEqual(applied, [1])
        self.assertEqual(self.runner.get_current_version(), 1)

        # Second run is a no-op
        self.assertEqual(self.runner.apply_pending(XDGPaths.get_migrations_dir()), [])

        # Verify WAL mode and foreign_keys = ON
        fk = self.conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        journal = str(self.conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        self.assertEqual(fk, 1)
        self.assertEqual(journal, "wal")

        # Verify all 8 expected BCNF tables exist
        rows = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table';"
        ).fetchall()
        table_names = {str(r["name"]) for r in rows}
        expected = {
            "schema_migration",
            "note",
            "recurrence_rule",
            "task",
            "tag",
            "note_tag",
            "task_tag",
            "note_task_link",
        }
        self.assertTrue(expected.issubset(table_names))

    def test_database_check_unique_and_cascade_constraints(self) -> None:
        self.runner.apply_pending(XDGPaths.get_migrations_dir())
        now = "2026-12-31T10:00:00Z"

        # ck_note_title_not_blank
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO note (title, body, created_at, updated_at) VALUES ('   ', '', ?, ?);",
                (now, now),
            )

        # ck_note_due_date_iso
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO note (title, due_date, created_at, updated_at) "
                "VALUES ('Valid', '31-12-2026', ?, ?);",
                (now, now),
            )

        # ck_recurrence_rule_frequency & ck_recurrence_rule_interval
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO recurrence_rule (frequency, interval_value, created_at) "
                "VALUES ('hourly', 1, ?);",
                (now,),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO recurrence_rule (frequency, interval_value, created_at) "
                "VALUES ('daily', 0, ?);",
                (now,),
            )

        # ck_task_completed_at_matches_status
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO task (title, status, priority, completed_at, created_at, updated_at) "
                "VALUES ('Mismatch', 'done', 'medium', NULL, ?, ?);",
                (now, now),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO task (title, status, priority, completed_at, created_at, updated_at) "
                "VALUES ('Mismatch 2', 'todo', 'medium', ?, ?, ?);",
                (now, now, now),
            )

        # uq_tag_name COLLATE NOCASE
        self.conn.execute("INSERT INTO tag (name, created_at) VALUES ('Errands', ?);", (now,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO tag (name, created_at) VALUES ('errands', ?);", (now,))

        # ON DELETE CASCADE across note_task_link, note_tag, task_tag
        note_id = self.conn.execute(
            "INSERT INTO note (title, created_at, updated_at) VALUES ('N1', ?, ?);",
            (now, now),
        ).lastrowid
        task_id = self.conn.execute(
            "INSERT INTO task (title, status, priority, created_at, updated_at) "
            "VALUES ('T1', 'todo', 'high', ?, ?);",
            (now, now),
        ).lastrowid
        tag_id = self.conn.execute("SELECT tag_id FROM tag WHERE name = 'errands';").fetchone()[0]

        self.conn.execute("INSERT INTO note_tag (note_id, tag_id) VALUES (?, ?);", (note_id, tag_id))
        self.conn.execute("INSERT INTO task_tag (task_id, tag_id) VALUES (?, ?);", (task_id, tag_id))
        self.conn.execute(
            "INSERT INTO note_task_link (note_id, task_id, created_at) VALUES (?, ?, ?);",
            (note_id, task_id, now),
        )

        self.conn.execute("DELETE FROM note WHERE note_id = ?;", (note_id,))
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM note_task_link;").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM note_tag;").fetchone()[0],
            0,
        )
        # Task and its tag remain intact
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM task_tag;").fetchone()[0],
            1,
        )

    def test_xdg_paths_resolution_and_private_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {"XDG_DATA_HOME": tmp, "NOTEBOARD_DB_PATH": ""},
                clear=False,
            ):
                data_dir = XDGPaths.get_data_dir("org.example.Noteboard")
                db_file = XDGPaths.get_database_path("org.example.Noteboard")
                self.assertEqual(data_dir, Path(tmp) / "org.example.Noteboard")
                self.assertEqual(db_file, data_dir / "app.db")
                mode = stat.S_IMODE(data_dir.stat().st_mode)
                self.assertEqual(mode, 0o700)


if __name__ == "__main__":
    unittest.main()
