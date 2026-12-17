-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create disk_watchdog_lane_state (the anti-runaway state)
-- Created: 2026-12-17
-- Commission: disk-cleanup-v2 (disk watchdog trigger matrix)
--
-- WHAT LIVES HERE (one table):
--   * ``disk_watchdog_lane_state`` — ONE row per population: the
--     consecutive no-op streak, the last lane's ref/outcome/reclaimed
--     bytes, and the next automatic dispatch deadline. The settle
--     (lane_state.record_outcome) writes it once per lane; the spacing
--     gate reads it before every automatic dispatch. A TABLE, not
--     memory — the deadline survives a daemon restart.
--
-- Additive only. The DOWN block drops the table.

-- UP
CREATE TABLE IF NOT EXISTS disk_watchdog_lane_state (
    population TEXT PRIMARY KEY,
    consecutive_noop_lanes INTEGER NOT NULL DEFAULT 0,
    last_lane_ref TEXT NOT NULL DEFAULT '',
    last_outcome TEXT NOT NULL DEFAULT 'unknown',
    last_reclaimed_bytes INTEGER NOT NULL DEFAULT 0,
    next_auto_dispatch_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

-- DOWN
DROP TABLE IF EXISTS disk_watchdog_lane_state;
