"""Adw.Application subclass managing startup, DI container, and fatal error handling."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio  # noqa: E402

from noteboard import APP_ID, APP_NAME  # noqa: E402
from noteboard.app.main_window import MainWindow  # noqa: E402
from noteboard.features.links.service import LinkService  # noqa: E402
from noteboard.features.notes.service import NoteService  # noqa: E402
from noteboard.features.tags.service import TagService  # noqa: E402
from noteboard.features.tasks.service import TaskService  # noqa: E402
from noteboard.features.trash.service import TrashService  # noqa: E402
from noteboard.platform.clock import Clock  # noqa: E402
from noteboard.shared.db.connection import DatabaseManager  # noqa: E402
from noteboard.shared.ui.dialogs import present_error_dialog  # noqa: E402


@dataclass(slots=True)
class AppContainer:
    """Dependency-injected services and database handle for the single-window app."""

    db: DatabaseManager
    clock: Clock
    tag_service: TagService
    note_service: NoteService
    task_service: TaskService
    link_service: LinkService
    trash_service: TrashService

    def close(self) -> None:
        self.db.close()


class NoteboardApplication(Adw.Application):
    """Native GNOME / Fedora libadwaita desktop application."""

    def __init__(
        self,
        container_factory: Callable[[], AppContainer],
        *,
        application_id: str = APP_ID,
    ) -> None:
        super().__init__(
            application_id=application_id,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self._container_factory = container_factory
        self._container: AppContainer | None = None
        self._main_window: MainWindow | None = None

    @property
    def container(self) -> AppContainer | None:
        return self._container

    @property
    def main_window(self) -> MainWindow | None:
        return self._main_window

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda _a, _p: self.quit())
        self.add_action(quit_action)

        self.set_accels_for_action("app.quit", ["<Primary>q"])
        self.set_accels_for_action("win.view-tasks", ["<Primary>1"])
        self.set_accels_for_action("win.view-notes", ["<Primary>2"])
        self.set_accels_for_action("win.view-trash", ["<Primary>3"])
        self.set_accels_for_action("win.new-item", ["<Primary>n"])

    def do_activate(self) -> None:
        if self._main_window is not None:
            self._main_window.present()
            return

        try:
            self._container = self._container_factory()
        except Exception as exc:
            # State Machine 4.3: Initializing --> FatalError : DB path unreadable / migration failed
            err_win = Adw.ApplicationWindow(application=self, title=f"{APP_NAME} — Startup Error")
            err_win.set_default_size(480, 260)
            err_win.present()
            present_error_dialog(
                err_win,
                heading="Failed to Initialize Local Database",
                body=f"Noteboard could not open or migrate its local SQLite database:\n\n{exc}",
                on_close=lambda: (err_win.close(), self.quit()),
            )
            return

        self._main_window = MainWindow(
            application=self,
            note_service=self._container.note_service,
            task_service=self._container.task_service,
            tag_service=self._container.tag_service,
            link_service=self._container.link_service,
            trash_service=self._container.trash_service,
            clock=self._container.clock,
            on_window_closing=self._close_container,
        )
        self._main_window.present()

    def do_shutdown(self) -> None:
        self._close_container()
        Adw.Application.do_shutdown(self)

    def _close_container(self) -> None:
        if self._container is not None:
            self._container.close()
            self._container = None
