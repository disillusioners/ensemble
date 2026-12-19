-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create satellite_audit_events (satellite ensure audit ledger)
-- Created: 2026-12-19
-- Commission: satellites-build (kingdom-node start-time ensure — ops/audit slice)
--
-- WHAT LIVES HERE (one table):
--   * ``satellite_audit_events`` — one row per satellite-ensure ACTION:
--     the audit-before-signal ``kill-pending`` write-ahead row, its
--     terminal ``killed`` / ``port-still-occupied`` counterpart, the
--     pre-probe refusals (``refused-predicate:*``), the start outcomes
--     (``started:ok`` / ``started:lost-race`` / ``started:exited:<code>``
--     / ``start-refused:<reason>``), ``ensure:interrupted`` and
--     ``skipped-gate``. Timestamps are ISO-8601 TEXT (the notify_audit /
--     instance_ops_audit lineage) so no naive-timestamp timezone shift can
--     occur. The occupant surface is SECRET-FREE BY CONSTRUCTION: exe +
--     argv0 + a sha256 of the raw cmdline — never the raw argv, never an
--     environment value.
--
-- Additive only. The DOWN block drops the table. No FK (rollback-inert;
-- POK-tables posture); no extra indexes beyond the PK.
-- The PG boot path materializes this table via the pre-create_all model
-- registration in daemon/manager.py (SQLModel.metadata.create_all is the
-- PG source of truth); this file is the SQLite path's persistent record.

-- UP
CREATE TABLE IF NOT EXISTS satellite_audit_events (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    verb TEXT NOT NULL,
    outcome TEXT NOT NULL,
    declared_port INTEGER,
    deployment_name TEXT NOT NULL,
    env_name TEXT,
    env_source TEXT,
    install_root TEXT,
    occupant_pid INTEGER,
    occupant_starttime INTEGER,
    occupant_exe TEXT,
    occupant_argv0 TEXT,
    occupant_cmdline_sha256 TEXT,
    occupant_cwd TEXT,
    occupant_attribution TEXT,
    occupant_cgroup_leaf TEXT,
    probe_outcome TEXT,
    detail TEXT NOT NULL DEFAULT '{}',
    actor TEXT NOT NULL DEFAULT 'kingdom-node',
    created_at TEXT NOT NULL
);

-- DOWN
DROP TABLE IF EXISTS satellite_audit_events;
