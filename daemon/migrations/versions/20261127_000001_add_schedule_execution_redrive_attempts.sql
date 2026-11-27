-- Migration: add the supervisor's re-drive ATTEMPT counter and its
--             terminalization marker to schedule_executions
-- Created: 2026-11-27
-- Commission: scheduled-fire supervisor false-terminalization fix (v5).
--
-- TWO columns, both additive:
--   * redrive_attempts           — counts CLAIMS (the refusal-loop bound);
--                                  redrive_count now counts ACCEPTED
--                                  re-drives (the budget). Exactly one of the
--                                  two moves per tick.
--   * supervisor_terminalized_at — the supervisor's own terminalization
--                                  marker. A row carrying it is NEVER
--                                  re-driven again (sticky-forever), while the
--                                  heal/callback seams stay marker-UNGATED so
--                                  truth can still land on it.
--
-- DUAL-DRIVER:
--   - SQLite (this file): applied by the .sql runner (the applied-version
--     ledger gates it).
--   - PostgreSQL: the .sql runner is a NO-OP on PG; the schema comes from
--     SQLModel create_all (the ScheduleExecution SQLModel carries the fields)
--     plus the idempotent ALTERs in daemon/manager.py::_ensure_postgres_columns
--     (both lines, ADD COLUMN IF NOT EXISTS).
--   - All TEXT/INTEGER — same naive frame as the existing TEXT columns.
--
-- NOT NULL (W6): `redrive_attempts` is declared NOT NULL DEFAULT 0 on BOTH
-- drivers — the SQLModel field is `redrive_attempts: int = Field(default=0)`
-- (NOT NULL), so the hand-written DDL must not be LOOSER than the model.
-- A NULL attempt counter is meaningless (the bound would compare NULL and
-- refuse every claim); the code additionally wraps the predicate in
-- `coalesce(redrive_attempts, 0)` so a database created BEFORE this
-- migration (whose column may be NULL) still behaves.
--
-- ROLLBACK POSTURE: additive only. DOWN leaves both columns in place (the
-- previous binary ignores them; the SQLite driver cannot remove a column
-- portably). This file introduces NO destructive-DDL token of its own.
-- A defaulted NOT NULL column is safe for the previous binary: it reads
-- none of these columns, and SQLite/PG backfill existing rows with 0.

-- UP

ALTER TABLE schedule_executions ADD COLUMN redrive_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE schedule_executions ADD COLUMN supervisor_terminalized_at VARCHAR;

-- DOWN
-- The two columns are LEFT IN PLACE (additive-only). The previous release
-- ignores them; the code that reads them is fenced by the lane's kill-switch.
