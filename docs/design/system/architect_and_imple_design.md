# Architecture & Implementation Design (v1.0) — Personal Notes & Tasks App

- **Document Status:** Draft v1.0
- **Date:** 2026-12-31
- **Application Name:** `[App Name]` (placeholder package name: `notetask`)
- **Language & Stack:** Python 3, GTK4 + libadwaita, SQLite 3 (`sqlite3` stdlib)
- **Target Platform:** Fedora Linux Workstation (RPM / Flatpak / Meson compatible)

## 1. Architecture Design (Selecting the Best-Fit Style)

### 1.1 Candidate Architectural Patterns Evaluated

| Pattern | Fit with v1 Requirements | Trade-offs for This Project |
| --- | --- | --- |
| **Pure Horizontal Layered (UI / Service / DAO)** | Moderate | Splits every feature across three distant folders; editing a single feature (e.g., recurring tasks) forces jumping across global layers and makes future Rust extraction harder to isolate. |
| **Strict Hexagonal / Clean Architecture (Ports & Adapters)** | Low–Moderate | High boilerplate (excessive DTOs, abstract ports, and mappers) for a single-developer, local-only Python desktop app with 8 SQLite tables. |
| **Modular Monolith — Hybrid Feature-First (Vertical Slice) with Thin Internal Layers** | **Best Fit** | Keeps UI, state, business logic, and SQLite queries localized per feature (`features/<name>/`), shares cross-cutting infrastructure (`shared/`) and Linux integration (`platform/`), minimizes boilerplate, and exposes clean pure-Python seams for selective future Rust extraction. |

### 1.2 Selected Architecture: Hybrid Feature-First Modular Monolith

We select a **Hybrid Feature-First (Vertical Slice) Modular Monolith** with **thin 3-layer internals** inside each feature (`view` → `service` → `repository`) plus two explicit horizontal foundations (`shared/` and `platform/`).

#### Why This Architecture Fits Our Requirements Best
1. **Matches Feature Scope Directly:** Every major requirement maps 1-to-1 to a cohesive feature slice (`notes`, `tasks`, `tags`, `links`, `trash`), eliminating cross-folder sprawl for a solo Python developer.
2. **Satisfies Product & Organizational NFRs:** Single-process local execution guarantees `< 2 s` cold startup and `< 100 ms` interactions on up to 10,000 items without IPC or background-daemon overhead.
3. **Protects Referential Integrity Across Features:** While each feature owns its own queries, all repositories share a single `DatabaseManager` transaction context in `shared/db/`, allowing atomic cross-feature writes (such as right-clicking a task to create a linked note, or completing a recurring task to spawn the next occurrence and copy its tags).
4. **Clean Future Rust Extraction Seam:** Pure domain logic (such as `features/tasks/recurrence.py` or future search indexing) has zero GTK4 or SQLite imports, so if profiling ever reveals a hot loop in v2+, that single module can be replaced by a Rust extension (`PyO3`/`maturin`) without touching UI or storage code.
5. **Isolates Fedora/Linux Platform Concerns:** `platform/` encapsulates XDG directory resolution today and acts as the single integration point if D-Bus, XDG portals, or desktop notifications are added in later versions.

## 2. Implementation Design — Layer 1: System-Level Design (C4 Model)

The system-level design uses **C4-PlantUML** across three zoom levels: **Level 1 (System Context)**, **Level 2 (Container)**, and **Level 3 (Component)** to show how components interact internally and with external systems.

### 2.1 C4 Level 1 — System Context Diagram

```plantuml
@startuml C4_Context
!include https://raw.githubusercontent.com/plantuml-stdlib/C4-PlantUML/master/C4_Context.puml

LAYOUT_WITH_LEGEND()
title System Context Diagram — Personal Notes & Tasks App (v1.0)

Person(user, "Local User", "Single Fedora desktop owner managing everyday notes and tasks.")

System(app, "Personal Notes & Tasks App", "Offline Python + GTK4/libadwaita desktop app for structured notes, recurring tasks, bidirectional linking, and Trash recovery.")

System_Ext(gnome, "Fedora OS / GNOME Desktop", "Wayland display server, GTK4/libadwaita theming, window management, and input events.")
System_Ext(xdg_fs, "XDG Filesystem", "Local user directory (XDG_DATA_HOME) with OS-enforced per-user file permissions.")
System_Ext(clock, "OS System Clock", "Provides UTC timestamps and local calendar dates.")

Rel(user, app, "Creates, edits, links, filters, and restores notes & tasks", "GTK4 GUI / Mouse & Keyboard")
Rel(app, gnome, "Renders native window, dialogs, and context menus", "GTK4 / libadwaita")
Rel(app, xdg_fs, "Resolves data path and persists local SQLite file", "POSIX File I/O")
Rel(app, clock, "Reads UTC timestamps and local today date", "Python datetime / OS API")
@enduml
```

### 2.2 C4 Level 2 — Container Diagram

```plantuml
@startuml C4_Container
!include https://raw.githubusercontent.com/plantuml-stdlib/C4-PlantUML/master/C4_Container.puml

LAYOUT_WITH_LEGEND()
title Container Diagram — Personal Notes & Tasks App (v1.0)

Person(user, "Local User", "Single desktop owner.")

System_Boundary(app_boundary, "Personal Notes & Tasks App (Single Local Process)") {
    Container(desktop_app, "Python Desktop Application", "Python 3, PyGObject (GTK4 + libadwaita)", "Hosts the main window shell, feature modules (notes, tasks, tags, links, trash), pure domain logic, and platform/DB layers.")
    ContainerDb(sqlite_db, "Local SQLite Database", "SQLite 3 (WAL mode, STRICT tables)", "Stores BCNF tables: note, task, recurrence_rule, tag, note_tag, task_tag, note_task_link, schema_migration.")
}

System_Ext(gnome, "Fedora OS / GNOME Desktop", "Windowing, theming, and input.")
System_Ext(xdg_fs, "XDG Filesystem", "XDG_DATA_HOME directory.")
System_Ext(clock, "OS System Clock", "UTC time and local calendar date.")

Rel(user, desktop_app, "Interacts with Notes, Tasks, and Trash views", "GTK4 UI")
Rel(desktop_app, gnome, "Draws native widgets & menus", "GTK4 / libadwaita")
Rel(desktop_app, xdg_fs, "Resolves DB directory under XDG_DATA_HOME", "GLib / pathlib")
Rel(desktop_app, clock, "Gets current UTC time & local date", "datetime")
Rel(desktop_app, sqlite_db, "Reads/writes via parameterized SQL & transactions", "Python sqlite3 (PRAGMA foreign_keys=ON)")
@enduml
```

### 2.3 C4 Level 3 — Component Diagram (Internal & External Interactions)

```plantuml
@startuml C4_Component
!include https://raw.githubusercontent.com/plantuml-stdlib/C4-PlantUML/master/C4_Component.puml

LAYOUT_WITH_LEGEND()
title Component Diagram — Python Desktop Application Internals (v1.0)

Person(user, "Local User", "Desktop owner.")

Container_Boundary(desktop_app, "Python Desktop Application") {
    Component(app_shell, "App Shell & Router", "GTK4 / Adw.ApplicationWindow", "Hosts top-level navigation (Notes, Tasks, Trash) and cross-view jump routing.")

    Component(notes_slice, "Notes Feature Slice", "features/notes/", "NotesView, NoteService, NoteRepository; structured note CRUD and keyword/tag filtering.")
    Component(tasks_slice, "Tasks Feature Slice", "features/tasks/", "TasksView (with right-click menu), TaskService, RecurrenceEngine, TaskRepository.")
    Component(links_slice, "Links Feature Slice", "features/links/", "LinkPickerDialog, LinkService, LinkRepository; bidirectional linking and quick 'Create New Note' from a task.")
    Component(tags_slice, "Tags Feature Slice", "features/tags/", "TagEditorWidget, TagService, TagRepository; shared case-insensitive tag taxonomy.")
    Component(trash_slice, "Trash Feature Slice", "features/trash/", "TrashView (with confirmation dialog), TrashService; soft-delete, restore, and confirmed permanent delete.")

    Component(shared_db, "Database & Migrations", "shared/db/", "DatabaseManager (WAL, FK PRAGMA, transactions) and sequential SQL MigrationRunner.")
    Component(shared_ui, "Shared UI & Models", "shared/ui/, shared/models/", "Common Adwaita dialogs, toast undo helper, and lightweight domain dataclasses/enums.")
    Component(platform_mod, "Platform Integration", "platform/", "XDGPaths (XDG_DATA_HOME resolution) and SystemClock wrapper.")
}

ContainerDb(sqlite_db, "Local SQLite Database", "SQLite 3", "BCNF schema in XDG_DATA_HOME/app.db.")
System_Ext(xdg_fs, "XDG Filesystem", "Local user storage.")
System_Ext(clock, "OS System Clock", "System time.")

Rel(user, app_shell, "Navigates views & triggers actions")
Rel(app_shell, notes_slice, "Displays & routes to Note")
Rel(app_shell, tasks_slice, "Displays & routes to Task")
Rel(app_shell, trash_slice, "Displays Trash view")

Rel(notes_slice, links_slice, "Displays/edits linked tasks & jumps")
Rel(tasks_slice, links_slice, "Displays/edits linked notes & right-click 'Create New Note'")
Rel(notes_slice, tags_slice, "Assigns & filters shared tags")
Rel(tasks_slice, tags_slice, "Assigns & filters shared tags")
Rel(notes_slice, trash_slice, "Triggers soft-delete")
Rel(tasks_slice, trash_slice, "Triggers soft-delete")

Rel(notes_slice, shared_db, "Executes note queries")
Rel(tasks_slice, shared_db, "Executes task & recurrence transactions")
Rel(links_slice, shared_db, "Executes link transactions")
Rel(tags_slice, shared_db, "Executes tag queries")
Rel(trash_slice, shared_db, "Updates deleted_at / cascades permanent delete")

Rel(notes_slice, shared_ui, "Uses shared widgets & models")
Rel(tasks_slice, shared_ui, "Uses shared widgets & models")
Rel(trash_slice, shared_ui, "Uses confirmation dialog & undo toast")

Rel(shared_db, platform_mod, "Gets DB file path")
Rel(tasks_slice, platform_mod, "Reads UTC time & local date")
Rel(trash_slice, platform_mod, "Reads UTC timestamp for deleted_at")

Rel(shared_db, sqlite_db, "SQL reads/writes", "sqlite3")
Rel(platform_mod, xdg_fs, "Ensures app data directory")
Rel(platform_mod, clock, "Reads system clock")
@enduml
```

### 2.4 Key Component Interaction Contracts

| Interaction Path | Contract & Transactional Guarantee |
| --- | --- |
| `TasksView` → `TaskService` → `RecurrenceEngine` → `TaskRepository` | `TaskService.complete_task()` wraps marking the current task `done` (`completed_at` set), inserting the new `todo` occurrence (`parent_task_id` + `recurrence_rule_id`), and copying its `task_tag` rows inside **one `DatabaseManager.transaction()`**. |
| `TasksView` (right-click) → `LinkService` → `NoteRepository` + `LinkRepository` | `LinkService.create_linked_note_for_task()` creates the `note` row and its `note_task_link` row atomically, then signals `AppShell` to route to `NotesView` with the new note open. |
| `NotesView` / `TasksView` → `TrashService` → `DatabaseManager` | Soft-delete updates only `deleted_at` (preserving `note_task_link` and `*_tag` rows). Permanent delete runs only after `TrashView` confirmation and relies on SQLite `ON DELETE CASCADE`. |

## 3. Implementation Design — Layer 2: Package-Level Design

### 3.1 Python Package & Repository Structure

```text
notetask/
├── meson.build                          # Fedora / Flatpak / RPM build entry point
├── pyproject.toml                       # Python tooling, pytest, ruff, mypy config
├── data/
│   ├── org.example.NoteTask.desktop.in  # GNOME desktop entry
│   └── migrations/
│       └── 0001_initial_schema.sql      # BCNF SQLite DDL
├── src/
│   └── notetask/
│       ├── __init__.py
│       ├── main.py                      # Application entry point & DI wiring
│       ├── app/
│       │   ├── __init__.py
│       │   ├── application.py           # Adw.Application subclass
│       │   └── main_window.py           # Adw.ApplicationWindow + ViewStack router
│       ├── features/
│       │   ├── notes/
│       │   │   ├── __init__.py
│       │   │   ├── model.py             # Note dataclass
│       │   │   ├── repository.py        # Note SQLite CRUD & keyword filtering
│       │   │   ├── service.py           # Note validation & orchestration
│       │   │   └── view.py              # GTK4/Adwaita Notes list & editor
│       │   ├── tasks/
│       │   │   ├── __init__.py
│       │   │   ├── model.py             # Task, RecurrenceRule, enums (Status/Priority/Frequency)
│       │   │   ├── recurrence.py        # Pure Python date math (future Rust extraction seam)
│       │   │   ├── repository.py        # Task + recurrence_rule SQLite CRUD & filtering
│       │   │   ├── service.py           # Task workflow & recurring occurrence spawning
│       │   │   └── view.py              # GTK4/Adwaita Tasks list, editor & right-click menu
│       │   ├── tags/
│       │   │   ├── __init__.py
│       │   │   ├── model.py             # Tag dataclass
│       │   │   ├── repository.py        # tag, note_tag, task_tag queries
│       │   │   ├── service.py           # Tag normalization & assignment
│       │   │   └── widget.py            # Reusable GTK4 tag chip & filter widget
│       │   ├── links/
│       │   │   ├── __init__.py
│       │   │   ├── model.py             # NoteTaskLink dataclass
│       │   │   ├── repository.py        # note_task_link bidirectional queries
│       │   │   ├── service.py           # Link/unlink & create_linked_note_for_task()
│       │   │   └── dialog.py            # Link picker dialog & linked-items list widget
│       │   └── trash/
│       │       ├── __init__.py
│       │       ├── model.py             # TrashedItem summary projection
│       │       ├── service.py           # Soft-delete, restore, permanent delete
│       │       └── view.py              # Trash list + irreversible delete confirmation dialog
│       ├── platform/
│       │   ├── __init__.py
│       │   ├── xdg.py                   # XDG_DATA_HOME path resolution
│       │   └── clock.py                 # SystemClock protocol & UTC/local implementation
│       └── shared/
│           ├── __init__.py
│           ├── db/
│           │   ├── __init__.py
│           │   ├── connection.py        # DatabaseManager (PRAGMAs, transaction context)
│           │   └── migrations.py        # Sequential .sql MigrationRunner
│           └── ui/
│               ├── __init__.py
│               ├── dialogs.py           # Reusable Adw.AlertDialog helpers
│               └── toasts.py            # Adw.Toast undo banner helper
└── tests/
    ├── unit/
    │   ├── test_recurrence.py           # Month-end, leap year, interval edge cases
    │   └── test_services.py             # Service logic with in-memory SQLite + fake clock
    └── integration/
        ├── test_migrations.py           # Applies 0001_initial_schema.sql & checks constraints
        └── test_repositories.py         # Soft-delete, restore, cascades, keyword filters
```

### 3.2 Package Dependency Rules (Preventing Circular Imports)

To keep the feature-first monolith clean and maintainable in Python, imports follow a strict acyclic hierarchy:

| Package | May Import From | Must NOT Import From |
| --- | --- | --- |
| `platform/` | Python stdlib (`pathlib`, `datetime`, `os`), `GLib` | `features/`, `shared/`, `app/` |
| `shared/db/` | Python stdlib (`sqlite3`), `platform/xdg.py` | `features/`, `app/`, GTK4 widgets |
| `shared/ui/` | GTK4 / libadwaita (`gi.repository.Gtk`, `Adw`) | `features/`, `shared/db/` |
| `features/tags/` | `shared/db/`, `shared/ui/`, `platform/` | `features/notes/`, `features/tasks/`, `features/links/`, `features/trash/` |
| `features/notes/` & `features/tasks/` | `shared/`, `platform/`, `features/tags/` (and `features/links/` UI/service interfaces via constructor injection) | Each other's `repository.py` or `view.py` directly |
| `features/links/` | `shared/`, `platform/`, `features/notes/model.py`, `features/tasks/model.py`, `features/notes/repository.py` | `app/` |
| `features/trash/` | `shared/`, `platform/`, `features/notes/repository.py`, `features/tasks/repository.py` | `app/` |
| `app/` & `main.py` | All `features/`, `shared/`, `platform/` (composition root) | — |

### 3.3 Internal Layering & Dependency Injection Strategy

- **Composition Root (`main.py`):** Instantiates `XDGPaths`, `SystemClock`, `DatabaseManager`, runs `MigrationRunner.apply_pending()`, constructs all repositories and services once, and injects them into `MainWindow` and its feature views.
- **No Global Singleton DB Connections:** Every repository accepts `db: DatabaseManager` in `__init__`, making unit and integration tests trivial using `sqlite3.connect(":memory:")` and a deterministic fake `SystemClock`.
- **Clean Rust Extraction Boundary:** `features/tasks/recurrence.py` exposes pure typed functions (`compute_next_due_date(base_date: date, rule: RecurrenceRule) -> date | None`) with zero UI or SQLite imports. If profiling ever demands native speed in a future release, only that module's implementation changes behind the exact same Python signature.
