-- Migration: add renderer + conversion-pending columns to live_view_interactive_views
-- Created: 2026-12-21
--
-- DUAL-DRIVER NOTE (mirrors the source_configs.system_owned precedent):
--   Fresh PostgreSQL databases get the ``renderer``, ``conversion_pending_since``
--   and ``converted_at`` columns from the ``LiveViewInteractiveView`` model via
--   ``SQLModel.metadata.create_all``. EXISTING PostgreSQL databases get them
--   from the idempotent boot-ensure entry in
--   ``EnsembleManager._ensure_postgres_columns`` (daemon/manager.py) —
--   the .sql migration runner is SQLite-only and never runs this file on
--   PostgreSQL. This file is the persistent record for the SQLite path.
--   Comments only above: the UP/DOWN statements below are the SQLite
--   statements and are unchanged.

-- UP

ALTER TABLE live_view_interactive_views ADD COLUMN renderer TEXT;
ALTER TABLE live_view_interactive_views ADD COLUMN conversion_pending_since TEXT;
ALTER TABLE live_view_interactive_views ADD COLUMN converted_at TEXT;

-- DOWN

ALTER TABLE live_view_interactive_views DROP COLUMN renderer;
ALTER TABLE live_view_interactive_views DROP COLUMN conversion_pending_since;
ALTER TABLE live_view_interactive_views DROP COLUMN converted_at;
