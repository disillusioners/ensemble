-- Migration: create the instance_supersessions table
--           (chat-bound instance lifecycle — the dedicated supersession record)
-- Created: 2026-12-13
-- Phase: feature/chat-bound-instance-lifecycle, PHASE 1 (plan §11.2).
--
-- What lives here:
--   * ``instance_supersessions`` — the DEDICATED supersession record:
--     the state machine (``status``) + handle list
--     (``released_handles``) + the two routing facts
--     (predecessor/successor) + the binding key. ONE row per
--     supersession act; the ``instance_ops_audit`` row (action
--     ``instance_supersede``) is its ACT-SIDE MIRROR ONLY.
--
-- THE THREE RULES THIS SHAPE ENCODES (plan §8.5):
--   1. THE FENCE IS ROW EXISTENCE — a row for the predecessor fences
--      it whatever the status (pending is the in-flight tombstone,
--      committed is the settled act, error STILL FENCES). ``refused``
--      is NOT a member of this vocabulary — a refused act writes no
--      tombstone (``refused`` is a LEDGER outcome).
--   2. THE PARTIAL UNIQUE INDEX (predecessor_instance_id) WHERE
--      status='pending' IS THE IDEMPOTENCY + CONCURRENCY GUARD — two
--      in-flight tombstones for one predecessor are impossible.
--   3. THE STATUS CHECK IS MIRRORED MODEL-SIDE, BYTE-IDENTICALLY
--      (daemon/repositories/supersession/models.py — the husk-ledger
--      precedent with the model↔DDL equivalence pin).
--
-- DUAL-DRIVER NOTES: SQLite (this file) is the canonical DDL;
-- PostgreSQL gets the table from SQLModel.metadata.create_all with
-- the model as the canonical source. Every string column is TEXT
-- (never VARCHAR); JSON-shaped columns are TEXT on SQLite and JSONB
-- on PG via the shared JSONBType. No FOREIGN KEY (rollback-inert).
--
-- EVERY CREATE CARRIES IF NOT EXISTS (mandatory): create_all may
-- have run first; IF NOT EXISTS keeps this file idempotent.
--
-- ROLLBACK POSTURE: additive only. DOWN drops the indexes and then
-- the table, in reverse order. No semicolon in any TRAILING
-- (inline) comment: the runner strips only full-line comments.

-- UP

CREATE TABLE IF NOT EXISTS instance_supersessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    settled_at TEXT,
    predecessor_instance_id TEXT NOT NULL,
    successor_instance_id TEXT NOT NULL,
    binding_source_id TEXT NOT NULL,
    binding_external_user_id TEXT NOT NULL,
    released_handles TEXT,
    forwarded_chat_rows INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    CHECK (status IN ('pending','committed','error'))
);

CREATE INDEX IF NOT EXISTS idx_instance_supersessions_pred
    ON instance_supersessions (predecessor_instance_id);

CREATE UNIQUE INDEX IF NOT EXISTS uq_instance_supersessions_pred_pending
    ON instance_supersessions (predecessor_instance_id) WHERE status='pending';

CREATE INDEX IF NOT EXISTS idx_instance_supersessions_pending
    ON instance_supersessions (status, created_at) WHERE status='pending';

-- DOWN

DROP INDEX IF EXISTS idx_instance_supersessions_pending;
DROP INDEX IF EXISTS uq_instance_supersessions_pred_pending;
DROP INDEX IF EXISTS idx_instance_supersessions_pred;
DROP TABLE IF EXISTS instance_supersessions;
