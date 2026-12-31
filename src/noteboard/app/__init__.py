"""Application shell and GTK4/libadwaita top-level window coordination."""

from noteboard.app.application import AppContainer, NoteboardApplication
from noteboard.app.main_window import MainWindow

__all__ = ["AppContainer", "MainWindow", "NoteboardApplication"]
