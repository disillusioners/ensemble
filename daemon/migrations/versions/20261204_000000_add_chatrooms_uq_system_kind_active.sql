-- Migration: 20261204_000000_add_chatrooms_uq_system_kind_active
-- Created: 2026-12-04
-- Author: system
-- MANUAL: TRUE
-- Description:
--   SYSTEM-LEVEL COMMISSION #2 (leader ruling D2 / D-XR-14): at most ONE
--   ACTIVE system room per system_kind — the DB-level race backstop for
--   the global Ari-room materialization. Partial: NULL system_kind rows
--   (every ordinary room) and CLOSED system rows (retired legacy rooms)
--   are excluded, so ordinary traffic can never collide and a post-GC
--   re-materialization stays possible.
--
--   CANONICAL DDL ONLY — THIS FILE IS NEVER AUTO-APPLIED. The MANUAL
--   marker makes the migration runner SKIP it (daemon/migrations/
--   runner.py:133 parses the marker; :858-869 skips such files in
--   run_pending_migrations). That is deliberate: the runner's
--   idempotent-error swallow list (runner.py:678-721) does NOT cover a
--   unique violation, so an auto-applied CREATE UNIQUE INDEX on a
--   database holding >=2 ACTIVE ari_room rows would raise, and
--   manager.py:1123 calls run_pending_migrations() with NO try/except =>
--   THE DEV BOOT WOULD ABORT.
--
--   The index is actually created by the GUARDED live creation
--   (InstanceManager._ensure_system_room_unique_index, daemon/manager.py):
--   its own transaction, a SAVEPOINT, the duplicate-rows failure
--   CONTAINED with a loud structured warning
--   ("... conflicting_active_system_kind_rows=N reconcile required"),
--   and a re-attempt at the end of a successful legacy reconcile
--   (Phase 3). Apply this file BY HAND only after the reconcile has
--   retired the duplicate rows.
--
--   House precedent for a MANUAL-only artefact: the runner's own
--   docstring names 20260621_000002_drop_legacy_completion_columns.sql;
--   20260927_000001_create_maintenance_runs_table.sql is the
--   "CANONICAL DOC ONLY" precedent.
--
--   Rollback: drop the index live on both drivers (additive-only).
--   PostgreSQL DOWN (manual — _ensure_postgres_columns is ensure-only):
--     DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;

-- UP
CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active
    ON chatrooms (system_kind)
    WHERE system_kind IS NOT NULL AND state = 'active';

-- DOWN
DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;
