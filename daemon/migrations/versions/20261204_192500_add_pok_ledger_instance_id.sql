-- Migration: add the instance-id column + index to pok_write_gate_ledger
--           (learning-engine Phase 4, task T4.1 — the LEDGER half)
-- Created: 2026-12-04
-- Phase: learning-engine Phase 4 — the receipt ledger
--        (branch feature/learning-engine; Phase 3's M1 cost spine
--        landed at 856e9944f; this lane continues from there).
--
-- What changes here (ADDITIVE-ONLY — one column + one index):
--   * ``pok_write_gate_ledger.instance_id`` TEXT NULLABLE.
--     The RECEIVING instance for a RETRIEVAL row: which instance's
--     context block carried the row. It is the JOIN KEY for the
--     per-instance coverage read (T4.8).
--   * ``idx_pok_ledger_instance_id`` — a NON-UNIQUE index on
--     ``(instance_id)`` with NO partial predicate. A RETRIEVAL row
--     belongs to no gate chain, so the gate-chain partial UNIQUE
--     (``uq_pok_ledger_gate_chain``) does not apply here; this is a
--     different index for a different population.
--
-- WHY THE COLUMN IS NULLABLE AND NEVER BACKFILLED:
--   A row written before this column existed has no receiving
--   instance. Inventing one (from ``agent_id``, from a timestamp,
--   from anything else) would be a FABRICATION — the row would then
--   claim a provenance it never had. The pre-existing rows stay NULL
--   and the coverage read (T4.8) reports them as uncovered, which
--   is the truth. There is NO backfill, now or later.
--
-- 3-SITE PIN (byte-identical index name):
--   * this file (SQLite),
--   * the SQLModel ``__table_args__`` in
--     ``daemon/repositories/pok/models.py`` (fresh databases via
--     ``create_all``),
--   * ``daemon/manager.py::_ensure_postgres_columns`` (the
--     PostgreSQL mirror — the .sql runner is a NO-OP on PG).
--
-- DUAL-DRIVER NOTES
--   - SQLite (this file): plain ADD COLUMN (no IF NOT EXISTS —
--     SQLite lacks it and the ledger records this file as applied
--     exactly once). The runner tolerates the duplicate column: on
--     a FRESH database ``create_all`` has already materialised the
--     model (column AND index) BEFORE the runner applies this file,
--     and the runner's own idempotent branch skips the duplicate
--     column and the pre-existing index. The applied-version ledger
--     gates the file a second time, so a second ``run_pending`` is a
--     NO-OP.
--   - PostgreSQL: the live PG table already exists, and
--     ``create_all`` cannot add a column to an existing table — the
--     operative PG path is the idempotent ``ALTER TABLE ... ADD
--     COLUMN IF NOT EXISTS`` + ``CREATE INDEX IF NOT EXISTS`` pair in
--     ``EnsembleManager._ensure_postgres_columns``. Fresh PG
--     databases get the column and the index from the model field
--     via ``create_all``. The PG-side .sql runner is a NO-OP.
--
-- RUNTIME-SPLITTER NOTE (defensive): semicolons only in full-line
--   comments (stripped before the runner's split).

-- UP

ALTER TABLE pok_write_gate_ledger ADD COLUMN instance_id TEXT;

CREATE INDEX IF NOT EXISTS idx_pok_ledger_instance_id
    ON pok_write_gate_ledger (instance_id);

-- DOWN

-- ROLLBACK-INERT adjudication (standing rule): the UP is ONE
--   additive column plus ONE additive index — an old binary neither
--   reads nor writes them (unknown columns are ignored by both
--   drivers' SELECT * paths and the ORM maps only declared fields).
--   Rollback safety therefore does NOT depend on the DOWN statement
--   ever running. The DROP statements below need SQLite >= 3.35.0
--   and, like every DOWN in this lane, never execute in production
--   (the runner is SQLite-only and applies UP-only; PG evolves via
--   create_all + _ensure_postgres_columns). Kept for house symmetry
--   with the other lane migrations.
DROP INDEX IF EXISTS idx_pok_ledger_instance_id;
ALTER TABLE pok_write_gate_ledger DROP COLUMN instance_id;
