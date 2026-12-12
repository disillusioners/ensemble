-- Migration: create live_view_interactive_views
-- Created: 2026-12-12

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_views (
    id TEXT PRIMARY KEY,
    root_name TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    title TEXT NOT NULL,
    creator_agent_id TEXT NOT NULL,
    creator_instance_id TEXT NOT NULL,
    project_id TEXT,
    write_token_hash TEXT NOT NULL,
    notified_at TEXT,
    notify_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_views;
