"""Shared GTK4 / libadwaita UI helpers, theme-aware styling, dialogs, and toast banners."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gdk, Gtk  # noqa: E402

_CSS_INSTALLED = False

_APP_CSS = """
.badge-pill {
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.78em;
    font-weight: 600;
}

.priority-high {
    background-color: alpha(@error_bg_color, 0.20);
    color: @error_color;
}

.priority-medium {
    background-color: alpha(@warning_bg_color, 0.22);
    color: @warning_color;
}

.priority-low {
    background-color: alpha(@accent_bg_color, 0.16);
    color: @accent_color;
}

.status-todo {
    background-color: alpha(currentColor, 0.10);
}

.status-doing {
    background-color: alpha(@accent_bg_color, 0.20);
    color: @accent_color;
}

.status-done {
    background-color: alpha(@success_bg_color, 0.20);
    color: @success_color;
}

.due-overdue {
    background-color: alpha(@error_bg_color, 0.22);
    color: @error_color;
}

.due-today {
    background-color: alpha(@warning_bg_color, 0.24);
    color: @warning_color;
}

.due-normal {
    background-color: alpha(currentColor, 0.08);
}

.recurrence-badge {
    background-color: alpha(@accent_bg_color, 0.13);
    color: @accent_color;
}

.tag-chip {
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.78em;
    background-color: alpha(currentColor, 0.09);
}

.task-title-done {
    text-decoration: line-through;
    opacity: 0.65;
}

.plain-editor-frame {
    border-radius: 8px;
    border: 1px solid alpha(currentColor, 0.16);
}

.validation-banner {
    padding: 8px 12px;
    border-radius: 8px;
    background-color: alpha(@error_bg_color, 0.18);
    color: @error_color;
    font-weight: 600;
}
"""


def install_app_css() -> None:
    """Register theme-adaptive CSS classes on the default Gdk display once."""
    global _CSS_INSTALLED
    if _CSS_INSTALLED:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_APP_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _CSS_INSTALLED = True
