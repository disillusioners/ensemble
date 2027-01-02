-- Migration: add quick-ref columns to board_items (board-quick-ref-ids)
-- Created: 2027-01-02
-- PRECONDITION: sqlite>=3.35.0
--
-- Adds two nullable TEXT columns to ``board_items``:
--   * quick_ref_job_id      — OPAQUE quick-reference pointer to the
--     RUNNING job the item describes (NOT a second linked-job list)
--   * quick_ref_instance_id — OPAQUE quick-reference pointer to the
--     RUNNING instance the item describes (NOT a second linked-job list)
-- NULL means no running item is attached. Opaque strings bounded to
-- 128 chars; no FK, no existence check, no validation.
--
-- PostgreSQL counterpart: columns arrive via
-- ``daemon/manager.py`` ``_ensure_postgres_columns`` (ALTER TABLE ...
-- ADD COLUMN IF NOT EXISTS) for existing PG databases, and via
-- ``SQLModel.metadata.create_all()`` for fresh PG databases (the
-- BoardItem SQLModel declaration at ``daemon/models/board.py``).

-- UP

ALTER TABLE board_items ADD COLUMN quick_ref_job_id TEXT;
ALTER TABLE board_items ADD COLUMN quick_ref_instance_id TEXT;

-- DOWN

ALTER TABLE board_items DROP COLUMN quick_ref_instance_id;
ALTER TABLE board_items DROP COLUMN quick_ref_job_id;
