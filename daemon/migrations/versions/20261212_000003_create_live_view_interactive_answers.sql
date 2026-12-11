-- Migration: create live_view_interactive_answers
-- Created: 2026-12-12

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_answers (
    id TEXT PRIMARY KEY,
    view_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    answer_json TEXT,
    saved_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_live_view_interactive_answers_view_question
    ON live_view_interactive_answers(view_id, question_id);

-- DOWN

DROP INDEX IF EXISTS uq_live_view_interactive_answers_view_question;
DROP TABLE IF EXISTS live_view_interactive_answers;
