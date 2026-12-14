"""SQLModel-based MessageQueue Repository implementation.

Size rationale (~1600 lines): every queue mutation path lives here so
the capture/DELETE disjunction (C7, audit-after-soak split, decision
(f)) cannot drift — capture_doomed_ids_and_audit() is the sync in-band
capture (returns the doomed list + audit line), delete_doomed_ids()
is the bounded chunked DELETE fired post-readyz. Both share the
session/engine handling, the stub-tested SQL shapes, and the
terminal-status filters; splitting the file would let a future editor
reunify capture+delete into one transaction — exactly the wedge this
split exists to prevent. Do NOT split."""


from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete as sql_delete, func, and_, or_, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select, col

from daemon.constants import TERMINAL_INSTANCE_STATUSES

def _receipt_preserve_arms_sql(engine: Engine) -> tuple[str, str]:
    """F3 receipt arms, gated on their backing tables being present.

    Production (SQLModel ``create_all`` / migrations) always carries both
    ``job_queue_items`` and ``event``. Minimal SQLite harnesses (and any
    legacy deployment whose schema predates them) may not — an
    unconditional join would turn the boot wipe into a hard
    ``OperationalError`` and wedge the boot (the very defect this lane
    exists to prevent). Degrade LOUDLY to the legacy predicate when a
    table is absent; the FP1/Event preserve arms are simply unavailable
    in that shape.
    """
    # Raw dialect SQL — NO ``sqlalchemy.inspect`` import: some hermetic
    # harnesses stub the sqlalchemy namespace module, and a lazy import
    # under that stub would break the boot wipe (the exact wedge class
    # this lane exists to prevent).
    # has_jobs / has_events default to "absent" ONLY on the verified
    # fact path (a successful probe that finds no row). A probe ERROR is
    # an UNKNOWN — it must NOT be conflated with verified absence, because
    # that silently drops both receipt arms and makes the MQ wipe weaker
    # than the task-side wipe (the asymmetry defect). On an error we mirror
    # the task side, which references job_queue_items and event
    # unconditionally, so the MQ keep-set stays a SUPERSET of the task
    # keep-set. If the tables are truly absent this surfaces as a louder
    # SQL error at wipe time instead of silent data loss.
    has_jobs = False
    has_events = False
    probe_errored = False
    try:
        dialect_name = getattr(getattr(engine, "dialect", None), "name", "")
        if dialect_name == "sqlite":
            probe_sql = (
                "SELECT 1 FROM sqlite_master "
                "WHERE type = 'table' AND name = :tname LIMIT 1"
            )
        else:
            probe_sql = (
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_name = :tname LIMIT 1"
            )
        # Use SQLAlchemy ``text()`` with a named bind so the placeholder is
        # translated to the dialect's paramstyle by SQLAlchemy's compiler.
        # ``exec_driver_sql`` hands the dict straight to the DBAPI driver,
        # which on psycopg3 (pyformat/positional) does NOT understand the
        # ``:name`` named form and raises SyntaxError — the live defect.
        # ``sqlalchemy.inspect`` stays unimported (hermetic harness stubs).
        from sqlalchemy import text as _text

        with engine.connect() as probe_conn:
            has_jobs = probe_conn.execute(
                _text(probe_sql), {"tname": "job_queue_items"}
            ).first() is not None
            has_events = probe_conn.execute(
                _text(probe_sql), {"tname": "event"}
            ).first() is not None
    except Exception as inspect_err:  # noqa: BLE001 — never wedge the wipe
        probe_errored = True
        logger.warning(
            "JOURNAL: receipt-arm table probe ERRORED (%s) — this is an "
            "UNKNOWN, not a verified absence. Mirroring the task side "
            "(which references job_queue_items and event unconditionally) "
            "so the MQ keep-set cannot be weaker than the task keep-set: "
            "treating BOTH tables as present. If the tables are truly "
            "absent this surfaces as a louder SQL error at wipe time, not "
            "silent data loss.",
            inspect_err,
        )
        has_jobs = True
        has_events = True
    if not has_jobs:
        logger.warning(
            "JOURNAL: job_queue_items table absent — the MQ wipe's FP1 "
            "preserve arm is unavailable (legacy predicate in force)"
        )
    if not has_events:
        logger.warning(
            "JOURNAL: event table absent — the MQ wipe's message_received "
            "receipt arm is unavailable (legacy predicate in force)"
        )
    fp1_arm = (
        " OR EXISTS ("
        "SELECT 1 FROM job_queue_items jqi "
        "JOIN task t_fp1 ON t_fp1.work_id = jqi.job_id "
        "WHERE t_fp1.message_id = message_queue.message_id "
        f"AND jqi.admission_state IN {active_admission_states_sql()} "
        "AND jqi.deleted_at IS NULL"
        ")"
    ) if has_jobs else ""
    event_arm = (
        " OR EXISTS ("
        "SELECT 1 FROM task t_ev "
        "WHERE t_ev.message_id = message_queue.message_id "
        "AND t_ev.status = 'pending' "
        "AND EXISTS ("
        "SELECT 1 FROM event e "
        "WHERE e.message_id = t_ev.message_id "
        "AND e.kind = 'message_received'"
        ")"
        ")"
    ) if has_events else ""
    return (fp1_arm, event_arm)

from daemon.repositories.job_queue.models import (
    active_admission_states_sql,
)
from daemon.services.timestamps import coerce_to_aware_utc, now_utc, now_utc_naive

from .models import MessageQueue, MessageStatus
# m1 (2026-10-03, report-delivery-bug-family) — shared helper for
# capping the doomed-id list in the wipe JOURNAL log. Imported
# lazily inside :meth:`clear_all` (a top-level import would create
# a circular dependency via ``daemon.services.task_processor`` ↔
# ``daemon.repositories.message_queue.__init__`` ↔ this module ↔
# ``daemon.repositories.task.repository`` — the import would fire
# while ``task.repository`` is still mid-initialization). The
# helper is a pure function with no DB dependencies so the
# late-bound import is safe.

# F-1 (durability-f1-f2 / phase1, plan §2c, §13c) — operator
# kill-switch that gates ONLY the arm-3 ``auto_continued_at`` arm
# of the ``clear_all`` 2-arm disjunction on the queue side.
# Default ON; ``=0`` disables arm 3, restoring the exact pre-F-1
# wipe predicate (arm 1 ``status IN ('running','paused')`` only).
# Read per wipe (NOT cached) so an operator flip takes effect on
# the next daemon restart. Mirrors the kill-switch on the
# task-repository side.
MESSAGE_QUEUE_BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV = (
    "ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE"
)


def _message_queue_boot_auto_continued_preserve_enabled() -> bool:
    """Per-wipe kill-switch read (queue side).

    Returns ``True`` unless the operator has explicitly set
    ``ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE=0``. The default is ON.
    """
    return (
        os.environ.get(
            MESSAGE_QUEUE_BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV, "1"
        ) != "0"
    )

# Configuration constants
MESSAGE_TIMEOUT_SECONDS = 3600  # 1 hour

logger = logging.getLogger(__name__)

# Sentinel for an *omitted* boot_epoch argument (legacy / sync /
# test callers). Distinct from an explicitly-passed None.
_BOOT_EPOCH_UNSET = object()


def _coerce_datetime(value: Any) -> datetime | None:
    """Coerce a RETURNING column value to a ``datetime`` (or ``None``).

    - ``None`` passes through.
    - ``datetime`` instances pass through (PostgreSQL native).
    - ISO-8601 strings (SQLite storage format) are parsed; values
      without a timezone offset are assumed UTC (the documented
      policy in ``daemon.services.timestamps`` — the model writes
      naive-UTC digits into the naive timestamp columns).
    """
    if value is None or isinstance(value, datetime):
        return value
    raw = str(value)
    # Python's fromisoformat accepts "+00:00" suffixes in 3.11+ but
    # not "Z"; normalise "Z" -> "+00:00" for cross-version safety.
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    # Shared assume-UTC companion (tz fix).
    return coerce_to_aware_utc(dt)


def _coerce_json(value: Any, *, as_dict: bool = False, as_list: bool = False) -> Any:
    """Coerce a RETURNING JSON column value to its expected Python type.

    - ``None`` passes through.
    - ``dict`` / ``list`` (PostgreSQL native) pass through.
    - JSON-encoded strings (SQLite storage format) are parsed. If
      the column is empty text (some SQLite/JSON adapter edge
      cases) we treat it as the default — empty dict for
      ``message_metadata``, ``None`` for ``images`` — matching
      the model's declared defaults.
    """
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    raw = str(value)
    if raw == "":
        return {} if as_dict else (None if as_list else None)
    parsed = json.loads(raw)
    if as_dict and not isinstance(parsed, dict):
        return {}
    if as_list and not isinstance(parsed, list):
        return None
    return parsed


class SQLModelMessageQueueRepository:
    """SQLModel-based MessageQueue repository for queue operations."""
    
    def __init__(self, engine: Engine):
        """Initialize repository with a database engine."""
        self.engine = engine

    # --------------------------------------------------------
    # CREATE
    # --------------------------------------------------------

    def enqueue(
        self,
        instance_id: str,
        content: str,
        source: str,
        priority: int = 1,
        max_retries: int = 5,
        message_metadata: dict[str, Any] | None = None,
        message_id: str | None = None,
        images: list[str] | None = None,
    ) -> MessageQueue:
        """Add a message to the queue.

        WARNING: delivery is task-driven only — a task-less insert sits at
        READY forever (Stage-0 ``child_report_check:`` wedge, d5e6adee
        strands a root at WAITING_CHILDREN). Mint row + delivery Task
        in the SAME transaction.
        """
        message_id = message_id or str(uuid.uuid4())
        
        message = MessageQueue(
            message_id=message_id,
            instance_id=instance_id,
            content=content,
            source=source,
            status=MessageStatus.READY.value,
            priority=priority,
            max_retries=max_retries,
            message_metadata=message_metadata or {},
            images=images,
            # Naive-UTC digits for the naive enqueued_at column
            # (DC-A fix).
            enqueued_at=now_utc_naive(),
        )

        with Session(self.engine) as session:
            session.add(message)
            session.commit()
            session.refresh(message)

        return message

    # --------------------------------------------------------
    # READ
    # --------------------------------------------------------

    def get(self, message_id: str) -> MessageQueue | None:
        """Get a message by ID."""
        with Session(self.engine) as session:
            return session.get(MessageQueue, message_id)

    def get_by_instance(self, instance_id: str) -> list[MessageQueue]:
        """Get all messages for an instance."""
        with Session(self.engine) as session:
            stmt = select(MessageQueue).where(
                MessageQueue.instance_id == instance_id
            ).order_by(col(MessageQueue.enqueued_at).desc())
            return list(session.exec(stmt))

    def get_by_id(self, message_id: str) -> MessageQueue | None:
        """Get a message by ID (alias for get)."""
        return self.get(message_id)

    # --------------------------------------------------------
    # F-2 PREFIX ledger (durability-f1-f2 / phase2 task 2.3)
    # --------------------------------------------------------

    def find_wake_already_delivered_evidence(
        self, parent_id: str, child_id: str
    ) -> bool:
        """Queue-side PREFIX ledger check — operative cross-path dedup.

        F-2 (durability-f1-f2 / phase2 task 2.3). Returns ``True`` if any
        ``MessageQueue`` row exists with
        ``instance_id = :parent_id AND source LIKE
        'internal_report:{child_id}:%' AND status IN
        ('ready', 'processing', 'completed')``.

        **This is the OPERATIVE cross-path dedup** (per
        ``decisions.md §14a`` W-1 LOCKED to fallback (ii)). The
        exact-id equality at ``child_reports.py:3498-3507`` is the
        natural-path-only check; the PREFIX ledger is the cross-path
        check that survives the F-2 wedge's id-space mismatch
        (``BaseMessage.id`` vs ``MessageQueue.message_id``).

        Precedent commits: ``dfac6ff0`` and ``000f39db``
        ("prefix-match internal_report:{child}:% for delivery
        evidence"). The parent-history-side PREFIX check lives in
        ``daemon/services/report_delivery_ledger.py`` (task 2.4).

        Args:
            parent_id: The parent instance ID (the ``MessageQueue``
                row's ``instance_id`` column).
            child_id: The child instance ID (the source-suffix
                segment after ``internal_report:``).

        Returns:
            ``True`` if any delivery-evidence row matches the PREFIX
            (a parent-side ``internal_report:{child}:%`` row in a
            non-failed status); ``False`` otherwise.
        """
        with Session(self.engine) as session:
            stmt = (
                select(MessageQueue.message_id)
                .where(MessageQueue.instance_id == parent_id)
                .where(
                    MessageQueue.source.like(
                        f"internal_report:{child_id}:%"
                    )
                )
                .where(
                    MessageQueue.status.in_([
                        MessageStatus.READY.value,
                        MessageStatus.PROCESSING.value,
                        MessageStatus.COMPLETED.value,
                    ])
                )
                .limit(1)
            )
            row = session.exec(stmt).first()
            return row is not None

    # --------------------------------------------------------
    # MASKED-ENQUEUE OBSERVABILITY (Proposal B PR3 — RDRS lane 7)
    # --------------------------------------------------------

    def has_row_since(
        self,
        instance_id: str,
        since: datetime,
    ) -> bool:
        """Is there ANY queue row for ``instance_id`` at/after ``since``?

        The reconciliation sweep's D4(iii) MASKED-ENQUEUE probe
        (Proposal B PR3 — the design's §6): "an outstanding commission
        whose commissioning act left NO queue row at all" is the
        conservative signal that the enqueue was MASKED (the
        commissioning act was recorded but the message never reached a
        queue).

        The check is WHOLE-WINDOW (any source, any status): a
        per-source match would false-positive on every live-target
        inject (the ``send_message`` live-target sub-lane writes NO
        MessageQueue row), so only the absence of ALL rows in the
        window is treated as a signal.

        ``since`` is a NAIVE UTC datetime (``enqueued_at`` is a
        ``timestamp without time zone`` column — the PG-UTC
        convention: bind naive UTC, never a tz-aware value).

        Read-only; writes nothing.
        """
        if not instance_id:
            return False
        with Session(self.engine) as session:
            stmt = (
                select(MessageQueue.message_id)
                .where(MessageQueue.instance_id == instance_id)
                .where(MessageQueue.enqueued_at >= since)
                .limit(1)
            )
            row = session.exec(stmt).first()
            return row is not None

    # --------------------------------------------------------
    # DEQUEUE (get next ready message)
    # --------------------------------------------------------

    def dequeue(self, instance_id: str | None = None) -> MessageQueue | None:
        """Atomically claim and return the next ready message for processing.

        Selection criteria (a message is eligible when ALL are true):
        - ``status = 'ready'``
        - ``next_retry_at IS NULL OR next_retry_at <= now`` (due)
        - ``instance_id = :instance_id`` when provided

        Ordered by ``priority ASC, enqueued_at ASC``; ``LIMIT 1``.

        Atomic claim: ``UPDATE ... WHERE message_id = (SELECT ...) AND
        status = 'ready' RETURNING *``. The outer ``AND status = 'ready'``
        is the EvalPlanQual guard — under PostgreSQL READ COMMITTED, if
        a concurrent worker has already claimed the candidate row, the
        outer guard re-evaluates against the post-lock row state and the
        UPDATE matches zero rows. SQLite achieves the same end via
        write serialisation. Either way, at most one worker observes a
        non-None result for any given message.

        Returns:
            The claimed message in ``processing`` status, or ``None``
            if no eligible message is currently available.
        """
        # Naive-UTC digits (DC-A fix): bound into the naive
        # processing_started_at / last_activity_at columns and
        # compared against next_retry_at digits — all in the same
        # naive-UTC frame.
        now = now_utc_naive()

        # Subquery selects the next eligible message. Built with
        # string concatenation rather than SQLAlchemy ORM so the
        # ``ORDER BY priority ASC, enqueued_at ASC LIMIT 1`` semantics
        # are crystal-clear and identical between SQLite and PostgreSQL.
        select_parts = [
            "SELECT message_id FROM message_queue",
            "WHERE status = :status_ready",
            "AND (next_retry_at IS NULL OR next_retry_at <= :now)",
        ]
        params: dict[str, Any] = {
            "status_ready": MessageStatus.READY.value,
            "status_ready_guard": MessageStatus.READY.value,
            "status_processing": MessageStatus.PROCESSING.value,
            "now": now,
            "processing_started_at": now,
            "last_activity_at": now,
        }
        if instance_id is not None:
            select_parts.append("AND instance_id = :instance_id")
            params["instance_id"] = instance_id
        select_parts.append("ORDER BY priority ASC, enqueued_at ASC LIMIT 1")
        select_subquery = " ".join(select_parts)

        update_sql = (
            "UPDATE message_queue "
            "SET status = :status_processing, "
            "    processing_started_at = :processing_started_at, "
            "    last_activity_at = :last_activity_at "
            f"WHERE message_id = ({select_subquery}) "
            "  AND status = :status_ready_guard "
            "RETURNING *"
        )

        with self.engine.begin() as conn:
            row = conn.execute(text(update_sql), params).fetchone()
            if row is None:
                return None
            return self._row_to_message(row)

    def claim_specific(self, message_id: str) -> MessageQueue | None:
        """Atomically transition a specific message READY -> PROCESSING.

        Used by the message-processing pipeline: both WorkerPool and JobQueue
        dispatchers know which message_id they are about to process, so a
        "claim the next ready message" query (``dequeue``) is the wrong
        shape — the candidate message has already been dequeued into a Task
        row (WorkerPool) or the message_id is embedded in the JobQueue job
        (JobQueue). This method transitions a *known* message_id from
        READY (or RETRYING-due) to PROCESSING so the downstream
        ``complete()`` and ``fail()`` guards can fire.

        The status guard makes the transition a no-op if a concurrent
        actor already advanced the message to PROCESSING / COMPLETED /
        FAILED, which mirrors the EvalPlanQual defence used by
        ``dequeue()``. Returns ``None`` when the row does not exist or its
        current status is not ``ready`` / due ``retrying``.

        This was previously missing: messages stayed in READY forever
        because nothing transitioned them, so ``complete()`` (which
        requires ``status='processing'``) silently no-op'd, leaving
        ``pending_count`` permanently non-zero and breaking the
        ``send_message`` in-progress guard in ``daemon/tools/instance.py``.
        """
        # Naive-UTC digits (DC-A fix) — same frame as the stored
        # naive-column digits and the next_retry_at comparison.
        now = now_utc_naive()
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET status = :status_processing,
                        processing_started_at = :processing_started_at,
                        last_activity_at = :last_activity_at
                    WHERE message_id = :message_id
                      AND (
                        status = :status_ready
                        OR (
                            status = :status_retrying
                            AND (next_retry_at IS NULL OR next_retry_at <= :now)
                        )
                      )
                    RETURNING *
                    """
                ),
                {
                    "message_id": message_id,
                    "status_processing": MessageStatus.PROCESSING.value,
                    "status_ready": MessageStatus.READY.value,
                    "status_retrying": MessageStatus.RETRYING.value,
                    "processing_started_at": now,
                    "last_activity_at": now,
                    "now": now,
                },
            ).fetchone()
            if row is None:
                return None
            return self._row_to_message(row)

    def find_stuck_messages(self) -> list[MessageQueue]:
        """Find all stuck processing messages.

        A message is stuck when status='processing' AND:
        - ``last_activity_at IS NULL`` (the worker never reported any
          activity since claiming the message), OR
        - ``last_activity_at < timeout_threshold`` (no heartbeat within
          ``MESSAGE_TIMEOUT_SECONDS`` of now)

        Both branches of the OR are evaluated against the SAME
        timestamp column (``last_activity_at``). The previous
        implementation OR'd ``last_activity_at IS NULL`` with
        ``processing_started_at < threshold`` and then AND'd the whole
        expression with ``last_activity_at < threshold``, which made
        the NULL branch unreachable (``NULL < threshold`` evaluates to
        NULL, which fails the AND).

        Args:
            timeout_seconds: Timeout threshold in seconds.

        Returns:
            List of stuck messages.
        """
        # Naive-UTC frame (DC-A fix): the stored last_activity_at
        # digits are naive-UTC; comparing them against an AWARE
        # threshold makes PostgreSQL cast the column through the
        # session TimeZone (+07) and inflate ages by 7h. Keep the
        # comparison naive-digits vs naive-digits.
        timeout_threshold = now_utc_naive() - timedelta(seconds=MESSAGE_TIMEOUT_SECONDS)

        with Session(self.engine) as session:
            stmt = select(MessageQueue).where(
                MessageQueue.status == MessageStatus.PROCESSING.value,
                or_(
                    MessageQueue.last_activity_at.is_(None),
                    MessageQueue.last_activity_at < timeout_threshold,
                ),
            )
            return list(session.exec(stmt))
    
    def find_stuck_messages_before(self, boot_epoch: datetime) -> list[MessageQueue]:
        """Select messages stranded in 'processing' before the boot epoch.

        Boot-epoch-relative (hard-reboot recovery). The age predicate of
        :meth:`find_stuck_messages` is boot-INVALID: at boot every
        'processing' row predates the boot by construction, so age is the
        wrong axis — the COMMON hard-kill shape (a row claimed seconds
        before the power loss) is missed by any age threshold. This
        selector uses the boot epoch as the axis instead.

        Single-table by design: ``message_queue`` alone, no joins. The
        skip-guards live in :meth:`reset_stuck_message_to_ready` so they
        are evaluated atomically with the write. ``boot_epoch`` is the
        process boot epoch in naive-UTC digits — the same frame as the
        stored ``last_activity_at`` digits (``daemon/services/boot_epoch.py``).
        """
        with Session(self.engine) as session:
            stmt = select(MessageQueue).where(
                MessageQueue.status == MessageStatus.PROCESSING.value,
                (MessageQueue.last_activity_at.is_(None)) | (MessageQueue.last_activity_at < boot_epoch))
            return list(session.exec(stmt))

    def reset_stuck_message_to_ready(self, message_id: str) -> bool:
        """Reset one stranded 'processing' row back to 'ready' (guarded CAS).

        Per-row CAS in the shape of :meth:`dequeue`: the status guard
        makes the UPDATE a no-op when a concurrent actor already moved
        the row, so a reboot-loop can never double-reset. Returns True
        when the row was actually flipped.

        The two skip-guards ride the same statement, so a row is never
        reset if it must not be: rows whose instance is TERMINAL (revive
        hazard — a later revive would deliver a stale row) and rows
        backed by a RUNNING/PAUSED task (AutoContinue owns those and
        completes the message row itself). They correlate via
        ``instances.instance_id`` and ``task.message_id`` — never the
        dead ``message_queue.processing_task_id``. This pass does NOT
        ride RDRS: no ``report_injection`` join.
        """
        with self.engine.begin() as conn:
            res = conn.execute(text(
                f"UPDATE message_queue SET status = '{MessageStatus.READY.value}', processing_started_at = NULL WHERE message_id = :mid"
                f" AND status = '{MessageStatus.PROCESSING.value}'"
                " AND NOT EXISTS (SELECT 1 FROM instances i WHERE i.instance_id = message_queue.instance_id"
                f" AND i.status IN ({','.join(repr(s) for s in sorted(TERMINAL_INSTANCE_STATUSES))}))"
                " AND NOT EXISTS (SELECT 1 FROM task t WHERE t.message_id = message_queue.message_id"
                " AND t.status IN ('running','paused'))"), {"mid": message_id})
            return res.rowcount == 1

    def find_retry_ready_messages(self) -> list[MessageQueue]:
        """Find all retry-ready messages that can be moved to ready.
        
        Returns:
            List of messages with next_retry_at <= now.
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # next_retry_at digits.
        now = now_utc_naive()
        with Session(self.engine) as session:
            stmt = select(MessageQueue).where(
                MessageQueue.status == MessageStatus.RETRYING.value
            ).where(MessageQueue.next_retry_at <= now)
            rows = list(session.exec(stmt))
        # ── B13 (chat-bound instance lifecycle) — additive exclusion ────
        # A retry-ready row for a SUPERSEDED instance is never moved back to
        # ready (the Phase-5 message_queue release also drops it). ADDITIVE,
        # never a substitution: every non-superseded row is returned
        # unchanged. The record read is DEFENSIVE (a missing table in a
        # minimal harness, a read error, or a mock engine ⇒ not superseded —
        # the G1 enqueue gate remains the authoritative fence).
        try:
            from daemon.services.supersession import predecessor_is_fenced

            return [
                message
                for message in rows
                if not predecessor_is_fenced(
                    message.instance_id, engine=self.engine
                )
            ]
        except Exception:  # noqa: BLE001 — fail open on any import issue
            return rows
    
    def move_retry_ready_to_ready(self, message_ids: list[str]) -> int:
        """Move retry-ready messages back to ready status.
        
        Args:
            message_ids: List of message IDs to update.
            
        Returns:
            Number of messages moved.
        """
        count = 0
        with Session(self.engine) as session:
            for msg_id in message_ids:
                message = session.get(MessageQueue, msg_id)
                if message:
                    message.status = MessageStatus.READY.value
                    message.next_retry_at = None
                    count += 1
            session.commit()
        return count
    
    def fail_stuck_message(self, message_id: str, error_message: str) -> MessageQueue | None:
        """Mark a stuck message as permanently failed.
        
        Args:
            message_id: The message ID to fail.
            error_message: The error message describing the failure.
            
        Returns:
            The updated message or None if not found.
        """
        with Session(self.engine) as session:
            message = session.get(MessageQueue, message_id)
            if message is None:
                return None
            
            message.status = MessageStatus.FAILED.value
            message.error_message = error_message
            # Naive-UTC digits (DC-A fix) — naive column bind.
            message.completed_at = now_utc_naive()
            
            session.commit()
            session.refresh(message)
            
            return message
    
    def schedule_retry_for_stuck(self, message_id: str, retry_count: int, error_message: str) -> MessageQueue | None:
        """Schedule a stuck message for retry.
        
        Args:
            message_id: The message ID to retry.
            retry_count: The new retry count.
            error_message: The error message from the stuck condition.
            
        Returns:
            The updated message or None if not found.
        """
        with Session(self.engine) as session:
            message = session.get(MessageQueue, message_id)
            if message is None:
                return None
            
            # Update retry count (retry_count > 0 is the canonical check for retry status)
            message.retry_count = retry_count
            
            # Exponential backoff: 1min, 2min, 4min, 8min, etc.
            delay = min(60 * (2 ** (retry_count - 1)), 3600)  # Max 1 hour
            # Naive-UTC digits (DC-A fix) — naive column bind.
            message.next_retry_at = now_utc_naive() + timedelta(seconds=delay)
            message.status = MessageStatus.RETRYING.value
            message.processing_started_at = None
            message.error_message = error_message
            
            session.commit()
            session.refresh(message)
            
            return message

    def dequeue_by_instance(self, instance_id: str) -> MessageQueue | None:
        """Get the next ready message for a specific instance.
        
        This is a convenience wrapper around dequeue() for instance-specific dequeue.
        
        Args:
            instance_id: The instance ID to dequeue from.
            
        Returns:
            The next ready message for the instance, or None if no messages available.
        """
        return self.dequeue(instance_id=instance_id)

    # --------------------------------------------------------
    # ROW MAPPING
    # --------------------------------------------------------

    def _row_to_message(self, row) -> MessageQueue:
        """Convert a database row (UPDATE-RETURNING / SELECT) to a
        ``MessageQueue`` model instance.

        The model declares ``message_metadata`` as a Python attribute
        that maps to the DB column ``metadata`` (via
        ``sa_column=Column("metadata", JSONBType)``) — we read the value
        from ``row._mapping`` to avoid the ``Row.metadata`` shadow
        attribute that SQLAlchemy reserves on Row objects.

        Type coercion: raw SQL via ``RETURNING`` returns
        ``datetime``/``JSON`` columns as native Python types on
        PostgreSQL, but as raw strings on SQLite (which has no
        native datetime/JSON types and stores them as text). The
        helpers below normalise both shapes into proper ``datetime``
        / ``dict`` / ``list`` objects so callers (and the model
        itself) see a consistent API regardless of dialect.
        """
        mapping = row._mapping
        return MessageQueue(
            message_id=mapping["message_id"],
            instance_id=mapping["instance_id"],
            content=mapping["content"],
            type=mapping["type"],
            source=mapping["source"],
            root_source=mapping["root_source"],
            status=mapping["status"],
            priority=mapping["priority"],
            retry_count=mapping["retry_count"],
            max_retries=mapping["max_retries"],
            error_message=mapping["error_message"],
            last_error=mapping["last_error"],
            message_metadata=_coerce_json(mapping["metadata"], as_dict=True),
            images=_coerce_json(mapping["images"], as_list=True),
            # Phase 2 / clipboard-image-chat (council NEEDS-FIXES,
            # 2026-09-19): dedicated JSONB column for clipboard
            # ``/api/tmp_images/<32hex>`` refs. Loaded as a list
            # (parallel to the ``images`` column coercion).
            image_refs=_coerce_json(mapping.get("image_refs"), as_list=True),
            enqueued_at=_coerce_datetime(mapping["enqueued_at"]),
            processing_started_at=_coerce_datetime(mapping["processing_started_at"]),
            last_activity_at=_coerce_datetime(mapping["last_activity_at"]),
            completed_at=_coerce_datetime(mapping["completed_at"]),
            next_retry_at=_coerce_datetime(mapping["next_retry_at"]),
            processing_task_id=mapping["processing_task_id"],
        )

    # --------------------------------------------------------
    # UPDATE STATUS
    # --------------------------------------------------------

    def update_ready_content(
        self,
        message_id: str,
        content: str,
        message_metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Guarded IN-PLACE update of a still-pending delivery's body.

        Commission ``scheduler-deferred-alarm-delivery`` (plan §(c) C0 /
        decisions.md DEC-15 + DEC-18 item 3): the coalescing path NEVER
        tears a pending delivery down and re-enqueues it (that
        check-then-act race can deliver TWICE — an at-most-once breach).
        Instead it rewrites the body of the STILL-PENDING row with ONE
        single-statement conditional UPDATE.

        The guard is ``status IN ('ready','retrying')`` — the W9 widening:
        a rollover against a ``retrying`` row would open a SECOND live
        delivery while the first is still in flight.

        ``message_metadata`` is OPTIONAL: ``None`` leaves the ``metadata``
        column UNTOUCHED (never overwritten with NULL — decisions.md DEC-12
        W4).  The metadata a coalescing update writes carries the
        SUBSTITUTED ``deferred-`` execution id, never the busy fire's own
        (never-INSERTed) ``execution_id``.

        Returns:
            ``True`` when the row was updated (the delivery is still live
            and the body was rewritten), ``False`` when the guard matched
            no row (the delivery was claimed / consumed / gone — the
            caller must roll over to a fresh generation).
        """
        # Naive-UTC digits (DC-A fix) — the column is naive on PostgreSQL.
        now = now_utc_naive()
        params: dict[str, Any] = {
            "message_id": message_id,
            "content": content,
            "now": now,
            "status_ready": MessageStatus.READY.value,
            "status_retrying": MessageStatus.RETRYING.value,
        }
        if message_metadata is None:
            # OPTIONAL (W4): ``None`` leaves the ``metadata`` column
            # UNTOUCHED (never overwritten with NULL).
            metadata_set = ""
        else:
            # The raw SQL binds the COLUMN ``metadata`` (the model attr is
            # ``message_metadata`` — binding the attr name would be an
            # UndefinedColumn).  PostgreSQL stores JSONB and has no
            # implicit text->jsonb ASSIGNMENT cast, so the value is cast
            # explicitly there; SQLite stores the JSON as TEXT.
            if self.engine.dialect.name == "postgresql":
                metadata_set = ", metadata = CAST(:metadata AS JSONB)"
            else:
                metadata_set = ", metadata = :metadata"
            params["metadata"] = json.dumps(message_metadata)

        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET content = :content,
                        last_activity_at = :now
                        """
                    + metadata_set
                    + """
                    WHERE message_id = :message_id
                      AND status IN (:status_ready, :status_retrying)
                    """
                ),
                params,
            )
            return result.rowcount == 1

    def abandon_pending(self, message_id: str) -> bool:
        """Guarded abandon of a still-pending delivery (the age-cap leg).

        ONE guarded statement: ``WHERE status IN ('ready','retrying')`` →
        the terminal ``failed`` state.  The guard is what makes the
        24h non-delivery age cap safe (decisions.md DEC-9's ONE rule): a
        delivery that was already CLAIMED (``processing``) or already
        terminal is NOT touched — it will land, so it must not be
        abandoned.

        Returns:
            ``True`` when a row was actually abandoned (the caller consumes
            the occurrence + writes the terminal ``failed`` row), ``False``
            when the guard matched no row (nothing pending — the caller
            consumes NOTHING and writes NO failed row; ADJ-4: the episode
            carrier is RETAINED).
        """
        now = now_utc_naive()
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET status = :status_failed,
                        error_message = :error_message,
                        completed_at = :completed_at,
                        last_activity_at = :now
                    WHERE message_id = :message_id
                      AND status IN (:status_ready, :status_retrying)
                    """
                ),
                {
                    "message_id": message_id,
                    "status_failed": MessageStatus.FAILED.value,
                    "error_message": "nondelivery_age_cap",
                    "completed_at": now,
                    "now": now,
                    "status_ready": MessageStatus.READY.value,
                    "status_retrying": MessageStatus.RETRYING.value,
                },
            )
            return result.rowcount == 1

    def complete(self, message_id: str) -> MessageQueue | None:
        """Atomically mark message as completed.

        Uses a guarded UPDATE (``status = 'processing'``) so a concurrent
        worker that already completed/failed/retrying the message cannot
        have its terminal status clobbered. Returns ``None`` if the row
        does not exist OR its current status is not ``processing``.
        """
        # Naive-UTC digits (DC-A fix) — naive column bind.
        now = now_utc_naive()
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET status = :status_completed,
                        completed_at = :completed_at
                    WHERE message_id = :message_id
                      AND status = :status_processing
                    RETURNING *
                    """
                ),
                {
                    "message_id": message_id,
                    "status_completed": MessageStatus.COMPLETED.value,
                    "status_processing": MessageStatus.PROCESSING.value,
                    "completed_at": now,
                },
            ).fetchone()
            if row is None:
                return None
            return self._row_to_message(row)

    def fail(self, message_id: str, error_message: str) -> MessageQueue | None:
        """Atomically mark message as failed with error message.

        Uses a guarded UPDATE (``status = 'processing'``) so a concurrent
        worker that already completed/failed/retrying the message cannot
        have its terminal status clobbered. Returns ``None`` if the row
        does not exist OR its current status is not ``processing``.
        """
        # Naive-UTC digits (DC-A fix) — naive column bind.
        now = now_utc_naive()
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET status = :status_failed,
                        error_message = :error_message,
                        completed_at = :completed_at
                    WHERE message_id = :message_id
                      AND status = :status_processing
                    RETURNING *
                    """
                ),
                {
                    "message_id": message_id,
                    "status_failed": MessageStatus.FAILED.value,
                    "status_processing": MessageStatus.PROCESSING.value,
                    "error_message": error_message,
                    "completed_at": now,
                },
            ).fetchone()
            if row is None:
                return None
            return self._row_to_message(row)

    def retry(self, message_id: str, error_message: str | None = None) -> MessageQueue | None:
        """Atomically transition a failed message to READY for retry.

        Two guarded UPDATEs may be issued (in order):

        1. ``WHERE status='failed' AND retry_count >= max_retries`` —
           marks the message permanently FAILED with a "Max retries (N)
           exceeded" error (mirrors the prior Python-side branch).
        2. ``WHERE status='failed' AND retry_count < max_retries`` —
           increments ``retry_count`` atomically (``retry_count + 1``)
           and schedules the next retry using exponential backoff.

        A follow-up ``SELECT`` reads the current ``retry_count`` and
        ``max_retries`` to compute the backoff delay (and the
        "Max retries (N)" message). If the row was concurrently
        advanced to ``max_retries`` between the SELECT and the UPDATE,
        the WHERE guard rejects our write and the method returns
        ``None`` — the caller can re-invoke ``retry`` and pick up
        branch (1) on the next attempt.

        Returns:
            The updated message, or ``None`` if the message does not
            exist or is not in ``failed`` status.
        """
        # Naive-UTC digits (DC-A fix): bound into the naive
        # completed_at column and used for the next_retry_at
        # backoff arithmetic — all in the same naive-UTC frame.
        now = now_utc_naive()
        with self.engine.begin() as conn:
            # Branch 1: max retries already exceeded — mark as FAILED.
            # We compute the error message in SQL so the
            # max_retries value from the row is included verbatim
            # (preserves the prior Python-side format).
            row = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET status = :status_failed,
                        error_message = 'Max retries (' || max_retries || ') exceeded',
                        completed_at = :completed_at
                    WHERE message_id = :message_id
                      AND status = :status_failed_guard
                      AND retry_count >= max_retries
                    RETURNING *
                    """
                ),
                {
                    "message_id": message_id,
                    "status_failed": MessageStatus.FAILED.value,
                    "status_failed_guard": MessageStatus.FAILED.value,
                    "completed_at": now,
                },
            ).fetchone()
            if row is not None:
                return self._row_to_message(row)

            # Branch 2: read current retry_count to compute backoff delay.
            # If the row was concurrently removed from FAILED status, the
            # UPDATE below will match zero rows and we return None.
            current = conn.execute(
                text(
                    """
                    SELECT retry_count, max_retries
                    FROM message_queue
                    WHERE message_id = :message_id
                      AND status = :status_failed_guard
                    """
                ),
                {
                    "message_id": message_id,
                    "status_failed_guard": MessageStatus.FAILED.value,
                },
            ).fetchone()
            if current is None:
                return None

            current_retry_count = int(current[0])
            # Exponential backoff: 1min, 2min, 4min, 8min, … capped at 1h.
            # Uses the OLD retry_count (before increment) — matches the
            # prior Python implementation's semantics exactly.
            delay = min(60 * (2 ** current_retry_count), 3600)
            next_retry_at = now + timedelta(seconds=delay)

            row = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET status = :status_ready,
                        retry_count = retry_count + 1,
                        error_message = :error_message,
                        next_retry_at = :next_retry_at,
                        processing_started_at = NULL
                    WHERE message_id = :message_id
                      AND status = :status_failed_guard
                      AND retry_count < max_retries
                    RETURNING *
                    """
                ),
                {
                    "message_id": message_id,
                    "status_ready": MessageStatus.READY.value,
                    "status_failed_guard": MessageStatus.FAILED.value,
                    "error_message": error_message,
                    "next_retry_at": next_retry_at,
                },
            ).fetchone()
            if row is None:
                return None
            return self._row_to_message(row)

    def update_activity(self, message_id: str) -> MessageQueue | None:
        """Atomically refresh last_activity_at for a processing message.

        Uses a guarded UPDATE (``status = 'processing'``) so a message
        that has been completed/failed/retrying concurrently will not
        have its activity timestamp refreshed. Returns ``None`` if the
        row does not exist OR its current status is not ``processing``.
        """
        # Naive-UTC digits for the naive last_activity_at column
        # (DC-A fix).
        now = now_utc_naive()
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    UPDATE message_queue
                    SET last_activity_at = :last_activity_at
                    WHERE message_id = :message_id
                      AND status = :status_processing
                    RETURNING *
                    """
                ),
                {
                    "message_id": message_id,
                    "status_processing": MessageStatus.PROCESSING.value,
                    "last_activity_at": now,
                },
            ).fetchone()
            if row is None:
                return None
            return self._row_to_message(row)
    
    def get_status(self, message_id: str) -> str | None:
        """Get the current status of a message.
        
        Args:
            message_id: The message ID to check.
            
        Returns:
            The status string or None if not found.
        """
        with Session(self.engine) as session:
            message = session.get(MessageQueue, message_id)
            if message is None:
                return None
            return message.status
    
    def is_empty(self, instance_id: str) -> bool:
        """Check if the queue is empty for an instance.
        
        Returns True if there are no ready, processing, or retry-ready messages.
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # next_retry_at digits.
        now = now_utc_naive()
        with Session(self.engine) as session:
            stmt = select(func.count()).select_from(MessageQueue).where(
                MessageQueue.instance_id == instance_id
            ).where(
                or_(
                    MessageQueue.status == MessageStatus.READY.value,
                    MessageQueue.status == MessageStatus.PROCESSING.value,
                    and_(
                        MessageQueue.status == MessageStatus.RETRYING.value,
                        MessageQueue.next_retry_at <= now
                    )
                )
            )
            count = session.exec(stmt).one()
            return count == 0

    # --------------------------------------------------------
    # LIST
    # --------------------------------------------------------

    def list(
        self,
        status: str | None = None,
        instance_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MessageQueue]:
        """List messages with optional filters."""
        with Session(self.engine) as session:
            stmt = select(MessageQueue)
            
            if status:
                stmt = stmt.where(MessageQueue.status == status)
            if instance_id:
                stmt = stmt.where(MessageQueue.instance_id == instance_id)

            stmt = stmt.order_by(
                col(MessageQueue.priority).asc(),
                col(MessageQueue.enqueued_at).asc()
            ).offset(offset).limit(limit)
            
            return list(session.exec(stmt))

    def list_ready(self, limit: int = 100) -> list[MessageQueue]:
        """List all ready messages."""
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # next_retry_at digits.
        now = now_utc_naive()
        with Session(self.engine) as session:
            stmt = (
                select(MessageQueue)
                .where(MessageQueue.status == MessageStatus.READY.value)
                .where(
                    (MessageQueue.next_retry_at.is_(None))
                    | (MessageQueue.next_retry_at <= now)
                )
                .order_by(
                    col(MessageQueue.priority).asc(),
                    col(MessageQueue.enqueued_at).asc()
                )
                .limit(limit)
            )
            return list(session.exec(stmt))

    def list_pending(self, instance_id: str | None = None, limit: int = 100) -> list[MessageQueue]:
        """List pending (ready or processing) messages."""
        with Session(self.engine) as session:
            stmt = select(MessageQueue).where(
                (MessageQueue.status == MessageStatus.READY.value)
                | (MessageQueue.status == MessageStatus.PROCESSING.value)
            )

            if instance_id:
                stmt = stmt.where(MessageQueue.instance_id == instance_id)

            stmt = stmt.order_by(
                col(MessageQueue.priority).asc(),
                col(MessageQueue.enqueued_at).asc()
            ).limit(limit)

            return list(session.exec(stmt))

    def get_pending_for_instances(
        self, instance_ids: list[str]
    ) -> list[tuple[str, str]]:
        """Get (instance_id, message_id) pairs for pending messages.

        Used by CorrelationManager.rebuild_from_db() to reconstruct
        correlation keys with real message_id UUIDs.

        Args:
            instance_ids: Instance IDs to filter by. Empty list returns
                an empty result.

        Returns:
            List of (instance_id, message_id) tuples for messages whose
            status is READY, PROCESSING, or RETRYING.
        """
        if not instance_ids:
            return []
        with Session(self.engine) as session:
            stmt = (
                select(MessageQueue.instance_id, MessageQueue.message_id)
                .where(MessageQueue.instance_id.in_(instance_ids))
                .where(MessageQueue.status.in_([
                    MessageStatus.READY.value,
                    MessageStatus.PROCESSING.value,
                    MessageStatus.RETRYING.value,
                ]))
            )
            rows = session.exec(stmt).all()
            return [(row[0], row[1]) for row in rows]

    def get_unprocessed_for_instances(
        self, instance_ids: list[str]
    ) -> list[tuple[str, str]]:
        """Get (instance_id, message_id) pairs for NOT-yet-processed messages.

        Wider than :meth:`get_pending_for_instances`: this predicate
        ALSO includes ``PENDING`` rows — the status written by retry
        scheduling (``schedule_retry_for_stuck`` family) while the row
        waits for its ``next_retry_at`` window. A PENDING row is work
        en route to the instance even though it is not claimable yet.

        Consumer: ``InstanceManager.count_live_descendants``
        (attestation-gate R2 third input). A dormant (``IDLE`` /
        ``QUEUED``) descendant with ANY unprocessed message row is
        live — a wakeup is en route. Incident b08f40fe (2026-09-11):
        IDLE-orphan grandchildren with zero message rows were wrongly
        counted live; this method is the message-lane half of the
        two-set live predicate (the job-lane half lives in
        ``JobRepository.get_active_by_instance``).

        Args:
            instance_ids: Instance IDs to filter by. Empty list returns
                an empty result.

        Returns:
            List of (instance_id, message_id) tuples for messages whose
            status is PENDING, READY, PROCESSING, or RETRYING.
        """
        if not instance_ids:
            return []
        with Session(self.engine) as session:
            stmt = (
                select(MessageQueue.instance_id, MessageQueue.message_id)
                .where(MessageQueue.instance_id.in_(instance_ids))
                .where(MessageQueue.status.in_([
                    MessageStatus.PENDING.value,
                    MessageStatus.READY.value,
                    MessageStatus.PROCESSING.value,
                    MessageStatus.RETRYING.value,
                ]))
            )
            rows = session.exec(stmt).all()
            return [(row[0], row[1]) for row in rows]

    # --------------------------------------------------------
    # CLEANUP
    # --------------------------------------------------------

    def cleanup_old(self, max_age_hours: int = 24) -> int:
        """Remove old completed/failed messages from the queue.
        
        Args:
            max_age_hours: Maximum age of completed/failed messages to keep.
            
        Returns:
            Number of messages deleted.
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # completed_at digits.
        cutoff = now_utc_naive() - timedelta(hours=max_age_hours)
        
        with Session(self.engine) as session:
            stmt = sql_delete(MessageQueue).where(
                MessageQueue.status.in_([
                    MessageStatus.COMPLETED.value,
                    MessageStatus.FAILED.value
                ])
            ).where(MessageQueue.completed_at < cutoff)
            
            result = session.exec(stmt)
            session.commit()
            
            return result.rowcount

    # --------------------------------------------------------
    # DELETE
    # --------------------------------------------------------

    def delete(self, message_id: str) -> dict[str, Any]:
        """Delete a message from the queue."""
        with Session(self.engine) as session:
            message = session.get(MessageQueue, message_id)
            if message is None:
                return {"deleted": False, "message_id": message_id, "error": "Not found"}

            session.delete(message)
            session.commit()

            return {
                "deleted": True,
                "message_id": message_id,
            }

    def delete_by_instance(self, instance_id: str) -> int:
        """Delete all messages for an instance."""
        with Session(self.engine) as session:
            stmt = sql_delete(MessageQueue).where(MessageQueue.instance_id == instance_id)
            result = session.exec(stmt)
            session.commit()
            
            return result.rowcount

    def capture_doomed_ids_and_audit(
        self,
        preserve_in_flight: bool = False,
        *,
        boot_epoch: Any = _BOOT_EPOCH_UNSET,
    ) -> list[str]:
        """CAPTURE_PHASE: read the doomed-id set + emit audit log line.

        P3 / decision (f) / D-P3.9, D-P3.10 — synchronous, in-band,
        stays pre-pool at ``daemon/manager.py:843``. Returns the
        doomed-id list (the rows the deferred DELETE will remove
        later). The audit log line shape at :1136-1143 (the
        env-poison dev-boot-on-prod incident family audit trail) is
        PRESERVED VERBATIM — only the deletion is deferred, never
        the audit.

        State location decision: this method lives on the same
        repository as the existing ``clear_all`` (not on the
        InstanceManager) because (a) the audit log line shape is
        the queue repo's contract, (b) the doomed-id set is derived
        from the SAME predicate each boot and the repository
        already owns that predicate, (c) idempotency is local —
        a 2nd boot's capture sees the same doomed set if the
        deferred delete didn't complete.

        Returns: list of doomed message_id strings. Empty list
        when the operator's config gate disables the wipe
        (QUEUE_DISCARD_ON_STARTUP=false) or no rows match the
        doomed predicate.

        boot_epoch is retained for parity with ``clear_all`` and
        consumed by the g8-discard refusal + per-row heartbeat arm;
        an explicitly-passed ``None`` refuses (fail-closed).
        """
        # m1 (2026-10-03) — lazy import (circular-dep safe).
        from daemon.repositories.task.repository import (
            _capped_doomed_id_repr as _capped_doomed_id_repr_fn,
        )

        arm3_active = _message_queue_boot_auto_continued_preserve_enabled()
        with Session(self.engine) as session:
            if preserve_in_flight:
                # g8-discard (occ#8 root fix) — WIPE-LEVEL REFUSAL.
                if boot_epoch is not _BOOT_EPOCH_UNSET:
                    _freshest_hb_row = session.exec(
                        text("SELECT MAX(last_heartbeat_at) FROM task")
                    ).first()
                    _freshest_hb = _freshest_hb_row[0] if _freshest_hb_row else None
                    if boot_epoch is None:
                        logger.warning(
                            "JOURNAL: MessageQueueRepository.capture_doomed_ids_and_audit "
                            "discard_refused:boot_epoch_unavailable "
                            "(boot_epoch=None; freshest_heartbeat=%s) — "
                            "refusing boot-recovery discard; returning empty doomed list.",
                            _freshest_hb,
                        )
                        return []
                    _live_writer_row = session.exec(
                        text(
                            "SELECT 1 FROM task "
                            "WHERE last_heartbeat_at IS NOT NULL "
                            "AND last_heartbeat_at >= :boot_epoch "
                            "LIMIT 1"
                        ),
                        params={"boot_epoch": boot_epoch},
                    ).first()
                    if _live_writer_row is not None:
                        logger.warning(
                            "JOURNAL: MessageQueueRepository.capture_doomed_ids_and_audit "
                            "discard_refused:live_heartbeat_at_or_after_boot_epoch "
                            "(boot_epoch=%s; freshest_heartbeat=%s) — "
                            "refusing boot-recovery discard; returning empty doomed list.",
                            boot_epoch,
                            _freshest_hb,
                        )
                        return []
                # g8-discard: per-row heartbeat keep arm availability.
                if boot_epoch is not _BOOT_EPOCH_UNSET and boot_epoch is not None:
                    _hb_keep_sql = (
                        " OR (task.last_heartbeat_at IS NOT NULL "
                        "AND task.last_heartbeat_at >= :boot_epoch)"
                    )
                    _hb_params = {"boot_epoch": boot_epoch}
                else:
                    _hb_keep_sql = ""
                    _hb_params = {}
                if arm3_active:
                    _terminal_instance_statuses_sql = (
                        "(" + ",".join(
                            f"'{s}'" for s in sorted(TERMINAL_INSTANCE_STATUSES)
                        ) + ")"
                    )
                    _arm3_keep_sql = (
                        " OR ("
                        "auto_continued_at IS NOT NULL "
                        "AND EXISTS ("
                        "SELECT 1 FROM instances "
                        "WHERE instances.instance_id = task.instance_id "
                        f"AND instances.status NOT IN {_terminal_instance_statuses_sql}"
                        ")"
                        ")"
                    )
                else:
                    _arm3_keep_sql = ""
                    logger.warning(
                        "JOURNAL: MessageQueueRepository.clear_all "
                        "kill-switch %s=0 — arm 3 DISABLED; "
                        "preserve predicate reverts to pre-F-1 "
                        "(arm 1 only).",
                        MESSAGE_QUEUE_BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV,
                    )
                _fp1_arm_sql, _event_arm_sql = _receipt_preserve_arms_sql(
                    self.engine
                )
                # Capture doomed ids BEFORE the wipe.
                #
                # F3 (fix/post-outage-recovery b2) — the mq wipe ALIGNS
                # with the task wipe's keep arms (the asymmetry defect:
                # a task could be preserved by FP1 while its message row
                # was deleted). Two preserve arms beyond the legacy
                # running/paused task-status IN:
                #   * FP1 alignment — the row's task anchors a
                #     non-terminal JobItem (same admission vocabulary as
                #     the task wipe's FP1 arm);
                #   * Event receipt — the row's task is PENDING and its
                #     message has a surviving ``message_received`` Event
                #     (the receipt-of-truth; the enqueue committed and is
                #     not doomed). Scoped to PENDING tasks in lockstep
                #     with the task wipe's Event arm so terminal-backlog
                #     rows stay doomed (pruner role intact).
                doomed_rows = session.exec(
                    text(
                        "SELECT message_id FROM message_queue "
                        "WHERE message_id NOT IN "
                        "(SELECT message_id FROM task "
                        "WHERE status IN ('running', 'paused')"
                        f"{_fp1_arm_sql}{_event_arm_sql}"
                        f"{_arm3_keep_sql}"
                        f"{_hb_keep_sql}"
                        ")"
                    ),
                    params=_hb_params,
                ).all()
                doomed_ids = [r[0] for r in doomed_rows]
                logger.warning(
                    "JOURNAL: MessageQueueRepository.clear_all "
                    "preserve_in_flight=True about to DELETE "
                    "%d message_queue row(s) (env-poison family "
                    "audit). doomed_message_ids=%s",
                    len(doomed_ids),
                    _capped_doomed_id_repr_fn(doomed_ids),
                )
            else:
                doomed_rows = session.exec(
                    text("SELECT message_id FROM message_queue")
                ).all()
                doomed_ids = [r[0] for r in doomed_rows]
                logger.warning(
                    "JOURNAL: MessageQueueRepository.clear_all "
                    "preserve_in_flight=False about to DELETE "
                    "%d message_queue row(s) (nuclear wipe — "
                    "env-poison family audit). doomed_message_ids=%s",
                    len(doomed_ids),
                    _capped_doomed_id_repr_fn(doomed_ids),
                )
            # NOTE: a bare commit here would publish the doomed-id
            # capture without a matching DELETE — the new split shape
            # intentionally does NOT commit. The doomed_ids are
            # returned to the caller (manager.py:843) which threads
            # them into the deferred-DELETE call below. The
            # transaction boundary stays INVISIBLE to the database
            # (the doomed set is in-memory only) so a crash between
            # capture and deferred-DELETE is handled by the
            # idempotency rule: the next boot's capture re-derives
            # the same doomed set (the predicate is stable).
            return doomed_ids

    def delete_doomed_ids(
        self,
        doomed_ids: list[str],
        *,
        preserve_in_flight: bool = False,
        chunk_size: int = 1000,
    ) -> int:
        """DELETE_PHASE: actually remove the doomed-id rows.

        P3 / decision (f) / D-P3.9 — the deferred half of the
        audit-after-soak sequencing. Called from the lifespan
        startup hook AFTER ``/readyz`` first returns green AND
        ``+1 s`` OR ``+5 s`` have elapsed (D-P3.9 precedence:
        (readyz-green still true AND +1 s) OR (+5 s) — the
        cheap-still-green re-check rides an already-warm pool +
        a single boolean; the +5 s hard floor guarantees the
        deferred DELETE cannot pile up faster than the queue
        can drain).

        Args:
            doomed_ids: list from ``capture_doomed_ids_and_audit``.
            preserve_in_flight: passed through so the DELETE SQL
                matches the audit log's predicate exactly (the
                audit and the DELETE must agree, per the F-1
                contract).
            chunk_size: rows per DELETE statement (default 1000;
                preserves the existing per-chunk DELETE-where-in
                pattern). Bounded by the existing pool.

        Returns: total number of rows deleted (sum across chunks).

        Crash-safety: a partial DELETE leaves the next boot's
        capture with a SHORTER doomed set (the deleted rows are
        already gone). The next boot's CAPTURE_PHASE re-logs
        audit + DELETE re-runs the residual set; bounded
        divergence is "remaining doomed ids" — at most
        chunk_size per cycle.
        """
        if not doomed_ids:
            logger.info(
                "JOURNAL: MessageQueueRepository.delete_doomed_ids "
                "(DELETE_PHASE) — empty doomed list (no rows to "
                "delete; possibly the prior boot's DELETE already "
                "completed, or QUEUE_DISCARD_ON_STARTUP=false)"
            )
            return 0

        total_deleted = 0
        # C7 (council 2026-10-12): preserve_in_flight was ACCEPTED but
        # never USED — the DELETE was a bare WHERE message_id IN (...)
        # with NO predicate re-check at fire time, so a message
        # dispatched inside the capture→DELETE window lost its backing
        # row mid-flight (the env-poison occ-#5 incident class — the
        # exact thing this parameter was built to prevent). The
        # preserve predicate is now RE-APPLIED at DELETE time: the
        # same NOT-IN subquery the capture ran, re-evaluated per chunk
        # against LIVE task state (F-1 contract: the audit and the
        # DELETE must agree on the predicate).
        preserve_sql = ""
        if preserve_in_flight:
            arm3_active = _message_queue_boot_auto_continued_preserve_enabled()
            terminal_sql = (
                "(" + ",".join(f"'{s}'" for s in sorted(TERMINAL_INSTANCE_STATUSES)) + ")"
            )
            # F3 (fix/post-outage-recovery b2): the DELETE re-check
            # predicate mirrors the CAPTURE predicate EXACTLY (the F-1
            # contract: audit and DELETE agree) — running/paused task
            # status + the FP1-alignment arm + the Event receipt arm.
            _fp1_arm_sql, _event_arm_sql = _receipt_preserve_arms_sql(
                self.engine
            )
            preserve_sql = (
                " AND message_id NOT IN (SELECT message_id FROM task "
                "WHERE status IN ('running', 'paused')"
                f"{_fp1_arm_sql}{_event_arm_sql}"
            )
            if arm3_active:
                preserve_sql += (
                    " OR (auto_continued_at IS NOT NULL AND EXISTS ("
                    "SELECT 1 FROM instances "
                    "WHERE instances.instance_id = task.instance_id "
                    f"AND instances.status NOT IN {terminal_sql})"
                    ")"
                )
            else:
                logger.warning(
                    "JOURNAL: MessageQueueRepository.delete_doomed_ids "
                    "(DELETE_PHASE) preserve_in_flight=True but kill-switch "
                    "%s=0 — arm 3 DISABLED for the DELETE re-check "
                    "(predicate matches the capture-time shape)",
                    MESSAGE_QUEUE_BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV,
                )
            preserve_sql += ")"
        # Chunk the doomed-id list; bounded DELETE-where-in per
        # chunk (matches the existing pre-P3 single-shot DELETE
        # shape, just chunked for safety on large doomed sets).
        for i in range(0, len(doomed_ids), chunk_size):
            chunk = doomed_ids[i : i + chunk_size]
            # Build a SQL IN clause safely with parameterized
            # values; the doomed_ids are server-side UUIDs we
            # captured ourselves — no untrusted input.
            placeholders = ",".join(
                f":id_{j}" for j in range(len(chunk))
            )
            params = {f"id_{j}": cid for j, cid in enumerate(chunk)}
            sql = (
                f"DELETE FROM message_queue WHERE message_id IN ({placeholders})"
                f"{preserve_sql}"
            )
            with Session(self.engine) as session:
                result = session.exec(text(sql), params=params)
                session.commit()
                total_deleted += result.rowcount or 0
        logger.info(
            "JOURNAL: MessageQueueRepository.delete_doomed_ids "
            "(DELETE_PHASE) — DELETED %d message_queue row(s) "
            "in %d chunk(s) (chunk_size=%d; deferred per D-P3.9; "
            "post-readyz background, ordered after (readyz-green "
            "still true AND +1 s) OR (+5 s) wall-clock floor)",
            total_deleted,
            (len(doomed_ids) + chunk_size - 1) // chunk_size,
            chunk_size,
        )
        return total_deleted

    def clear_all(
        self,
        preserve_in_flight: bool = False,
        *,
        boot_epoch: Any = _BOOT_EPOCH_UNSET,
    ) -> int:
        """Synchronous coordinator: capture + DELETE in one shot.

        P3 / decision (f) — preserves the v0.18-era synchronous
        semantics (capture + DELETE in a single Session) for non-boot
        callers and tests. This method has ZERO production callers:
        the boot path is the capture/DELETE split —
        :meth:`capture_doomed_ids_and_audit` (the ``InstanceManager``
        constructor's ``discard_on_startup`` CAPTURE_PHASE,
        ``daemon/manager.py``) then :meth:`delete_doomed_ids` (the
        deferred DELETE_PHASE fired from ``daemon/api.py`` post-readyz)
        — so the DELETE moves off the boot critical path
        (D-P3.9 / D-P3.10).

        Args:
            preserve_in_flight: When ``False`` (default) every
                message is deleted. When ``True``, only messages
                that are NOT backing a RUNNING or PAUSED task are
                deleted (mirrors :meth:`TaskRepository.clear_all`'s
                preserve mode; the F-1 arm-3 still applies).
            boot_epoch: Captured boot epoch (naive-UTC, ``None``
                when capture failed). Consumed by the g8-discard
                wipe-level refusal and per-row heartbeat arm; an
                explicitly-passed ``None`` refuses (fail-closed).

        Returns:
            Number of messages deleted.
        """
        # m1 (2026-10-03) — lazy import (circular-dep safe).
        from daemon.repositories.task.repository import (
            _capped_doomed_id_repr as _capped_doomed_id_repr_fn,
        )

        arm3_active = _message_queue_boot_auto_continued_preserve_enabled()
        with Session(self.engine) as session:
            if preserve_in_flight:
                # g8-discard (occ#8 root fix) — WIPE-LEVEL REFUSAL.
                if boot_epoch is not _BOOT_EPOCH_UNSET:
                    _freshest_hb_row = session.exec(
                        text("SELECT MAX(last_heartbeat_at) FROM task")
                    ).first()
                    _freshest_hb = _freshest_hb_row[0] if _freshest_hb_row else None
                    if boot_epoch is None:
                        logger.warning(
                            "JOURNAL: MessageQueueRepository.clear_all "
                            "discard_refused:boot_epoch_unavailable "
                            "(boot_epoch=None; freshest_heartbeat=%s) — "
                            "refusing boot-recovery discard; deleting NOTHING.",
                            _freshest_hb,
                        )
                        return 0
                    _live_writer_row = session.exec(
                        text(
                            "SELECT 1 FROM task "
                            "WHERE last_heartbeat_at IS NOT NULL "
                            "AND last_heartbeat_at >= :boot_epoch "
                            "LIMIT 1"
                        ),
                        params={"boot_epoch": boot_epoch},
                    ).first()
                    if _live_writer_row is not None:
                        logger.warning(
                            "JOURNAL: MessageQueueRepository.clear_all "
                            "discard_refused:live_heartbeat_at_or_after_boot_epoch "
                            "(boot_epoch=%s; freshest_heartbeat=%s) — "
                            "refusing boot-recovery discard; deleting NOTHING.",
                            boot_epoch,
                            _freshest_hb,
                        )
                        return 0
                # g8-discard: per-row heartbeat keep arm availability.
                if boot_epoch is not _BOOT_EPOCH_UNSET and boot_epoch is not None:
                    _hb_keep_sql = (
                        " OR (task.last_heartbeat_at IS NOT NULL "
                        "AND task.last_heartbeat_at >= :boot_epoch)"
                    )
                    _hb_params = {"boot_epoch": boot_epoch}
                else:
                    _hb_keep_sql = ""
                    _hb_params = {}
                if arm3_active:
                    # F-1 arm 3 SQL fragment — terminal-stamped
                    # rows of non-terminal instances (symmetric to
                    # the task-side predicate).
                    _terminal_instance_statuses_sql = (
                        "(" + ",".join(
                            f"'{s}'" for s in sorted(TERMINAL_INSTANCE_STATUSES)
                        ) + ")"
                    )
                    _arm3_keep_sql = (
                        " OR ("
                        "auto_continued_at IS NOT NULL "
                        "AND EXISTS ("
                        "SELECT 1 FROM instances "
                        "WHERE instances.instance_id = task.instance_id "
                        f"AND instances.status NOT IN {_terminal_instance_statuses_sql}"
                        ")"
                        ")"
                    )
                else:
                    _arm3_keep_sql = ""
                    logger.warning(
                        "JOURNAL: MessageQueueRepository.clear_all "
                        "kill-switch %s=0 — arm 3 DISABLED; "
                        "preserve predicate reverts to pre-F-1 "
                        "(arm 1 only).",
                        MESSAGE_QUEUE_BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV,
                    )
                _fp1_arm_sql, _event_arm_sql = _receipt_preserve_arms_sql(
                    self.engine
                )
                # Capture doomed ids BEFORE the wipe.
                #
                # F3 (fix/post-outage-recovery b2) — the mq wipe ALIGNS
                # with the task wipe's keep arms (the asymmetry defect:
                # a task could be preserved by FP1 while its message row
                # was deleted). Two preserve arms beyond the legacy
                # running/paused task-status IN:
                #   * FP1 alignment — the row's task anchors a
                #     non-terminal JobItem (same admission vocabulary as
                #     the task wipe's FP1 arm);
                #   * Event receipt — the row's task is PENDING and its
                #     message has a surviving ``message_received`` Event
                #     (the receipt-of-truth; the enqueue committed and is
                #     not doomed). Scoped to PENDING tasks in lockstep
                #     with the task wipe's Event arm so terminal-backlog
                #     rows stay doomed (pruner role intact).
                doomed_rows = session.exec(
                    text(
                        "SELECT message_id FROM message_queue "
                        "WHERE message_id NOT IN "
                        "(SELECT message_id FROM task "
                        "WHERE status IN ('running', 'paused')"
                        f"{_fp1_arm_sql}{_event_arm_sql}"
                        f"{_arm3_keep_sql}"
                        f"{_hb_keep_sql}"
                        ")"
                    ),
                    params=_hb_params,
                ).all()
                doomed_ids = [r[0] for r in doomed_rows]
                logger.warning(
                    "JOURNAL: MessageQueueRepository.clear_all "
                    "preserve_in_flight=True about to DELETE "
                    "%d message_queue row(s) (env-poison family "
                    "audit). doomed_message_ids=%s",
                    len(doomed_ids),
                    _capped_doomed_id_repr_fn(doomed_ids),
                )
                # Keep messages backing a RUNNING (in-flight) or PAUSED
                # (resumable) task; discard the rest (backlog + messages
                # whose task is pending/terminal). The task table is
                # intact when this runs (the startup hook clears messages
                # before tasks), so the correlated subquery is valid.
                # Status literals mirror ``TaskStatus.RUNNING/Paused``;
                # hardcoded here to avoid a cross-repo import cycle.
                #
                # F-1 (durability-f1-f2 / phase1, plan §2, §13b) —
                # queue-side ownership block. The BOOT wipe is the
                # capture/DELETE split, NOT this method: CAPTURE_PHASE
                # via ``capture_doomed_ids_and_audit`` (the
                # ``InstanceManager`` constructor's ``discard_on_startup``
                # step) and the deferred DELETE_PHASE via
                # ``delete_doomed_ids`` (fired from ``daemon/api.py``
                # post-readyz); this sync coordinator shares the same
                # predicate and exists for non-boot callers and tests
                # (zero production callers). The ``_parent_errored``
                # flip in ``dependency_bus.py`` and the F-1 wipe
                # predicate (identical on both paths) are the F-1
                # contract's two seams.
                result = session.exec(
                    text(
                        "DELETE FROM message_queue WHERE message_id NOT IN "
                        "(SELECT message_id FROM task "
                        "WHERE status IN ('running', 'paused')"
                        f"{_fp1_arm_sql}{_event_arm_sql}"
                        f"{_arm3_keep_sql}"
                        f"{_hb_keep_sql}"
                        ")"
                    ),
                    params=_hb_params,
                )
            else:
                doomed_rows = session.exec(
                    text("SELECT message_id FROM message_queue")
                ).all()
                doomed_ids = [r[0] for r in doomed_rows]
                logger.warning(
                    "JOURNAL: MessageQueueRepository.clear_all "
                    "preserve_in_flight=False about to DELETE "
                    "%d message_queue row(s) (nuclear wipe — "
                    "env-poison family audit). doomed_message_ids=%s",
                    len(doomed_ids),
                    _capped_doomed_id_repr_fn(doomed_ids),
                )
                stmt = sql_delete(MessageQueue)
                result = session.exec(stmt)
            session.commit()

            return result.rowcount

    # --------------------------------------------------------
    # STATS
    # --------------------------------------------------------

    def count_by_status(self) -> dict[str, int]:
        """Get count of messages by status."""
        counts = {}
        with Session(self.engine) as session:
            for status in MessageStatus:
                stmt = select(func.count()).select_from(MessageQueue).where(
                    MessageQueue.status == status.value
                )
                counts[status.value] = session.exec(stmt).one()
        return counts

    def count_pending(self) -> int:
        """Get count of pending (ready + processing) messages."""
        with Session(self.engine) as session:
            stmt = select(func.count()).select_from(MessageQueue).where(
                (MessageQueue.status == MessageStatus.READY.value)
                | (MessageQueue.status == MessageStatus.PROCESSING.value)
            )
            return session.exec(stmt).one()
    
    def get_stats(self, instance_id: str) -> dict[str, Any]:
        """Get queue statistics for an instance.
        
        Returns a dict with:
        - pending_count: Number of ready + retry-ready messages
        - processing_count: Number of processing messages
        - oldest_message_age_seconds: Age of oldest message in seconds (or None)
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # next_retry_at digits.
        now = now_utc_naive()
        
        with Session(self.engine) as session:
            # Pending count (ready + retrying with next_retry_at <= now)
            pending_stmt = select(func.count()).select_from(MessageQueue).where(
                MessageQueue.instance_id == instance_id
            ).where(
                or_(
                    MessageQueue.status == MessageStatus.READY.value,
                    and_(
                        MessageQueue.status == MessageStatus.RETRYING.value,
                        MessageQueue.next_retry_at <= now
                    )
                )
            )
            pending_count = session.exec(pending_stmt).one()
            
            # Processing count
            processing_stmt = select(func.count()).select_from(MessageQueue).where(
                MessageQueue.instance_id == instance_id
            ).where(
                MessageQueue.status == MessageStatus.PROCESSING.value
            )
            processing_count = session.exec(processing_stmt).one()
            
            # Oldest message age
            oldest_stmt = select(func.min(MessageQueue.enqueued_at)).where(
                MessageQueue.instance_id == instance_id
            ).where(
                MessageQueue.status.in_([
                    MessageStatus.READY.value,
                    MessageStatus.PROCESSING.value,
                    MessageStatus.RETRYING.value
                ])
            )
            oldest = session.exec(oldest_stmt).one()
            oldest_message_age_seconds = None
            if oldest:
                # tz fix: coerce the stored value to the aware-UTC
                # frame via the shared companion (naive digits are
                # assumed-UTC per policy; legacy aware shapes pass
                # through) and subtract in that ONE frame — mixing
                # the naive ``now`` bind with an aware read raises
                # TypeError.
                oldest_aware = coerce_to_aware_utc(oldest)
                now_aware = coerce_to_aware_utc(now)
                if oldest_aware is not None and now_aware is not None:
                    oldest_message_age_seconds = (
                        now_aware - oldest_aware
                    ).total_seconds()
            
            return {
                "pending_count": pending_count,
                "processing_count": processing_count,
                "oldest_message_age_seconds": oldest_message_age_seconds
            }
