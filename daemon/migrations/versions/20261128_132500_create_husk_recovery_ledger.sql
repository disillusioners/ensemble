-- Migration: create the husk_recovery_ledger table
--           (never-dispatched husk recovery — Seam A / A-ledger)
-- Created: 2026-11-28
-- Phase: fix/never-dispatched-husk-recovery, sub-step A-0.
--
-- What lives here:
--   * ``husk_recovery_ledger`` — the APPEND-ONLY decision substrate
--     shared by the intake side (``kind='loss'``) and the recovery
--     lane (observe / act / refusal rows). One row per event.
--
-- ROW-SHAPE VOCABULARY (mirrored in BOTH this file AND
-- daemon/repositories/husk_recovery/models.py — keep both sides in
-- sync; the DB CHECK constraints below make the vocabulary
-- FAIL-CLOSED at the storage layer):
--   kind ∈ observed|loss|redispatched|nudged|notified|retired|
--          refused|terminalized                       (exactly 8; D3.11)
--   classification ∈ BY_DESIGN_IDLE|BY_DESIGN_IDLE_INFERRED|
--          PROTECTED_SURFACE|AMBIGUOUS_SURFACE|
--          UNRECOVERABLE_IDENTITY_LOST|UNRECOVERABLE_OWNER_GONE|
--          UNRECOVERABLE_DISPATCH_FAILING|
--          RECOVERABLE_REUSABLE_PAYLOAD_LOST|
--          RECOVERABLE_RECONSTRUCTABLE|RECOVERABLE_REDISPATCHABLE|
--          SESSION_IDLE_BY_DESIGN|COMPLETED_NOT_LANDED_CHILD|
--          ZOMBIE_TERMINALIZE_TO_MATCH|ZOMBIE_IDLE_SUSPECTED|
--          ZOMBIE_WITH_LIVE_CHILDREN|TORN_INSTANCE_WITHOUT_MAPPING|
--          TORN_SPOOL_PAYLOAD|TORN_STAMP_WITHOUT_SPOOL   (exactly 18; D3.8a)
--   actor ∈ intake|husk-recovery
-- ``HELD_USER_ORIGIN`` is RETIRED and is NOT in the classification
-- set. A NULL classification PASSES (the intake loss row carries
-- none); any other value is REFUSED.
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

CREATE TABLE IF NOT EXISTS husk_recovery_ledger (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    boot_id TEXT,
    engine_job_id TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('observed','loss','redispatched','nudged','notified','retired','refused','terminalized')),
    instance_id TEXT,
    agent_id TEXT,
    parent_id TEXT,
    source_id TEXT,
    identity_key TEXT,
    intent_kind TEXT,
    classification TEXT CHECK (classification IN ('BY_DESIGN_IDLE','BY_DESIGN_IDLE_INFERRED','PROTECTED_SURFACE','AMBIGUOUS_SURFACE','UNRECOVERABLE_IDENTITY_LOST','UNRECOVERABLE_OWNER_GONE','UNRECOVERABLE_DISPATCH_FAILING','RECOVERABLE_REUSABLE_PAYLOAD_LOST','RECOVERABLE_RECONSTRUCTABLE','RECOVERABLE_REDISPATCHABLE','SESSION_IDLE_BY_DESIGN','COMPLETED_NOT_LANDED_CHILD','ZOMBIE_TERMINALIZE_TO_MATCH','ZOMBIE_IDLE_SUSPECTED','ZOMBIE_WITH_LIVE_CHILDREN','TORN_INSTANCE_WITHOUT_MAPPING','TORN_SPOOL_PAYLOAD','TORN_STAMP_WITHOUT_SPOOL')),
    rule TEXT,
    evidence TEXT,
    actor TEXT,
    action TEXT,
    outcome TEXT,
    idempotency_key TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    error_class TEXT,
    detail TEXT
);

CREATE INDEX IF NOT EXISTS idx_husk_recovery_instance_created
    ON husk_recovery_ledger (instance_id, created_at);

CREATE INDEX IF NOT EXISTS idx_husk_recovery_kind_created
    ON husk_recovery_ledger (kind, created_at);

CREATE UNIQUE INDEX IF NOT EXISTS uq_husk_recovery_idempotency_key
    ON husk_recovery_ledger (idempotency_key)
    WHERE idempotency_key IS NOT NULL;

-- DOWN

DROP INDEX IF EXISTS uq_husk_recovery_idempotency_key;
DROP INDEX IF EXISTS idx_husk_recovery_kind_created;
DROP INDEX IF EXISTS idx_husk_recovery_instance_created;
DROP TABLE IF EXISTS husk_recovery_ledger;
