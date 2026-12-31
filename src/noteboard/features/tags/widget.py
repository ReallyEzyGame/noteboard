"""Reusable GTK4 tag chip editor and compact tag badge strip."""

from __future__ import annotations

from collections.abc import Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gtk  # noqa: E402

from noteboard.features.tags.model import Tag  # noqa: E402
from noteboard.features.tags.service import normalize_tag_names, parse_tag_input  # noqa: E402


def build_tag_badges_box(tag_names: Sequence[str], *, max_visible: int = 4) -> Gtk.Box:
    """Build a compact horizontal strip of read-only tag chips for list rows."""
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    for name in tag_names[:max_visible]:
        lbl = Gtk.Label(label=f"#{name}")
        lbl.add_css_class("tag-chip")
        box.append(lbl)
    extra = len(tag_names) - max_visible
    if extra > 0:
        more_lbl = Gtk.Label(label=f"+{extra}")
        more_lbl.add_css_class("tag-chip")
        box.append(more_lbl)
    return box


class TagEditorWidget(Gtk.Box):
    """Interactive shared tag chip editor with entry input and existing-tag quick picks."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._selected_tags: list[str] = []
        self._available_tags: list[str] = []

        # Assigned tag chips flow box
        self._chips_flow = Gtk.FlowBox()
        self._chips_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._chips_flow.set_max_children_per_line(12)
        self._chips_flow.set_row_spacing(4)
        self._chips_flow.set_column_spacing(6)
        self.append(self._chips_flow)

        # Input row
        entry_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("Add tags (comma-separated, press Enter)...")
        self._entry.set_hexpand(True)
        self._entry.connect("activate", self._on_add_triggered)
        entry_row.append(self._entry)

        add_btn = Gtk.Button(label="Add Tag")
        add_btn.connect("clicked", self._on_add_triggered)
        entry_row.append(add_btn)
        self.append(entry_row)

        # Quick-pick existing shared tags
        self._suggestions_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sugg_label = Gtk.Label(label="Shared tags (click to add):")
        sugg_label.set_xalign(0.0)
        sugg_label.add_css_class("dim-label")
        sugg_label.add_css_class("caption")
        self._suggestions_box.append(sugg_label)

        self._suggestions_flow = Gtk.FlowBox()
        self._suggestions_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._suggestions_flow.set_max_children_per_line(12)
        self._suggestions_flow.set_row_spacing(4)
        self._suggestions_flow.set_column_spacing(4)
        self._suggestions_box.append(self._suggestions_flow)
        self.append(self._suggestions_box)

        self._rebuild_ui()

    def _on_add_triggered(self, _widget: Gtk.Widget) -> None:
        raw = self._entry.get_text()
        parsed = parse_tag_input(raw)
        if parsed:
            self._selected_tags = normalize_tag_names([*self._selected_tags, *parsed])
            self._entry.set_text("")
            self._rebuild_ui()

    def set_available_tags(self, tags: Sequence[Tag]) -> None:
        """Refresh the shared tag vocabulary suggestions."""
        self._available_tags = [t.name for t in tags]
        self._rebuild_suggestions()

    def set_tag_names(self, tag_names: Sequence[str]) -> None:
        """Replace currently assigned tags on the active form."""
        self._selected_tags = normalize_tag_names(tag_names)
        self._entry.set_text("")
        self._rebuild_ui()

    def get_tag_names(self) -> list[str]:
        """Return all assigned tag names (including any unsubmitted text in the entry)."""
        pending = parse_tag_input(self._entry.get_text())
        if pending:
            self._selected_tags = normalize_tag_names([*self._selected_tags, *pending])
            self._entry.set_text("")
            self._rebuild_ui()
        return list(self._selected_tags)

    def _remove_tag(self, name: str) -> None:
        target_key = name.casefold()
        self._selected_tags = [t for t in self._selected_tags if t.casefold() != target_key]
        self._rebuild_ui()

    def _quick_add_tag(self, name: str) -> None:
        self._selected_tags = normalize_tag_names([*self._selected_tags, name])
        self._rebuild_ui()

    def _clear_flowbox(self, flowbox: Gtk.FlowBox) -> None:
        child = flowbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            flowbox.remove(child)
            child = nxt

    def _rebuild_ui(self) -> None:
        self._clear_flowbox(self._chips_flow)
        for name in self._selected_tags:
            chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            chip.add_css_class("tag-chip")

            lbl = Gtk.Label(label=f"#{name}")
            chip.append(lbl)

            rm_btn = Gtk.Button()
            rm_btn.set_icon_name("window-close-symbolic")
            rm_btn.add_css_class("flat")
            rm_btn.add_css_class("circular")
            rm_btn.set_tooltip_text(f"Remove tag '{name}'")
            rm_btn.connect("clicked", lambda _b, n=name: self._remove_tag(n))
            chip.append(rm_btn)

            self._chips_flow.append(chip)

        self._chips_flow.set_visible(bool(self._selected_tags))
        self._rebuild_suggestions()

    def _rebuild_suggestions(self) -> None:
        self._clear_flowbox(self._suggestions_flow)
        selected_keys = {t.casefold() for t in self._selected_tags}
        unselected = [t for t in self._available_tags if t.casefold() not in selected_keys]

        for name in unselected[:20]:
            btn = Gtk.Button(label=f"+ #{name}")
            btn.add_css_class("flat")
            btn.add_css_class("caption")
            btn.connect("clicked", lambda _b, n=name: self._quick_add_tag(n))
            self._suggestions_flow.append(btn)

        self._suggestions_box.set_visible(bool(unselected))
