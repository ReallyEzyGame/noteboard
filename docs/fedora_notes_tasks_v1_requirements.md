# Software Requirements Specification (v1.0) — Personal Notes & Tasks App

- **Document Status:** v1.0
- **Date:** 2026-12-31
- **Application Name:** Noteboard
- **Target User:** Single local user (personal notes and tasks across all areas of everyday life)
- **Target Platform:** Fedora Linux Desktop

## 1. Purpose & Scope

This specification defines the feasibility, functional requirements, use cases, scenarios, and non-functional requirements for version 1.0 of a personal, offline desktop application for managing everyday notes and tasks on Fedora Linux.

### 1.1 In Scope (v1.0)
- Single main desktop window with separate **Notes**, **Tasks**, and **Trash** views.
- Simple structured fields for notes and tasks (title, body, tags, due date; plus status, `Low / Medium / High` priority, and recurrence for tasks).
- Bidirectional linking between notes and tasks.
- Shared tagging, basic keyword filtering, and in-app sorting/filtering.
- Soft-delete into a Trash view with restore and permanent delete.
- Strictly local persistence on the user's machine.

### 1.2 Explicitly Out of Scope (v1.0)
- Background reminders, scheduled notifications, or background daemons while the window is closed.
- System tray icon, global quick-capture shortcuts, or companion CLI tools.
- Rich text, WYSIWYG editing, or Markdown rendering.
- Full-text search ranking engine (basic keyword filtering only in v1.0).
- Cloud synchronization, multi-device sync, user accounts, or multi-user collaboration.

## 2. Feasibility Study

Before committing to implementation, the project is evaluated across technical, operational, economic, and schedule dimensions.

| Dimension | Assessment | Key Factors & Risks |
| --- | --- | --- |
| **Technical Feasibility** | **High** | All v1 capabilities (structured forms, local storage, bidirectional linking, recurrence calculation, basic keyword filtering, soft-delete) are well-understood desktop patterns achievable in Python with native Fedora desktop tooling. No Rust or native C/C++ worker is required for v1. Main technical risk: edge cases in calendar recurrence rules (e.g., month-end dates, leap years). |
| **Operational Feasibility** | **High** | Built for a single known user with an explicit preference for separate Notes/Tasks views, simple structured fields, `Low / Medium / High` priority, and a single-window workflow. Removing background daemons and rich-text complexity lowers daily friction and maintenance burden. |
| **Economic Feasibility** | **High** | Zero software licensing, hosting, or infrastructure cost. Uses open-source tooling already available on Fedora Linux. |
| **Schedule & Effort Feasibility** | **High** | Scope is tightly bounded by excluding sync, reminders, rich text, advanced FTS ranking, and CLI/global capture. A single developer can realistically deliver, test, and package v1 without external dependencies. Main risk: scope creep from v2 ideas (e.g., premature Rust optimization or sync). |

### Feasibility Conclusion
**The project is FEASIBLE for v1.0.** The required feature set matches the developer's Python-first skillset, carries zero external infrastructure cost, and has no unresolved technical blockers—provided v1 strictly respects the out-of-scope boundaries and tests recurrence edge cases early.

## 3. Functional Requirements

### 3.1 Application Shell & Navigation
- **FR-01:** The system shall operate within a single main desktop window in v1.0.
- **FR-02:** The system shall allow the user to switch between three primary views: **Notes**, **Tasks**, and **Trash**.

### 3.2 Notes Management
- **FR-03:** The system shall allow the user to create, view, edit, and soft-delete notes.
- **FR-04:** Each note shall support a required title, an optional multiline plain-text body, zero or more tags, and an optional due date.
- **FR-05:** The Notes view shall display only active (non-trashed) notes.

### 3.3 Tasks Management
- **FR-06:** The system shall allow the user to create, view, edit, and soft-delete tasks.
- **FR-07:** Each task shall support a required title, an optional multiline plain-text body, zero or more tags, a status (`To-Do`, `Doing`, `Done`), a priority (`Low`, `Medium`, `High`), an optional due date, and an optional recurrence rule.
- **FR-08:** The Tasks view shall display only active (non-trashed) tasks and display due dates strictly within the application UI without triggering background reminders.
- **FR-09:** When the user marks a recurring task as `Done`, the system shall by default keep the completed task for history and automatically create a **new task occurrence** scheduled for the next due date according to its recurrence rule.
- **FR-10:** Right-clicking a task shall provide a context menu with additional follow-up actions (for example, **Create New Note** linked to that task).

### 3.4 Bidirectional Linking
- **FR-11:** The system shall allow the user to link any active note to one or more active tasks, and any active task to one or more active notes.
- **FR-12:** Viewing a note shall display its linked active tasks; viewing a task shall display its linked active notes.
- **FR-13:** Selecting a linked item shall navigate directly to that item in its corresponding view.
- **FR-14:** The system shall allow the user to unlink a note and a task without deleting either item.

### 3.5 Tagging, Basic Keyword Filtering & Sorting
- **FR-15:** Notes and tasks shall share a common tag vocabulary.
- **FR-16:** The system shall provide basic keyword filtering matching against item titles and bodies in both the Notes and Tasks views.
- **FR-17:** The system shall allow the user to filter notes by keyword, tag, or due date, and filter/sort tasks by keyword, status, priority (`Low`, `Medium`, `High`), tag, or due date.

### 3.6 Soft-Delete & Trash Recovery
- **FR-18:** Deleting a note or task from an active view shall move it to **Trash** (soft-delete) rather than erasing it immediately.
- **FR-19:** Trashed items shall be hidden from active Notes, active Tasks, and active link lists, while preserving their underlying link relationships for potential recovery.
- **FR-20:** From the Trash view, the user shall be able to restore any trashed item back to its active view with its metadata and links intact.
- **FR-21:** From the Trash view, the user shall be able to permanently delete an item only after confirming the irreversible action.

### 3.7 Local Persistence
- **FR-22:** All creations, edits, links, status changes, and deletions shall persist locally across application restarts without requiring network connectivity.

## 4. Use Cases

**Primary Actor:** `User` (the single local owner managing everyday personal notes and tasks).

### 4.1 Use Case Summary

| ID | Use Case Name | Primary Goal | Related FRs |
| --- | --- | --- | --- |
| UC-01 | Create and Edit a Note | Capture and update structured personal reference information | FR-03, FR-04, FR-22 |
| UC-02 | Create and Manage a Task | Track an actionable item with status, `Low / Medium / High` priority, and due date | FR-06, FR-07, FR-08, FR-22 |
| UC-03 | Complete a Recurring Task | Mark a repeating task done, spawn the next task occurrence, and optionally trigger right-click actions | FR-07, FR-09, FR-10, FR-22 |
| UC-04 | Link and Navigate Between Note and Task | Connect context (note) with action (task) and jump between them | FR-10, FR-11, FR-12, FR-13, FR-14 |
| UC-05 | Filter and Sort Items | Locate relevant notes or tasks via basic keyword filtering, tag, status, priority, or due date | FR-15, FR-16, FR-17 |
| UC-06 | Soft-Delete and Restore an Item | Safely remove an item to Trash and recover it if needed | FR-18, FR-19, FR-20 |
| UC-07 | Permanently Delete an Item from Trash | Irreversibly erase an unwanted trashed item | FR-21, FR-22 |

### 4.2 Detailed Use Case Specifications

#### UC-01: Create and Edit a Note
- **Actor:** User
- **Preconditions:** Application is open; User is in the **Notes** view.
- **Main Success Flow:**
  1. User initiates creating a new note.
  2. System presents structured input fields (title, body, tags, optional due date).
  3. User enters a title, optional body, tags, and optional due date, then saves.
  4. System validates that the title is non-empty, persists the note locally, and displays it in the Notes list.
- **Alternative / Exception Flows:**
  - *3a. Empty title:* System prevents saving and highlights the required title field.
  - *3b. Existing note edit:* User selects an existing note, modifies fields, and saves; system updates the persisted record.
- **Postconditions:** The note is persisted locally and visible in the active Notes view.

#### UC-02: Create and Manage a Task
- **Actor:** User
- **Preconditions:** Application is open; User is in the **Tasks** view.
- **Main Success Flow:**
  1. User initiates creating a new task.
  2. User enters title, optional body, tags, priority (`Low`, `Medium`, or `High`), optional due date, and optional recurrence rule, with initial status `To-Do`.
  3. System validates required fields and persists the task locally.
  4. Later, User updates the task status from `To-Do` to `Doing`, and eventually to `Done`.
- **Alternative / Exception Flows:**
  - *2a. Missing title:* System blocks saving and prompts for a title.
  - *2b. Invalid due date format:* System rejects the invalid date and asks for a valid calendar date.
- **Postconditions:** The task and its latest status/priority/due date are persisted locally.

#### UC-03: Complete a Recurring Task
- **Actor:** User
- **Preconditions:** An active task exists with a valid recurrence rule and status `To-Do` or `Doing`.
- **Main Success Flow:**
  1. User changes the task's status to `Done`.
  2. System evaluates the recurrence rule to compute the next occurrence date.
  3. System keeps the completed task as `Done` and creates a **new task occurrence** (status `To-Do`) with the computed next due date and inherited task fields.
  4. System persists both records locally and updates the Tasks view.
- **Alternative / Exception Flows:**
  - *1a. Context-menu follow-up action:* User right-clicks the task to access additional choices—for example, selecting **Create New Note** to open a new note automatically linked to that task.
  - *2a. Recurrence rule has no base due date:* System calculates the next occurrence relative to the completion date.
- **Postconditions:** The completed task remains preserved in history and the new upcoming occurrence is active in the Tasks view.

#### UC-04: Link and Navigate Between Note and Task
- **Actor:** User
- **Preconditions:** At least one active note and one active task exist (or User creates a linked note via a task's right-click menu).
- **Main Success Flow:**
  1. From a Note (or Task) detail view, User selects the option to link a Task (or Note).
  2. System displays a selectable list of active target items.
  3. User selects one or more target items to link.
  4. System persists the bidirectional link and displays the linked item in both views.
  5. User clicks the linked item and the system switches directly to that item's detail view.
- **Alternative / Exception Flows:**
  - *1a. Quick linked-note creation:* User right-clicks a task and selects **Create New Note**; system creates a new note and automatically links it to that task.
  - *3a. Item already linked:* System prevents duplicate links between the same note and task.
  - *5a. Unlink:* User chooses to unlink; system removes only the association while keeping both items intact.
- **Postconditions:** The note and task reflect the updated link state symmetrically.

#### UC-05: Filter and Sort Items
- **Actor:** User
- **Preconditions:** User is in the **Notes** or **Tasks** view with one or more stored items.
- **Main Success Flow:**
  1. User enters a keyword in the basic keyword filter (matching title/body) and/or selects filter criteria (tag, status, priority `Low / Medium / High`, or due date) and sort order.
  2. System updates the visible list to show only matching active items in the chosen order.
- **Alternative / Exception Flows:**
  - *2a. No matching items:* System shows a clear empty state with an option to clear active filters.
- **Postconditions:** Displayed list reflects the active filters without modifying underlying stored data.

#### UC-06: Soft-Delete and Restore an Item
- **Actor:** User
- **Preconditions:** An active note or task is selected.
- **Main Success Flow:**
  1. User deletes the item from the Notes or Tasks view.
  2. System marks the item as trashed, removes it from active views and active link lists, and shows it in the **Trash** view.
  3. User opens the **Trash** view, selects the trashed item, and chooses **Restore**.
  4. System clears the trashed state and returns the item to its active view with its previous links visible again.
- **Alternative / Exception Flows:**
  - *2a. Immediate Undo:* User clicks Undo right after deleting; system immediately restores the item without requiring a visit to Trash.
- **Postconditions:** Restored item is active again with no data or link loss.

#### UC-07: Permanently Delete an Item from Trash
- **Actor:** User
- **Preconditions:** At least one item exists in the **Trash** view.
- **Main Success Flow:**
  1. User selects a trashed item and chooses **Delete Permanently**.
  2. System displays a confirmation prompt warning that the action cannot be undone.
  3. User confirms deletion.
  4. System permanently removes the item and cleans up its orphaned link associations.
- **Alternative / Exception Flows:**
  - *3a. User cancels:* System closes the confirmation prompt and leaves the item untouched in Trash.
- **Postconditions:** The item is irreversibly removed from local storage.

## 5. Scenarios

Each scenario follows the structured scenario template (*Initial assumption*, *Normal*, *What can go wrong*, *Other activities*, *System state on completion*).

### Scenario 1: Capturing an Everyday Task and Linking It to a Reference Note
- **Initial assumption:** The user has an existing note titled *"Annual Motorcycle Maintenance"* containing garage contact details and checklist items, and opens the app on Fedora to plan weekend errands.
- **Normal:** The user switches to the **Tasks** view, creates a new task *"Change engine oil and brake fluid"*, sets status to `To-Do`, priority to `High`, tag to `errands`, and due date to Saturday. In the task's Linked Notes section, the user clicks **Link Note**, selects *"Annual Motorcycle Maintenance"*, and saves. Clicking the linked note jumps directly to the maintenance note, which now lists the oil-change task.
- **What can go wrong:** The user tries to save the task before typing a title, or accidentally links the wrong note. The system blocks saving without a title, and lets the user unlink the wrong note with one click without deleting it.
- **Other activities:** The user may add a second tag (`vehicle`) or edit the note body while reviewing it.
- **System state on completion:** Both the note and the new task are persisted locally, share the link bidirectionally, and appear in their respective active views.

### Scenario 2: Completing a Recurring Personal Task
- **Initial assumption:** The user has an active task *"Pay monthly electricity bill"* with status `Doing`, priority `High`, due date on the 5th of the month, and a monthly recurrence rule.
- **Normal:** After paying the bill, the user opens the app, locates the task in the **Tasks** view, and changes its status to `Done`. By default, the system marks the current task `Done` (preserving completion history) and creates a new `To-Do` task occurrence scheduled for the 5th of the following month.
- **What can go wrong:** The user marks the task `Done` by mistake, or the task is scheduled on the 31st of a month followed by a 30-day month. For an accidental completion, the user can soft-delete the newly spawned occurrence and revert the original task's status; for short months, the recurrence rule resolves deterministically to a valid calendar date (e.g., last day of the month) without crashing.
- **Other activities:** The user right-clicks the completed task and chooses **Create New Note** to jot down the payment receipt number in a note automatically linked to that task.
- **System state on completion:** The completed occurrence is preserved as `Done`, a new occurrence for next month is active as `To-Do`, the newly created receipt note is linked to the completed task, and no background notification process is spawned.

### Scenario 3: Accidentally Deleting a Linked Note and Recovering It from Trash
- **Initial assumption:** A note *"Apartment Lease Notes"* is linked to an active task *"Renew lease agreement"*.
- **Normal:** While tidying up old notes, the user deletes *"Apartment Lease Notes"*. The note immediately disappears from the **Notes** view and from the task's visible linked-notes list, and moves into **Trash**. Realizing the mistake, the user opens **Trash**, selects *"Apartment Lease Notes"*, and clicks **Restore**.
- **What can go wrong:** The user navigates to Trash and clicks **Delete Permanently** by mistake instead of **Restore**. The system intercepts with an explicit confirmation dialog so the user can cancel before data is lost.
- **Other activities:** The user continues editing the *"Renew lease agreement"* task while the note is temporarily in Trash.
- **System state on completion:** *"Apartment Lease Notes"* is back in the active **Notes** view, and its bidirectional link with *"Renew lease agreement"* is automatically restored.

### Scenario 4: Reviewing Upcoming Tasks Inside the Main Window
- **Initial assumption:** The user has 15 active tasks across personal, study, and household tags with `Low`, `Medium`, and `High` priorities and various due dates. The app was closed overnight.
- **Normal:** The user launches the app in the morning, opens the **Tasks** view, filters by status `To-Do` and `Doing`, and sorts by due date and priority to see `High`-priority or overdue items immediately. The user also types `"bill"` into the basic keyword filter to quickly narrow down matching items.
- **What can go wrong:** The user expects a desktop popup reminder while the app was closed. Because v1 intentionally has no background reminders, due-date visibility relies on clear visual cues inside the Tasks view (e.g., distinct overdue/today indicators).
- **Other activities:** The user promotes one task from `To-Do` to `Doing` and clears the keyword filter to review remaining `home` tasks.
- **System state on completion:** All status updates are saved locally and the Tasks view clearly reflects current priorities and due dates.

## 6. Non-Functional Requirements

Non-functional requirements are classified according to the standard Product, Organizational, and External taxonomy.

### 6.1 Product Requirements

- **Usability Requirements:**
  - The interface shall follow native GNOME/Fedora desktop conventions (standard window controls, clear visual hierarchy, system light/dark theme alignment) so a single user can capture a note or task in a few seconds without training.
  - Priority levels (`Low`, `Medium`, `High`) shall be immediately recognizable at a glance in the Tasks list.
  - All destructive actions (permanent deletion from Trash) shall require explicit user confirmation; standard deletion shall remain reversible via Trash.
  - Empty views and empty filter results shall provide clear, actionable guidance rather than blank screens.
- **Efficiency Requirements:**
  - *Performance Requirements:* Application cold startup shall complete in under 2 seconds on a typical Fedora laptop; switching views, basic keyword filtering/sorting, creating/editing items, and toggling task status shall feel instantaneous (target `< 100 ms` for up to 10,000 personal notes and tasks).
  - *Space Requirements:* Local storage footprint for text-based personal notes and tasks shall remain lightweight (a few megabytes for typical multi-year personal use), and resident memory usage during normal idle operation shall remain modest for a native Python/GTK4 desktop app.
- **Dependability Requirements:**
  - Data writes shall be atomic and durable so an unexpected application crash or power loss does not corrupt previously saved notes, tasks, or links.
  - Soft-delete shall prevent accidental permanent data loss during everyday use.
- **Security Requirements:**
  - Local data files shall be stored inside the user's private home directory with standard per-user OS file permissions so other system accounts cannot read or modify them.
  - The application shall make zero network connections in v1.0, eliminating remote attack surfaces.

### 6.2 Organizational Requirements

- **Environmental Requirements:**
  - The application shall run natively on Fedora Linux Workstation (Wayland/GNOME desktop) and respect standard XDG base directories for storing user data.
  - The application shall operate 100% offline with no external servers or cloud dependencies.
- **Operational Requirements:**
  - The application shall run strictly as an on-demand foreground main window with no persistent background daemon or autostart service in v1.0.
  - User data shall remain in a single self-contained local database location so the user can back it up using standard Fedora/Linux file backup tools.
- **Development Requirements:**
  - Implementation shall be Python-first (matching the developer's primary language) with GTK4 + libadwaita for native Fedora integration and Fedora-friendly build/packaging compatibility (Meson, Flatpak, or RPM as needed).
  - Feature code shall be modularized so pure domain logic remains cleanly decoupled from UI and storage, enabling selective future Rust extraction only if real profiling identifies a bottleneck.

### 6.3 External Requirements

- **Regulatory Requirements:**
  - *Not applicable for v1.0:* The application is a single-user, offline personal productivity tool and does not process regulated medical, financial, or third-party enterprise data.
- **Ethical Requirements:**
  - Full user privacy and data ownership: zero telemetry, zero analytics, zero third-party tracking, and no lock-in or external account requirement.
- **Legislative Requirements:**
  - *Accounting Requirements:* *Not applicable for v1.0* (non-commercial personal software with no billing, payments, or financial transactions).
  - *Safety / Security Requirements:* While not a safety-critical system, the application shall protect personal user information by honoring local OS access controls and preventing silent, unconfirmed permanent deletion of user records.

## 7. Requirements Decisions Log

| ID | Topic | Status | Decision |
| --- | --- | --- | --- |
| OD-1 | Recurring task completion behavior | **Resolved** | By default, marking a recurring task `Done` preserves it and creates a **new task occurrence**; right-click context menu provides extra choices (e.g., **Create New Note** linked to the task). |
| OD-2 | Priority scale | **Resolved** | `Low`, `Medium`, `High` for immediate visual clarity. |
| OD-3 | Search scope in v1.0 | **Resolved** | Basic keyword filtering across title and body. |
| OD-4 | Application name | **Pending** | To be filled in (`[App Name]`) once the requirements specification is finalized. |
