-- Migration: create the llm_token_ledger table (M1 — the cost spine)
--           (learning-engine Phase 3, task T3.1)
-- Created: 2026-12-03
-- Phase: learning-engine P3 — MEASUREMENT SPINE (M1 token ledger)
--
-- What lives here:
--   * ``llm_token_ledger`` — ONE ROW PER LLM CALL that produced usage,
--     at the ELEVEN in-scope emission sites (D3.2 / phase3-plan.md
--     §3.1). It is the ONLY table the cost spine adds.
--
-- THE SCHEMA CONTRACT IS PINNED (T3.1): the column names below are
-- what a parallel lane's rollup SQL and fixture DDL are written
-- against. Do NOT rename anything here.
--
--   id             INTEGER PRIMARY KEY  (autoincrement — the rowid alias)
--   instance_id    TEXT        NULLABLE  (recorded, NEVER skipped)
--   site           TEXT        NOT NULL  (one of the eleven labels)
--   call_ordinal   INTEGER     NOT NULL  (process-local monotonic sequence)
--   model          TEXT        NULLABLE  (the model / cluster label)
--   input_tokens   INTEGER     NULLABLE
--   output_tokens  INTEGER     NULLABLE
--   total_tokens   INTEGER     NULLABLE
--   attempt        INTEGER     NOT NULL DEFAULT 1
--   usage_missing  BOOLEAN     NOT NULL DEFAULT FALSE
--   created_at     TIMESTAMP   NOT NULL
--
-- WHY THE NULLABLE SHAPE (D3.3):
--   * A NULL ``instance_id`` row is RECORDED, never skipped — a
--     skipped row corrupts the global total while the per-instance
--     rollup (a recursive CTE over ``instances.parent_id``) excludes
--     NULLs.
--   * The token columns are NULLABLE and the ``usage_missing`` flag
--     carries "this call reported no usage": the CALL is counted, its
--     tokens are never invented.
--
-- DUAL-DRIVER:
--   - SQLite (this file): applied by the .sql runner (the applied-version
--     ledger gates it).
--   - PostgreSQL: the .sql runner is a NO-OP on PG; a FRESH database
--     gets the table from ``SQLModel.metadata.create_all`` via the M1
--     SQLModel (registered before create_all in daemon/manager.py), and
--     an ALREADY-MIGRATED database gains it from the idempotent
--     ``CREATE TABLE IF NOT EXISTS`` leg in
--     ``daemon/manager.py::_ensure_postgres_columns``.
--   - Every string column is TEXT on both drivers (never VARCHAR).
--   - ``created_at`` is ``TIMESTAMP`` here (SQLite has no timestamptz
--     type; the column carries NUMERIC affinity on SQLite and the
--     values are UTC ISO-8601 strings). The PG mirror declares
--     ``TIMESTAMPTZ`` to match the model's ``DateTime(timezone=True)``.
--
-- EVERY CREATE CARRIES IF NOT EXISTS (mandatory): create_all may have
-- run first; IF NOT EXISTS keeps this file idempotent, and the applied
-- version ledger gates it a second time.
--
-- ROLLBACK POSTURE: additive only. DOWN drops the index and then the
-- table, in reverse order. No semicolon in any TRAILING (inline)
-- comment: the runner strips only full-line comments.

-- UP

CREATE TABLE IF NOT EXISTS llm_token_ledger (
    id INTEGER PRIMARY KEY,
    instance_id TEXT,
    site TEXT NOT NULL,
    call_ordinal INTEGER NOT NULL,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    attempt INTEGER NOT NULL DEFAULT 1,
    usage_missing BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_llm_token_ledger_instance_id
    ON llm_token_ledger (instance_id);

-- DOWN

DROP INDEX IF EXISTS idx_llm_token_ledger_instance_id;
DROP TABLE IF EXISTS llm_token_ledger;
