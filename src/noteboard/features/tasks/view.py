"""GTK4 / libadwaita Tasks view: filtering, sorting, recurrence, and right-click actions."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from noteboard.features.links.dialog import (  # noqa: E402
    LinkCandidateItem,
    LinkedItemsSection,
    LinkPickerDialog,
)
from noteboard.features.links.service import LinkService  # noqa: E402
from noteboard.features.tags.model import Tag  # noqa: E402
from noteboard.features.tags.service import TagService  # noqa: E402
from noteboard.features.tags.widget import (  # noqa: E402
    TagEditorWidget,
    build_tag_badges_box,
)
from noteboard.features.tasks.model import (  # noqa: E402
    RecurrenceFrequency,
    RecurrenceRule,
    Task,
    TaskDueDateFilter,
    TaskPriority,
    TaskSortOrder,
    TaskStatus,
)
from noteboard.features.tasks.service import TaskService  # noqa: E402
from noteboard.features.trash.service import TrashService  # noqa: E402
from noteboard.platform.clock import Clock, parse_iso_date  # noqa: E402
from noteboard.shared.errors import ValidationError  # noqa: E402
from noteboard.shared.ui.dialogs import DateEntryWidget  # noqa: E402

_STATUS_FILTER_OPTIONS: list[tuple[str, list[TaskStatus] | None]] = [
    ("All Statuses", None),
    ("Active (To-Do & Doing)", [TaskStatus.TODO, TaskStatus.DOING]),
    ("To-Do", [TaskStatus.TODO]),
    ("Doing", [TaskStatus.DOING]),
    ("Done", [TaskStatus.DONE]),
]

_PRIORITY_FILTER_OPTIONS: list[tuple[str, TaskPriority | None]] = [
    ("All Priorities", None),
    ("High Priority", TaskPriority.HIGH),
    ("Medium Priority", TaskPriority.MEDIUM),
    ("Low Priority", TaskPriority.LOW),
]

_DUE_FILTER_OPTIONS: list[tuple[str, TaskDueDateFilter]] = [
    ("All Dates", TaskDueDateFilter.ALL),
    ("Overdue", TaskDueDateFilter.OVERDUE),
    ("Due Today", TaskDueDateFilter.TODAY),
    ("Upcoming", TaskDueDateFilter.UPCOMING),
    ("Has Due Date", TaskDueDateFilter.HAS_DUE_DATE),
    ("No Due Date", TaskDueDateFilter.NO_DUE_DATE),
    ("Exact Date...", TaskDueDateFilter.EXACT_DATE),
]

_SORT_OPTIONS: list[tuple[str, TaskSortOrder]] = [
    ("Due Date & Priority", TaskSortOrder.DUE_DATE_AND_PRIORITY),
    ("Priority (High → Low)", TaskSortOrder.PRIORITY_DESC),
    ("Due Date (Earliest)", TaskSortOrder.DUE_DATE_ASC),
    ("Recently Updated", TaskSortOrder.UPDATED_DESC),
    ("Title (A–Z)", TaskSortOrder.TITLE_ASC),
]

_EDITOR_STATUSES: list[TaskStatus] = [TaskStatus.TODO, TaskStatus.DOING, TaskStatus.DONE]
_EDITOR_PRIORITIES: list[TaskPriority] = [
    TaskPriority.LOW,
    TaskPriority.MEDIUM,
    TaskPriority.HIGH,
]
_RECURRENCE_OPTIONS: list[tuple[str, RecurrenceFrequency | None]] = [
    ("Does not repeat", None),
    ("Daily", RecurrenceFrequency.DAILY),
    ("Weekly", RecurrenceFrequency.WEEKLY),
    ("Monthly", RecurrenceFrequency.MONTHLY),
    ("Yearly", RecurrenceFrequency.YEARLY),
]


class TasksView(Gtk.Box):
    """Master-detail Tasks view with recurrence spawning, context menus, and linked notes."""

    def __init__(
        self,
        *,
        task_service: TaskService,
        tag_service: TagService,
        link_service: LinkService,
        trash_service: TrashService,
        clock: Clock,
        on_navigate_to_note: Callable[[int, bool], None],
        on_data_changed: Callable[[], None],
        on_show_info: Callable[[str], None],
        on_show_undo: Callable[[str, Callable[[], None]], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._task_service = task_service
        self._tag_service = tag_service
        self._link_service = link_service
        self._trash_service = trash_service
        self._clock = clock
        self._on_navigate_to_note = on_navigate_to_note
        self._on_data_changed = on_data_changed
        self._on_show_info = on_show_info
        self._on_show_undo = on_show_undo

        self._current_task_id: int | None = None
        self._is_drafting_new: bool = False
        self._filter_tags: list[Tag] = []
        self._visible_tasks: list[Task] = []
        self._suppress_filter_signals: bool = False
        self._suppress_selection_signal: bool = False
        self._context_task_id: int | None = None

        self._install_context_actions()

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(430)
        paned.set_wide_handle(True)
        paned.set_hexpand(True)
        paned.set_vexpand(True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)

        paned.set_start_child(self._build_left_pane())
        paned.set_end_child(self._build_right_pane())
        self.append(paned)

    def _install_context_actions(self) -> None:
        """Install context-menu actions for right-clicking tasks (FR-10)."""
        group = Gio.SimpleActionGroup()

        act_create_note = Gio.SimpleAction.new("create-linked-note", None)
        act_create_note.connect(
            "activate",
            lambda _a, _p: (
                self.create_linked_note_from_task(self._context_task_id)
                if self._context_task_id is not None
                else None
            ),
        )
        group.add_action(act_create_note)

        act_link_note = Gio.SimpleAction.new("link-existing-note", None)
        act_link_note.connect(
            "activate",
            lambda _a, _p: (
                self._open_link_note_picker_for_task(self._context_task_id)
                if self._context_task_id is not None
                else None
            ),
        )
        group.add_action(act_link_note)

        act_todo = Gio.SimpleAction.new("mark-todo", None)
        act_todo.connect(
            "activate",
            lambda _a, _p: (
                self._quick_change_status(self._context_task_id, TaskStatus.TODO)
                if self._context_task_id is not None
                else None
            ),
        )
        group.add_action(act_todo)

        act_doing = Gio.SimpleAction.new("mark-doing", None)
        act_doing.connect(
            "activate",
            lambda _a, _p: (
                self._quick_change_status(self._context_task_id, TaskStatus.DOING)
                if self._context_task_id is not None
                else None
            ),
        )
        group.add_action(act_doing)

        act_done = Gio.SimpleAction.new("mark-done", None)
        act_done.connect(
            "activate",
            lambda _a, _p: (
                self._quick_change_status(self._context_task_id, TaskStatus.DONE)
                if self._context_task_id is not None
                else None
            ),
        )
        group.add_action(act_done)

        act_trash = Gio.SimpleAction.new("move-to-trash", None)
        act_trash.connect(
            "activate",
            lambda _a, _p: (
                self._soft_delete_task_by_id(self._context_task_id)
                if self._context_task_id is not None
                else None
            ),
        )
        group.add_action(act_trash)

        self.insert_action_group("taskctx", group)

        menu = Gio.Menu()
        notes_sec = Gio.Menu()
        notes_sec.append("Create New Note", "taskctx.create-linked-note")
        notes_sec.append("Link Existing Note...", "taskctx.link-existing-note")
        menu.append_section(None, notes_sec)

        status_sec = Gio.Menu()
        status_sec.append("Mark as To-Do", "taskctx.mark-todo")
        status_sec.append("Mark as Doing", "taskctx.mark-doing")
        status_sec.append("Mark as Done", "taskctx.mark-done")
        menu.append_section("Status", status_sec)

        danger_sec = Gio.Menu()
        danger_sec.append("Move to Trash", "taskctx.move-to-trash")
        menu.append_section(None, danger_sec)

        self._context_menu_model = menu
        self._context_popover: Gtk.PopoverMenu | None = None

    def _build_left_pane(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_size_request(360, -1)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(8)

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._count_lbl = Gtk.Label(label="Tasks")
        self._count_lbl.set_xalign(0.0)
        self._count_lbl.set_hexpand(True)
        self._count_lbl.add_css_class("title-4")
        top_bar.append(self._count_lbl)

        new_btn = Gtk.Button(label="+ New Task")
        new_btn.add_css_class("suggested-action")
        new_btn.connect("clicked", lambda _b: self.start_new_task())
        top_bar.append(new_btn)
        box.append(top_bar)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Filter tasks by title or body...")
        self._search_entry.connect("search-changed", self._on_filters_changed)
        box.append(self._search_entry)

        # Row 1: Status + Priority filters
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status_labels = [label for label, _ in _STATUS_FILTER_OPTIONS]
        self._status_filter_dd = Gtk.DropDown(model=Gtk.StringList.new(status_labels))
        self._status_filter_dd.set_hexpand(True)
        self._status_filter_dd.set_tooltip_text("Filter by task status")
        self._status_filter_dd.connect("notify::selected", self._on_filters_changed)
        row1.append(self._status_filter_dd)

        prio_labels = [label for label, _ in _PRIORITY_FILTER_OPTIONS]
        self._priority_filter_dd = Gtk.DropDown(model=Gtk.StringList.new(prio_labels))
        self._priority_filter_dd.set_hexpand(True)
        self._priority_filter_dd.set_tooltip_text("Filter by priority")
        self._priority_filter_dd.connect("notify::selected", self._on_filters_changed)
        row1.append(self._priority_filter_dd)
        box.append(row1)

        # Row 2: Tag + Due Date filters
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._tag_model = Gtk.StringList.new(["All Tags"])
        self._tag_filter_dd = Gtk.DropDown(model=self._tag_model)
        self._tag_filter_dd.set_hexpand(True)
        self._tag_filter_dd.set_tooltip_text("Filter by shared tag")
        self._tag_filter_dd.connect("notify::selected", self._on_filters_changed)
        row2.append(self._tag_filter_dd)

        due_labels = [label for label, _ in _DUE_FILTER_OPTIONS]
        self._due_filter_dd = Gtk.DropDown(model=Gtk.StringList.new(due_labels))
        self._due_filter_dd.set_hexpand(True)
        self._due_filter_dd.set_tooltip_text("Filter by due date")
        self._due_filter_dd.connect("notify::selected", self._on_due_filter_changed)
        row2.append(self._due_filter_dd)
        box.append(row2)

        self._exact_date_entry = Gtk.Entry()
        self._exact_date_entry.set_placeholder_text("Exact due date (YYYY-MM-DD)")
        self._exact_date_entry.set_visible(False)
        self._exact_date_entry.connect("changed", self._on_filters_changed)
        box.append(self._exact_date_entry)

        # Row 3: Sort + Clear
        sort_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sort_lbl = Gtk.Label(label="Sort:")
        sort_lbl.add_css_class("dim-label")
        sort_row.append(sort_lbl)

        sort_labels = [label for label, _ in _SORT_OPTIONS]
        self._sort_dd = Gtk.DropDown(model=Gtk.StringList.new(sort_labels))
        self._sort_dd.set_hexpand(True)
        self._sort_dd.connect("notify::selected", self._on_filters_changed)
        sort_row.append(self._sort_dd)

        self._clear_filters_btn = Gtk.Button(label="Clear")
        self._clear_filters_btn.set_tooltip_text("Clear active search and filter criteria")
        self._clear_filters_btn.set_visible(False)
        self._clear_filters_btn.connect("clicked", lambda _b: self.clear_filters())
        sort_row.append(self._clear_filters_btn)
        box.append(sort_row)

        # List / Empty state stack
        self._list_stack = Gtk.Stack()
        self._list_stack.set_vexpand(True)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._listbox.add_css_class("navigation-sidebar")
        self._listbox.connect("row-selected", self._on_row_selected)
        scrolled.set_child(self._listbox)
        self._list_stack.add_named(scrolled, "list")

        self._empty_status = Adw.StatusPage()
        self._empty_status.set_icon_name("view-list-symbolic")
        self._empty_action_btn = Gtk.Button(label="+ Create First Task")
        self._empty_action_btn.set_halign(Gtk.Align.CENTER)
        self._empty_action_btn.add_css_class("pill")
        self._empty_action_btn.add_css_class("suggested-action")
        self._empty_action_btn.connect("clicked", self._on_empty_action_clicked)
        self._empty_status.set_child(self._empty_action_btn)
        self._list_stack.add_named(self._empty_status, "empty")

        box.append(self._list_stack)
        return box

    def _build_right_pane(self) -> Gtk.Widget:
        self._detail_stack = Gtk.Stack()
        self._detail_stack.set_hexpand(True)
        self._detail_stack.set_vexpand(True)

        placeholder = Adw.StatusPage()
        placeholder.set_icon_name("selection-mode-symbolic")
        placeholder.set_title("Select or Create a Task")
        placeholder.set_description(
            "Track personal to-dos with clear priorities, optional recurrence, and linked notes.\n"
            "Tip: Right-click any task in the list for quick follow-up actions."
        )
        start_btn = Gtk.Button(label="+ New Task")
        start_btn.set_halign(Gtk.Align.CENTER)
        start_btn.add_css_class("pill")
        start_btn.add_css_class("suggested-action")
        start_btn.connect("clicked", lambda _b: self.start_new_task())
        placeholder.set_child(start_btn)
        self._detail_stack.add_named(placeholder, "placeholder")

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)

        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        form.set_margin_top(16)
        form.set_margin_bottom(20)
        form.set_margin_start(16)
        form.set_margin_end(16)

        # Header bar of editor
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._editor_heading = Gtk.Label(label="New Task")
        self._editor_heading.set_xalign(0.0)
        self._editor_heading.set_hexpand(True)
        self._editor_heading.add_css_class("title-3")
        header_row.append(self._editor_heading)

        self._complete_btn = Gtk.Button(label="Mark Done")
        self._complete_btn.connect("clicked", self._on_mark_done_button_clicked)
        header_row.append(self._complete_btn)

        self._trash_btn = Gtk.Button(label="Move to Trash")
        self._trash_btn.add_css_class("destructive-action")
        self._trash_btn.connect("clicked", self._on_trash_clicked)
        header_row.append(self._trash_btn)

        self._save_btn = Gtk.Button(label="Save Task")
        self._save_btn.add_css_class("suggested-action")
        self._save_btn.connect("clicked", self._on_save_clicked)
        header_row.append(self._save_btn)
        form.append(header_row)

        self._validation_lbl = Gtk.Label(label="")
        self._validation_lbl.set_xalign(0.0)
        self._validation_lbl.set_wrap(True)
        self._validation_lbl.add_css_class("validation-banner")
        self._validation_lbl.set_visible(False)
        form.append(self._validation_lbl)

        # Title
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_lbl = Gtk.Label(label="Title *")
        title_lbl.set_xalign(0.0)
        title_lbl.add_css_class("heading")
        title_box.append(title_lbl)

        self._title_entry = Gtk.Entry()
        self._title_entry.set_placeholder_text("Required task title...")
        self._title_entry.connect("changed", self._on_title_changed)
        title_box.append(self._title_entry)
        form.append(title_box)

        # Status & Priority side-by-side
        sp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        status_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        status_col.set_hexpand(True)
        status_lbl = Gtk.Label(label="Status")
        status_lbl.set_xalign(0.0)
        status_lbl.add_css_class("heading")
        status_col.append(status_lbl)
        self._editor_status_dd = Gtk.DropDown(
            model=Gtk.StringList.new([s.label for s in _EDITOR_STATUSES])
        )
        status_col.append(self._editor_status_dd)
        sp_row.append(status_col)

        prio_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        prio_col.set_hexpand(True)
        prio_lbl = Gtk.Label(label="Priority")
        prio_lbl.set_xalign(0.0)
        prio_lbl.add_css_class("heading")
        prio_col.append(prio_lbl)
        self._editor_priority_dd = Gtk.DropDown(
            model=Gtk.StringList.new([p.label for p in _EDITOR_PRIORITIES])
        )
        self._editor_priority_dd.set_selected(1)  # Default Medium
        prio_col.append(self._editor_priority_dd)
        sp_row.append(prio_col)
        form.append(sp_row)

        # Due Date
        due_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        due_lbl = Gtk.Label(label="Due Date")
        due_lbl.set_xalign(0.0)
        due_lbl.add_css_class("heading")
        due_box.append(due_lbl)
        self._due_widget = DateEntryWidget()
        due_box.append(self._due_widget)
        form.append(due_box)

        # Recurrence section
        rec_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rec_lbl = Gtk.Label(label="Recurrence")
        rec_lbl.set_xalign(0.0)
        rec_lbl.add_css_class("heading")
        rec_box.append(rec_lbl)

        rec_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._recurrence_freq_dd = Gtk.DropDown(
            model=Gtk.StringList.new([label for label, _ in _RECURRENCE_OPTIONS])
        )
        self._recurrence_freq_dd.set_hexpand(True)
        self._recurrence_freq_dd.connect("notify::selected", self._on_recurrence_freq_changed)
        rec_top.append(self._recurrence_freq_dd)

        self._interval_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        every_lbl = Gtk.Label(label="Every")
        self._interval_box.append(every_lbl)

        adj = Gtk.Adjustment(value=1, lower=1, upper=365, step_increment=1, page_increment=5)
        self._interval_spin = Gtk.SpinButton(adjustment=adj, climb_rate=1, digits=0)
        self._interval_spin.set_numeric(True)
        self._interval_box.append(self._interval_spin)

        self._interval_unit_lbl = Gtk.Label(label="days")
        self._interval_box.append(self._interval_unit_lbl)
        rec_top.append(self._interval_box)
        rec_box.append(rec_top)

        self._rec_end_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        end_lbl = Gtk.Label(label="Repeat Until (Optional End Date)")
        end_lbl.set_xalign(0.0)
        end_lbl.add_css_class("caption")
        end_lbl.add_css_class("dim-label")
        self._rec_end_box.append(end_lbl)
        self._rec_end_widget = DateEntryWidget(placeholder="YYYY-MM-DD end date (optional)")
        self._rec_end_box.append(self._rec_end_widget)
        rec_box.append(self._rec_end_box)

        form.append(rec_box)

        # Shared Tags
        tags_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tags_lbl = Gtk.Label(label="Tags")
        tags_lbl.set_xalign(0.0)
        tags_lbl.add_css_class("heading")
        tags_box.append(tags_lbl)
        self._tag_editor = TagEditorWidget()
        tags_box.append(self._tag_editor)
        form.append(tags_box)

        # Plain-text multiline body
        body_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        body_lbl = Gtk.Label(label="Details / Notes (Plain Text)")
        body_lbl.set_xalign(0.0)
        body_lbl.add_css_class("heading")
        body_box.append(body_lbl)

        body_scroll = Gtk.ScrolledWindow()
        body_scroll.set_min_content_height(150)
        body_scroll.set_vexpand(True)
        body_scroll.add_css_class("plain-editor-frame")

        self._body_buffer = Gtk.TextBuffer()
        self._body_view = Gtk.TextView(buffer=self._body_buffer)
        self._body_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._body_view.set_top_margin(8)
        self._body_view.set_bottom_margin(8)
        self._body_view.set_left_margin(10)
        self._body_view.set_right_margin(10)
        body_scroll.set_child(self._body_view)
        body_box.append(body_scroll)
        form.append(body_box)

        # Bidirectional Linked Notes section
        self._linked_notes_section = LinkedItemsSection(
            heading="Linked Notes",
            link_button_label="Link Note...",
            empty_hint="No active notes linked to this task.",
            on_open_picker=self._on_open_link_note_picker_current,
            on_navigate=lambda nid: self._on_navigate_to_note(nid, False),
            on_unlink=self._on_unlink_note,
            extra_action_label="+ Create New Note",
            on_extra_action=self._on_create_linked_note_current,
        )
        form.append(self._linked_notes_section)

        self._meta_lbl = Gtk.Label(label="")
        self._meta_lbl.set_xalign(0.0)
        self._meta_lbl.add_css_class("dim-label")
        self._meta_lbl.add_css_class("caption")
        form.append(self._meta_lbl)

        scrolled.set_child(form)
        self._detail_stack.add_named(scrolled, "editor")
        self._detail_stack.set_visible_child_name("placeholder")
        self._update_recurrence_controls_visibility()
        return self._detail_stack

    # --- Recurrence Form Helpers ---

    def _on_recurrence_freq_changed(self, *_args: object) -> None:
        self._update_recurrence_controls_visibility()

    def _update_recurrence_controls_visibility(self) -> None:
        idx = int(self._recurrence_freq_dd.get_selected())
        _, freq = _RECURRENCE_OPTIONS[idx]
        is_repeating = freq is not None
        self._interval_box.set_visible(is_repeating)
        self._rec_end_box.set_visible(is_repeating)
        if freq is not None:
            self._interval_unit_lbl.set_label(freq.plural_unit)

    # --- Filtering & Refresh ---

    def _has_active_filters(self) -> bool:
        if self._search_entry.get_text().strip():
            return True
        if self._status_filter_dd.get_selected() > 0:
            return True
        if self._priority_filter_dd.get_selected() > 0:
            return True
        if self._tag_filter_dd.get_selected() > 0:
            return True
        if self._due_filter_dd.get_selected() > 0:
            return True
        return False

    def clear_filters(self) -> None:
        self._suppress_filter_signals = True
        try:
            self._search_entry.set_text("")
            self._status_filter_dd.set_selected(0)
            self._priority_filter_dd.set_selected(0)
            self._tag_filter_dd.set_selected(0)
            self._due_filter_dd.set_selected(0)
            self._exact_date_entry.set_text("")
            self._exact_date_entry.set_visible(False)
        finally:
            self._suppress_filter_signals = False
        self.refresh()

    def _on_due_filter_changed(self, *_args: object) -> None:
        idx = int(self._due_filter_dd.get_selected())
        _, due_filter = _DUE_FILTER_OPTIONS[idx]
        self._exact_date_entry.set_visible(due_filter == TaskDueDateFilter.EXACT_DATE)
        if not self._suppress_filter_signals:
            self.refresh()

    def _on_filters_changed(self, *_args: object) -> None:
        if not self._suppress_filter_signals:
            self.refresh()

    def _on_empty_action_clicked(self, _btn: Gtk.Button) -> None:
        if self._has_active_filters():
            self.clear_filters()
        else:
            self.start_new_task()

    def _refresh_tag_dropdown(self, all_tags: list[Tag]) -> None:
        prev_idx = int(self._tag_filter_dd.get_selected())
        prev_tag_id = (
            self._filter_tags[prev_idx - 1].tag_id
            if 1 <= prev_idx <= len(self._filter_tags)
            else None
        )
        self._filter_tags = list(all_tags)
        labels = ["All Tags", *[f"#{t.name}" for t in self._filter_tags]]

        self._suppress_filter_signals = True
        try:
            self._tag_model = Gtk.StringList.new(labels)
            self._tag_filter_dd.set_model(self._tag_model)
            new_idx = 0
            if prev_tag_id is not None:
                for idx, tag in enumerate(self._filter_tags, start=1):
                    if tag.tag_id == prev_tag_id:
                        new_idx = idx
                        break
            self._tag_filter_dd.set_selected(new_idx)
        finally:
            self._suppress_filter_signals = False

    def refresh(self) -> None:
        """Reload shared tags, active filtered/sorted tasks, and current task detail."""
        all_tags = self._tag_service.list_all_tags()
        self._refresh_tag_dropdown(all_tags)
        self._tag_editor.set_available_tags(all_tags)

        keyword = self._search_entry.get_text().strip() or None
        _, statuses = _STATUS_FILTER_OPTIONS[int(self._status_filter_dd.get_selected())]
        _, priority = _PRIORITY_FILTER_OPTIONS[int(self._priority_filter_dd.get_selected())]

        tag_idx = int(self._tag_filter_dd.get_selected())
        tag_id = (
            self._filter_tags[tag_idx - 1].tag_id
            if 1 <= tag_idx <= len(self._filter_tags)
            else None
        )

        due_idx = int(self._due_filter_dd.get_selected())
        _, due_filter = _DUE_FILTER_OPTIONS[due_idx]
        exact_due: date | None = None
        invalid_exact_filter = False
        if due_filter == TaskDueDateFilter.EXACT_DATE:
            raw_exact = self._exact_date_entry.get_text().strip()
            if raw_exact:
                try:
                    exact_due = parse_iso_date(raw_exact)
                    self._exact_date_entry.remove_css_class("error")
                except ValueError:
                    invalid_exact_filter = True
                    self._exact_date_entry.add_css_class("error")
            else:
                self._exact_date_entry.remove_css_class("error")
                due_filter = TaskDueDateFilter.ALL

        _, sort_order = _SORT_OPTIONS[int(self._sort_dd.get_selected())]
        has_filters = self._has_active_filters()
        self._clear_filters_btn.set_visible(has_filters)

        if invalid_exact_filter:
            tasks: list[Task] = []
        else:
            tasks = self._task_service.search_tasks(
                keyword=keyword,
                priority=priority,
                tag_id=tag_id,
                statuses=statuses,
                due_date=exact_due,
                due_filter=due_filter,
                sort_by=sort_order,
            )

        self._visible_tasks = tasks
        self._count_lbl.set_label(f"Tasks ({len(tasks)})")
        self._populate_tasks_list(tasks, has_filters=has_filters)

        if self._current_task_id is not None and not self._is_drafting_new:
            latest = self._task_service.get_task(self._current_task_id)
            if latest is None or latest.is_trashed():
                self._current_task_id = None
                self._detail_stack.set_visible_child_name("placeholder")
            else:
                self._refresh_linked_notes(self._current_task_id)

    def _populate_tasks_list(self, tasks: list[Task], *, has_filters: bool) -> None:
        self._suppress_selection_signal = True
        try:
            child = self._listbox.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self._listbox.remove(child)
                child = nxt

            if not tasks:
                self._list_stack.set_visible_child_name("empty")
                if has_filters:
                    self._empty_status.set_title("No Matching Tasks")
                    self._empty_status.set_description(
                        "No active tasks match the current search or filter settings."
                    )
                    self._empty_action_btn.set_label("Clear Active Filters")
                else:
                    self._empty_status.set_title("No Tasks Yet")
                    self._empty_status.set_description(
                        "Create a personal task with priority, due date, or recurrence."
                    )
                    self._empty_action_btn.set_label("+ Create First Task")
                return

            self._list_stack.set_visible_child_name("list")
            today = self._clock.local_today()
            row_to_select: Gtk.ListBoxRow | None = None

            for task in tasks:
                row = Gtk.ListBoxRow()
                row._task_id = task.task_id  # type: ignore[attr-defined]
                row.set_child(self._build_task_row_widget(task, today=today))
                self._listbox.append(row)
                if task.task_id == self._current_task_id and not self._is_drafting_new:
                    row_to_select = row

            if row_to_select is not None:
                self._listbox.select_row(row_to_select)
            else:
                self._listbox.unselect_all()
        finally:
            self._suppress_selection_signal = False

    def _build_task_row_widget(self, task: Task, *, today: date) -> Gtk.Widget:
        assert task.task_id is not None
        task_id = task.task_id

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.set_margin_top(8)
        outer.set_margin_bottom(8)
        outer.set_margin_start(8)
        outer.set_margin_end(6)

        # Quick completion checkbox
        done_check = Gtk.CheckButton()
        done_check.set_valign(Gtk.Align.START)
        done_check.set_active(task.status == TaskStatus.DONE)
        done_check.set_tooltip_text(
            "Reopen task as To-Do" if task.status == TaskStatus.DONE else "Mark task Done"
        )
        done_check.connect("toggled", self._on_row_done_toggled, task_id)
        outer.append(done_check)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        vbox.set_hexpand(True)

        # Title + context menu button
        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_lbl = Gtk.Label(label=task.title)
        title_lbl.set_xalign(0.0)
        title_lbl.set_hexpand(True)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.add_css_class("heading")
        if task.status == TaskStatus.DONE:
            title_lbl.add_css_class("task-title-done")
        title_row.append(title_lbl)

        # Priority badge (Low / Medium / High immediately recognizable at a glance)
        prio_lbl = Gtk.Label(label=task.priority.label.upper())
        prio_lbl.add_css_class("badge-pill")
        prio_lbl.add_css_class(f"priority-{task.priority.value}")
        title_row.append(prio_lbl)

        menu_btn = Gtk.Button()
        menu_btn.set_icon_name("view-more-symbolic")
        menu_btn.add_css_class("flat")
        menu_btn.set_tooltip_text("Task actions (or right-click row)")
        menu_btn.connect(
            "clicked",
            lambda btn, tid=task_id: self.show_context_menu(tid, anchor=btn),
        )
        title_row.append(menu_btn)
        vbox.append(title_row)

        # Metadata pills: Status, Due Date, Recurrence
        badges_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        status_lbl = Gtk.Label(label=task.status.label)
        status_lbl.add_css_class("badge-pill")
        status_lbl.add_css_class(f"status-{task.status.value}")
        badges_row.append(status_lbl)

        if task.due_date is not None:
            if task.status != TaskStatus.DONE and task.due_date < today:
                due_text = f"Overdue · {task.due_date.isoformat()}"
                due_cls = "due-overdue"
            elif task.status != TaskStatus.DONE and task.due_date == today:
                due_text = f"Today · {task.due_date.isoformat()}"
                due_cls = "due-today"
            else:
                due_text = f"Due {task.due_date.isoformat()}"
                due_cls = "due-normal"
            due_lbl = Gtk.Label(label=due_text)
            due_lbl.add_css_class("badge-pill")
            due_lbl.add_css_class(due_cls)
            badges_row.append(due_lbl)

        if task.recurrence_rule is not None:
            rec_lbl = Gtk.Label(label=f"↻ {task.recurrence_rule.describe()}")
            rec_lbl.add_css_class("badge-pill")
            rec_lbl.add_css_class("recurrence-badge")
            badges_row.append(rec_lbl)

        vbox.append(badges_row)

        if task.tags:
            vbox.append(build_tag_badges_box([t.name for t in task.tags]))

        outer.append(vbox)

        # Right-click gesture controller (FR-10)
        right_click = Gtk.GestureClick()
        right_click.set_button(Gdk.BUTTON_SECONDARY)
        right_click.connect(
            "pressed",
            self._on_row_right_clicked,
            task_id,
            outer,
        )
        outer.add_controller(right_click)
        return outer

    # --- Context Menu & Quick Status Handlers ---

    def _on_row_right_clicked(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
        task_id: int,
        anchor: Gtk.Widget,
    ) -> None:
        self.show_context_menu(task_id, anchor=anchor, x=int(x), y=int(y))

    def show_context_menu(
        self,
        task_id: int,
        *,
        anchor: Gtk.Widget | None = None,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        """Open the right-click follow-up context menu for task_id (FR-10)."""
        self._context_task_id = task_id
        if self._context_popover is not None:
            self._context_popover.unparent()
            self._context_popover = None

        target_widget = anchor or self
        popover = Gtk.PopoverMenu.new_from_model(self._context_menu_model)
        popover.set_parent(target_widget)
        popover.set_has_arrow(True)
        if x is not None and y is not None:
            rect = Gdk.Rectangle()
            rect.x = x
            rect.y = y
            rect.width = 1
            rect.height = 1
            popover.set_pointing_to(rect)
        self._context_popover = popover
        popover.popup()

    def create_linked_note_from_task(self, task_id: int) -> int | None:
        """Create a new note linked to task_id and navigate to it in NotesView."""
        try:
            new_note = self._link_service.create_linked_note_for_task(task_id)
        except (LookupError, ValidationError) as err:
            self._on_show_info(str(err))
            return None

        assert new_note.note_id is not None
        self._on_data_changed()
        self._on_show_info(f"Created linked note '{new_note.title}'.")
        self._on_navigate_to_note(new_note.note_id, True)
        return new_note.note_id

    def _on_row_done_toggled(self, check: Gtk.CheckButton, task_id: int) -> None:
        desired = TaskStatus.DONE if check.get_active() else TaskStatus.TODO
        # Defer DB update + list rebuild slightly so GTK finishes checkbox event cleanly
        GLib.idle_add(self._apply_deferred_status_change, task_id, desired)

    def _apply_deferred_status_change(self, task_id: int, desired: TaskStatus) -> bool:
        self._quick_change_status(task_id, desired)
        return GLib.SOURCE_REMOVE

    def _quick_change_status(self, task_id: int, desired: TaskStatus) -> None:
        task = self._task_service.get_task(task_id)
        if task is None or task.status == desired:
            return
        updated, spawned = self._task_service.set_task_status(task_id, desired)
        self._on_data_changed()
        if self._current_task_id == task_id:
            self.open_task(task_id)
        self._announce_status_transition(updated, spawned)

    def _announce_status_transition(self, updated: Task, spawned: Task | None) -> None:
        if spawned is not None:
            due_info = (
                f" due {spawned.due_date.isoformat()}" if spawned.due_date is not None else ""
            )
            self._on_show_info(
                f"Completed '{updated.title}' and scheduled next occurrence{due_info}."
            )
        else:
            self._on_show_info(f"Marked '{updated.title}' as {updated.status.label}.")

    # --- Selection & Form Actions ---

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._suppress_selection_signal or row is None:
            return
        task_id = getattr(row, "_task_id", None)
        if task_id is not None:
            self.open_task(int(task_id))

    def _clear_validation_errors(self) -> None:
        self._validation_lbl.set_visible(False)
        self._validation_lbl.set_label("")
        self._title_entry.remove_css_class("error")
        self._due_widget.clear_error()
        self._rec_end_widget.clear_error()

    def _on_title_changed(self, _entry: Gtk.Entry) -> None:
        if self._title_entry.get_text().strip():
            self._title_entry.remove_css_class("error")

    def start_new_task(self) -> None:
        """Open a blank structured form to draft a new task."""
        self._is_drafting_new = True
        self._current_task_id = None
        self._suppress_selection_signal = True
        try:
            self._listbox.unselect_all()
        finally:
            self._suppress_selection_signal = False

        self._clear_validation_errors()
        self._editor_heading.set_label("New Task")
        self._complete_btn.set_visible(False)
        self._trash_btn.set_visible(False)

        self._title_entry.set_text("")
        self._editor_status_dd.set_selected(0)  # To-Do
        self._editor_priority_dd.set_selected(1)  # Medium
        self._due_widget.set_date_value(None)
        self._recurrence_freq_dd.set_selected(0)  # Does not repeat
        self._interval_spin.set_value(1)
        self._rec_end_widget.set_date_value(None)
        self._update_recurrence_controls_visibility()
        self._tag_editor.set_tag_names([])
        self._body_buffer.set_text("")
        self._linked_notes_section.set_enabled_for_saved_item(
            False, "Save this task first to link or create notes for it."
        )
        self._meta_lbl.set_label("")
        self._detail_stack.set_visible_child_name("editor")
        self._title_entry.grab_focus()

    def open_task(self, task_id: int) -> None:
        """Load an active task into the structured detail editor."""
        task = self._task_service.get_task(task_id)
        if task is None or task.is_trashed():
            return

        self._is_drafting_new = False
        self._current_task_id = task_id
        self._clear_validation_errors()

        self._editor_heading.set_label("Edit Task")
        self._trash_btn.set_visible(True)
        self._complete_btn.set_visible(task.status != TaskStatus.DONE)

        self._title_entry.set_text(task.title)
        self._editor_status_dd.set_selected(_EDITOR_STATUSES.index(task.status))
        self._editor_priority_dd.set_selected(_EDITOR_PRIORITIES.index(task.priority))
        self._due_widget.set_date_value(task.due_date)

        if task.recurrence_rule is not None:
            freq_idx = next(
                idx
                for idx, (_, f) in enumerate(_RECURRENCE_OPTIONS)
                if f == task.recurrence_rule.frequency
            )
            self._recurrence_freq_dd.set_selected(freq_idx)
            self._interval_spin.set_value(task.recurrence_rule.interval_value)
            self._rec_end_widget.set_date_value(task.recurrence_rule.end_date)
        else:
            self._recurrence_freq_dd.set_selected(0)
            self._interval_spin.set_value(1)
            self._rec_end_widget.set_date_value(None)
        self._update_recurrence_controls_visibility()

        self._tag_editor.set_tag_names([t.name for t in task.tags])
        self._body_buffer.set_text(task.body)

        self._linked_notes_section.set_enabled_for_saved_item(
            True, "No active notes linked to this task."
        )
        self._refresh_linked_notes(task_id)

        meta_parts = [
            f"Created: {task.created_at.strftime('%Y-%m-%d %H:%M UTC')}",
            f"Updated: {task.updated_at.strftime('%Y-%m-%d %H:%M UTC')}",
        ]
        if task.completed_at is not None:
            meta_parts.append(f"Completed: {task.completed_at.strftime('%Y-%m-%d %H:%M UTC')}")
        self._meta_lbl.set_label("  •  ".join(meta_parts))
        self._detail_stack.set_visible_child_name("editor")

        self._select_row_for_task(task_id)

    def _select_row_for_task(self, task_id: int) -> None:
        self._suppress_selection_signal = True
        try:
            idx = 0
            while True:
                row = self._listbox.get_row_at_index(idx)
                if row is None:
                    break
                if getattr(row, "_task_id", None) == task_id:
                    self._listbox.select_row(row)
                    return
                idx += 1
        finally:
            self._suppress_selection_signal = False

    def _refresh_linked_notes(self, task_id: int) -> None:
        linked_notes = self._link_service.list_active_notes_for_task(task_id)
        items: list[LinkCandidateItem] = []
        for note in linked_notes:
            if note.note_id is None:
                continue
            subtitle = (
                f"Due {note.due_date.isoformat()}"
                if note.due_date is not None
                else (" ".join(note.body.strip().splitlines()[:1])[:60] if note.body.strip() else "")
            )
            items.append(
                LinkCandidateItem(
                    item_id=note.note_id,
                    title=note.title,
                    subtitle=subtitle,
                )
            )
        self._linked_notes_section.set_items(items)

    def _get_body_text(self) -> str:
        start = self._body_buffer.get_start_iter()
        end = self._body_buffer.get_end_iter()
        return self._body_buffer.get_text(start, end, True)

    def _build_recurrence_rule_from_form(self) -> RecurrenceRule | None:
        idx = int(self._recurrence_freq_dd.get_selected())
        _, freq = _RECURRENCE_OPTIONS[idx]
        if freq is None:
            return None
        interval = int(self._interval_spin.get_value_as_int())
        end_date = self._rec_end_widget.parse_date_or_raise(
            field="recurrence_end_date",
            label="recurrence end date",
        )
        return RecurrenceRule(
            frequency=freq,
            interval_value=interval,
            end_date=end_date,
        )

    def _on_save_clicked(self, _btn: Gtk.Button) -> None:
        self._clear_validation_errors()
        title = self._title_entry.get_text()
        body = self._get_body_text()
        status = _EDITOR_STATUSES[int(self._editor_status_dd.get_selected())]
        priority = _EDITOR_PRIORITIES[int(self._editor_priority_dd.get_selected())]
        tag_names = self._tag_editor.get_tag_names()

        try:
            due_date = self._due_widget.parse_date_or_raise(field="due_date", label="due date")
            rule = self._build_recurrence_rule_from_form()

            if self._is_drafting_new or self._current_task_id is None:
                saved = self._task_service.create_task(
                    title=title,
                    body=body,
                    priority=priority,
                    due_date=due_date,
                    rule=rule,
                    tag_names=tag_names,
                    status=status,
                )
                spawned: Task | None = None
                self._on_show_info(f"Created task '{saved.title}'.")
            else:
                saved, spawned = self._task_service.update_task_fields(
                    task_id=self._current_task_id,
                    title=title,
                    body=body,
                    status=status,
                    priority=priority,
                    due_date=due_date,
                    rule=rule,
                    tag_names=tag_names,
                )
                if spawned is not None:
                    self._announce_status_transition(saved, spawned)
                else:
                    self._on_show_info(f"Updated task '{saved.title}'.")
        except ValidationError as err:
            self._show_validation_error(err)
            return

        target_task = spawned if spawned is not None else saved
        assert target_task.task_id is not None
        self._current_task_id = target_task.task_id
        self._is_drafting_new = False
        self._on_data_changed()
        self.open_task(target_task.task_id)

    def _on_mark_done_button_clicked(self, _btn: Gtk.Button) -> None:
        if self._current_task_id is None:
            return
        completed, spawned = self._task_service.complete_task(self._current_task_id)
        self._on_data_changed()
        self._announce_status_transition(completed, spawned)
        next_target = spawned if spawned is not None else completed
        if next_target.task_id is not None:
            self.open_task(next_target.task_id)

    def _show_validation_error(self, err: ValidationError) -> None:
        self._validation_lbl.set_label(err.message)
        self._validation_lbl.set_visible(True)
        if err.field == "title":
            self._title_entry.add_css_class("error")
            self._title_entry.grab_focus()
        elif err.field == "due_date":
            self._due_widget.mark_error()
            self._due_widget.entry.grab_focus()
        elif err.field == "recurrence_end_date":
            self._rec_end_widget.mark_error()
            self._rec_end_widget.entry.grab_focus()

    def _on_trash_clicked(self, _btn: Gtk.Button) -> None:
        if self._current_task_id is not None:
            self._soft_delete_task_by_id(self._current_task_id)

    def _soft_delete_task_by_id(self, task_id: int) -> None:
        task = self._task_service.get_task(task_id)
        title = task.title if task is not None else "task"

        self._trash_service.soft_delete_task(task_id)
        if self._current_task_id == task_id:
            self._current_task_id = None
            self._is_drafting_new = False
            self._detail_stack.set_visible_child_name("placeholder")
        self._on_data_changed()

        def _undo() -> None:
            self._trash_service.restore_task(task_id)
            self._on_data_changed()
            self.open_task(task_id)

        self._on_show_undo(f"Moved '{title}' to Trash.", _undo)

    def _on_create_linked_note_current(self) -> None:
        if self._current_task_id is not None:
            self.create_linked_note_from_task(self._current_task_id)

    def _on_open_link_note_picker_current(self) -> None:
        if self._current_task_id is not None:
            self._open_link_note_picker_for_task(self._current_task_id)

    def _open_link_note_picker_for_task(self, task_id: int) -> None:
        def _fetch(keyword: str | None) -> list[LinkCandidateItem]:
            notes = self._link_service.list_linkable_notes_for_task(task_id, keyword=keyword)
            result: list[LinkCandidateItem] = []
            for n in notes:
                if n.note_id is None:
                    continue
                sub = f"Due {n.due_date.isoformat()}" if n.due_date is not None else ""
                result.append(
                    LinkCandidateItem(
                        item_id=n.note_id,
                        title=n.title,
                        subtitle=sub,
                    )
                )
            return result

        def _confirm(note_ids: list[int]) -> None:
            added = self._link_service.link_task_to_notes(task_id, note_ids)
            self._on_data_changed()
            if self._current_task_id == task_id:
                self._refresh_linked_notes(task_id)
            if added:
                self._on_show_info(f"Linked {added} note(s).")

        dlg = LinkPickerDialog(
            heading="Link Active Notes",
            empty_message="No additional active notes are available to link.",
            fetch_candidates=_fetch,
            on_confirm_ids=_confirm,
        )
        dlg.present(self)

    def _on_unlink_note(self, note_id: int) -> None:
        if self._current_task_id is None:
            return
        self._link_service.unlink_note_and_task(note_id, self._current_task_id)
        self._refresh_linked_notes(self._current_task_id)
        self._on_data_changed()
        self._on_show_info("Removed link between task and note.")
