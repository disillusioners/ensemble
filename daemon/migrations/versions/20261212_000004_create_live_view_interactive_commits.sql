-- Migration: create live_view_interactive_commits
-- Created: 2026-12-12

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_commits (
    id TEXT PRIMARY KEY,
    view_id TEXT NOT NULL,
    committed_at TEXT NOT NULL,
    answer_set_hash TEXT NOT NULL,
    answer_count INTEGER NOT NULL
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_commits;
