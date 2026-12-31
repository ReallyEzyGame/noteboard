"""GTK4 / libadwaita Notes view: filterable list, structured editor, and linked tasks."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk, Pango  # noqa: E402

from noteboard.features.links.dialog import (  # noqa: E402
    LinkCandidateItem,
    LinkedItemsSection,
    LinkPickerDialog,
)
from noteboard.features.links.service import LinkService  # noqa: E402
from noteboard.features.notes.model import (  # noqa: E402
    Note,
    NoteDueDateFilter,
    NoteSortOrder,
)
from noteboard.features.notes.service import NoteService  # noqa: E402
from noteboard.features.tags.model import Tag  # noqa: E402
from noteboard.features.tags.service import TagService  # noqa: E402
from noteboard.features.tags.widget import (  # noqa: E402
    TagEditorWidget,
    build_tag_badges_box,
)
from noteboard.features.trash.service import TrashService  # noqa: E402
from noteboard.platform.clock import Clock, parse_iso_date  # noqa: E402
from noteboard.shared.errors import ValidationError  # noqa: E402
from noteboard.shared.ui.dialogs import DateEntryWidget  # noqa: E402

_DUE_FILTER_OPTIONS: list[tuple[str, NoteDueDateFilter]] = [
    ("All Dates", NoteDueDateFilter.ALL),
    ("Overdue", NoteDueDateFilter.OVERDUE),
    ("Due Today", NoteDueDateFilter.TODAY),
    ("Upcoming", NoteDueDateFilter.UPCOMING),
    ("Has Due Date", NoteDueDateFilter.HAS_DUE_DATE),
    ("No Due Date", NoteDueDateFilter.NO_DUE_DATE),
    ("Exact Date...", NoteDueDateFilter.EXACT_DATE),
]

_SORT_OPTIONS: list[tuple[str, NoteSortOrder]] = [
    ("Recently Updated", NoteSortOrder.UPDATED_DESC),
    ("Due Date (Earliest)", NoteSortOrder.DUE_DATE_ASC),
    ("Title (A–Z)", NoteSortOrder.TITLE_ASC),
    ("Newest Created", NoteSortOrder.CREATED_DESC),
]


class NotesView(Gtk.Box):
    """Master-detail Notes view with keyword/tag/date filtering and linked tasks."""

    def __init__(
        self,
        *,
        note_service: NoteService,
        tag_service: TagService,
        link_service: LinkService,
        trash_service: TrashService,
        clock: Clock,
        on_navigate_to_task: Callable[[int], None],
        on_data_changed: Callable[[], None],
        on_show_info: Callable[[str], None],
        on_show_undo: Callable[[str, Callable[[], None]], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._note_service = note_service
        self._tag_service = tag_service
        self._link_service = link_service
        self._trash_service = trash_service
        self._clock = clock
        self._on_navigate_to_task = on_navigate_to_task
        self._on_data_changed = on_data_changed
        self._on_show_info = on_show_info
        self._on_show_undo = on_show_undo

        self._current_note_id: int | None = None
        self._is_drafting_new: bool = False
        self._filter_tags: list[Tag] = []
        self._visible_notes: list[Note] = []
        self._suppress_filter_signals: bool = False
        self._suppress_selection_signal: bool = False

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(390)
        paned.set_wide_handle(True)
        paned.set_hexpand(True)
        paned.set_vexpand(True)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)

        paned.set_start_child(self._build_left_pane())
        paned.set_end_child(self._build_right_pane())
        self.append(paned)

    def _build_left_pane(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_size_request(320, -1)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(8)

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._count_lbl = Gtk.Label(label="Notes")
        self._count_lbl.set_xalign(0.0)
        self._count_lbl.set_hexpand(True)
        self._count_lbl.add_css_class("title-4")
        top_bar.append(self._count_lbl)

        new_btn = Gtk.Button(label="+ New Note")
        new_btn.add_css_class("suggested-action")
        new_btn.connect("clicked", lambda _b: self.start_new_note())
        top_bar.append(new_btn)
        box.append(top_bar)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Filter notes by title or body...")
        self._search_entry.connect("search-changed", self._on_filters_changed)
        box.append(self._search_entry)

        # Tag + Due date filters
        filter_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._tag_model = Gtk.StringList.new(["All Tags"])
        self._tag_dropdown = Gtk.DropDown(model=self._tag_model)
        self._tag_dropdown.set_hexpand(True)
        self._tag_dropdown.set_tooltip_text("Filter by shared tag")
        self._tag_dropdown.connect("notify::selected", self._on_filters_changed)
        filter_grid.append(self._tag_dropdown)

        due_labels = [label for label, _ in _DUE_FILTER_OPTIONS]
        self._due_dropdown = Gtk.DropDown(model=Gtk.StringList.new(due_labels))
        self._due_dropdown.set_hexpand(True)
        self._due_dropdown.set_tooltip_text("Filter by due date")
        self._due_dropdown.connect("notify::selected", self._on_due_filter_changed)
        filter_grid.append(self._due_dropdown)
        box.append(filter_grid)

        self._exact_date_entry = Gtk.Entry()
        self._exact_date_entry.set_placeholder_text("Exact due date (YYYY-MM-DD)")
        self._exact_date_entry.set_visible(False)
        self._exact_date_entry.connect("changed", self._on_filters_changed)
        box.append(self._exact_date_entry)

        # Sort + Clear filters row
        sort_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sort_lbl = Gtk.Label(label="Sort:")
        sort_lbl.add_css_class("dim-label")
        sort_row.append(sort_lbl)

        sort_labels = [label for label, _ in _SORT_OPTIONS]
        self._sort_dropdown = Gtk.DropDown(model=Gtk.StringList.new(sort_labels))
        self._sort_dropdown.set_hexpand(True)
        self._sort_dropdown.connect("notify::selected", self._on_filters_changed)
        sort_row.append(self._sort_dropdown)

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
        self._empty_status.set_icon_name("accessories-text-editor-symbolic")
        self._empty_action_btn = Gtk.Button(label="+ Create First Note")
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
        placeholder.set_icon_name("document-edit-symbolic")
        placeholder.set_title("Select or Create a Note")
        placeholder.set_description(
            "Capture structured personal reference notes and link them to your tasks."
        )
        start_btn = Gtk.Button(label="+ New Note")
        start_btn.set_halign(Gtk.Align.CENTER)
        start_btn.add_css_class("pill")
        start_btn.add_css_class("suggested-action")
        start_btn.connect("clicked", lambda _b: self.start_new_note())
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

        # Header actions
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._editor_heading = Gtk.Label(label="New Note")
        self._editor_heading.set_xalign(0.0)
        self._editor_heading.set_hexpand(True)
        self._editor_heading.add_css_class("title-3")
        header_row.append(self._editor_heading)

        self._trash_btn = Gtk.Button(label="Move to Trash")
        self._trash_btn.add_css_class("destructive-action")
        self._trash_btn.connect("clicked", self._on_trash_clicked)
        header_row.append(self._trash_btn)

        self._save_btn = Gtk.Button(label="Save Note")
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

        # Title field
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_lbl = Gtk.Label(label="Title *")
        title_lbl.set_xalign(0.0)
        title_lbl.add_css_class("heading")
        title_box.append(title_lbl)

        self._title_entry = Gtk.Entry()
        self._title_entry.set_placeholder_text("Required note title...")
        self._title_entry.connect("changed", self._on_title_changed)
        title_box.append(self._title_entry)
        form.append(title_box)

        # Due date field
        due_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        due_lbl = Gtk.Label(label="Due Date")
        due_lbl.set_xalign(0.0)
        due_lbl.add_css_class("heading")
        due_box.append(due_lbl)
        self._due_widget = DateEntryWidget()
        due_box.append(self._due_widget)
        form.append(due_box)

        # Tags field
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
        body_lbl = Gtk.Label(label="Body (Plain Text)")
        body_lbl.set_xalign(0.0)
        body_lbl.add_css_class("heading")
        body_box.append(body_lbl)

        body_scroll = Gtk.ScrolledWindow()
        body_scroll.set_min_content_height(190)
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

        # Bidirectional Linked Tasks section
        self._linked_tasks_section = LinkedItemsSection(
            heading="Linked Tasks",
            link_button_label="Link Task...",
            empty_hint="No active tasks linked to this note.",
            on_open_picker=self._on_open_link_task_picker,
            on_navigate=self._on_navigate_to_task,
            on_unlink=self._on_unlink_task,
        )
        form.append(self._linked_tasks_section)

        self._meta_lbl = Gtk.Label(label="")
        self._meta_lbl.set_xalign(0.0)
        self._meta_lbl.add_css_class("dim-label")
        self._meta_lbl.add_css_class("caption")
        form.append(self._meta_lbl)

        scrolled.set_child(form)
        self._detail_stack.add_named(scrolled, "editor")
        self._detail_stack.set_visible_child_name("placeholder")
        return self._detail_stack

    # --- Filtering & Refresh ---

    def _has_active_filters(self) -> bool:
        if self._search_entry.get_text().strip():
            return True
        if self._tag_dropdown.get_selected() > 0:
            return True
        if self._due_dropdown.get_selected() > 0:
            return True
        return False

    def clear_filters(self) -> None:
        self._suppress_filter_signals = True
        try:
            self._search_entry.set_text("")
            self._tag_dropdown.set_selected(0)
            self._due_dropdown.set_selected(0)
            self._exact_date_entry.set_text("")
            self._exact_date_entry.set_visible(False)
        finally:
            self._suppress_filter_signals = False
        self.refresh()

    def _on_due_filter_changed(self, *_args: object) -> None:
        idx = int(self._due_dropdown.get_selected())
        _, due_filter = _DUE_FILTER_OPTIONS[idx]
        self._exact_date_entry.set_visible(due_filter == NoteDueDateFilter.EXACT_DATE)
        if not self._suppress_filter_signals:
            self.refresh()

    def _on_filters_changed(self, *_args: object) -> None:
        if not self._suppress_filter_signals:
            self.refresh()

    def _on_empty_action_clicked(self, _btn: Gtk.Button) -> None:
        if self._has_active_filters():
            self.clear_filters()
        else:
            self.start_new_note()

    def _refresh_tag_dropdown(self, all_tags: list[Tag]) -> None:
        prev_idx = int(self._tag_dropdown.get_selected())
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
            self._tag_dropdown.set_model(self._tag_model)
            new_idx = 0
            if prev_tag_id is not None:
                for idx, tag in enumerate(self._filter_tags, start=1):
                    if tag.tag_id == prev_tag_id:
                        new_idx = idx
                        break
            self._tag_dropdown.set_selected(new_idx)
        finally:
            self._suppress_filter_signals = False

    def refresh(self) -> None:
        """Reload shared tags, active filtered notes, and current editor detail."""
        all_tags = self._tag_service.list_all_tags()
        self._refresh_tag_dropdown(all_tags)
        self._tag_editor.set_available_tags(all_tags)

        keyword = self._search_entry.get_text().strip() or None
        tag_idx = int(self._tag_dropdown.get_selected())
        tag_id = (
            self._filter_tags[tag_idx - 1].tag_id
            if 1 <= tag_idx <= len(self._filter_tags)
            else None
        )

        due_idx = int(self._due_dropdown.get_selected())
        _, due_filter = _DUE_FILTER_OPTIONS[due_idx]
        exact_due: date | None = None
        invalid_exact_filter = False
        if due_filter == NoteDueDateFilter.EXACT_DATE:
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
                due_filter = NoteDueDateFilter.ALL

        sort_idx = int(self._sort_dropdown.get_selected())
        _, sort_order = _SORT_OPTIONS[sort_idx]

        has_filters = self._has_active_filters()
        self._clear_filters_btn.set_visible(has_filters)

        if invalid_exact_filter:
            notes: list[Note] = []
        else:
            notes = self._note_service.search_notes(
                keyword=keyword,
                tag_id=tag_id,
                due_date=exact_due,
                due_filter=due_filter,
                sort_by=sort_order,
            )

        self._visible_notes = notes
        self._count_lbl.set_label(f"Notes ({len(notes)})")
        self._populate_notes_list(notes, has_filters=has_filters)

        if self._current_note_id is not None and not self._is_drafting_new:
            latest = self._note_service.get_note(self._current_note_id)
            if latest is None or latest.is_trashed():
                self._current_note_id = None
                self._detail_stack.set_visible_child_name("placeholder")
            else:
                self._refresh_linked_tasks(self._current_note_id)

    def _populate_notes_list(self, notes: list[Note], *, has_filters: bool) -> None:
        self._suppress_selection_signal = True
        try:
            child = self._listbox.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self._listbox.remove(child)
                child = nxt

            if not notes:
                self._list_stack.set_visible_child_name("empty")
                if has_filters:
                    self._empty_status.set_title("No Matching Notes")
                    self._empty_status.set_description(
                        "No active notes match the current search or filter settings."
                    )
                    self._empty_action_btn.set_label("Clear Active Filters")
                else:
                    self._empty_status.set_title("No Notes Yet")
                    self._empty_status.set_description(
                        "Create your first personal note to store reference details."
                    )
                    self._empty_action_btn.set_label("+ Create First Note")
                return

            self._list_stack.set_visible_child_name("list")
            today = self._clock.local_today()
            row_to_select: Gtk.ListBoxRow | None = None

            for note in notes:
                row = Gtk.ListBoxRow()
                row._note_id = note.note_id  # type: ignore[attr-defined]
                row.set_child(self._build_note_row_widget(note, today=today))
                self._listbox.append(row)
                if note.note_id == self._current_note_id and not self._is_drafting_new:
                    row_to_select = row

            if row_to_select is not None:
                self._listbox.select_row(row_to_select)
            else:
                self._listbox.unselect_all()
        finally:
            self._suppress_selection_signal = False

    def _build_note_row_widget(self, note: Note, *, today: date) -> Gtk.Widget:
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        vbox.set_margin_top(8)
        vbox.set_margin_bottom(8)
        vbox.set_margin_start(8)
        vbox.set_margin_end(8)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_lbl = Gtk.Label(label=note.title)
        title_lbl.set_xalign(0.0)
        title_lbl.set_hexpand(True)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.add_css_class("heading")
        top_row.append(title_lbl)

        if note.due_date is not None:
            if note.due_date < today:
                due_lbl = Gtk.Label(label=f"Overdue · {note.due_date.isoformat()}")
                due_lbl.add_css_class("due-overdue")
            elif note.due_date == today:
                due_lbl = Gtk.Label(label="Today")
                due_lbl.add_css_class("due-today")
            else:
                due_lbl = Gtk.Label(label=note.due_date.isoformat())
                due_lbl.add_css_class("due-normal")
            due_lbl.add_css_class("badge-pill")
            top_row.append(due_lbl)

        vbox.append(top_row)

        if note.body.strip():
            first_line = " ".join(note.body.strip().splitlines()[:2])
            snippet = Gtk.Label(label=first_line)
            snippet.set_xalign(0.0)
            snippet.set_ellipsize(Pango.EllipsizeMode.END)
            snippet.add_css_class("dim-label")
            snippet.add_css_class("caption")
            vbox.append(snippet)

        if note.tags:
            vbox.append(build_tag_badges_box([t.name for t in note.tags]))

        return vbox

    # --- Selection & Form Actions ---

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._suppress_selection_signal or row is None:
            return
        note_id = getattr(row, "_note_id", None)
        if note_id is not None:
            self.open_note(int(note_id))

    def _clear_validation_errors(self) -> None:
        self._validation_lbl.set_visible(False)
        self._validation_lbl.set_label("")
        self._title_entry.remove_css_class("error")
        self._due_widget.clear_error()

    def _on_title_changed(self, _entry: Gtk.Entry) -> None:
        if self._title_entry.get_text().strip():
            self._title_entry.remove_css_class("error")

    def start_new_note(self) -> None:
        """Open a blank structured form to draft a new note."""
        self._is_drafting_new = True
        self._current_note_id = None
        self._suppress_selection_signal = True
        try:
            self._listbox.unselect_all()
        finally:
            self._suppress_selection_signal = False

        self._clear_validation_errors()
        self._editor_heading.set_label("New Note")
        self._trash_btn.set_visible(False)
        self._title_entry.set_text("")
        self._due_widget.set_date_value(None)
        self._tag_editor.set_tag_names([])
        self._body_buffer.set_text("")
        self._linked_tasks_section.set_enabled_for_saved_item(
            False, "Save this note first to link it with tasks."
        )
        self._meta_lbl.set_label("")
        self._detail_stack.set_visible_child_name("editor")
        self._title_entry.grab_focus()

    def open_note(self, note_id: int, *, focus_title: bool = False) -> None:
        """Load an active note into the structured detail editor."""
        note = self._note_service.get_note(note_id)
        if note is None or note.is_trashed():
            return

        self._is_drafting_new = False
        self._current_note_id = note_id
        self._clear_validation_errors()

        self._editor_heading.set_label("Edit Note")
        self._trash_btn.set_visible(True)
        self._title_entry.set_text(note.title)
        self._due_widget.set_date_value(note.due_date)
        self._tag_editor.set_tag_names([t.name for t in note.tags])
        self._body_buffer.set_text(note.body)

        self._linked_tasks_section.set_enabled_for_saved_item(
            True, "No active tasks linked to this note."
        )
        self._refresh_linked_tasks(note_id)

        created_str = note.created_at.strftime("%Y-%m-%d %H:%M UTC")
        updated_str = note.updated_at.strftime("%Y-%m-%d %H:%M UTC")
        self._meta_lbl.set_label(f"Created: {created_str}  •  Last updated: {updated_str}")
        self._detail_stack.set_visible_child_name("editor")

        self._select_row_for_note(note_id)
        if focus_title:
            self._title_entry.grab_focus()

    def _select_row_for_note(self, note_id: int) -> None:
        self._suppress_selection_signal = True
        try:
            idx = 0
            while True:
                row = self._listbox.get_row_at_index(idx)
                if row is None:
                    break
                if getattr(row, "_note_id", None) == note_id:
                    self._listbox.select_row(row)
                    return
                idx += 1
        finally:
            self._suppress_selection_signal = False

    def _refresh_linked_tasks(self, note_id: int) -> None:
        linked_tasks = self._link_service.list_active_tasks_for_note(note_id)
        items: list[LinkCandidateItem] = []
        for task in linked_tasks:
            if task.task_id is None:
                continue
            parts = [task.status.label, f"{task.priority.label} priority"]
            if task.due_date is not None:
                parts.append(f"Due {task.due_date.isoformat()}")
            items.append(
                LinkCandidateItem(
                    item_id=task.task_id,
                    title=task.title,
                    subtitle=" • ".join(parts),
                )
            )
        self._linked_tasks_section.set_items(items)

    def _get_body_text(self) -> str:
        start = self._body_buffer.get_start_iter()
        end = self._body_buffer.get_end_iter()
        return self._body_buffer.get_text(start, end, True)

    def _on_save_clicked(self, _btn: Gtk.Button) -> None:
        self._clear_validation_errors()
        title = self._title_entry.get_text()
        body = self._get_body_text()
        tag_names = self._tag_editor.get_tag_names()

        try:
            due_date = self._due_widget.parse_date_or_raise(field="due_date", label="due date")
            if self._is_drafting_new or self._current_note_id is None:
                saved = self._note_service.create_note(
                    title=title,
                    body=body,
                    tag_names=tag_names,
                    due_date=due_date,
                )
                self._on_show_info(f"Saved note '{saved.title}'.")
            else:
                saved = self._note_service.update_note_fields(
                    note_id=self._current_note_id,
                    title=title,
                    body=body,
                    tag_names=tag_names,
                    due_date=due_date,
                )
                self._on_show_info(f"Updated note '{saved.title}'.")
        except ValidationError as err:
            self._show_validation_error(err)
            return

        assert saved.note_id is not None
        self._current_note_id = saved.note_id
        self._is_drafting_new = False
        self._on_data_changed()
        self.open_note(saved.note_id)

    def _show_validation_error(self, err: ValidationError) -> None:
        self._validation_lbl.set_label(err.message)
        self._validation_lbl.set_visible(True)
        if err.field == "title":
            self._title_entry.add_css_class("error")
            self._title_entry.grab_focus()
        elif err.field == "due_date":
            self._due_widget.mark_error()
            self._due_widget.entry.grab_focus()

    def _on_trash_clicked(self, _btn: Gtk.Button) -> None:
        if self._current_note_id is None:
            return
        note_id = self._current_note_id
        note = self._note_service.get_note(note_id)
        title = note.title if note is not None else "note"

        self._trash_service.soft_delete_note(note_id)
        self._current_note_id = None
        self._is_drafting_new = False
        self._detail_stack.set_visible_child_name("placeholder")
        self._on_data_changed()

        def _undo() -> None:
            self._trash_service.restore_note(note_id)
            self._on_data_changed()
            self.open_note(note_id)

        self._on_show_undo(f"Moved '{title}' to Trash.", _undo)

    def _on_open_link_task_picker(self) -> None:
        if self._current_note_id is None:
            return
        note_id = self._current_note_id

        def _fetch(keyword: str | None) -> list[LinkCandidateItem]:
            tasks = self._link_service.list_linkable_tasks_for_note(note_id, keyword=keyword)
            result: list[LinkCandidateItem] = []
            for t in tasks:
                if t.task_id is None:
                    continue
                parts = [t.status.label, f"{t.priority.label} priority"]
                if t.due_date is not None:
                    parts.append(f"Due {t.due_date.isoformat()}")
                result.append(
                    LinkCandidateItem(
                        item_id=t.task_id,
                        title=t.title,
                        subtitle=" • ".join(parts),
                    )
                )
            return result

        def _confirm(task_ids: list[int]) -> None:
            added = self._link_service.link_note_to_tasks(note_id, task_ids)
            self._on_data_changed()
            self._refresh_linked_tasks(note_id)
            if added:
                self._on_show_info(f"Linked {added} task(s).")

        dlg = LinkPickerDialog(
            heading="Link Active Tasks",
            empty_message="No additional active tasks are available to link.",
            fetch_candidates=_fetch,
            on_confirm_ids=_confirm,
        )
        dlg.present(self)

    def _on_unlink_task(self, task_id: int) -> None:
        if self._current_note_id is None:
            return
        self._link_service.unlink_note_and_task(self._current_note_id, task_id)
        self._refresh_linked_tasks(self._current_note_id)
        self._on_data_changed()
        self._on_show_info("Removed link between note and task.")
