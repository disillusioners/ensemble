-- Migration: add detail_short column to live_view_interactive_question_details
-- Created: 2026-12-19
--
-- DUAL-DRIVER NOTE (mirrors the source_configs.system_owned precedent):
--   Fresh PostgreSQL databases get the ``detail_short`` column from the
--   ``LiveViewInteractiveQuestionDetail`` model via
--   ``SQLModel.metadata.create_all``. EXISTING PostgreSQL databases get
--   it from the idempotent boot-ensure entry in
--   ``EnsembleManager._ensure_postgres_columns`` (daemon/manager.py) —
--   the .sql migration runner is SQLite-only and never runs this file on
--   PostgreSQL. This file is the persistent record for the SQLite path.
--   Comments only above: the UP/DOWN statements below are the SQLite
--   statements and are unchanged.

-- UP

ALTER TABLE live_view_interactive_question_details ADD COLUMN detail_short TEXT;

-- DOWN

ALTER TABLE live_view_interactive_question_details DROP COLUMN detail_short;
