"""Reusable Adwaita AlertDialog helpers and calendar date entry widget."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from noteboard.platform.clock import format_iso_date, parse_iso_date  # noqa: E402
from noteboard.shared.errors import ValidationError  # noqa: E402


def present_confirm_dialog(
    parent: Gtk.Widget,
    heading: str,
    body: str,
    confirm_label: str,
    on_confirm: Callable[[], None],
    *,
    cancel_label: str = "Cancel",
    destructive: bool = True,
) -> Adw.AlertDialog:
    """Present a native Adwaita confirmation dialog before irreversible actions."""
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("cancel", cancel_label)
    dialog.add_response("confirm", confirm_label)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.set_response_appearance(
        "confirm",
        Adw.ResponseAppearance.DESTRUCTIVE
        if destructive
        else Adw.ResponseAppearance.SUGGESTED,
    )

    def _on_response(_dlg: Adw.AlertDialog, response: str) -> None:
        if response == "confirm":
            on_confirm()

    dialog.connect("response", _on_response)
    dialog.present(parent)
    return dialog


def present_error_dialog(
    parent: Gtk.Widget | None,
    heading: str,
    body: str,
    on_close: Callable[[], None] | None = None,
) -> Adw.AlertDialog:
    """Present a modal error alert dialog."""
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("ok", "Close")
    dialog.set_default_response("ok")
    dialog.set_close_response("ok")

    def _on_response(_dlg: Adw.AlertDialog, _response: str) -> None:
        if on_close is not None:
            on_close()

    dialog.connect("response", _on_response)
    dialog.present(parent)
    return dialog


class DateEntryWidget(Gtk.Box):
    """Structured YYYY-MM-DD date entry paired with a popover Gtk.Calendar picker."""

    def __init__(self, placeholder: str = "YYYY-MM-DD (optional)") -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text(placeholder)
        self._entry.set_hexpand(True)
        self._entry.connect("changed", self._on_entry_changed)
        self.append(self._entry)

        self._calendar = Gtk.Calendar()
        self._calendar.connect("day-selected", self._on_calendar_day_selected)

        popover_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        popover_box.set_margin_top(8)
        popover_box.set_margin_bottom(8)
        popover_box.set_margin_start(8)
        popover_box.set_margin_end(8)
        popover_box.append(self._calendar)

        quick_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        today_btn = Gtk.Button(label="Today")
        today_btn.set_hexpand(True)
        today_btn.connect("clicked", self._on_pick_today)
        clear_pop_btn = Gtk.Button(label="Clear")
        clear_pop_btn.set_hexpand(True)
        clear_pop_btn.connect("clicked", self._on_clear_clicked)
        quick_row.append(today_btn)
        quick_row.append(clear_pop_btn)
        popover_box.append(quick_row)

        self._popover = Gtk.Popover()
        self._popover.set_child(popover_box)

        self._cal_btn = Gtk.MenuButton()
        self._cal_btn.set_icon_name("x-office-calendar-symbolic")
        self._cal_btn.set_tooltip_text("Pick date from calendar")
        self._cal_btn.set_popover(self._popover)
        self._cal_btn.connect("notify::active", self._on_popover_toggled)
        self.append(self._cal_btn)

        self._clear_btn = Gtk.Button()
        self._clear_btn.set_icon_name("edit-clear-symbolic")
        self._clear_btn.set_tooltip_text("Clear date")
        self._clear_btn.connect("clicked", self._on_clear_clicked)
        self.append(self._clear_btn)

        self._syncing_calendar = False

    @property
    def entry(self) -> Gtk.Entry:
        return self._entry

    def _on_entry_changed(self, _entry: Gtk.Entry) -> None:
        self.clear_error()

    def _on_popover_toggled(self, btn: Gtk.MenuButton, _pspec: object) -> None:
        if not btn.get_active():
            return
        raw = self._entry.get_text().strip()
        target = date.today()
        if raw:
            try:
                target = parse_iso_date(raw)
            except ValueError:
                target = date.today()
        self._set_calendar_date(target)

    def _set_calendar_date(self, target: date) -> None:
        self._syncing_calendar = True
        try:
            gdt = GLib.DateTime.new_local(target.year, target.month, target.day, 0, 0, 0)
            if gdt is not None:
                if hasattr(self._calendar, "set_date"):
                    self._calendar.set_date(gdt)
                else:
                    self._calendar.select_day(gdt)
        finally:
            self._syncing_calendar = False

    def _on_calendar_day_selected(self, calendar: Gtk.Calendar) -> None:
        if self._syncing_calendar:
            return
        gdt = calendar.get_date()
        picked = date(gdt.get_year(), gdt.get_month(), gdt.get_day_of_month())
        self._entry.set_text(format_iso_date(picked))
        self.clear_error()
        self._popover.popdown()

    def _on_pick_today(self, _btn: Gtk.Button) -> None:
        today = date.today()
        self._set_calendar_date(today)
        self._entry.set_text(format_iso_date(today))
        self.clear_error()
        self._popover.popdown()

    def _on_clear_clicked(self, _btn: Gtk.Button) -> None:
        self._entry.set_text("")
        self.clear_error()
        self._popover.popdown()

    def get_raw_text(self) -> str:
        return self._entry.get_text().strip()

    def set_date_value(self, value: date | None) -> None:
        self._entry.set_text(format_iso_date(value) if value is not None else "")
        self.clear_error()

    def mark_error(self) -> None:
        self._entry.add_css_class("error")

    def clear_error(self) -> None:
        self._entry.remove_css_class("error")

    def parse_date_or_raise(self, *, field: str, label: str = "due date") -> date | None:
        """Parse the entered YYYY-MM-DD date or raise ValidationError if malformed."""
        raw = self._entry.get_text().strip()
        if not raw:
            self.clear_error()
            return None
        try:
            parsed = parse_iso_date(raw)
        except ValueError as exc:
            self.mark_error()
            raise ValidationError(
                f"Invalid {label} '{raw}'. Please enter a valid calendar date as YYYY-MM-DD.",
                field=field,
            ) from exc
        self.clear_error()
        return parsed
