-- Migration: add processed_external_messages spool columns
--           (never-dispatched husk recovery — Seam A / A2)
-- Created: 2026-11-28
-- Phase: fix/never-dispatched-husk-recovery, sub-step A-2.
--
-- What lives here:
--   * ``payload``      — the inbound message (JSONB on PG, JSON/TEXT on
--                        SQLite), NULL after a delivery commit (R1).
--   * ``state``        — marked | enqueued | lost (tri-state spool).
--   * ``instance_id``  — best-effort pointer to the handling instance.
--   * ``updated_at``   — ISO-8601 UTC of the last state transition.
--   * ``edit_token``   — A5's edit discriminator (A2 adds the column and
--                        the token semantics in ``spool_inbound`` only).
--
-- W-3 — THE TWO-DEFAULT DIVERGENCE (deliberate, pinned by AC-A2.8):
--   The DB column default is 'enqueued' because a row that existed
--   BEFORE this migration was already handled by the pre-spool code and
--   MUST NOT be re-processed (it becomes a "dedup"). The ORM default is
--   'marked' (daemon/repositories/source/models.py) because a NEW row is
--   pending until a durable enqueue / live injection commits. Never
--   "fix" one default to match the other — the divergence IS the legacy
--   safety boundary.
--
-- DUAL-DRIVER NOTES: SQLite (this file) is the canonical DDL for a FRESH
--   database; the runner skips "duplicate column name" on a second apply
--   (idempotent UP). PostgreSQL gets the columns from SQLModel
--   create_all (the ProcessedMessage model carries them) on FRESH
--   databases. On an ALREADY-MIGRATED PG database these ADDED columns
--   are materialized by the boot mechanism
--   ``InstanceManager._ensure_postgres_columns`` (daemon/manager.py),
--   which mirrors all five ADD COLUMN statements with the same
--   'enqueued' default. The .sql runner itself is a NO-OP on PG.
--   Both halves are pinned by tests/unit/repositories/test_intake_spool.py.
--
-- No trailing-comment semicolons (the v0.29.3 fresh-SQLite boot lesson).
-- Teardown drops only the 5 columns this migration created, in reverse order.

-- UP

ALTER TABLE processed_external_messages ADD COLUMN payload JSONB;
ALTER TABLE processed_external_messages ADD COLUMN state TEXT NOT NULL DEFAULT 'enqueued';
ALTER TABLE processed_external_messages ADD COLUMN instance_id TEXT;
ALTER TABLE processed_external_messages ADD COLUMN updated_at TEXT;
ALTER TABLE processed_external_messages ADD COLUMN edit_token TEXT;

-- DOWN

ALTER TABLE processed_external_messages DROP COLUMN edit_token;
ALTER TABLE processed_external_messages DROP COLUMN updated_at;
ALTER TABLE processed_external_messages DROP COLUMN instance_id;
ALTER TABLE processed_external_messages DROP COLUMN state;
ALTER TABLE processed_external_messages DROP COLUMN payload;
