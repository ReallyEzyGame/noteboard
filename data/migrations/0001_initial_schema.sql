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
