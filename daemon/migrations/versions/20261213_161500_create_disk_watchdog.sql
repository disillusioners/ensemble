-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create the disk_watchdog tables (system disk metric + alert)
-- Created: 2026-12-13
-- Commission: system-disk-metric-alert (disk-watchdog, DATA lane)
--
-- WHAT LIVES HERE (four tables, ONE additive migration):
--   * ``disk_watchdog_sample``      — ONE append-only row per
--     (mount, sample tick): size/used/avail bytes + the derived
--     ``used_ratio``. The time-series spine the thresholds read.
--   * ``disk_watchdog_lane_anchor`` — the durable record that a lane
--     was DISPATCHED for a population at a time, with the lane
--     reference. The (kind, population, dispatched_at) index serves
--     the dedupe read ("was a lane already dispatched for this
--     population in this window?").
--   * ``disk_watchdog_watcher``     — the roster of watching
--     instances with the ``active`` liveness flag (+ timestamps).
--   * ``disk_watchdog_alert``       — ONE append-only row per
--     threshold crossing: severity/state/observed ratio/avail bytes
--     + a free-form JSON payload. NO CHECK constraints: the tables
--     are dumb stores; the service owns the vocabulary.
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
--   sorts lexicographically — which IS chronological — and the
--   session timezone cannot move a digit.
--
-- WHY BYTE COUNTERS ARE INTEGER (BIGINT on PG):
--   The models declare ``BigInteger``; BIGINT in the SQLModel maps
--   to BigInteger on PG (``int8``), INTEGER on SQLite — which is a
--   64-bit affinity for the create/insert path. ``size_bytes`` /
--   ``used_bytes`` / ``avail_bytes`` / ``avail`` exceed PG INTEGER
--   (2^31-1 ≈ 2.1 GiB) on any real volume (the maintenance_runs
--   BigInteger precedent, incident 2026-09-28).
--
-- WHY THE ALERT PAYLOAD COLUMN IS ``JSON`` AND NOT ``JSONB``:
--   The model's ``payload`` uses
--   ``daemon.repositories.infra.types.JSONBType`` — JSONB on
--   PostgreSQL, JSON on SQLite. Raw PG JSONB breaks the SQLite
--   create_all path, so this SQLite-side record spells it ``JSON``
--   (the ``maintenance_task_ledger.evidence_json`` precedent).
--
-- WHY ``active`` IS INTEGER NOT NULL DEFAULT 1:
--   The model's ``active`` is ``Boolean`` (PG native BOOLEAN via
--   create_all; SQLite INTEGER 0|1 via type affinity — the
--   resource_monitor ``estimated``/``enabled`` precedent; an Integer
--   override on the model side caused the PG DatatypeMismatch
--   incident 2026-10-19). A roster row without a liveness flag is
--   meaningless, so it is NOT NULL and defaults to active.
--
-- WHY EVERY CREATE CARRIES IF NOT EXISTS (MANDATORY):
--   On the boot path ``SQLModel.metadata.create_all(self._engine)``
--   runs FIRST and the migration runner applies this file IMMEDIATELY
--   AFTER it. By the time this file is applied, create_all has already
--   created the tables AND their indexes. A bare CREATE would
--   therefore raise "already exists" on the SQLite boot path.
--
-- POSTGRESQL GETS THE SCHEMA FROM create_all:
--   The .sql migration runner applies .sql files ONLY on SQLite — the
--   runner is a NO-OP on PostgreSQL. On PG the schema comes from
--   ``SQLModel.metadata.create_all`` with the four models in
--   ``daemon/models/disk_watchdog.py`` as the canonical source. The
--   models are registered into the metadata by the late-import block
--   in ``daemon/manager.py`` BEFORE create_all (the app_settings /
--   resource_monitor / board precedent). These are brand-new tables,
--   so they need NO ``_ensure_postgres_columns`` mirror entries.
--
-- ADDITIVE ONLY (rollback-safe):
--   No DROP of any pre-existing table, no ALTER of any pre-existing
--   table, no data backfill. The DOWN section drops ONLY what the UP
--   created, in reverse order.
--
-- THE INDEX NAMES ARE THE CONTRACT:
--   ``idx_disk_watchdog_sample_ts``,
--   ``idx_disk_watchdog_lane_anchor_kind_population_dispatched`` and
--   ``idx_disk_watchdog_watcher_instance_active`` are byte-identical
--   to the models' ``__table_args__`` (the house 3-site index
--   lockstep precedent: resource_monitor / maintenance_task_ledger).
--
-- RUNTIME-SPLITTER NOTE (defensive):
--   Full-line ``--`` comments are stripped by the runner before the
--   statement split, and inline (trailing) comments are left alone --
--   a semicolon inside an inline comment corrupts the statement
--   boundaries. THE INVARIANT THIS FILE UPHOLDS: no INLINE (trailing)
--   comment carries a semicolon. Semicolons appear ONLY as statement
--   terminators on DDL lines.

-- UP

CREATE TABLE IF NOT EXISTS disk_watchdog_sample (
    -- SQLite-friendly autoincrement serial. PG mirror uses BIGSERIAL.
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mount TEXT NOT NULL,
    -- Naive-UTC ISO-8601 — the sample tick.
    ts TEXT NOT NULL,
    -- BIGINT in the SQLModel (PG int8); INTEGER on SQLite (64-bit affinity).
    size_bytes INTEGER NOT NULL,
    used_bytes INTEGER NOT NULL,
    avail_bytes INTEGER NOT NULL,
    used_ratio REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_disk_watchdog_sample_ts
    ON disk_watchdog_sample (ts);

CREATE TABLE IF NOT EXISTS disk_watchdog_lane_anchor (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    population TEXT NOT NULL,
    dispatched_at TEXT NOT NULL,
    lane_ref TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_disk_watchdog_lane_anchor_kind_population_dispatched
    ON disk_watchdog_lane_anchor (kind, population, dispatched_at);

CREATE TABLE IF NOT EXISTS disk_watchdog_watcher (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instance_id TEXT NOT NULL,
    -- Model column is Boolean (PG BOOLEAN; SQLite INTEGER 0|1 affinity).
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_disk_watchdog_watcher_instance_active
    ON disk_watchdog_watcher (instance_id, active);

CREATE TABLE IF NOT EXISTS disk_watchdog_alert (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    severity TEXT NOT NULL,
    state TEXT NOT NULL,
    ratio REAL NOT NULL,
    -- BIGINT in the SQLModel (PG int8); INTEGER on SQLite (64-bit affinity).
    avail INTEGER NOT NULL,
    -- JSONBType: JSONB on PG via create_all; JSON on SQLite.
    payload JSON
);

-- DOWN

DROP TABLE IF EXISTS disk_watchdog_alert;
DROP INDEX IF EXISTS idx_disk_watchdog_watcher_instance_active;
DROP TABLE IF EXISTS disk_watchdog_watcher;
DROP INDEX IF EXISTS idx_disk_watchdog_lane_anchor_kind_population_dispatched;
DROP TABLE IF EXISTS disk_watchdog_lane_anchor;
DROP INDEX IF EXISTS idx_disk_watchdog_sample_ts;
DROP TABLE IF EXISTS disk_watchdog_sample;
