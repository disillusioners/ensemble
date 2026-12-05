-- Migration: add the instance-id column to engine_runs
--           (learning-engine Phase 4, task T4.4)
-- Created: 2026-12-04
-- Phase: learning-engine Phase 4 — the receipt ledger
--        (branch feature/learning-engine; Phase 3's M1 cost spine
--        landed at 856e9944f; this lane continues from there).
--
-- What changes here (ADDITIVE-ONLY — one column):
--   * ``engine_runs.instance_id`` TEXT NULLABLE. The instance the run
--     belongs to.
--
-- WHY THE COLUMN IS NULLABLE AND NEVER BACKFILLED:
--   The engine is a SERVICE-LEVEL poller — ``JobSpec`` carries no
--   instance/project/owner field, so NO production caller can supply
--   an instance id today (R4.8 is real). Every existing run row is
--   therefore NULL and stays NULL: inventing a binding would be a
--   FABRICATION. LABELLED LIMIT: in production this column is NULL
--   until P5 binds a run to an instance.
--
-- NO INDEX rides this migration: T4.4 asks for the COLUMN only.
--
-- DUAL-DRIVER NOTES
--   - SQLite (this file): plain ADD COLUMN (no IF NOT EXISTS —
--     SQLite lacks it and the ledger records this file as applied
--     exactly once). The runner tolerates the duplicate column: on a
--     FRESH database ``create_all`` has already materialised the
--     model (column included) BEFORE the runner applies this file,
--     and the runner's own idempotent branch skips the duplicate
--     column. The applied-version ledger gates the file a second
--     time, so a second ``run_pending`` is a NO-OP.
--   - PostgreSQL: the live PG table already exists (the engine
--     substrate landed at 20261121_120001), and ``create_all`` cannot
--     add a column to an existing table — the operative PG path is
--     the idempotent ``ALTER TABLE ... ADD COLUMN IF NOT EXISTS``
--     entry in ``EnsembleManager._ensure_postgres_columns``. This is
--     the FIRST mirror statement for ``engine_runs`` (a brand-new
--     table took none: ``create_all`` OWNS it). Fresh PG databases
--     get the column from the model field via ``create_all``. The
--     PG-side .sql runner is a NO-OP.
--
-- RUNTIME-SPLITTER NOTE (defensive): semicolons only in full-line
--   comments (stripped before the runner's split).

-- UP

ALTER TABLE engine_runs ADD COLUMN instance_id TEXT;

-- DOWN

-- ROLLBACK-INERT adjudication (standing rule): the UP is ONE
--   additive column — an old binary neither reads nor writes it
--   (unknown columns are ignored by both drivers' SELECT * paths and
--   the ORM maps only declared fields). Rollback safety therefore
--   does NOT depend on the DOWN statement ever running. The DROP
--   COLUMN below needs SQLite >= 3.35.0 and, like every DOWN in this
--   lane, never executes in production (the runner is SQLite-only and
--   applies UP-only; PG evolves via create_all +
--   _ensure_postgres_columns). Kept for house symmetry with the
--   other lane migrations.
ALTER TABLE engine_runs DROP COLUMN instance_id;
