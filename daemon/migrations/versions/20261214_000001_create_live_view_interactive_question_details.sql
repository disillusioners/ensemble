-- Migration: create live_view_interactive_question_details
-- Created: 2026-12-14

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_question_details (
    view_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    detail TEXT,
    detail_visibility TEXT NOT NULL DEFAULT 'collapsed',
    PRIMARY KEY (view_id, question_id)
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_question_details;
