"""Adwaita Toast feedback and Undo toast banner helpers."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw  # noqa: E402


def show_info_toast(
    overlay: Adw.ToastOverlay,
    message: str,
    *,
    timeout: int = 3,
) -> Adw.Toast:
    """Display a non-blocking informational toast banner."""
    toast = Adw.Toast.new(message)
    toast.set_timeout(timeout)
    overlay.add_toast(toast)
    return toast


def show_undo_toast(
    overlay: Adw.ToastOverlay,
    message: str,
    on_undo: Callable[[], None],
    *,
    timeout: int = 5,
) -> Adw.Toast:
    """Display a toast banner with an immediate 'Undo' action button (UC-06 2a)."""
    toast = Adw.Toast.new(message)
    toast.set_button_label("Undo")
    toast.set_timeout(timeout)

    def _on_clicked(_t: Adw.Toast) -> None:
        on_undo()

    toast.connect("button-clicked", _on_clicked)
    overlay.add_toast(toast)
    return toast
