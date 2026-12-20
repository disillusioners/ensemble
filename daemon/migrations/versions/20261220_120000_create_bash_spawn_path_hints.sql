-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create bash_spawn_path_hints (the privacy-safe /tmp
--            path-hint ledger for bash-tool spawns)
-- Created: 2026-12-20
-- Commission: disk-watchdog-v2.1 (requirement A — the storage leg)
--
-- WHAT LIVES HERE (one table):
--   * ``bash_spawn_path_hints`` — at most ONE row per bash-tool spawn,
--     keyed by the spawn's ``tracking_id`` (the join key to
--     ``bash_spawn_registry``): the normalized ``/tmp`` paths the raw
--     command mentioned + the exec cwd, so a leftover /tmp entry can be
--     attributed to its owner instance AFTER the creator has exited.
--     Written in the SAME transaction as the spawn row
--     (BashSpawnRepository.insert_open_row), ONLY when there is something
--     to record. ``path_hints`` is JSONB on PG via create_all / JSON on
--     SQLite. NEVER the raw command: env-assignment values are dropped,
--     only strictly-under-/tmp normalized paths are kept.
--
-- Additive only. The DOWN block drops the table. No FK to
-- bash_spawn_registry (its 3-site index lockstep and no-mirror contract
-- stay intact); rows are pruned by age alongside the registry's reaped
-- rows (the retention window bounds the hint table).
--
-- DUAL-DRIVER NOTES
--   - SQLite (this file): runs via the .sql migration runner on every
--     startup (idempotent CREATE TABLE IF NOT EXISTS).
--   - PostgreSQL: brand-new table — created by
--     SQLModel.metadata.create_all from the BashSpawnPathHint model
--     (daemon/repositories/bash_spawn/models.py) via the late-import
--     block in daemon/manager.py. Brand-new table ⇒ NO
--     _ensure_postgres_columns mirror (api.py:975-976 convention).
--   - Index names are byte-identical to __table_args__ in
--     daemon/repositories/bash_spawn/models.py (3-site lockstep:
--     model / migration / storage test pack).
--
-- RUNTIME-SPLITTER NOTE (defensive):
--   Full-line ``--`` comments are stripped by the runner; inline
--   comments that contain a ``;`` character are NOT stripped. This
--   file uses no inline semicolons.

-- UP

CREATE TABLE IF NOT EXISTS bash_spawn_path_hints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracking_id TEXT NOT NULL,
    instance_id TEXT NOT NULL,
    cwd TEXT,
    path_hints JSON NOT NULL,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_bash_spawn_path_hints_tracking_id
    ON bash_spawn_path_hints (tracking_id);

CREATE INDEX IF NOT EXISTS idx_bash_spawn_path_hints_created_at
    ON bash_spawn_path_hints (created_at);

-- DOWN

DROP INDEX IF EXISTS idx_bash_spawn_path_hints_created_at;
DROP INDEX IF EXISTS uq_bash_spawn_path_hints_tracking_id;
DROP TABLE IF EXISTS bash_spawn_path_hints;
