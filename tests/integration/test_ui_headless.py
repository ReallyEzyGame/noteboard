"""Offscreen GTK4 + libadwaita UI integration test using gtk4-broadwayd."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


class TestGTK4UIHeadless(unittest.TestCase):
    """Exercises MainWindow, NotesView, TasksView, and TrashView in an offscreen display."""

    def test_full_gtk4_window_and_views_workflow_offscreen(self) -> None:
        broadwayd = shutil.which("gtk4-broadwayd")
        if broadwayd is None:
            self.skipTest("gtk4-broadwayd is not installed")

        # Run inside an isolated subprocess attached to an ephemeral broadway display
        # so the parent test runner process never touches the user's real Wayland session.
        display_num = ":47"
        port = 18947
        daemon = subprocess.Popen(
            [broadwayd, "--port", str(port), display_num],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.25)
            if daemon.poll() is not None:
                self.skipTest("gtk4-broadwayd could not bind local port in this environment")

            with tempfile.TemporaryDirectory() as tmpdir:
                db_path = Path(tmpdir) / "ui_test.db"
                driver_code = f"""
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib

Adw.init()

from noteboard.app.application import NoteboardApplication
from noteboard.main import build_container

container = build_container(db_path={str(db_path)!r})
app = NoteboardApplication(
    container_factory=lambda: container,
    application_id="org.example.NoteboardUITest",
)

def drive_ui():
    win = app.main_window
    assert win is not None, "MainWindow was not created"
    assert win.view_stack.get_visible_child_name() == "tasks"

    # 1. Validation check in NotesView (empty title rejected & highlighted)
    win.view_stack.set_visible_child_name("notes")
    nv = win.notes_view
    nv.start_new_note()
    nv._title_entry.set_text("   ")
    nv._on_save_clicked(nv._save_btn)
    assert nv._title_entry.has_css_class("error"), "Expected error class on blank note title"

    # 2. Save valid Note via UI form
    nv._title_entry.set_text("Annual Motorcycle Maintenance")
    nv._due_widget.entry.set_text("2027-01-10")
    nv._tag_editor._entry.set_text("vehicle, errands")
    nv._body_buffer.set_text("Garage phone: 555-0199")
    nv._on_save_clicked(nv._save_btn)
    notes = container.note_service.search_notes()
    assert len(notes) == 1 and notes[0].title == "Annual Motorcycle Maintenance"
    note_id = notes[0].note_id

    # 3. Invalid calendar date check in TasksView (UC-02 2b)
    win.view_stack.set_visible_child_name("tasks")
    tv = win.tasks_view
    tv.start_new_task()
    tv._title_entry.set_text("Pay monthly electricity bill")
    tv._due_widget.entry.set_text("2026-02-31")
    tv._on_save_clicked(tv._save_btn)
    assert tv._due_widget.entry.has_css_class("error"), "Expected error class on invalid date"

    # 4. Save valid recurring Task via UI form
    tv._due_widget.entry.set_text("2027-01-05")
    tv._editor_priority_dd.set_selected(2)  # High
    tv._recurrence_freq_dd.set_selected(3)  # Monthly
    tv._interval_spin.set_value(1)
    tv._tag_editor._entry.set_text("bills")
    tv._on_save_clicked(tv._save_btn)
    tasks = container.task_service.search_tasks()
    assert len(tasks) == 1 and tasks[0].is_recurring()
    task_id = tasks[0].task_id

    # 5. Link Note <-> Task and navigate across views (FR-11..13)
    container.link_service.link_note_and_task(note_id, task_id)
    win.refresh_all_views()
    win.switch_to_note(note_id)
    assert win.view_stack.get_visible_child_name() == "notes"
    win.switch_to_task(task_id)
    assert win.view_stack.get_visible_child_name() == "tasks"

    # 6. Right-click follow-up action: Create New Note from Task (FR-10)
    created_note_id = tv.create_linked_note_from_task(task_id)
    assert created_note_id is not None
    assert win.view_stack.get_visible_child_name() == "notes"

    # 7. Complete recurring task -> spawns next occurrence (FR-09)
    win.switch_to_task(task_id)
    tv._on_mark_done_button_clicked(tv._complete_btn)
    all_tasks = container.task_service.search_tasks()
    assert len(all_tasks) == 2

    # 8. Soft-delete note, check Trash badge, restore from TrashView, then permanent delete
    nv.open_note(created_note_id)
    nv._on_trash_clicked(nv._trash_btn)
    assert len(container.trash_service.list_trashed_items()) == 1

    win.switch_to_trash()
    trv = win.trash_view
    first_row = trv._listbox.get_row_at_index(0)
    assert first_row is not None
    trv._listbox.select_row(first_row)
    trv._on_restore_clicked(trv._restore_btn)
    assert len(container.trash_service.list_trashed_items()) == 0

    # Soft-delete again and verify confirmation dialog creation before permanent delete
    container.trash_service.soft_delete_note(created_note_id)
    win.refresh_all_views()
    dlg = trv.confirm_permanent_delete("note", created_note_id, title="Linked note")
    assert dlg is not None
    # Item is NOT deleted until user confirms
    assert len(container.trash_service.list_trashed_items()) == 1
    dlg.close()

    win.close()
    app.quit()
    return GLib.SOURCE_REMOVE

app.connect("activate", lambda _a: GLib.idle_add(drive_ui))
rc = app.run([])
assert rc == 0, f"App exited with {{rc}}"
print("HEADLESS_UI_OK")
"""
                env = dict(os.environ)
                env["GDK_BACKEND"] = "broadway"
                env["BROADWAY_DISPLAY"] = display_num
                env["GTK_A11Y"] = "none"
                src_dir = str(Path(__file__).resolve().parents[2] / "src")
                env["PYTHONPATH"] = src_dir

                proc = subprocess.run(
                    [sys.executable, "-c", driver_code],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"Headless GTK4 test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )
                self.assertIn("HEADLESS_UI_OK", proc.stdout)
        finally:
            daemon.terminate()
            try:
                daemon.wait(timeout=3)
            except subprocess.TimeoutExpired:
                daemon.kill()


if __name__ == "__main__":
    unittest.main()
