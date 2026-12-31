"""XDG Base Directory resolution for local user data and SQL migrations."""

from __future__ import annotations

import os
from pathlib import Path


class XDGPaths:
    """Resolves XDG-compliant local storage and migration directories."""

    DB_FILENAME = "app.db"

    @staticmethod
    def get_base_data_home() -> Path:
        """Return XDG_DATA_HOME if set and non-empty, else ~/.local/share."""
        env_val = os.environ.get("XDG_DATA_HOME", "").strip()
        if env_val:
            base = Path(env_val).expanduser()
            if base.is_absolute():
                return base
        return Path.home() / ".local" / "share"

    @classmethod
    def get_data_dir(cls, app_id: str) -> Path:
        """Ensure and return the private per-user application data directory."""
        if not app_id or not app_id.strip():
            raise ValueError("app_id must not be empty")
        app_dir = cls.get_base_data_home() / app_id.strip()
        app_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(app_dir, 0o700)
        except OSError:
            pass
        return app_dir

    @classmethod
    def get_database_path(cls, app_id: str) -> Path:
        """Return the SQLite database file path (respecting NOTEBOARD_DB_PATH if set)."""
        override = os.environ.get("NOTEBOARD_DB_PATH", "").strip()
        if override:
            override_path = Path(override).expanduser()
            override_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            return override_path
        return cls.get_data_dir(app_id) / cls.DB_FILENAME

    @staticmethod
    def get_migrations_dir() -> Path:
        """Locate the directory containing sequential SQL migration files."""
        migrations_override = os.environ.get("NOTEBOARD_MIGRATIONS_DIR", "").strip()
        if migrations_override:
            return Path(migrations_override).expanduser()

        data_dir_override = os.environ.get("NOTEBOARD_DATA_DIR", "").strip()
        if data_dir_override:
            candidate = Path(data_dir_override).expanduser() / "migrations"
            if candidate.is_dir():
                return candidate

        # Development / source checkout layout: <repo_root>/data/migrations
        repo_root = Path(__file__).resolve().parents[3]
        repo_migrations = repo_root / "data" / "migrations"
        if repo_migrations.is_dir():
            return repo_migrations

        raise FileNotFoundError(
            f"Could not locate SQL migrations directory (checked {repo_migrations})"
        )
