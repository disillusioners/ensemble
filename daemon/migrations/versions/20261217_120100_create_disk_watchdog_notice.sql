-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create disk_watchdog_notice (the durable notice ledger)
-- Created: 2026-12-17
-- Commission: disk-cleanup-v2 (disk watchdog trigger matrix)
--
-- WHAT LIVES HERE (one table):
--   * ``disk_watchdog_notice`` — ONE append-only row per emitted
--     notice: the critical human alert (rate-limited to one per 6 h)
--     and the owner tap (one per owner per 6 h). The rate limits read
--     the latest matching row, so they survive a daemon restart.
--     ``payload`` is JSONB on PG via create_all / JSON on SQLite.
--
-- Additive only. The DOWN block drops the table.

-- UP
CREATE TABLE IF NOT EXISTS disk_watchdog_notice (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    population TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    notified_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    payload JSON
);

CREATE INDEX IF NOT EXISTS idx_disk_watchdog_notice_kind_population_notified
    ON disk_watchdog_notice (kind, population, notified_at);

CREATE INDEX IF NOT EXISTS idx_disk_watchdog_notice_kind_subject_notified
    ON disk_watchdog_notice (kind, subject, notified_at);

-- DOWN
DROP INDEX IF EXISTS idx_disk_watchdog_notice_kind_subject_notified;
DROP INDEX IF EXISTS idx_disk_watchdog_notice_kind_population_notified;
DROP TABLE IF EXISTS disk_watchdog_notice;
