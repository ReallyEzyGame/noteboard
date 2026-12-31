"""SQLite 3 connection manager with WAL durability, FK enforcement, and nested transactions."""

from __future__ import annotations

import os
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class DatabaseManager:
    """Manages a local SQLite connection and atomic (nested-safe) transactions."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = str(db_path)
        self._conn: sqlite3.Connection | None = None
        self._tx_depth: int = 0

    @property
    def db_path(self) -> str:
        return self._db_path

    def connect(self) -> sqlite3.Connection:
        """Open (or return the active) SQLite connection with required PRAGMAs."""
        if self._conn is not None:
            return self._conn

        is_memory = self._db_path == ":memory:" or self._db_path.startswith("file::memory:")
        if not is_memory:
            parent = Path(self._db_path).expanduser().parent
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)

        if sys.version_info >= (3, 12):
            conn = sqlite3.connect(self._db_path, autocommit=True)
        else:
            conn = sqlite3.connect(self._db_path, isolation_level=None)

        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA journal_mode = WAL;")

        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        if fk_enabled != 1:
            conn.close()
            raise RuntimeError("SQLite failed to enable PRAGMA foreign_keys = ON")

        if not is_memory and os.path.exists(self._db_path):
            try:
                os.chmod(self._db_path, 0o600)
            except OSError:
                pass

        self._conn = conn
        self._tx_depth = 0
        return conn

    @property
    def connection(self) -> sqlite3.Connection:
        """Return the open SQLite connection, connecting lazily if needed."""
        return self.connect()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute a block atomically; supports re-entrant nested savepoints."""
        conn = self.connect()
        depth = self._tx_depth
        savepoint_name = f"sp_noteboard_{depth}"

        if depth == 0:
            conn.execute("BEGIN IMMEDIATE;")
        else:
            conn.execute(f"SAVEPOINT {savepoint_name};")

        self._tx_depth += 1
        try:
            yield conn
        except BaseException:
            self._tx_depth -= 1
            if depth == 0:
                conn.execute("ROLLBACK;")
            else:
                conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint_name};")
                conn.execute(f"RELEASE SAVEPOINT {savepoint_name};")
            raise
        else:
            self._tx_depth -= 1
            if depth == 0:
                conn.execute("COMMIT;")
            else:
                conn.execute(f"RELEASE SAVEPOINT {savepoint_name};")

    def close(self) -> None:
        """Close the underlying SQLite connection cleanly."""
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None
                self._tx_depth = 0
