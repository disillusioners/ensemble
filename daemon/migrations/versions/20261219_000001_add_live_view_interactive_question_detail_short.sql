-- Migration: add detail_short column to live_view_interactive_question_details
-- Created: 2026-12-19

-- UP

ALTER TABLE live_view_interactive_question_details ADD COLUMN detail_short TEXT;

-- DOWN

ALTER TABLE live_view_interactive_question_details DROP COLUMN detail_short;
