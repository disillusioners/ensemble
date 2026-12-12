-- Migration: create live_view_interactive_questions
-- Created: 2026-12-12

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_questions (
    id TEXT PRIMARY KEY,
    view_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    question_text TEXT NOT NULL,
    answer_type TEXT NOT NULL,
    required INTEGER NOT NULL DEFAULT 0,
    recommended_option TEXT,
    options_json TEXT,
    created_at TEXT NOT NULL
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_questions;
