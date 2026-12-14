-- Migration: create live_view_interactive_question_embeds
-- Created: 2026-12-14

-- UP

CREATE TABLE IF NOT EXISTS live_view_interactive_question_embeds (
    view_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    embed_index INTEGER NOT NULL,
    html TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    byte_len INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (view_id, question_id, embed_index)
);

-- DOWN

DROP TABLE IF EXISTS live_view_interactive_question_embeds;
