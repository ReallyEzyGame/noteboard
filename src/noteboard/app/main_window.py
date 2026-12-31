"""Main single-window shell hosting Tasks, Notes, and Trash views (FR-01, FR-02)."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, Gtk  # noqa: E402

from noteboard import APP_NAME  # noqa: E402
from noteboard.features.links.service import LinkService  # noqa: E402
from noteboard.features.notes.service import NoteService  # noqa: E402
from noteboard.features.notes.view import NotesView  # noqa: E402
from noteboard.features.tags.service import TagService  # noqa: E402
from noteboard.features.tasks.service import TaskService  # noqa: E402
from noteboard.features.tasks.view import TasksView  # noqa: E402
from noteboard.features.trash.service import TrashService  # noqa: E402
from noteboard.features.trash.view import TrashView  # noqa: E402
from noteboard.platform.clock import Clock  # noqa: E402
from noteboard.shared.ui import install_app_css  # noqa: E402
from noteboard.shared.ui.toasts import show_info_toast, show_undo_toast  # noqa: E402


class MainWindow(Adw.ApplicationWindow):
    """Single main desktop window routing between Tasks, Notes, and Trash."""

    def __init__(
        self,
        *,
        application: Adw.Application,
        note_service: NoteService,
        task_service: TaskService,
        tag_service: TagService,
        link_service: LinkService,
        trash_service: TrashService,
        clock: Clock,
        on_window_closing: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(application=application, title=APP_NAME)
        self.set_default_size(1140, 760)
        self.set_size_request(760, 520)

        install_app_css()
        self._trash_service = trash_service
        self._on_window_closing = on_window_closing

        self._toast_overlay = Adw.ToastOverlay()
        toolbar_view = Adw.ToolbarView()

        header_bar = Adw.HeaderBar()
        self._view_stack = Adw.ViewStack()

        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self._view_stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header_bar.set_title_widget(switcher)

        toolbar_view.add_top_bar(header_bar)

        # Build the three primary feature views
        self.tasks_view = TasksView(
            task_service=task_service,
            tag_service=tag_service,
            link_service=link_service,
            trash_service=trash_service,
            clock=clock,
            on_navigate_to_note=self.switch_to_note,
            on_data_changed=self.refresh_all_views,
            on_show_info=self.show_info,
            on_show_undo=self.show_undo,
        )
        self.notes_view = NotesView(
            note_service=note_service,
            tag_service=tag_service,
            link_service=link_service,
            trash_service=trash_service,
            clock=clock,
            on_navigate_to_task=self.switch_to_task,
            on_data_changed=self.refresh_all_views,
            on_show_info=self.show_info,
            on_show_undo=self.show_undo,
        )
        self.trash_view = TrashView(
            trash_service=trash_service,
            on_data_changed=self.refresh_all_views,
            on_show_info=self.show_info,
        )

        # State machine 4.3 starts in TasksView
        self._tasks_page = self._view_stack.add_titled_with_icon(
            self.tasks_view,
            "tasks",
            "Tasks",
            "view-list-symbolic",
        )
        self._notes_page = self._view_stack.add_titled_with_icon(
            self.notes_view,
            "notes",
            "Notes",
            "accessories-text-editor-symbolic",
        )
        self._trash_page = self._view_stack.add_titled_with_icon(
            self.trash_view,
            "trash",
            "Trash",
            "user-trash-symbolic",
        )

        toolbar_view.set_content(self._view_stack)
        self._toast_overlay.set_child(toolbar_view)
        self.set_content(self._toast_overlay)

        self._install_window_actions()
        self.connect("close-request", self._handle_close_request)

        self.refresh_all_views()
        self._view_stack.set_visible_child_name("tasks")

    def _install_window_actions(self) -> None:
        act_tasks = Gio.SimpleAction.new("view-tasks", None)
        act_tasks.connect(
            "activate", lambda _a, _p: self._view_stack.set_visible_child_name("tasks")
        )
        self.add_action(act_tasks)

        act_notes = Gio.SimpleAction.new("view-notes", None)
        act_notes.connect(
            "activate", lambda _a, _p: self._view_stack.set_visible_child_name("notes")
        )
        self.add_action(act_notes)

        act_trash = Gio.SimpleAction.new("view-trash", None)
        act_trash.connect("activate", lambda _a, _p: self.switch_to_trash())
        self.add_action(act_trash)

        act_new = Gio.SimpleAction.new("new-item", None)
        act_new.connect("activate", self._on_shortcut_new_item)
        self.add_action(act_new)

    def _on_shortcut_new_item(self, _action: Gio.SimpleAction, _param: object) -> None:
        visible = self._view_stack.get_visible_child_name()
        if visible == "notes":
            self.notes_view.start_new_note()
        else:
            self._view_stack.set_visible_child_name("tasks")
            self.tasks_view.start_new_task()

    def _handle_close_request(self, _win: Adw.ApplicationWindow) -> bool:
        if self._on_window_closing is not None:
            self._on_window_closing()
        return False

    @property
    def view_stack(self) -> Adw.ViewStack:
        return self._view_stack

    def show_info(self, message: str) -> None:
        show_info_toast(self._toast_overlay, message)

    def show_undo(self, message: str, on_undo: Callable[[], None]) -> None:
        show_undo_toast(self._toast_overlay, message, on_undo)

    def refresh_all_views(self) -> None:
        """Refresh Tasks, Notes, Trash lists and update the Trash badge count."""
        self.tasks_view.refresh()
        self.notes_view.refresh()
        self.trash_view.refresh()
        trashed_count = len(self._trash_service.list_trashed_items())
        self._trash_page.set_badge_number(trashed_count)

    def switch_to_note(self, note_id: int, focus_title: bool = False) -> None:
        """Switch to the Notes view and open note_id (FR-13)."""
        self._view_stack.set_visible_child_name("notes")
        self.notes_view.open_note(note_id, focus_title=focus_title)

    def switch_to_task(self, task_id: int) -> None:
        """Switch to the Tasks view and open task_id (FR-13)."""
        self._view_stack.set_visible_child_name("tasks")
        self.tasks_view.open_task(task_id)

    def switch_to_trash(self) -> None:
        """Switch to the Trash view."""
        self._view_stack.set_visible_child_name("trash")
        self.trash_view.refresh()
