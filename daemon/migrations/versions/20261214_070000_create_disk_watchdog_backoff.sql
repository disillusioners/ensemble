-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create disk_watchdog_backoff (the K2 post-void retry backoff)
-- Created: 2026-12-14
-- Commission: system-disk-metric-alert (disk-watchdog) — Phase K2
--
-- WHAT LIVES HERE (one table):
--   * ``disk_watchdog_backoff`` — ONE row per population: the wall-clock
--     ``until_ts`` before which a retry dispatch is REFUSED. The lane
--     anchor row was the ONLY retry backoff; voiding it on a failed lane
--     (so the spurious 24 h rule-6 bar clears) would otherwise
--     re-dispatch every tick (~60 s) with a CRITICAL each cycle. A TABLE,
--     not memory — the backoff survives a daemon restart.
--
-- Additive only. The DOWN block drops the table.

-- UP
CREATE TABLE IF NOT EXISTS disk_watchdog_backoff (
    population TEXT PRIMARY KEY,
    until_ts TEXT NOT NULL
);

-- DOWN
DROP TABLE IF EXISTS disk_watchdog_backoff;
