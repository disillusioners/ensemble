-- Migration: add live_view_interactive_qa_detail
-- Created: 2026-12-14

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_question_details (
    view_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    detail TEXT,
    detail_visibility TEXT NOT NULL DEFAULT 'collapsed',
    PRIMARY KEY (view_id, question_id)
);

CREATE TABLE IF NOT EXISTS live_view_interactive_view_notify_state (
    view_id TEXT NOT NULL PRIMARY KEY,
    last_notified_hash TEXT,
    last_notified_at TEXT
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_question_details;
DROP TABLE IF EXISTS live_view_interactive_view_notify_state;
