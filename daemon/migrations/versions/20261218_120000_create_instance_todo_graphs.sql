-- APPLY VIA THE MIGRATION RUNNER ONLY. Do NOT `psql -f` this file:
-- it contains an UP block AND a `-- DOWN` block; a literal psql run
-- executes BOTH (the additive statements, then the DOWN drops —
-- add-then-drop in one shot).
-- Migration: create instance_todo_graphs (durable per-instance todo store)
-- Created: 2026-12-18
-- Commission: todo-store-core (per-instance todo store persistence)
--
-- WHAT LIVES HERE (one table):
--   * ``instance_todo_graphs`` — ONE row per owning instance: the
--     frozen node-list snapshot (the plain dicts returned by
--     TodoGraphManager.get_all() — seven keys per node: id, index,
--     text, status, comment, next_ids, subtasks), the
--     optimistic-concurrency CAS ``version`` counter, and the
--     naive-UTC ISO-8601 ``updated_at`` stamp. The
--     PersistentTodoManager wrapper (daemon/services/todo_store.py)
--     writes it commit-before-ack: the DB is the source of truth and
--     the in-RAM TodoGraphManager is only a cache.
--
-- Additive only. The DOWN block drops the table. No FK (rollback-
-- inert; POK-tables posture); no extra indexes beyond the PK.

-- UP
CREATE TABLE IF NOT EXISTS instance_todo_graphs (
    instance_id TEXT PRIMARY KEY,
    graph JSON NOT NULL,
    version INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

-- DOWN
DROP TABLE IF EXISTS instance_todo_graphs;
