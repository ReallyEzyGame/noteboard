"""Modal multi-select link picker dialog and bidirectional linked-items section widget."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk, Pango  # noqa: E402


@dataclass(frozen=True, slots=True)
class LinkCandidateItem:
    """Display model for an active candidate Note or Task in LinkPickerDialog."""

    item_id: int
    title: str
    subtitle: str = ""


class LinkPickerDialog(Adw.Dialog):
    """Multi-select picker dialog for linking active Notes and active Tasks (UC-04)."""

    def __init__(
        self,
        *,
        heading: str,
        empty_message: str,
        fetch_candidates: Callable[[str | None], Sequence[LinkCandidateItem]],
        on_confirm_ids: Callable[[list[int]], None],
    ) -> None:
        super().__init__()
        self.set_title(heading)
        self.set_content_width(480)
        self.set_content_height(460)

        self._fetch_candidates = fetch_candidates
        self._on_confirm_ids = on_confirm_ids
        self._selected_ids: set[int] = set()

        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda _b: self.close())
        header.pack_start(cancel_btn)

        self._confirm_btn = Gtk.Button(label="Link Selected")
        self._confirm_btn.add_css_class("suggested-action")
        self._confirm_btn.set_sensitive(False)
        self._confirm_btn.connect("clicked", self._on_confirm_clicked)
        header.pack_end(self._confirm_btn)

        toolbar_view.add_top_bar(header)

        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content_box.set_margin_top(12)
        content_box.set_margin_bottom(12)
        content_box.set_margin_start(12)
        content_box.set_margin_end(12)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Filter items by keyword...")
        self._search_entry.connect("search-changed", lambda _e: self._reload_list())
        content_box.append(self._search_entry)

        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._listbox.add_css_class("boxed-list")
        scrolled.set_child(self._listbox)
        self._stack.add_named(scrolled, "list")

        self._empty_page = Adw.StatusPage()
        self._empty_page.set_icon_name("insert-link-symbolic")
        self._empty_page.set_title("No Linkable Items")
        self._empty_page.set_description(empty_message)
        self._stack.add_named(self._empty_page, "empty")

        content_box.append(self._stack)
        toolbar_view.set_content(content_box)
        self.set_child(toolbar_view)

        self._reload_list()

    def _clear_listbox(self) -> None:
        child = self._listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._listbox.remove(child)
            child = nxt

    def _reload_list(self) -> None:
        self._clear_listbox()
        query = self._search_entry.get_text().strip() or None
        candidates = self._fetch_candidates(query)

        if not candidates:
            self._stack.set_visible_child_name("empty")
            return

        self._stack.set_visible_child_name("list")
        for cand in candidates:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(8)
            hbox.set_margin_bottom(8)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)

            check = Gtk.CheckButton()
            check.set_active(cand.item_id in self._selected_ids)
            check.connect("toggled", self._on_check_toggled, cand.item_id)
            hbox.append(check)

            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vbox.set_hexpand(True)
            title_lbl = Gtk.Label(label=cand.title)
            title_lbl.set_xalign(0.0)
            title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            vbox.append(title_lbl)

            if cand.subtitle:
                sub_lbl = Gtk.Label(label=cand.subtitle)
                sub_lbl.set_xalign(0.0)
                sub_lbl.add_css_class("dim-label")
                sub_lbl.add_css_class("caption")
                sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                vbox.append(sub_lbl)

            hbox.append(vbox)
            row.set_child(hbox)
            self._listbox.append(row)

    def _on_check_toggled(self, check: Gtk.CheckButton, item_id: int) -> None:
        if check.get_active():
            self._selected_ids.add(item_id)
        else:
            self._selected_ids.discard(item_id)
        count = len(self._selected_ids)
        self._confirm_btn.set_sensitive(count > 0)
        self._confirm_btn.set_label(
            f"Link Selected ({count})" if count > 0 else "Link Selected"
        )

    def _on_confirm_clicked(self, _btn: Gtk.Button) -> None:
        chosen = sorted(self._selected_ids)
        if chosen:
            self._on_confirm_ids(chosen)
        self.close()


class LinkedItemsSection(Gtk.Box):
    """Reusable section displaying active linked Notes or Tasks with jump & unlink."""

    def __init__(
        self,
        *,
        heading: str,
        link_button_label: str,
        empty_hint: str,
        on_open_picker: Callable[[], None],
        on_navigate: Callable[[int], None],
        on_unlink: Callable[[int], None],
        extra_action_label: str | None = None,
        on_extra_action: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._on_navigate = on_navigate
        self._on_unlink = on_unlink
        self._empty_hint = empty_hint

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._heading_lbl = Gtk.Label(label=heading)
        self._heading_lbl.set_xalign(0.0)
        self._heading_lbl.set_hexpand(True)
        self._heading_lbl.add_css_class("heading")
        header_row.append(self._heading_lbl)
        self._base_heading = heading

        if extra_action_label and on_extra_action is not None:
            self._extra_btn = Gtk.Button(label=extra_action_label)
            self._extra_btn.connect("clicked", lambda _b: on_extra_action())
            header_row.append(self._extra_btn)
        else:
            self._extra_btn = None

        self._link_btn = Gtk.Button(label=link_button_label)
        self._link_btn.connect("clicked", lambda _b: on_open_picker())
        header_row.append(self._link_btn)
        self.append(header_row)

        self._hint_lbl = Gtk.Label(label=empty_hint)
        self._hint_lbl.set_xalign(0.0)
        self._hint_lbl.add_css_class("dim-label")
        self.append(self._hint_lbl)

        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._listbox.add_css_class("boxed-list")
        self.append(self._listbox)

    def set_enabled_for_saved_item(self, is_saved: bool, unsaved_hint: str) -> None:
        """Disable linking while an item is still an unsaved draft."""
        self._link_btn.set_sensitive(is_saved)
        if self._extra_btn is not None:
            self._extra_btn.set_sensitive(is_saved)
        if not is_saved:
            self._clear_rows()
            self._heading_lbl.set_label(self._base_heading)
            self._listbox.set_visible(False)
            self._hint_lbl.set_label(unsaved_hint)
            self._hint_lbl.set_visible(True)

    def _clear_rows(self) -> None:
        child = self._listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._listbox.remove(child)
            child = nxt

    def set_items(self, items: Sequence[LinkCandidateItem]) -> None:
        """Populate the linked items list."""
        self._clear_rows()
        count = len(items)
        self._heading_lbl.set_label(
            f"{self._base_heading} ({count})" if count > 0 else self._base_heading
        )

        if not items:
            self._listbox.set_visible(False)
            self._hint_lbl.set_label(self._empty_hint)
            self._hint_lbl.set_visible(True)
            return

        self._hint_lbl.set_visible(False)
        self._listbox.set_visible(True)

        for item in items:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hbox.set_margin_top(6)
            hbox.set_margin_bottom(6)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)

            jump_btn = Gtk.Button()
            jump_btn.add_css_class("flat")
            jump_btn.set_hexpand(True)
            jump_btn.set_tooltip_text(f"Open '{item.title}'")

            btn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title_lbl = Gtk.Label(label=item.title)
            title_lbl.set_xalign(0.0)
            title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            btn_box.append(title_lbl)

            if item.subtitle:
                sub_lbl = Gtk.Label(label=item.subtitle)
                sub_lbl.set_xalign(0.0)
                sub_lbl.add_css_class("dim-label")
                sub_lbl.add_css_class("caption")
                sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                btn_box.append(sub_lbl)

            jump_btn.set_child(btn_box)
            jump_btn.connect("clicked", lambda _b, iid=item.item_id: self._on_navigate(iid))
            hbox.append(jump_btn)

            unlink_btn = Gtk.Button(label="Unlink")
            unlink_btn.add_css_class("flat")
            unlink_btn.set_tooltip_text("Remove link without deleting either item")
            unlink_btn.connect("clicked", lambda _b, iid=item.item_id: self._on_unlink(iid))
            hbox.append(unlink_btn)

            row.set_child(hbox)
            self._listbox.append(row)
