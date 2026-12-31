# Database Schema Design (v1.0) — Personal Notes & Tasks App

- **Document Status:** Draft v1.0
- **Date:** 2026-12-31
- **Database Engine:** SQLite 3 (local file under `XDG_DATA_HOME`, accessed via Python standard library `sqlite3`)
- **Normalization Target:** BCNF (satisfies 1NF, 2NF, 3NF, and BCNF)
- **Naming Conventions:**
  - Singular `snake_case` table names (`note`, `task`, `tag`, `recurrence_rule`, `note_tag`, `task_tag`, `note_task_link`, `schema_migration`)
  - Explicit constraint & index prefixes: `pk_` (primary key), `fk_` (foreign key), `uq_` (unique), `ck_` (check), `idx_` (index)

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    recurrence_rule ||--o{ task : "schedules"
    task ||--o{ task : "spawns next occurrence"
    note ||--o{ note_task_link : "linked in"
    task ||--o{ note_task_link : "linked in"
    note ||--o{ note_tag : "tagged with"
    tag ||--o{ note_tag : "categorizes"
    task ||--o{ task_tag : "tagged with"
    tag ||--o{ task_tag : "categorizes"

    note {
        INTEGER note_id PK
        TEXT title
        TEXT body
        TEXT due_date
        TEXT created_at
        TEXT updated_at
        TEXT deleted_at
    }

    recurrence_rule {
        INTEGER recurrence_rule_id PK
        TEXT frequency
        INTEGER interval_value
        TEXT end_date
        TEXT created_at
    }

    task {
        INTEGER task_id PK
        TEXT title
        TEXT body
        TEXT status
        TEXT priority
        TEXT due_date
        TEXT completed_at
        INTEGER recurrence_rule_id FK
        INTEGER parent_task_id FK
        TEXT created_at
        TEXT updated_at
        TEXT deleted_at
    }

    tag {
        INTEGER tag_id PK
        TEXT name UK
        TEXT created_at
    }

    note_tag {
        INTEGER note_id PK,FK
        INTEGER tag_id PK,FK
    }

    task_tag {
        INTEGER task_id PK,FK
        INTEGER tag_id PK,FK
    }

    note_task_link {
        INTEGER note_id PK,FK
        INTEGER task_id PK,FK
        TEXT created_at
    }
```

## 2. Normalization Proof (3NF / BCNF)

Every table in this schema is designed to satisfy **Boyce-Codd Normal Form (BCNF)**—meaning for every non-trivial functional dependency $X \to Y$, $X$ is a superkey:

| Table | Candidate Key(s) | Non-Trivial Functional Dependencies | Normal Form | Design Rationale |
| --- | --- | --- | --- | --- |
| `note` | `{note_id}` | `note_id -> title, body, due_date, created_at, updated_at, deleted_at` | **BCNF** | All attributes are atomic and depend solely on `note_id`. |
| `recurrence_rule` | `{recurrence_rule_id}` | `recurrence_rule_id -> frequency, interval_value, end_date, created_at` | **BCNF** | Extracted from `task` so spawned recurring occurrences share one rule definition without duplicating rule fields or causing update anomalies. |
| `task` | `{task_id}` | `task_id -> title, body, status, priority, due_date, completed_at, recurrence_rule_id, parent_task_id, created_at, updated_at, deleted_at` | **BCNF** | No partial or transitive dependencies; `status` and `priority` are atomic scalar domains constrained via `CHECK`. |
| `tag` | `{tag_id}`, `{name}` | `tag_id -> name, created_at`; `name -> tag_id, created_at` | **BCNF** | Both `tag_id` and case-insensitive unique `name` are candidate keys; shared across notes and tasks without repeating tag strings. |
| `note_tag` | `{note_id, tag_id}` | None (all-key relation) | **BCNF** | Eliminates multivalued tag attributes on `note` (1NF/BCNF). |
| `task_tag` | `{task_id, tag_id}` | None (all-key relation) | **BCNF** | Eliminates multivalued tag attributes on `task` (1NF/BCNF). |
| `note_task_link` | `{note_id, task_id}` | `{note_id, task_id} -> created_at` | **BCNF** | Resolves many-to-many bidirectional links; composite PK prevents duplicate links (UC-04). |
| `schema_migration` | `{version}` | `version -> name, applied_at` | **BCNF** | Tracks applied SQL migrations cleanly without an ORM. |

### Why Separate `note_tag` and `task_tag` (Instead of Polymorphic `item_tag`)
Using a single polymorphic `item_tag(item_type, item_id, tag_id)` table breaks SQLite foreign-key enforcement because a column cannot reference two parent tables simultaneously. Splitting into `note_tag` and `task_tag` guarantees strict referential integrity (`ON DELETE CASCADE`) at the database level.

## 3. SQLite DDL (`0001_initial_schema.sql`)

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE schema_migration (
    version    INTEGER NOT NULL,
    name       TEXT    NOT NULL,
    applied_at TEXT    NOT NULL,
    CONSTRAINT pk_schema_migration PRIMARY KEY (version),
    CONSTRAINT ck_schema_migration_version CHECK (version >= 1)
) STRICT;

CREATE TABLE note (
    note_id    INTEGER NOT NULL,
    title      TEXT    NOT NULL,
    body       TEXT    NOT NULL DEFAULT '',
    due_date   TEXT    NULL,
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL,
    deleted_at TEXT    NULL,
    CONSTRAINT pk_note PRIMARY KEY (note_id),
    CONSTRAINT ck_note_title_not_blank CHECK (length(trim(title)) > 0),
    CONSTRAINT ck_note_due_date_iso CHECK (
        due_date IS NULL OR due_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'
    )
) STRICT;

CREATE TABLE recurrence_rule (
    recurrence_rule_id INTEGER NOT NULL,
    frequency          TEXT    NOT NULL,
    interval_value     INTEGER NOT NULL DEFAULT 1,
    end_date           TEXT    NULL,
    created_at         TEXT    NOT NULL,
    CONSTRAINT pk_recurrence_rule PRIMARY KEY (recurrence_rule_id),
    CONSTRAINT ck_recurrence_rule_frequency CHECK (
        frequency IN ('daily', 'weekly', 'monthly', 'yearly')
    ),
    CONSTRAINT ck_recurrence_rule_interval CHECK (interval_value >= 1),
    CONSTRAINT ck_recurrence_rule_end_date_iso CHECK (
        end_date IS NULL OR end_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'
    )
) STRICT;

CREATE TABLE task (
    task_id            INTEGER NOT NULL,
    title              TEXT    NOT NULL,
    body               TEXT    NOT NULL DEFAULT '',
    status             TEXT    NOT NULL DEFAULT 'todo',
    priority           TEXT    NOT NULL DEFAULT 'medium',
    due_date           TEXT    NULL,
    completed_at       TEXT    NULL,
    recurrence_rule_id INTEGER NULL,
    parent_task_id     INTEGER NULL,
    created_at         TEXT    NOT NULL,
    updated_at         TEXT    NOT NULL,
    deleted_at         TEXT    NULL,
    CONSTRAINT pk_task PRIMARY KEY (task_id),
    CONSTRAINT fk_task_recurrence_rule FOREIGN KEY (recurrence_rule_id)
        REFERENCES recurrence_rule (recurrence_rule_id)
        ON DELETE SET NULL,
    CONSTRAINT fk_task_parent_task FOREIGN KEY (parent_task_id)
        REFERENCES task (task_id)
        ON DELETE SET NULL,
    CONSTRAINT ck_task_title_not_blank CHECK (length(trim(title)) > 0),
    CONSTRAINT ck_task_status CHECK (status IN ('todo', 'doing', 'done')),
    CONSTRAINT ck_task_priority CHECK (priority IN ('low', 'medium', 'high')),
    CONSTRAINT ck_task_due_date_iso CHECK (
        due_date IS NULL OR due_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'
    ),
    CONSTRAINT ck_task_completed_at_matches_status CHECK (
        (status = 'done' AND completed_at IS NOT NULL)
        OR (status <> 'done' AND completed_at IS NULL)
    ),
    CONSTRAINT ck_task_not_self_parent CHECK (
        parent_task_id IS NULL OR parent_task_id <> task_id
    )
) STRICT;

CREATE TABLE tag (
    tag_id     INTEGER NOT NULL,
    name       TEXT    NOT NULL COLLATE NOCASE,
    created_at TEXT    NOT NULL,
    CONSTRAINT pk_tag PRIMARY KEY (tag_id),
    CONSTRAINT uq_tag_name UNIQUE (name),
    CONSTRAINT ck_tag_name_not_blank CHECK (length(trim(name)) > 0)
) STRICT;

CREATE TABLE note_tag (
    note_id INTEGER NOT NULL,
    tag_id  INTEGER NOT NULL,
    CONSTRAINT pk_note_tag PRIMARY KEY (note_id, tag_id),
    CONSTRAINT fk_note_tag_note FOREIGN KEY (note_id)
        REFERENCES note (note_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_note_tag_tag FOREIGN KEY (tag_id)
        REFERENCES tag (tag_id)
        ON DELETE CASCADE
) STRICT;

CREATE TABLE task_tag (
    task_id INTEGER NOT NULL,
    tag_id  INTEGER NOT NULL,
    CONSTRAINT pk_task_tag PRIMARY KEY (task_id, tag_id),
    CONSTRAINT fk_task_tag_task FOREIGN KEY (task_id)
        REFERENCES task (task_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_task_tag_tag FOREIGN KEY (tag_id)
        REFERENCES tag (tag_id)
        ON DELETE CASCADE
) STRICT;

CREATE TABLE note_task_link (
    note_id    INTEGER NOT NULL,
    task_id    INTEGER NOT NULL,
    created_at TEXT    NOT NULL,
    CONSTRAINT pk_note_task_link PRIMARY KEY (note_id, task_id),
    CONSTRAINT fk_note_task_link_note FOREIGN KEY (note_id)
        REFERENCES note (note_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_note_task_link_task FOREIGN KEY (task_id)
        REFERENCES task (task_id)
        ON DELETE CASCADE
) STRICT;

-- Indexes for active views, sorting, filtering, Trash, and reverse FK lookups
CREATE INDEX idx_note_active_due_date
    ON note (due_date, updated_at DESC)
    WHERE deleted_at IS NULL;

CREATE INDEX idx_note_trashed
    ON note (deleted_at DESC)
    WHERE deleted_at IS NOT NULL;

CREATE INDEX idx_task_active_status_due_date
    ON task (status, due_date, priority)
    WHERE deleted_at IS NULL;

CREATE INDEX idx_task_trashed
    ON task (deleted_at DESC)
    WHERE deleted_at IS NOT NULL;

CREATE INDEX idx_task_recurrence_rule_id
    ON task (recurrence_rule_id)
    WHERE recurrence_rule_id IS NOT NULL;

CREATE INDEX idx_task_parent_task_id
    ON task (parent_task_id)
    WHERE parent_task_id IS NOT NULL;

CREATE INDEX idx_note_tag_tag_id
    ON note_tag (tag_id, note_id);

CREATE INDEX idx_task_tag_tag_id
    ON task_tag (tag_id, task_id);

CREATE INDEX idx_note_task_link_task_id
    ON note_task_link (task_id, note_id);
```

## 4. Behavioral Mapping to v1 Requirements

| Requirement / Behavior | Schema Support |
| --- | --- |
| **Soft-delete & Trash recovery (FR-18 to FR-20)** | Setting `deleted_at` hides a `note` or `task` from active views (`WHERE deleted_at IS NULL`) without firing `ON DELETE CASCADE`, so `note_task_link`, `note_tag`, and `task_tag` remain intact and reappear automatically when `deleted_at` is reset to `NULL`. |
| **Permanent delete from Trash (FR-21)** | Executing `DELETE FROM note` or `DELETE FROM task` automatically removes dependent rows in `note_task_link`, `note_tag`, and `task_tag` via `ON DELETE CASCADE`. |
| **Recurring task spawning (FR-09, OD-1)** | Marking a recurring `task` as `done` sets `completed_at` and inserts a new `task` row in the same transaction with `status = 'todo'`, the computed `due_date`, the same `recurrence_rule_id`, and `parent_task_id` pointing to the completed occurrence. |
| **Right-click → Create New Note (FR-10, UC-04)** | Single transaction inserts into `note` and `note_task_link(note_id, task_id, created_at)` simultaneously. |
| **Basic keyword filtering (FR-16, OD-3)** | Queries use parameterized case-insensitive `LIKE` matching on `title` and `body` combined with `deleted_at IS NULL` partial indexes—fast for up to 10,000 personal items without FTS5 overhead. |
| **Priority ordering (`Low / Medium / High`, OD-2)** | Stored as `'low'`, `'medium'`, `'high'` via `ck_task_priority`; sorted in SQL using `CASE priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END`. |

## 5. Python `sqlite3` Runtime & Migration Notes

- **Connection bootstrap (`shared/db/`):** Every connection opened in Python must execute:
  - `PRAGMA foreign_keys = ON;` (required per connection in SQLite)
  - `PRAGMA journal_mode = WAL;` (better crash durability and concurrency)
  - `PRAGMA busy_timeout = 5000;`
- **Timestamps & Dates:** Store `created_at`, `updated_at`, `completed_at`, and `deleted_at` as UTC ISO-8601 strings (`YYYY-MM-DDTHH:MM:SSZ`) and `due_date` / `end_date` as local calendar date strings (`YYYY-MM-DD`), which sort lexicographically in SQLite.
- **Migrations:** Numbered `.sql` files (`0001_initial_schema.sql`, `0002_...sql`) applied in order inside transactions and recorded in `schema_migration`—keeping each feature's repository layer pure Python + `sqlite3` with zero external ORM dependency.
