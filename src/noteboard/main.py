"""Application entry point and Dependency Injection composition root."""

from __future__ import annotations

import sys
from pathlib import Path

# Guard against direct script execution (`python3 src/noteboard/main.py`) putting
# `src/noteboard` on sys.path[0], which would shadow stdlib `platform`.
if not __package__:
    _this_dir = Path(__file__).resolve().parent
    _src_dir = _this_dir.parent
    sys.path = [p for p in sys.path if Path(p or ".").resolve() != _this_dir]
    if str(_src_dir) not in sys.path:
        sys.path.insert(0, str(_src_dir))

from noteboard import APP_ID  # noqa: E402
from noteboard.features.links.repository import LinkRepository  # noqa: E402
from noteboard.features.links.service import LinkService  # noqa: E402
from noteboard.features.notes.repository import NoteRepository  # noqa: E402
from noteboard.features.notes.service import NoteService  # noqa: E402
from noteboard.features.tags.repository import TagRepository  # noqa: E402
from noteboard.features.tags.service import TagService  # noqa: E402
from noteboard.features.tasks.recurrence import RecurrenceEngine  # noqa: E402
from noteboard.features.tasks.repository import TaskRepository  # noqa: E402
from noteboard.features.tasks.service import TaskService  # noqa: E402
from noteboard.features.trash.service import TrashService  # noqa: E402
from noteboard.platform.clock import Clock, SystemClock, format_utc_iso  # noqa: E402
from noteboard.platform.xdg import XDGPaths  # noqa: E402
from noteboard.shared.db.connection import DatabaseManager  # noqa: E402
from noteboard.shared.db.migrations import MigrationRunner  # noqa: E402


def build_container(
    *,
    db_path: Path | str | None = None,
    migrations_dir: Path | None = None,
    clock: Clock | None = None,
) -> object:
    """Bootstrap SQLite, run pending migrations, and wire all repositories and services."""
    from noteboard.app.application import AppContainer

    resolved_clock = clock or SystemClock()
    resolved_db_path = db_path if db_path is not None else XDGPaths.get_database_path(APP_ID)
    resolved_migrations = (
        migrations_dir if migrations_dir is not None else XDGPaths.get_migrations_dir()
    )

    db = DatabaseManager(resolved_db_path)
    try:
        db.connect()
        runner = MigrationRunner(db)
        runner.apply_pending(
            resolved_migrations,
            applied_at_iso=format_utc_iso(resolved_clock.utc_now()),
        )
    except BaseException:
        db.close()
        raise

    tag_repo = TagRepository(db)
    note_repo = NoteRepository(db, tag_repo=tag_repo)
    task_repo = TaskRepository(db, tag_repo=tag_repo)
    link_repo = LinkRepository(db, tag_repo=tag_repo)
    recurrence_engine = RecurrenceEngine()

    tag_service = TagService(db=db, tag_repo=tag_repo, clock=resolved_clock)
    note_service = NoteService(
        db=db,
        note_repo=note_repo,
        tag_repo=tag_repo,
        clock=resolved_clock,
    )
    task_service = TaskService(
        db=db,
        task_repo=task_repo,
        tag_repo=tag_repo,
        recurrence=recurrence_engine,
        clock=resolved_clock,
    )
    link_service = LinkService(
        db=db,
        link_repo=link_repo,
        note_repo=note_repo,
        task_repo=task_repo,
        clock=resolved_clock,
    )
    trash_service = TrashService(
        db=db,
        note_repo=note_repo,
        task_repo=task_repo,
        clock=resolved_clock,
    )

    return AppContainer(
        db=db,
        clock=resolved_clock,
        tag_service=tag_service,
        note_service=note_service,
        task_service=task_service,
        link_service=link_service,
        trash_service=trash_service,
    )


def main(argv: list[str] | None = None) -> int:
    """Launch the Noteboard GTK4 / libadwaita desktop application."""
    from noteboard.app.application import NoteboardApplication

    args = sys.argv if argv is None else argv
    app = NoteboardApplication(container_factory=build_container)  # type: ignore[arg-type]
    return int(app.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
