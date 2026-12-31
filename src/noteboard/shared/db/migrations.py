"""Sequential SQL migration runner tracking applied versions in schema_migration."""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from noteboard.shared.db.connection import DatabaseManager

_MIGRATION_FILE_RE = re.compile(r"^(\d+)_([a-zA-Z0-9_]+)\.sql$")


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split a SQL script into individual executable SQLite statements."""
    statements: list[str] = []
    buffer_lines: list[str] = []

    for raw_line in sql_text.splitlines():
        stripped = raw_line.strip()
        if not buffer_lines and (not stripped or stripped.startswith("--")):
            continue
        # Skip full-line SQL comments so trailing comments do not hold buffer open
        if stripped.startswith("--"):
            continue
        buffer_lines.append(raw_line)
        candidate = "\n".join(buffer_lines).strip()
        if candidate and sqlite3.complete_statement(candidate):
            statements.append(candidate)
            buffer_lines.clear()

    remainder = "\n".join(buffer_lines).strip()
    if remainder:
        raise ValueError(f"Incomplete SQL statement at end of migration: {remainder!r}")

    return statements


class MigrationRunner:
    """Applies numbered .sql migration files in ascending version order."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def _has_migration_table(self) -> bool:
        row = self._db.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migration';"
        ).fetchone()
        return row is not None

    def get_current_version(self) -> int:
        """Return the highest applied migration version, or 0 if uninitialized."""
        if not self._has_migration_table():
            return 0
        row = self._db.connection.execute(
            "SELECT COALESCE(MAX(version), 0) AS max_ver FROM schema_migration;"
        ).fetchone()
        return int(row["max_ver"]) if row is not None else 0

    def get_applied_versions(self) -> set[int]:
        """Return the set of all applied migration version numbers."""
        if not self._has_migration_table():
            return set()
        rows = self._db.connection.execute(
            "SELECT version FROM schema_migration ORDER BY version ASC;"
        ).fetchall()
        return {int(r["version"]) for r in rows}

    def discover_migrations(self, migrations_dir: Path) -> list[tuple[int, str, Path]]:
        """Return sorted (version, name, path) tuples from migrations_dir."""
        if not migrations_dir.is_dir():
            raise FileNotFoundError(f"Migrations directory does not exist: {migrations_dir}")

        discovered: dict[int, tuple[int, str, Path]] = {}
        for entry in sorted(migrations_dir.iterdir()):
            if not entry.is_file() or entry.suffix.lower() != ".sql":
                continue
            match = _MIGRATION_FILE_RE.match(entry.name)
            if not match:
                continue
            version = int(match.group(1))
            name = match.group(2)
            if version in discovered:
                raise ValueError(
                    f"Duplicate migration version {version}: "
                    f"{discovered[version][2].name} and {entry.name}"
                )
            discovered[version] = (version, name, entry)

        return [discovered[v] for v in sorted(discovered)]

    def apply_pending(
        self,
        migrations_dir: Path,
        applied_at_iso: str | None = None,
    ) -> list[int]:
        """Apply any unapplied SQL migrations atomically and return applied versions."""
        migrations = self.discover_migrations(migrations_dir)
        applied = self.get_applied_versions()
        newly_applied: list[int] = []

        timestamp = applied_at_iso or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        for version, name, sql_path in migrations:
            if version in applied:
                continue

            sql_text = sql_path.read_text(encoding="utf-8")
            statements = _split_sql_statements(sql_text)

            with self._db.transaction() as conn:
                for stmt in statements:
                    # PRAGMA foreign_keys cannot be modified inside a transaction;
                    # DatabaseManager already enables it per connection.
                    if stmt.strip().upper().startswith("PRAGMA FOREIGN_KEYS"):
                        continue
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migration (version, name, applied_at) VALUES (?, ?, ?);",
                    (version, name, timestamp),
                )

            newly_applied.append(version)
            applied.add(version)

        return newly_applied
