"""GTK4 / libadwaita Trash view: soft-deleted items, restore, and confirmed erasure."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk, Pango  # noqa: E402

from noteboard.features.tags.widget import build_tag_badges_box  # noqa: E402
from noteboard.features.trash.model import TrashedItem, TrashItemType  # noqa: E402
from noteboard.features.trash.service import TrashService  # noqa: E402
from noteboard.shared.ui.dialogs import present_confirm_dialog  # noqa: E402

_TYPE_FILTER_OPTIONS: list[tuple[str, TrashItemType | None]] = [
    ("All Items", None),
    ("Notes Only", TrashItemType.NOTE),
    ("Tasks Only", TrashItemType.TASK),
]


class TrashView(Gtk.Box):
    """Master-detail Trash recovery view with mandatory permanent-delete confirmation."""

    def __init__(
        self,
        *,
        trash_service: TrashService,
        on_data_changed: Callable[[], None],
        on_show_info: Callable[[str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._trash_service = trash_service
        self._on_data_changed = on_data_changed
        self._on_show_info = on_show_info

        self._items: list[TrashedItem] = []
        self._selected_key: tuple[TrashItemType, int] | None = None
        self._suppress_selection: bool = False

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(400)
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
        box.set_size_request(330, -1)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(8)

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._count_lbl = Gtk.Label(label="Trash")
        self._count_lbl.set_xalign(0.0)
        self._count_lbl.set_hexpand(True)
        self._count_lbl.add_css_class("title-4")
        top_bar.append(self._count_lbl)

        self._empty_trash_btn = Gtk.Button(label="Empty Trash...")
        self._empty_trash_btn.add_css_class("destructive-action")
        self._empty_trash_btn.connect("clicked", self._on_empty_trash_clicked)
        top_bar.append(self._empty_trash_btn)
        box.append(top_bar)

        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Filter trashed items...")
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", lambda _e: self.refresh())
        filter_row.append(self._search_entry)

        type_labels = [label for label, _ in _TYPE_FILTER_OPTIONS]
        self._type_dd = Gtk.DropDown(model=Gtk.StringList.new(type_labels))
        self._type_dd.connect("notify::selected", lambda *_a: self.refresh())
        filter_row.append(self._type_dd)
        box.append(filter_row)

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
        self._empty_status.set_icon_name("user-trash-symbolic")
        self._empty_status.set_title("Trash is Empty")
        self._empty_status.set_description(
            "Deleted notes and tasks appear here so you can safely restore them."
        )
        self._list_stack.add_named(self._empty_status, "empty")

        box.append(self._list_stack)
        return box

    def _build_right_pane(self) -> Gtk.Widget:
        self._detail_stack = Gtk.Stack()
        self._detail_stack.set_hexpand(True)
        self._detail_stack.set_vexpand(True)

        placeholder = Adw.StatusPage()
        placeholder.set_icon_name("user-trash-symbolic")
        placeholder.set_title("Select a Trashed Item")
        placeholder.set_description(
            "Restore a deleted note or task with all of its metadata and links intact, "
            "or permanently erase it."
        )
        self._detail_stack.add_named(placeholder, "placeholder")

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)

        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        pane.set_margin_top(16)
        pane.set_margin_bottom(20)
        pane.set_margin_start(16)
        pane.set_margin_end(16)

        action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._preview_type_lbl = Gtk.Label(label="Trashed Item")
        self._preview_type_lbl.set_xalign(0.0)
        self._preview_type_lbl.set_hexpand(True)
        self._preview_type_lbl.add_css_class("title-3")
        action_bar.append(self._preview_type_lbl)

        self._delete_perm_btn = Gtk.Button(label="Delete Permanently...")
        self._delete_perm_btn.add_css_class("destructive-action")
        self._delete_perm_btn.connect("clicked", self._on_delete_permanently_clicked)
        action_bar.append(self._delete_perm_btn)

        self._restore_btn = Gtk.Button(label="Restore")
        self._restore_btn.add_css_class("suggested-action")
        self._restore_btn.connect("clicked", self._on_restore_clicked)
        action_bar.append(self._restore_btn)
        pane.append(action_bar)

        self._preview_title_lbl = Gtk.Label(label="")
        self._preview_title_lbl.set_xalign(0.0)
        self._preview_title_lbl.set_wrap(True)
        self._preview_title_lbl.add_css_class("title-2")
        pane.append(self._preview_title_lbl)

        self._preview_meta_lbl = Gtk.Label(label="")
        self._preview_meta_lbl.set_xalign(0.0)
        self._preview_meta_lbl.set_wrap(True)
        self._preview_meta_lbl.add_css_class("dim-label")
        pane.append(self._preview_meta_lbl)

        self._preview_tags_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pane.append(self._preview_tags_holder)

        body_scroll = Gtk.ScrolledWindow()
        body_scroll.set_min_content_height(180)
        body_scroll.set_vexpand(True)
        body_scroll.add_css_class("plain-editor-frame")

        self._preview_buffer = Gtk.TextBuffer()
        preview_tv = Gtk.TextView(buffer=self._preview_buffer)
        preview_tv.set_editable(False)
        preview_tv.set_cursor_visible(False)
        preview_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        preview_tv.set_top_margin(8)
        preview_tv.set_bottom_margin(8)
        preview_tv.set_left_margin(10)
        preview_tv.set_right_margin(10)
        body_scroll.set_child(preview_tv)
        pane.append(body_scroll)

        info_lbl = Gtk.Label(
            label=(
                "Restoring returns this item to its active view and automatically "
                "re-exposes any links to active notes or tasks."
            )
        )
        info_lbl.set_xalign(0.0)
        info_lbl.set_wrap(True)
        info_lbl.add_css_class("dim-label")
        info_lbl.add_css_class("caption")
        pane.append(info_lbl)

        scrolled.set_child(pane)
        self._detail_stack.add_named(scrolled, "preview")
        self._detail_stack.set_visible_child_name("placeholder")
        return self._detail_stack

    def refresh(self) -> None:
        """Reload unified trashed Notes and Tasks."""
        keyword = self._search_entry.get_text().strip() or None
        _, type_filter = _TYPE_FILTER_OPTIONS[int(self._type_dd.get_selected())]
        items = self._trash_service.list_trashed_items(keyword=keyword, item_type=type_filter)
        all_count = len(self._trash_service.list_trashed_items())

        self._items = items
        self._count_lbl.set_label(f"Trash ({len(items)})")
        self._empty_trash_btn.set_sensitive(all_count > 0)

        self._suppress_selection = True
        try:
            child = self._listbox.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self._listbox.remove(child)
                child = nxt

            if not items:
                self._list_stack.set_visible_child_name("empty")
                if keyword or type_filter is not None:
                    self._empty_status.set_title("No Matching Trashed Items")
                    self._empty_status.set_description(
                        "Try clearing the search box or switching the item type filter."
                    )
                else:
                    self._empty_status.set_title("Trash is Empty")
                    self._empty_status.set_description(
                        "Deleted notes and tasks appear here so you can safely restore them."
                    )
                self._selected_key = None
                self._detail_stack.set_visible_child_name("placeholder")
                return

            self._list_stack.set_visible_child_name("list")
            row_to_select: Gtk.ListBoxRow | None = None

            for item in items:
                row = Gtk.ListBoxRow()
                key = (item.item_type, item.item_id)
                row._trash_key = key  # type: ignore[attr-defined]
                row.set_child(self._build_row_widget(item))
                self._listbox.append(row)
                if key == self._selected_key:
                    row_to_select = row

            if row_to_select is not None:
                self._listbox.select_row(row_to_select)
                selected_item = self._find_item(self._selected_key)
                if selected_item is not None:
                    self._populate_preview(selected_item)
            else:
                self._selected_key = None
                self._listbox.unselect_all()
                self._detail_stack.set_visible_child_name("placeholder")
        finally:
            self._suppress_selection = False

    def _build_row_widget(self, item: TrashedItem) -> Gtk.Widget:
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        vbox.set_margin_top(8)
        vbox.set_margin_bottom(8)
        vbox.set_margin_start(8)
        vbox.set_margin_end(8)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        type_badge = Gtk.Label(label=item.item_type.label.upper())
        type_badge.add_css_class("badge-pill")
        type_badge.add_css_class(
            "priority-low" if item.item_type == TrashItemType.NOTE else "status-doing"
        )
        top.append(type_badge)

        title_lbl = Gtk.Label(label=item.title)
        title_lbl.set_xalign(0.0)
        title_lbl.set_hexpand(True)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.add_css_class("heading")
        top.append(title_lbl)
        vbox.append(top)

        del_lbl = Gtk.Label(
            label=f"Deleted {item.deleted_at.strftime('%Y-%m-%d %H:%M UTC')}"
        )
        del_lbl.set_xalign(0.0)
        del_lbl.add_css_class("dim-label")
        del_lbl.add_css_class("caption")
        vbox.append(del_lbl)

        if item.tags:
            vbox.append(build_tag_badges_box(item.tags))
        return vbox

    def _find_item(self, key: tuple[TrashItemType, int] | None) -> TrashedItem | None:
        if key is None:
            return None
        for item in self._items:
            if (item.item_type, item.item_id) == key:
                return item
        return None

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._suppress_selection or row is None:
            return
        key = getattr(row, "_trash_key", None)
        if key is None:
            return
        self._selected_key = key
        item = self._find_item(key)
        if item is not None:
            self._populate_preview(item)

    def _populate_preview(self, item: TrashedItem) -> None:
        self._preview_type_lbl.set_label(f"Trashed {item.item_type.label}")
        self._preview_title_lbl.set_label(item.title)

        meta_parts = [f"Deleted: {item.deleted_at.strftime('%Y-%m-%d %H:%M UTC')}"]
        if item.status:
            meta_parts.append(f"Status: {item.status}")
        if item.priority:
            meta_parts.append(f"Priority: {item.priority}")
        if item.due_date is not None:
            meta_parts.append(f"Due Date: {item.due_date.isoformat()}")
        self._preview_meta_lbl.set_label("  •  ".join(meta_parts))

        child = self._preview_tags_holder.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._preview_tags_holder.remove(child)
            child = nxt
        if item.tags:
            self._preview_tags_holder.append(build_tag_badges_box(item.tags, max_visible=12))

        self._preview_buffer.set_text(item.body or "(No body text)")
        self._detail_stack.set_visible_child_name("preview")

    def _on_restore_clicked(self, _btn: Gtk.Button) -> None:
        item = self._find_item(self._selected_key)
        if item is None:
            return
        self._trash_service.restore_item(item.item_type, item.item_id)
        self._selected_key = None
        self._on_data_changed()
        self._on_show_info(
            f"Restored {item.item_type.label.lower()} '{item.title}'."
        )

    def _on_delete_permanently_clicked(self, _btn: Gtk.Button) -> None:
        item = self._find_item(self._selected_key)
        if item is None:
            return
        self.confirm_permanent_delete(item.item_type, item.item_id, title=item.title)

    def confirm_permanent_delete(
        self,
        item_type: TrashItemType | str,
        item_id: int,
        *,
        title: str | None = None,
    ) -> Adw.AlertDialog:
        """Show mandatory confirmation dialog before permanent deletion (FR-21, UC-07)."""
        resolved_type = (
            item_type if isinstance(item_type, TrashItemType) else TrashItemType(item_type)
        )
        display_name = f"'{title}'" if title else f"{resolved_type.label} #{item_id}"

        def _do_delete() -> None:
            self._trash_service.permanently_delete_item(resolved_type, item_id)
            if self._selected_key == (resolved_type, item_id):
                self._selected_key = None
            self._on_data_changed()
            self._on_show_info(f"Permanently deleted {display_name}.")

        return present_confirm_dialog(
            self,
            heading=f"Permanently Delete {resolved_type.label}?",
            body=(
                f"Are you sure you want to permanently delete {display_name}? "
                "This action cannot be undone and will remove all of its link associations."
            ),
            confirm_label="Delete Permanently",
            on_confirm=_do_delete,
            destructive=True,
        )

    def _on_empty_trash_clicked(self, _btn: Gtk.Button) -> None:
        count = len(self._trash_service.list_trashed_items())
        if count == 0:
            return

        def _do_empty() -> None:
            removed = self._trash_service.empty_trash()
            self._selected_key = None
            self._on_data_changed()
            self._on_show_info(f"Permanently deleted {removed} item(s) from Trash.")

        present_confirm_dialog(
            self,
            heading="Empty Trash Permanently?",
            body=(
                f"Are you sure you want to permanently delete all {count} item(s) in Trash? "
                "This action cannot be undone."
            ),
            confirm_label="Empty Trash",
            on_confirm=_do_empty,
            destructive=True,
        )
