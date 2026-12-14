-- Migration: create live_view_interactive_view_notify_state
-- Created: 2026-12-14

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_view_notify_state (
    view_id TEXT NOT NULL PRIMARY KEY,
    last_notified_hash TEXT,
    last_notified_at TEXT
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_view_notify_state;
