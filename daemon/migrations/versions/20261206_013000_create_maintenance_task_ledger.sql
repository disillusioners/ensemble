-- Migration: create the maintenance_task_ledger (the durable proof store)
-- Created: 2026-12-06
-- Commission: one-time-task-ledger (LEDGER half)
--
-- WHAT LIVES HERE:
--   * ``maintenance_task_ledger`` -- one row per (catalog task, cadence
--     window): WHAT HAS RUN, WHEN, AND WITH WHAT RESULT. The primary
--     key is the composite ``(task_id, window_key)``:
--       - ``task_id``    the catalog task id
--       - ``window_key`` the cadence window -- 'once' for a run-once
--                      task, 'YYYY-MM' for a check-config monthly
--                      window
--     The ledger is the ONLY source of truth for a task's done-ness:
--     the catalog file carries no done-ness, so editing the catalog can
--     never silently un-do work. The catalog decides the FUTURE; this
--     table holds the PROOF.
--
-- THE STATUS VOCABULARY (the pinned set):
--     'pending' | 'unverified' | 'failed' | 'done'
--   Only 'done' means verified-done, and ``completed_at`` is stamped
--   ONLY on a verified success -- an unverified or failed attempt never
--   stamps it. There is deliberately NO CHECK constraint here: the
--   ledger is a dumb store that owns no task semantics (no selection,
--   no retry counting, no 'done' rule); the engine owns those.
--
-- WHY EVERY STRING COLUMN IS TEXT (never VARCHAR):
--   The columns mirror the SQLModel byte-for-byte. TEXT keeps the
--   SQLite side and the PostgreSQL side identical (the model's
--   ``sa_column=Column(..., Text, ...)`` renders TEXT on BOTH
--   drivers), so the .sql record and the create_all schema cannot
--   drift. A VARCHAR length would be a second, divergent spelling of
--   the same fact.
--
-- WHY EVERY TIMESTAMP IS TEXT ISO-8601 UTC:
--   A naive ``DATETIME``/``timestamp without time zone`` column is
--   rendered in the PostgreSQL SESSION timezone, which silently
--   shifts the stored instant (the naive/tz trap). TEXT ISO-8601 UTC
--   (``daemon.services.timestamps.now_utc_iso()``) sorts
--   lexicographically -- which IS chronological -- and the session
--   timezone cannot move a digit.
--
-- WHY THE JSON COLUMN IS ``JSON`` AND NOT ``JSONB``:
--   The model's ``evidence_json`` uses
--   ``daemon.repositories.infra.types.JSONBType`` -- JSONB on
--   PostgreSQL, JSON on SQLite. Raw PG JSONB breaks the SQLite
--   create_all path, so this SQLite-side record spells it ``JSON``.
--   ``evidence_json`` holds the PROOF (what verified the task), never
--   "it ran".
--
-- WHY EVERY CREATE CARRIES IF NOT EXISTS (MANDATORY):
--   On the boot path ``SQLModel.metadata.create_all(self._engine)``
--   runs FIRST and the migration runner applies this file IMMEDIATELY
--   AFTER it. By the time this file is applied, create_all has already
--   created the table AND its indexes. A bare CREATE would therefore
--   raise "already exists" and the runner would SWALLOW that error on
--   its idempotent-skip branch -- the failure would be silent and this
--   file would degrade into a no-op on every boot.
--
-- POSTGRESQL GETS THE SCHEMA FROM create_all:
--   The .sql migration runner applies .sql files ONLY on SQLite -- the
--   runner is a NO-OP on PostgreSQL. On PG the schema comes from
--   ``SQLModel.metadata.create_all`` with the MaintenanceTaskLedger
--   model (``daemon/repositories/maintenance_task_ledger/models.py``)
--   as the canonical source. The model is registered into
--   the metadata by the import in ``daemon/repositories/__init__.py``
--   (imported by ``daemon/manager.py`` BEFORE create_all). This is a
--   brand-new table, so it needs NO ``_ensure_postgres_columns`` mirror
--   entry (the ``project_future`` / ``stored_watches`` precedent).
--
-- THE INDEX NAMES ARE THE CONTRACT:
--   ``ix_maintenance_task_ledger_task_status``, ``
--   ``ix_maintenance_task_ledger_status`` and
--   ``ix_maintenance_task_ledger_window`` are byte-identical to the
--   model's ``__table_args__`` (the house 3-site index lockstep
--   precedent: tool_usage / room / husk_recovery).
--
-- RUNTIME-SPLITTER NOTE (defensive):
--   Full-line ``--`` comments are stripped by the runner before the
--   statement split, and inline (trailing) comments are left alone --
--   a semicolon inside an inline comment corrupts the statement
--   boundaries. THE INVARIANT THIS FILE UPHOLDS: no INLINE (trailing)
--   comment carries a semicolon. Semicolons appear ONLY inside
--   full-line ``--`` comments, which the runner strips before
--   splitting the remainder on ``;``
--   (``daemon/migrations/runner.py``:670-673).

-- UP

CREATE TABLE IF NOT EXISTS maintenance_task_ledger (
    task_id TEXT NOT NULL,
    window_key TEXT NOT NULL,
    task_type TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    first_attempted_at TEXT,
    last_attempted_at TEXT,
    completed_at TEXT,
    last_error TEXT,
    evidence_json JSON,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (task_id, window_key)
);

CREATE INDEX IF NOT EXISTS ix_maintenance_task_ledger_task_status
    ON maintenance_task_ledger (task_id, status);

CREATE INDEX IF NOT EXISTS ix_maintenance_task_ledger_status
    ON maintenance_task_ledger (status);

CREATE INDEX IF NOT EXISTS ix_maintenance_task_ledger_window
    ON maintenance_task_ledger (window_key);

-- DOWN

DROP INDEX IF EXISTS ix_maintenance_task_ledger_window;
DROP INDEX IF EXISTS ix_maintenance_task_ledger_status;
DROP INDEX IF EXISTS ix_maintenance_task_ledger_task_status;
DROP TABLE IF EXISTS maintenance_task_ledger;
