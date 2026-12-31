# System Modeling Document — 4 Design Perspectives (v1.0)

- **Document Status:** Draft v1.0
- **Date:** 2026-12-31
- **Application Name:** Noteboard
- **Implementation Language:** Python 3 (GTK4 + libadwaita, SQLite 3)
- **Modeling Framework:** Four System Modeling Perspectives (External, Interactive, Structural, Behavioral)

## 1. External Context Perspective

The external perspective defines the system's operational environment, its relationships with external systems, the exact system boundary, and the social/organizational forces shaping design decisions.

### 1.1 Context Model (Relationship with Other Systems)

```mermaid
flowchart LR
    User["User (Local Desktop Owner)"]
    App["Personal Notes & Tasks App\n(System Under Design)"]
    GNOME["Fedora OS / GNOME Desktop\n(Wayland, GTK4, libadwaita)"]
    XDG["XDG Base Directory &\nLocal Filesystem"]
    SQLite["SQLite 3 Engine\n(Local DB File)"]
    Clock["OS System Clock &\nLocal Timezone"]
    Backup["External OS Backup /\nPackaging Tools (RPM, Flatpak)"]


    User <-->|"UI input / views"| App
    App <-->|"Windowing, theme, input"| GNOME
    App <-->|"Resolve XDG_DATA_HOME"| XDG
    App <-->|"SQL reads / atomic writes"| SQLite
    SQLite <-->|"File I/O & OS permissions"| XDG
    Clock -->|"UTC timestamps & local date"| App
    Backup -.->|"Reads DB file / packages app"| XDG
```

### 1.2 System Boundary & Impact on the Project

| Boundary Classification | Element / Capability | How This Boundary Affects the Project |
| --- | --- | --- |
| **Inside System Boundary** | Main GTK4/libadwaita window (`Notes`, `Tasks`, `Trash` views), structured editors, `Low / Medium / High` priority, recurrence engine, bidirectional linking, basic keyword filtering, soft-delete/restore, SQLite repository & migration runner | Fully owned by our Python codebase; all core business rules (such as spawning a new recurring task occurrence and preserving links on soft-delete) are testable offline without external dependencies. |
| **External — Interfacing (Trusted OS Dependencies)** | Fedora GNOME/Wayland display stack, `XDG_DATA_HOME` filesystem, SQLite 3 library, OS system clock & permissions | Reduces custom code: theming (light/dark), accessibility, atomic WAL durability, and file-level access control are delegated to proven Fedora/SQLite components. Requires strict adherence to XDG paths and per-connection `PRAGMA foreign_keys = ON`. |
| **Outside System Boundary (Explicitly Excluded in v1.0)** | Background notification daemon, system tray, global shortcuts, CLI companion, rich-text/Markdown rendering, FTS5 ranking engine, cloud sync/accounts, Rust native workers | Eliminates background process lifecycle management, D-Bus autostart complexity, sync conflict resolution, and cross-language build tooling—keeping v1.0 focused, reliable, and deliverable by a single Python developer. |

### 1.3 Social & Organizational Elements Affecting the Project

- **Single-User, Single-Developer Governance:** Because the author is also the sole user, requirements feedback is immediate and there is no multi-team coordination overhead. However, without formal milestones and a strict boundary, solo projects face a high risk of **scope creep** (e.g., adding rich text or premature Rust optimization before v1 works).
- **Everyday Life Domain (Non-Programming Scope):** The app tracks personal errands, bills, study, and household tasks—not just developer workflows. This directly drives the preference for plain structured fields, immediate visual `Low / Medium / High` priorities, and forgiving soft-delete/Trash recovery rather than complex CLI-only or rigid developer issue-tracker conventions.
- **Fedora / GNOME Desktop Culture:** Fedora Workstation users expect apps to follow GNOME Human Interface Guidelines (libadwaita styling, clean header bars, light/dark theme integration), respect XDG directories, and package cleanly via Meson, Flatpak, or RPM.
- **Privacy & Local Ownership Norms:** Zero telemetry, zero cloud accounts, and a single self-contained SQLite database align with personal data sovereignty and allow simple local file backups.
- **Skillset Constraint (Python-Only for v1.0):** Keeping v1.0 strictly in Python leverages the developer's strongest language while modularizing pure domain logic (like recurrence calculation) so future optimization remains optional rather than a blocker.

## 2. Interactive Context Perspective

The interactive perspective models how external actors communicate with the system across its boundary.

### 2.1 System Boundary, Actors & Core Interaction Use Cases

- **System Boundary:** The desktop application process (`MainWindow` → Feature Services → Repositories → `DatabaseManager`), bounded externally by the GUI event loop on one side and OS/SQLite interfaces on the other.
- **Identified Actors:**
  - **Primary Human Actor:** `User` — interacts via mouse and keyboard with the **Notes**, **Tasks**, and **Trash** views.
  - **Secondary External System Actors:**
    - `Fedora OS / XDG Filesystem` — supplies `XDG_DATA_HOME` path and file storage.
    - `SQLite 3 Engine` — executes SQL statements, enforces `pk_`/`fk_`/`ck_`/`uq_` constraints, and guarantees ACID transactions.
    - `OS System Clock` — provides current UTC timestamps and local calendar dates.

| Interaction ID | Use Case | Actors Involved | Trigger | Outcome |
| --- | --- | --- | --- | --- |
| INT-01 | Launch & Initialize App | `User`, `Fedora OS`, `SQLite 3` | User opens app | XDG path resolved, DB opened with PRAGMAs, pending migrations applied, active views rendered |
| INT-02 | Complete Recurring Task | `User`, `System Clock`, `SQLite 3` | User sets recurring task status to `Done` | Completed task preserved (`completed_at` set); new `To-Do` occurrence inserted atomically with `parent_task_id` |
| INT-03 | Right-Click Task → Create Linked Note | `User`, `System Clock`, `SQLite 3` | User right-clicks task and chooses **Create New Note** | New `note` and `note_task_link` created in one transaction; UI navigates to the new note |
| INT-04 | Soft-Delete, Restore & Permanent Delete | `User`, `System Clock`, `SQLite 3` | User deletes item / restores / confirms permanent delete | Soft-delete preserves links; restore re-exposes item & links; permanent delete cascades links |

### 2.2 Sequence Diagrams

#### Sequence 1: Application Startup & Database Bootstrap (INT-01)

```mermaid
sequenceDiagram
    actor User
    participant MainWindow
    participant XDGPaths
    participant FedoraOS as "Fedora OS / XDG FS"
    participant DBManager as "DatabaseManager"
    participant SQLite as "SQLite 3 Engine"

    User->>MainWindow: Launch application
    MainWindow->>XDGPaths: get_database_path()
    XDGPaths->>FedoraOS: Read XDG_DATA_HOME & ensure app dir
    FedoraOS-->>XDGPaths: Path to app.db
    XDGPaths-->>MainWindow: db_path

    MainWindow->>DBManager: initialize(db_path)
    DBManager->>SQLite: connect(db_path)
    DBManager->>SQLite: PRAGMA foreign_keys = ON, journal_mode = WAL
    DBManager->>SQLite: Check schema_migration & apply pending SQL
    SQLite-->>DBManager: Schema up to date
    DBManager-->>MainWindow: Ready

    MainWindow->>SQLite: Query active notes & tasks (deleted_at IS NULL)
    SQLite-->>MainWindow: Active item lists
    MainWindow-->>User: Render main window (Notes / Tasks / Trash)
```

#### Sequence 2: Complete a Recurring Task — Default Spawn New Occurrence (INT-02)

```mermaid
sequenceDiagram
    actor User
    participant TasksView
    participant TaskService
    participant Clock as "OS System Clock"
    participant RecurrenceEngine
    participant TaskRepo as "TaskRepository"
    participant SQLite as "SQLite 3 Engine"

    User->>TasksView: Change task status to "Done"
    TasksView->>TaskService: complete_task(task_id)
    TaskService->>TaskRepo: get_by_id(task_id)
    TaskRepo->>SQLite: SELECT task + recurrence_rule
    SQLite-->>TaskRepo: Task + RecurrenceRule
    TaskRepo-->>TaskService: task, rule

    TaskService->>Clock: utc_now() & local_today()
    Clock-->>TaskService: now_utc, today

    alt Task has recurrence_rule
        TaskService->>RecurrenceEngine: compute_next_due_date(base_date, rule)
        RecurrenceEngine-->>TaskService: next_due_date
        TaskService->>TaskRepo: complete_and_spawn(task_id, now_utc, next_due_date)
        TaskRepo->>SQLite: BEGIN TRANSACTION
        TaskRepo->>SQLite: UPDATE task SET status='done', completed_at=now_utc
        TaskRepo->>SQLite: INSERT INTO task (status='todo', due_date=next_due_date, parent_task_id=task_id, recurrence_rule_id=rule_id)
        TaskRepo->>SQLite: Copy task_tag rows to new occurrence
        TaskRepo->>SQLite: COMMIT
        SQLite-->>TaskRepo: new_task_id
        TaskRepo-->>TaskService: completed_task, next_task
    else Non-recurring task
        TaskService->>TaskRepo: mark_done(task_id, now_utc)
        TaskRepo->>SQLite: UPDATE task SET status='done', completed_at=now_utc
        SQLite-->>TaskRepo: OK
        TaskRepo-->>TaskService: completed_task
    end

    TaskService-->>TasksView: Updated tasks
    TasksView-->>User: Show completed task + new upcoming occurrence
```

#### Sequence 3: Right-Click Task → Create New Linked Note (INT-03)

```mermaid
sequenceDiagram
    actor User
    participant TasksView
    participant LinkService
    participant Clock as "OS System Clock"
    participant NoteRepo as "NoteRepository"
    participant LinkRepo as "LinkRepository"
    participant SQLite as "SQLite 3 Engine"
    participant NotesView

    User->>TasksView: Right-click task → "Create New Note"
    TasksView->>LinkService: create_note_for_task(task_id, initial_title)
    LinkService->>Clock: utc_now()
    Clock-->>LinkService: now_utc

    LinkService->>SQLite: BEGIN TRANSACTION
    LinkService->>NoteRepo: insert(title, body="", created_at=now_utc)
    NoteRepo->>SQLite: INSERT INTO note
    SQLite-->>NoteRepo: new_note_id
    LinkService->>LinkRepo: link(new_note_id, task_id, created_at=now_utc)
    LinkRepo->>SQLite: INSERT INTO note_task_link
    LinkService->>SQLite: COMMIT
    SQLite-->>LinkService: OK

    LinkService-->>TasksView: new_note
    TasksView->>NotesView: Navigate to new_note
    NotesView-->>User: Open new note editor with task already linked
```

#### Sequence 4: Soft-Delete, Restore, and Permanent Delete (INT-04)

```mermaid
sequenceDiagram
    actor User
    participant ActiveView as "NotesView / TasksView"
    participant TrashView
    participant TrashService
    participant Clock as "OS System Clock"
    participant SQLite as "SQLite 3 Engine"

    User->>ActiveView: Delete item
    ActiveView->>TrashService: soft_delete(item_type, item_id)
    TrashService->>Clock: utc_now()
    Clock-->>TrashService: now_utc
    TrashService->>SQLite: UPDATE note/task SET deleted_at = now_utc
    SQLite-->>TrashService: OK (note_task_link rows preserved)
    TrashService-->>ActiveView: Item hidden from active view

    opt User restores item from Trash
        User->>TrashView: Select item → "Restore"
        TrashView->>TrashService: restore(item_type, item_id)
        TrashService->>SQLite: UPDATE note/task SET deleted_at = NULL
        SQLite-->>TrashService: OK (links automatically visible again)
        TrashService-->>TrashView: Item returned to active view
    end

    opt User permanently deletes item from Trash
        User->>TrashView: Select item → "Delete Permanently"
        TrashView-->>User: Show irreversible confirmation dialog
        User->>TrashView: Confirm permanent delete
        TrashView->>TrashService: permanent_delete(item_type, item_id)
        TrashService->>SQLite: DELETE FROM note/task (ON DELETE CASCADE cleans links & tags)
        SQLite-->>TrashService: OK
        TrashService-->>TrashView: Item permanently removed
    end
```

## 3. Structural Context Perspective (Static Class Diagram)

The structural perspective uses a static UML class diagram showing the domain entities, pure domain logic, repositories, feature services, platform utilities, and GTK4/libadwaita UI layer in our Python-only v1.0 design.

```mermaid
classDiagram
    direction TB

    %% --- Domain Enums ---
    class TaskStatus {
        <<enumeration>>
        TODO
        DOING
        DONE
    }

    class TaskPriority {
        <<enumeration>>
        LOW
        MEDIUM
        HIGH
    }

    class RecurrenceFrequency {
        <<enumeration>>
        DAILY
        WEEKLY
        MONTHLY
        YEARLY
    }

    %% --- Domain Entities ---
    class Note {
        +int note_id
        +str title
        +str body
        +date? due_date
        +datetime created_at
        +datetime updated_at
        +datetime? deleted_at
        +is_trashed() bool
    }

    class Task {
        +int task_id
        +str title
        +str body
        +TaskStatus status
        +TaskPriority priority
        +date? due_date
        +datetime? completed_at
        +int? recurrence_rule_id
        +int? parent_task_id
        +datetime created_at
        +datetime updated_at
        +datetime? deleted_at
        +is_trashed() bool
        +is_recurring() bool
    }

    class RecurrenceRule {
        +int recurrence_rule_id
        +RecurrenceFrequency frequency
        +int interval_value
        +date? end_date
        +datetime created_at
    }

    class Tag {
        +int tag_id
        +str name
        +datetime created_at
    }

    class NoteTaskLink {
        +int note_id
        +int task_id
        +datetime created_at
    }

    %% --- Pure Domain Logic ---
    class RecurrenceEngine {
        +compute_next_due_date(base_date: date, rule: RecurrenceRule) date?
        -clamp_day_of_month(year: int, month: int, day: int) date
    }

    %% --- Shared Infrastructure & Platform ---
    class XDGPaths {
        +get_data_dir(app_id: str) Path
        +get_database_path(app_id: str) Path
    }

    class SystemClock {
        +utc_now() datetime
        +local_today() date
    }

    class DatabaseManager {
        -Path db_path
        -Connection conn
        +connect() Connection
        +transaction() ContextManager
        +close() void
    }

    class MigrationRunner {
        -DatabaseManager db
        +apply_pending(migrations_dir: Path) list~int~
        +get_current_version() int
    }

    %% --- Repositories (Feature Persistence) ---
    class NoteRepository {
        -DatabaseManager db
        +create(note: Note) int
        +update(note: Note) void
        +get_by_id(note_id: int) Note?
        +list_active(keyword: str?, tag_id: int?, due_date: date?) list~Note~
        +list_trashed() list~Note~
        +set_deleted_at(note_id: int, ts: datetime?) void
        +delete_permanently(note_id: int) void
    }

    class TaskRepository {
        -DatabaseManager db
        +create(task: Task) int
        +update(task: Task) void
        +get_by_id(task_id: int) Task?
        +list_active(keyword: str?, status: TaskStatus?, priority: TaskPriority?, tag_id: int?) list~Task~
        +list_trashed() list~Task~
        +set_deleted_at(task_id: int, ts: datetime?) void
        +delete_permanently(task_id: int) void
    }

    class TagRepository {
        -DatabaseManager db
        +get_or_create(name: str) Tag
        +list_all() list~Tag~
        +set_note_tags(note_id: int, tag_ids: list~int~) void
        +set_task_tags(task_id: int, tag_ids: list~int~) void
    }

    class LinkRepository {
        -DatabaseManager db
        +link(note_id: int, task_id: int, created_at: datetime) void
        +unlink(note_id: int, task_id: int) void
        +list_active_tasks_for_note(note_id: int) list~Task~
        +list_active_notes_for_task(task_id: int) list~Note~
    }

    %% --- Feature Services ---
    class NoteService {
        -NoteRepository note_repo
        -TagRepository tag_repo
        -SystemClock clock
        +create_note(title: str, body: str, tag_names: list~str~, due_date: date?) Note
        +update_note(note: Note, tag_names: list~str~) Note
        +search_notes(keyword: str?, tag_id: int?, due_date: date?) list~Note~
    }

    class TaskService {
        -TaskRepository task_repo
        -TagRepository tag_repo
        -RecurrenceEngine recurrence
        -SystemClock clock
        +create_task(title: str, body: str, priority: TaskPriority, due_date: date?, rule: RecurrenceRule?) Task
        +complete_task(task_id: int) tuple~Task, Task?~
        +search_tasks(keyword: str?, status: TaskStatus?, priority: TaskPriority?, tag_id: int?) list~Task~
    }

    class LinkService {
        -LinkRepository link_repo
        -NoteService note_service
        -SystemClock clock
        +link_note_and_task(note_id: int, task_id: int) void
        +unlink_note_and_task(note_id: int, task_id: int) void
        +create_linked_note_for_task(task_id: int, title: str) Note
    }

    class TrashService {
        -NoteRepository note_repo
        -TaskRepository task_repo
        -SystemClock clock
        +soft_delete_note(note_id: int) void
        +soft_delete_task(task_id: int) void
        +restore_note(note_id: int) void
        +restore_task(task_id: int) void
        +permanently_delete_note(note_id: int) void
        +permanently_delete_task(task_id: int) void
    }

    %% --- Presentation Layer (GTK4 + libadwaita) ---
    class MainWindow {
        -NotesView notes_view
        -TasksView tasks_view
        -TrashView trash_view
        +switch_to_note(note_id: int) void
        +switch_to_task(task_id: int) void
        +switch_to_trash() void
    }

    class NotesView {
        -NoteService note_service
        -LinkService link_service
        -TrashService trash_service
        +refresh() void
        +open_note(note_id: int) void
    }

    class TasksView {
        -TaskService task_service
        -LinkService link_service
        -TrashService trash_service
        +refresh() void
        +open_task(task_id: int) void
        +show_context_menu(task_id: int) void
    }

    class TrashView {
        -TrashService trash_service
        +refresh() void
        +confirm_permanent_delete(item_type: str, item_id: int) void
    }

    %% --- Relationships ---
    Task --> TaskStatus : has
    Task --> TaskPriority : has
    RecurrenceRule --> RecurrenceFrequency : uses
    RecurrenceRule "0..1" <-- "0..*" Task : schedules
    Task "0..1" <-- "0..*" Task : parent_task
    Note "1" -- "0..*" NoteTaskLink
    Task "1" -- "0..*" NoteTaskLink
    Note "0..*" -- "0..*" Tag : tagged
    Task "0..*" -- "0..*" Tag : tagged

    MigrationRunner --> DatabaseManager
    DatabaseManager ..> XDGPaths : resolves path
    NoteRepository --> DatabaseManager
    TaskRepository --> DatabaseManager
    TagRepository --> DatabaseManager
    LinkRepository --> DatabaseManager

    NoteService --> NoteRepository
    NoteService --> TagRepository
    NoteService --> SystemClock
    TaskService --> TaskRepository
    TaskService --> TagRepository
    TaskService --> RecurrenceEngine
    TaskService --> SystemClock
    LinkService --> LinkRepository
    LinkService --> NoteService
    LinkService --> SystemClock
    TrashService --> NoteRepository
    TrashService --> TaskRepository
    TrashService --> SystemClock

    MainWindow *-- NotesView
    MainWindow *-- TasksView
    MainWindow *-- TrashView
    NotesView --> NoteService
    NotesView --> LinkService
    NotesView --> TrashService
    TasksView --> TaskService
    TasksView --> LinkService
    TasksView --> TrashService
    TrashView --> TrashService
```

## 4. Behavioral Context Perspective (State Machine Diagrams)

Because the application is a single-user, event-driven desktop system with clear lifecycle rules, state machine diagrams concisely specify how entities and the application window respond to user events.

### 4.1 Task Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> Drafting : Click "New Task"
    Drafting --> Drafting : Validation failed (empty title / invalid date)
    Drafting --> Active : Save valid task

    state Active {
        [*] --> ToDo
        ToDo --> Doing : Start work
        Doing --> ToDo : Pause / move back
        ToDo --> Done : Mark Done
        Doing --> Done : Mark Done
        Done --> ToDo : Reopen task (clears completed_at)
        Done --> Doing : Reopen as Doing (clears completed_at)
    }

    note right of Active
        When a recurring task enters Done:
        completed_at is recorded AND a new
        Task instance is spawned in ToDo
        with parent_task_id set.
    end note

    Active --> Trashed : Soft Delete (sets deleted_at)
    Trashed --> Active : Restore / Undo (clears deleted_at, restores links)
    Trashed --> ConfirmingDelete : Click "Delete Permanently"
    ConfirmingDelete --> Trashed : Cancel
    ConfirmingDelete --> PermanentlyDeleted : Confirm (DELETE + CASCADE)
    PermanentlyDeleted --> [*]
```

### 4.2 Note & Link Visibility State Machine

```mermaid
stateDiagram-v2
    [*] --> Drafting : Click "New Note" or Right-Click Task → "Create New Note"
    Drafting --> Drafting : Validation failed (empty title)
    Drafting --> Active : Save valid note

    state Active {
        [*] --> Unlinked
        Unlinked --> Linked : Link to 1+ active tasks
        Linked --> Linked : Add / remove link (still >= 1 link)
        Linked --> Unlinked : Unlink last task
    }

    Active --> Trashed : Soft Delete (sets deleted_at; hidden from active views & link lists; DB links preserved)
    Trashed --> Active : Restore / Undo (clears deleted_at; links reappear)
    Trashed --> ConfirmingDelete : Click "Delete Permanently"
    ConfirmingDelete --> Trashed : Cancel
    ConfirmingDelete --> PermanentlyDeleted : Confirm (DELETE + CASCADE removes links & tags)
    PermanentlyDeleted --> [*]
```

### 4.3 Application Window State Machine

```mermaid
stateDiagram-v2
    [*] --> Initializing : User launches app
    Initializing --> FatalError : DB path unreadable / migration failed
    FatalError --> [*] : User closes error dialog
    Initializing --> Running : DB & migrations ready

    state Running {
        [*] --> TasksView
        TasksView --> NotesView : Select Notes tab / click linked Note
        NotesView --> TasksView : Select Tasks tab / click linked Task
        TasksView --> TrashView : Select Trash tab
        NotesView --> TrashView : Select Trash tab
        TrashView --> TasksView : Select Tasks tab
        TrashView --> NotesView : Select Notes tab
    }

    Running --> Closing : User closes main window
    Closing --> [*] : Close SQLite connection cleanly
```
