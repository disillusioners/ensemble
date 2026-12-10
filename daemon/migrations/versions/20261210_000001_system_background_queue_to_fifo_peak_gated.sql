-- Migration: convert system_background_queue to FIFO + peak-gated
-- Created: 2026-12-10
-- Author: system
-- Description:
--   Converts the reserved ``system_background_queue`` from a ``background``
--   queue (which only processes when ALL projects are idle) to a ``fifo``
--   queue that does NOT pull during blueprint peak hours (Settings ->
--   Blueprint peak hours). The legacy ``task.is_background`` flag is
--   cleared for tasks whose linked JobItem sits on that queue, since the
--   queue is no longer a background queue.
--
--   The migration is idempotent by its WHERE guards: a second apply
--   matches zero rows on both statements.
--
--   Post-migration, new projects are provisioned with
--   ``queue_type='fifo'`` (see ``auto_provision_system_queues``).
--
-- DUAL-DRIVER NOTES:
--   This .sql is applied by MigrationRunner ONLY when the engine dialect
--   is SQLite. Existing PostgreSQL databases receive the equivalent
--   UPDATE statements from ``EnsembleManager._ensure_postgres_columns``
--   in ``daemon/manager.py`` (the .sql runner is a NO-OP on PostgreSQL).
--   The two statements are kept byte-identical so the two paths converge
--   on the same final state.

-- UP

-- Convert system_background_queue from background to FIFO.
UPDATE job_queues
SET queue_type = 'fifo',
    description = 'System background queue - FIFO' || char(59) || ' does not pull during blueprint peak hours (Settings -> Blueprint peak hours)'
WHERE queue_name = 'system_background_queue'
  AND queue_type = 'background';

-- Clear is_background for tasks linked to system_background_queue.
UPDATE task
SET
    is_background = FALSE
WHERE task.is_background = TRUE
  AND EXISTS (
      SELECT 1 FROM job_queue_items ji
      JOIN job_queues q ON ji.queue_id = q.queue_id
      WHERE ji.job_id = task.work_id
        AND q.queue_name = 'system_background_queue'
        AND ji.deleted_at IS NULL
  );

-- DOWN

-- Restore system_background_queue to background.
UPDATE job_queues
SET queue_type = 'background',
    description = 'System background queue - only processes when ALL projects are idle'
WHERE queue_name = 'system_background_queue'
  AND queue_type = 'fifo';

-- Re-flag is_background for tasks linked to system_background_queue.
UPDATE task
SET is_background = TRUE
WHERE task.is_background = FALSE
  AND EXISTS (
      SELECT 1 FROM job_queue_items ji
      JOIN job_queues q ON ji.queue_id = q.queue_id
      WHERE ji.job_id = task.work_id
        AND q.queue_name = 'system_background_queue'
        AND ji.deleted_at IS NULL
  );
