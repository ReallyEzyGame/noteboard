# Noteboard (v1.0) — Local Desktop Notes & Tasks App

**Noteboard** is a strictly offline, single-window personal notes and tasks desktop application for **Fedora Linux Workstation**, built with **Python 3**, **GTK4 + libadwaita**, and **SQLite 3** (`STRICT` BCNF schema in WAL mode).

---

## 1. Features Included in v1.0

- **Single Native Window (`Tasks`, `Notes`, `Trash`)** following GNOME / Fedora Human Interface Guidelines (automatic system Light & Dark theme support).
- **Structured Notes:** Required title, optional due date (ISO `YYYY-MM-DD` input + calendar popover picker), shared case-insensitive tags, and multiline plain-text body.
- **Structured Tasks & Recurrence:**
  - Status workflow: `To-Do` → `Doing` → `Done` (plus reopening back to `To-Do` / `Doing`).
  - At-a-glance priority badges: `Low`, `Medium`, `High`.
  - Optional recurrence rules (`Daily`, `Weekly`, `Monthly`, `Yearly`, custom `Every N` interval, optional `End Date`) with deterministic month-end and leap-year date clamping.
  - **Automatic Next Occurrence:** Marking a recurring task `Done` preserves the completed task in history and atomically spawns the next `To-Do` occurrence.
  - **Right-Click Context Menu:** Right-click any task row (or click `⋮`) to **Create New Note** automatically linked to that task, link an existing note, change status, or move to Trash.
- **Bidirectional Linking:** Link any active note to one or more active tasks (and vice versa), click any linked item to jump directly to it across views, or unlink in one click without deleting either item.
- **Shared Tagging, Filtering & Sorting:** Case-insensitive keyword filtering across title and body, tag filter, due-date filters (`Overdue`, `Due Today`, `Upcoming`, `Has Due Date`, `No Due Date`, `Exact Date`), task status/priority filters, and priority/due-date sorting.
- **Safe Soft-Delete & Trash Recovery:** Deleting moves items to **Trash** (with an immediate **Undo** toast banner) while preserving underlying links for recovery; **Delete Permanently** and **Empty Trash** require explicit confirmation.

---

## 2. Prerequisites (Fedora Linux)

Noteboard uses system GTK4, libadwaita, PyGObject, and Python's built-in `sqlite3` module—no third-party PyPI runtime packages or network access are required.

On Fedora Workstation, ensure the standard desktop bindings are installed:

```bash
sudo dnf install python3 python3-gobject gtk4 libadwaita sqlite
```

You can verify that Python sees GTK4 and libadwaita with:

```bash
python3 -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1'); from gi.repository import Gtk, Adw; print('GTK4 & libadwaita ready!')"
```

---

## 3. How to Run Noteboard Locally

From the project root directory (`/path/to/noteboard`):

### Option A: Run Directly from Source (Zero Install)

```bash
PYTHONPATH=src python3 -m noteboard
```

*(You can also run `python3 src/noteboard/main.py` directly.)*

### Option B: Run Inside the Local Virtual Environment (`.venv`)

Because PyGObject (`gi`) links against Fedora's native GTK4/libadwaita system libraries, create (or update) `.venv` with `--system-site-packages`, then install `noteboard` in editable mode:

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --no-build-isolation --no-deps -e .

# Launch the desktop app:
noteboard
```

### Option C: Run with a Temporary / Demo Database File

To test or explore the app without touching your personal database, override `NOTEBOARD_DB_PATH`:

```bash
NOTEBOARD_DB_PATH=/tmp/noteboard_demo.db PYTHONPATH=src python3 -m noteboard
```

---

## 4. Keyboard Shortcuts & Daily Usage Tips

| Shortcut / Gesture | Action |
| --- | --- |
| `Ctrl+1` | Switch to **Tasks** view |
| `Ctrl+2` | Switch to **Notes** view |
| `Ctrl+3` | Switch to **Trash** view |
| `Ctrl+N` | Start a new Task (or new Note when in Notes view) |
| `Ctrl+Q` | Quit Noteboard cleanly |
| **Right-click** a Task row (or click `⋮`) | Open task follow-up menu (**Create New Note**, **Link Existing Note...**, status transitions, **Move to Trash**) |

---

## 5. Local Database Location & Backup

By default, Noteboard follows the XDG Base Directory specification and stores all data in a single SQLite database inside your private home directory (`0700` directory permissions, `0600` database file permissions):

```text
~/.local/share/org.example.Noteboard/app.db
```

*(If `XDG_DATA_HOME` is set in your environment, Noteboard uses `$XDG_DATA_HOME/org.example.Noteboard/app.db`.)*

### Environment Variable Overrides

| Variable | Purpose |
| --- | --- |
| `XDG_DATA_HOME` | Base XDG user data directory (defaults to `~/.local/share`) |
| `NOTEBOARD_DB_PATH` | Explicit path to the SQLite `.db` file (overrides `XDG_DATA_HOME`) |
| `NOTEBOARD_MIGRATIONS_DIR` | Custom path to SQL migration scripts (defaults to `data/migrations/`) |

### Backing Up Your Data

1. Close the Noteboard window (or use SQLite's online backup command).
2. Copy the database file to your backup destination:

```bash
sqlite3 ~/.local/share/org.example.Noteboard/app.db ".backup '$HOME/noteboard-backup.db'"
```

---

## 6. Running the Automated Test Suite

The test suite covers SQLite migrations and BCNF constraints, pure calendar recurrence edge cases (short months, leap years, end-date cutoffs), service workflows, architecture import boundaries, 1,000+ item query latency (`< 100 ms`), and offscreen GTK4/libadwaita UI verification (via `gtk4-broadwayd` when available).

Run all tests using Python's standard library `unittest` runner (no extra packages needed):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

*(If you have `pytest` installed, `pytest -v` also works out of the box.)*

---

## 7. Optional Local Desktop Installation (Meson)

If `meson` and `ninja-build` are installed (`sudo dnf install meson ninja-build`), you can install the `noteboard` launcher and GNOME `.desktop` entry into `~/.local`:

```bash
meson setup builddir --prefix="$HOME/.local"
meson compile -C builddir
meson install -C builddir
```

After installing, **Noteboard** appears in the GNOME Activities / App Grid and can be launched from any terminal as `~/.local/bin/noteboard`.

---

## 8. Architecture & Design Documentation

All design specifications implemented by this codebase live under `docs/`:

- Requirements Specification: `docs/requirements/reqs_spec.md`
- BCNF SQLite Database Design: `docs/design/database/db_design.md`
- System Models (External, Interactive, Structural, Behavioral): `docs/design/system/system_models.md`
- Hybrid Feature-First Modular Architecture & C4 Design: `docs/design/system/architect_and_imple_design.md`
