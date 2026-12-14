"""SQLModel-based ReportInjection repository.

Persistence layer for the ``report_injections`` table. Exposes the
three primitives the two delivery paths need:

* :meth:`enqueue` — register a new PENDING report (used by tests and
  callers that do not already hold a ``WriteGuardSession``; production
  enqueue happens inline in ``child_reports`` for transactional
  atomicity with the ``message_queue`` row + ``PROCESS_REPORT`` task).
* :meth:`claim_for_injection` — atomically claim ALL pending reports
  for a parent (the live agent-node drain) and mark their companion
  ``message_queue`` rows ``COMPLETED`` so they are not counted as
  pending own-queue work. Marks each row ``INJECTED``.
* :meth:`claim_for_task_delivery` — atomically claim a single report
  for the fallback ``PROCESS_REPORT`` task. Marks the row
  ``TASK_DELIVERED``; returns ``None`` when the row was already
  claimed by the injection path (exactly-once).

All claim methods use a guarded ``WHERE state = 'PENDING'`` UPDATE so
the two delivery paths cannot double-deliver a report, regardless of
which races ahead. The per-instance serialization guard in
``claim_pending_task`` (one RUNNING task per instance) guarantees the
agent-node drain and a fallback task for the SAME instance never run
concurrently, so the two claim methods are serialized per instance by
construction — the atomic claim is defense-in-depth for the
cross-instance / restart window.

The repository is intentionally sync; callers bridge to async via
``asyncio.to_thread`` (the project's standard pattern). The
agent-node drain runs inside the graph task on the event loop and
wraps the claim in ``asyncio.to_thread`` so the DB write does not
block the loop.

Phase 1 (pause-report-recovery) marker lifecycle
------------------------------------------------

The ``report_injections`` table is the home for the
DEFERRED delivery-obligation marker. State machine (mirrors the
model docstring):

* ``enqueue`` — creates a PENDING row WITH an artifact
  (``report_message_id`` set). Used by the regular completion path.
* :meth:`ensure_deferred` — creates a DEFERRED marker WITHOUT an
  artifact (``report_message_id`` NULL). The pause drop-site writers
  (Site 1, Variant B live site, Variant B idempotency guard) call
  this so a paused/cancelled obligation can be recovered later. The
  partial unique index ``uq_report_injections_oblig_triple`` (state
  IN ('PENDING','DEFERRED')) is the write-once gate: a concurrent
  duplicate ``ensure_deferred`` for the same triple raises
  ``sqlalchemy.exc.IntegrityError`` and this method absorbs it (W6).
* :meth:`find_deferred_for_parent` — Phase 2/3 recovery path lists
  the DEFERRED markers awaiting recovery for a parent.
* :meth:`transition_deferred_to_pending` — guarded ``UPDATE ...
  WHERE state='DEFERRED'`` plus a ``recovery_attempted_at`` stamp.
  rowcount=0 means another actor already recovered → returns False.

Contract: ``enqueue`` and ``ensure_deferred`` are the ONLY row-creation
paths on this table. Every non-terminal obligation is gated by the
triple unique index; every DEFERRED → INJECTED/TASK_DELIVERED
transition is forbidden by the ``state='PENDING'`` claim guards.

The recovery_attempted_at column is partial-indexed over PENDING rows
so the Phase 2 recovery sweep (``state='PENDING' AND
recovery_attempted_at IS NOT NULL``) stays cheap as the table grows.

Case-lockstep contract (C1): storage literals ('PENDING','DEFERRED',
reason values from ``daemon.constants``) and the app-layer constants
are UPPERCASE and must never drift in case. Any new state/reason value
is added to the storage enum / DDL AND the app constants in the same
change. The partial-index predicate uses the storage literals verbatim.

C4 NULL-keyed ``report_message_id`` grep-audit checklist
-------------------------------------------------------

``report_message_id`` is nullable (Phase 1 C4). NULL arises ONLY from
marker-first writes (``ensure_deferred`` — DEFERRED rows with no
artifact yet). Every consumer of the column MUST handle-or-exclude
NULL so a NULL-keyed row never silently mis-claims.

* :meth:`claim_for_injection` — guarded by ``state='PENDING'`` (not
  on ``report_message_id``); the ``RETURNING`` set only includes
  non-terminal rows. DEFERRED rows have NULL ``report_message_id``
  but are excluded by the state predicate. PASS (handles).
* :meth:`claim_for_task_delivery` — keyed on
  ``report_message_id`` via a SELECT-FIRST / UPDATE-SECOND pattern;
  the ``SELECT `` returns ``missing`` when the row is NULL-keyed
  (Phase 2 C4 acceptance — the natural ``enqueue`` path's tri-state
  is unchanged at the consumer; recovery reconciliation handles the
  NULL branch via the 2.2 reconciliation path).
* :meth:`ensure_deferred` — writes ``report_message_id=None``; the
  partial unique index absorbs concurrent duplicates (W6).
* :meth:`enqueue` — production path requires a non-NULL
  ``report_message_id`` (the artifact exists); the parameter type
  is non-optional. PASS (excludes).
* :meth:`transition_deferred_to_pending` — keyed on
  ``injection_id``, not on ``report_message_id``. PASS (excludes).
* :meth:`count_pending_for_parent` — counts by state, not by
  ``report_message_id``. PASS (excludes).
* :meth:`find_deferred_for_parent` and
  :meth:`find_deferred_for_parent_all` — keyed on state, not on
  ``report_message_id``. PASS (excludes).
* :meth:`find_completed_children_without_delivery` (Lane 2) — keyed
  on ``child_instance_id`` / ``child_message_id``, NOT on
  ``report_message_id``. PASS (excludes).
* :meth:`find_pending_past_age` (Lane 3+4) — keyed on state +
  timestamps, NOT on ``report_message_id``. PASS (excludes).
* The reconciliation path in
  :func:`InstanceManager._recover_deferred_report`
  (manager.py 2.1+2.2) explicitly handles the ``report_message_id IS
  NULL`` branch — full artifact creation when NULL, UPDATE-in-place
  when non-NULL.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple

from sqlalchemy import literal, text, true, update as sa_update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased
from sqlmodel import Session, select

from ..dependency_bus.models import DependencyWatcher, DependencyWatcherState
from ..instance.models import Instance, InstanceStatus
from ..message_queue.models import MessageQueue, MessageStatus
from ..task.models import Task
from .models import ReportInjection, ReportInjectionState

logger = logging.getLogger(__name__)


# Module-level literals captured once to avoid re-evaluating the enums
# on every claim call.
_PENDING_STATE: str = ReportInjectionState.PENDING.value
_DEFERRED_STATE: str = ReportInjectionState.DEFERRED.value
_INJECTED_STATE: str = ReportInjectionState.INJECTED.value
_TASK_DELIVERED_STATE: str = ReportInjectionState.TASK_DELIVERED.value
_FAILED_STATE: str = ReportInjectionState.FAILED.value
_MSG_COMPLETED: str = MessageStatus.COMPLETED.value

# DEFERRED marker content sentinel (incident 2026-09-08 b7ead8a4).
#
# The :class:`ReportInjection` model declares ``content: str | None``
# (nullable) per the Phase 1 marker design — a DEFERRED marker carries
# no artifact yet, ``report_message_id IS NULL`` is the pre-artifact
# Site-1 shape. Production schema, however, has ``content NOT NULL``
# because the table was originally created with a non-nullable
# ``content`` column (predates Phase 1 C4). The Phase 1 commit
# ``eeb4b286`` (2026-08-20) flipped the model to nullable but never
# added a PG ``ALTER COLUMN content DROP NOT NULL`` to
# ``InstanceManager._ensure_postgres_columns`` — the migration runner
# is SQLite-only and the SQLite companion migration doesn't touch the
# column either. The drift is documented and pinned by
# ``tests/unit/test_ensure_deferred_schema_pin.py::test_legacy_not_null_schema_accepts_marker``.
#
# Self-heal contract: the marker INSERT must satisfy whichever schema
# the deployment carries. An empty string is the truthful sentinel —
# "no content available yet, will be filled at reconciliation time by
# ``_create_subshape_a_artifacts``". No consumer of the column reads
# DEFERRED rows: ``claim_for_injection`` filters ``state='PENDING'``
# and ``claim_for_task_delivery`` keys on ``report_message_id`` (which
# is NULL on DEFERRED rows). The recovery path
# ``_create_subshape_a_artifacts`` always overwrites ``content`` with
# the fetched last-assistant content before transitioning DEFERRED →
# PENDING, so the sentinel never reaches a delivery lane.
#
# DOC-TRUTH (Reviewer W3, 2026-09-08): actually transition happens
# first; functionally moot via the backfill's blind overwrite —
# content is real by the time any consumer reads it. The W1
# claim-filter hardening on ``claim_for_injection`` (requires
# ``report_message_id IS NOT NULL``) is the structural guarantee:
# a sentinel row CANNOT reach the INJECTED lane.
_DEFERRED_MARKER_CONTENT_SENTINEL: str = ""

# IntegrityError classification (incident 2026-09-08, post-mortem on
# b7ead8a4/d90b18f9 sweep). The obligation-triple partial unique
# index ``uq_report_injections_oblig_triple`` is the ONLY constraint
# that ``ensure_deferred`` may legitimately race against — the
# W6 phantom-conflict re-read path exists exclusively to absorb
# concurrent duplicates on that index. Any OTHER constraint violation
# (NOT NULL / FOREIGN KEY / CHECK / a different UNIQUE) is a
# deterministic write defect; the current code routed them through
# the same re-read path, which produced a misleading "phantom conflict"
# log AND a wasted second INSERT — for the content-NOT-NULL case the
# second INSERT also raised NotNullViolation, leaving the marker
# stranded forever (production: leader b7ead8a4 children aae1539c /
# 8629bc77 / 50b7c9a9, all DEFERRED every sweep pass).
#
# ``_is_obligation_triple_unique_violation`` discriminates via the
# constraint NAME (PG renders it) or the column SET (SQLite renders
# the columns) — same dialect-aware discriminator the natural
# completion path uses at
# ``daemon/services/child_reports.py::_is_obligation_triple_integrity_error``.
_OBLIGATION_TRIPLE_INDEX_NAME: str = "uq_report_injections_oblig_triple"
_OBLIGATION_TRIPLE_COLUMNS: tuple[str, ...] = (
    "parent_instance_id",
    "child_instance_id",
    "child_message_id",
)


def _is_obligation_triple_unique_violation(exc: IntegrityError) -> bool:
    """Return ``True`` iff ``exc`` is the obligation-triple unique violation.

    Dialect-aware discriminator for :meth:`ensure_deferred`'s
    IntegrityError handling — mirrors the contract at
    ``daemon/services/child_reports.py::_is_obligation_triple_integrity_error``.

    * **PostgreSQL** — the constraint NAME is embedded in
      ``str(exc.orig)`` (driver renders
      ``"duplicate key value violates unique constraint
      \"uq_report_injections_oblig_triple\""``). The SQLSTATE
      ``23505`` (unique_violation) is also a hint, but other UNIQUE
      constraints on ``report_injections`` could yield the same code
      (the PK on ``injection_id`` is one); the constraint-NAME match
      is the discriminator.
    * **SQLite** — the index NAME is NOT in the error message.
      Instead, the columns covered by the index appear:
      ``"UNIQUE constraint failed: report_injections.parent_instance_id,
      report_injections.child_instance_id, report_injections.child_message_id"``.
      The simultaneous presence of all three column names is the
      SQLite discriminator. This is sound because no OTHER UNIQUE
      constraint on ``report_injections`` covers all three columns
      (the PK is on ``injection_id``; the other indexes are non-unique).

    Args:
        exc: The :class:`sqlalchemy.exc.IntegrityError` raised by
            ``session.commit()`` (or ``session.flush()``) on the
            deferred-marker INSERT.

    Returns:
        ``True`` iff the error is from the obligation-triple index.
        Any other IntegrityError (NOT NULL / FOREIGN KEY / CHECK /
        a different UNIQUE) returns ``False`` and the caller MUST
        re-raise — silently absorbing a deterministic write defect is
        exactly the b7ead8a4 bug class.
    """
    orig = getattr(exc, "orig", None)
    msg = str(orig) if orig is not None else str(exc)

    # Constraint-name match (PG; SQLite future-proof if the driver
    # ever starts emitting the index name).
    if _OBLIGATION_TRIPLE_INDEX_NAME in msg:
        return True

    # Column-set match (SQLite). All three obligation-triple columns
    # must appear together — a UNIQUE on a strict subset (none
    # exist on ``report_injections`` today) would not match all
    # three, and a multi-column UNIQUE that includes all three
    # alongside an extra column would still match — which is
    # acceptable (the obligation triple is still violated).
    return all(col in msg for col in _OBLIGATION_TRIPLE_COLUMNS)

# Phase 2 (pause-report-recovery) sweep: the parent terminal set is
# the same set the pause-cascade selectors use
# (``InstanceStatus.is_valid`` terminal set + FAILED for task-level
# failures). Mirrored verbatim from
# ``daemon/services/job_queue_service.py:TERMINAL_STATUSES``.
_PARENT_TERMINAL_STATUSES: frozenset[str] = frozenset(
    {
        InstanceStatus.COMPLETED.value,
        InstanceStatus.ERROR.value,
        InstanceStatus.TERMINATED.value,
        InstanceStatus.FAILED.value,
    }
)

# ``dependency_watchers.state`` note (PENDING / FIRED / CANCELLED):
# the watcher table's ``state`` is its own TEXT enum
# (:class:`DependencyWatcherState`) and is NOT the same as
# ``ReportInjectionState``. The FIRED-exclusion subquery below
# references ``DependencyWatcherState.FIRED.value`` directly.


class TaskDeliveryClaim(NamedTuple):
    """Tri-state result of :meth:`ReportInjectionRepository.claim_for_task_delivery`.

    Distinguishes three outcomes so the caller never silently loses a
    report by conflating "no row" with "already delivered":

    * ``"claimed"`` — a PENDING row existed and this call atomically
      transitioned it to ``TASK_DELIVERED``. The task OWNS delivery and
      proceeds with the normal message-processing pipeline. ``row`` is
      the claimed :class:`ReportInjection`.
    * ``"already_delivered"`` — a row exists but is terminal
      (``INJECTED`` by the live agent-node drain, or
      ``TASK_DELIVERED`` by a prior task run). The task MUST skip
      (dedup gate). ``row`` is ``None``.
    * ``"missing"`` — no ``report_injections`` row exists for this
      ``report_message_id`` at all (e.g. a ``PROCESS_REPORT`` task
      created by older code before this table existed, or a code path
      that forgot to enqueue). The task MUST proceed with normal
      delivery — treating "missing" as "delivered" would silently lose
      the report. ``row`` is ``None``.
    """

    status: str
    row: ReportInjection | None


class ReportInjectionRepository:
    """SQLModel-based repository for the ``report_injections`` table.

    All methods are synchronous; callers bridge to async via
    ``asyncio.to_thread`` or invoke from inside a worker-thread
    context.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy Engine bound to a SQLite or PostgreSQL
                database. Should be the same shared engine used by the
                other repositories to avoid lock contention.
        """
        self.engine = engine

    # --------------------------------------------------------
    # INTERNAL HELPERS
    # --------------------------------------------------------

    def _now_iso(self) -> str:
        """Return current UTC time as ISO-8601 string."""
        return datetime.now(timezone.utc).isoformat()

    # --------------------------------------------------------
    # CREATE
    # --------------------------------------------------------

    def enqueue(
        self,
        parent_instance_id: str,
        child_instance_id: str,
        child_message_id: str,
        report_message_id: str,
        content: str,
    ) -> ReportInjection:
        """Insert a new PENDING report-injection row (WITH artifact).

        Production enqueue happens INLINE in
        ``child_reports._process_child_completion_db_sync`` (same
        ``WriteGuardSession`` transaction as the ``message_queue``
        row + ``PROCESS_REPORT`` task) for crash-consistency. This
        method exists for tests and for any caller that does not
        already hold a session.

        Phase 1 (pause-report-recovery): this is one of the ONLY two
        row-creation paths on this table (the other is
        :meth:`ensure_deferred`). The regular completion path uses
        ``enqueue`` because it has a real artifact
        (``report_message_id`` set, ``content`` non-null). Pause
        drop-site writers use ``ensure_deferred`` (no artifact yet —
        Phase 2 reconciliation fills it in).

        Args:
            parent_instance_id: The parent that should receive the
                report.
            child_instance_id: The child that produced the report.
            child_message_id: The child's completed ``message_id``.
            report_message_id: The ``message_id`` of the companion
                ``completion_report`` row in ``message_queue``.
            content: The report text to inject.

        Returns:
            The persisted :class:`ReportInjection` row (refreshed
            with any DB-side defaults).
        """
        row = ReportInjection(
            parent_instance_id=parent_instance_id,
            child_instance_id=child_instance_id,
            child_message_id=child_message_id,
            report_message_id=report_message_id,
            content=content,
        )
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    # --------------------------------------------------------
    # PHASE 1 — DEFERRED marker lifecycle
    # --------------------------------------------------------

    def ensure_deferred(
        self,
        parent_instance_id: str,
        child_instance_id: str,
        child_message_id: str,
        deferred_reason: str,
    ) -> ReportInjection | None:
        """Write-once insert (or in-place update) of a DEFERRED marker.

        Pause drop-site writers (Site 1 at
        ``message_processing_pipeline.py``, Variant B live site at
        ``child_reports.py:2106``, Variant B idempotency guard at
        ``child_reports.py:1626``) call this to record a
        delivery-obligation marker when the natural completion path
        is blocked. Phase 2's router/sweep will recover the marker
        back to PENDING via
        :meth:`transition_deferred_to_pending` and then complete the
        delivery.

        Three call shapes, gated by the partial unique index
        ``uq_report_injections_oblig_triple`` (``WHERE state IN
        ('PENDING','DEFERRED')`` — the write-once gate):

        * **No existing non-terminal row**: insert a fresh DEFERRED
          row with ``report_message_id=None`` and
          ``content=_DEFERRED_MARKER_CONTENT_SENTINEL`` (empty string
          — satisfies legacy prod ``content NOT NULL`` schema; see
          the sentinel's module-level docstring for the audit
          checklist of consumers).
        * **Concurrent duplicate** (e.g. router vs sweep vs Site 1
          racing the same triple): the partial unique index rejects
          the second INSERT with ``sqlalchemy.exc.IntegrityError``;
          this method absorbs the error (W6 — the child-keyed bus
          lock does NOT serialize the three actors, so the index is
          the only cross-actor gate). Post-rollback the triple is
          re-read: a non-terminal row → in-place reason update (or
          benign no-op); a terminal row → positive delivery
          evidence → legitimate no-op.
        * **Existing DEFERRED/PENDING row for the same triple**:
          re-fetch and (only if the ``deferred_reason`` differs) UPDATE
          the reason in-place. Never duplicates; never escalates the
          state.

        Debug Phase 4 (2026-09-07) — INSERT-ON-MISSING: the
        post-rollback re-read covers ALL states, and absence of rows
        is NEVER interpreted as "already delivered". An
        ``IntegrityError`` with ZERO rows for the obligation triple
        (a phantom conflict — e.g. the row was deleted by the drift
        sweep's dead-parent Pattern (e) DELETE, or escalated to
        terminal and removed between INSERT and SELECT) previously
        produced a FALSE-POSITIVE "racing delivery won" no-op that
        stranded the parent's completion gate permanently and made
        the recovery sweep self-heal impossible (production incident
        leader b7ead8a4 / child d90b18f9, 2026-09-07). The corrected
        semantics:

        * terminal row present BEFORE the insert (pre-check) →
          POSITIVE evidence of delivery → legitimate no-op (the
          partial unique index does NOT cover terminal rows, so the
          insert alone could not detect this);
        * non-terminal row present → duplicate absorbed (W6, above);
        * ZERO rows present → INSERT a fresh DEFERRED marker
          (insert-on-missing). If that retry also raises
          ``IntegrityError`` and the re-read STILL finds no row, the
          error is re-raised — a persistent conflict with zero rows
          is a real DB failure, and silently claiming "already
          delivered" is the bug class this method must never
          exhibit. Callers already wrap this method best-effort.

        IntegrityError subtype classification (incident 2026-09-08,
        post-mortem on b7ead8a4/d90b18f9 sweep):
        ``_is_obligation_triple_unique_violation`` discriminates the
        obligation-triple unique violation from every other
        ``IntegrityError`` (NOT NULL / FOREIGN KEY / CHECK / a
        different UNIQUE). Deterministic violations re-raise
        IMMEDIATELY without the phantom-conflict retry — that retry
        can only absorb an obligation-triple race. A NOT NULL on the
        ``content`` column (the legacy prod schema, NOT NULL on a
        column the model declares nullable) raises ``NotNullViolation``
        every pass; the pre-fix code silently logged "phantom
        conflict" and tried a second INSERT with the SAME params,
        which raised the SAME error — leader b7ead8a4's three
        children (aae1539c / 8629bc77 / 50b7c9a9) stayed DEFERRED
        every sweep forever. The fix routes NOT NULL / FK / CHECK /
        non-triple-UNIQUE straight to a truthful "deterministic
        IntegrityError — re-raising without phantom-conflict retry"
        ERROR log + re-raise; the per-row callers (sweep /
        ``message_processing_pipeline`` Site 1) already log + count
        errors, so the row is retried next cycle after the schema
        mismatch is fixed.

        Args:
            parent_instance_id: The parent that should eventually
                receive the report.
            child_instance_id: The child that produced the report.
            child_message_id: The child's completed ``message_id``.
            deferred_reason: One of the ``DEFERRED_REASON_*``
                constants in ``daemon.constants`` (UPPERCASE;
                C1 case-lockstep contract — the value written here
                matches the storage enum literal verbatim).

        Returns:
            The persisted :class:`ReportInjection` row when this call
            inserted or updated; ``None`` when the call was a
            no-op — which now REQUIRES positive evidence: either a
            concurrent duplicate was absorbed (non-terminal row
            present) or a terminal row proves delivery. ``None`` is
            NEVER returned for a zero-row triple.

        Raises:
            Any non-integrity DB error propagates.
            ``IntegrityError`` on the obligation-triple index is
            absorbed EXCEPT in the persistent-conflict-with-zero-rows
            case (insert-on-missing retry also rejected with still no
            row visible), where it re-raises. ``IntegrityError`` on ANY
            OTHER constraint (NOT NULL / FOREIGN KEY / CHECK /
            different UNIQUE) re-raises IMMEDIATELY — the
            phantom-conflict retry path can only legitimately absorb
            the obligation-triple race, and routing deterministic
            violations through it was the b7ead8a4 bug class.
        """
        try:
            # Positive-evidence pre-check (Debug Phase 4): the partial
            # unique index only gates (parent, child, msg) among
            # NON-TERMINAL rows — a fresh DEFERRED insert alongside an
            # existing TERMINAL row is index-LEGAL (re-spawn
            # allowance). Since "already delivered" must rest on
            # positive evidence, the terminal check happens BEFORE the
            # insert: a delivered obligation has nothing to preserve.
            with Session(self.engine) as session:
                delivered = session.exec(
                    select(ReportInjection)
                    .where(
                        ReportInjection.parent_instance_id
                        == parent_instance_id
                    )
                    .where(
                        ReportInjection.child_instance_id
                        == child_instance_id
                    )
                    .where(
                        ReportInjection.child_message_id
                        == child_message_id
                    )
                    .where(
                        ReportInjection.state.in_([
                            _INJECTED_STATE,
                            _TASK_DELIVERED_STATE,
                            _FAILED_STATE,
                        ])
                    )
                ).first()
            if delivered is not None:
                _is_failed = delivered.state == _FAILED_STATE
                logger.info(
                    f"[ReportInjection] ensure_deferred no-op: terminal "
                    f"row present (state={delivered.state}, "
                    f"delivered_at={delivered.delivered_at}) — "
                    f"{'dead-letter marker present — obligation abandoned, not delivered' if _is_failed else 'positive delivery evidence'} "
                    f"for "
                    f"parent={parent_instance_id[:8]}..., "
                    f"child={child_instance_id[:8]}..., "
                    f"msg={child_message_id[:8]}... "
                    f"(original reason={deferred_reason}) "
                    f"— no action needed"
                )
                return None
            return self._insert_deferred_marker(
                parent_instance_id=parent_instance_id,
                child_instance_id=child_instance_id,
                child_message_id=child_message_id,
                deferred_reason=deferred_reason,
            )
        except IntegrityError as exc:
            # IntegrityError subtype classification (incident 2026-09-08,
            # post-mortem on b7ead8a4/d90b18f9). Only the obligation-
            # triple unique violation is the legitimate phantom-conflict
            # case — concurrent INSERTs racing the partial unique index
            # ``uq_report_injections_oblig_triple``. Every OTHER
            # IntegrityError is a deterministic write defect:
            #   * NOT NULL (e.g. legacy ``content NOT NULL`` schema) →
            #     real schema mismatch, retrying with another None
            #     will raise the same constraint every pass.
            #   * FOREIGN KEY / CHECK → storage-shape defect.
            #   * UNIQUE on a different column (e.g. ``injection_id``
            #     PK collision) → caller defect (UUID collision is
            #     effectively impossible, but the contract still
            #     applies).
            #
            # Routing ALL IntegrityErrors through the phantom-conflict
            # re-read path produced two production-visible failures:
            #   1. The misleading "phantom conflict (row deleted or
            #      escalated between INSERT and re-read)" log fired
            #      for what was actually a schema-mismatch NotNull
            #      violation (incident 2026-09-08 15:27+07 on leader
            #      b7ead8a4 children aae1539c/8629bc77/50b7c9a9).
            #   2. The insert-on-missing retry ALSO raised NotNull
            #      (same INSERT params → same violation), so the row
            #      was stranded forever — every sweep pass produced
            #      the same error pair.
            #
            # Deterministic violations must re-raise immediately and
            # be observable by the caller / log infrastructure. The
            # only path that benefits from the re-read is the
            # obligation-triple unique violation.
            if not _is_obligation_triple_unique_violation(exc):
                # Deterministic constraint violation — NOT a delivery
                # race. Surface the bug; the per-row caller (the
                # sweep's ``_recover_one_no_row`` and the Site 1
                # dispatcher in ``message_processing_pipeline.py``)
                # is best-effort and logs+swallows, but the log line
                # must NOT lie about a phantom conflict.
                logger.error(
                    f"[ReportInjection] ensure_deferred: "
                    f"deterministic IntegrityError (NOT a delivery race) "
                    f"for parent={parent_instance_id[:8]}..., "
                    f"child={child_instance_id[:8]}..., "
                    f"msg={child_message_id[:8]}..., "
                    f"reason={deferred_reason}: "
                    f"{type(exc).__name__}: {exc.orig if exc.orig else exc} — "
                    f"re-raising without phantom-conflict retry "
                    f"(schema/write defect; no row state change)"
                )
                raise
            # ── Obligation-triple unique violation → existing
            # convergence path (W6 / Debug Phase 4 insert-on-missing).
            with Session(self.engine) as session:
                # W6: concurrent duplicate (router/sweep/Site 1 races
                # the same triple). The child-keyed bus lock does
                # NOT serialize the three actors — this is the only
                # cross-actor gate. Roll back, then read the triple
                # across ALL states: the routing decision needs
                # POSITIVE evidence, not absence.
                session.rollback()
                existing = self._fetch_obligation_row(
                    session,
                    parent_instance_id=parent_instance_id,
                    child_instance_id=child_instance_id,
                    child_message_id=child_message_id,
                )
                if existing is None:
                    # INSERT-ON-MISSING (Debug Phase 4): the
                    # IntegrityError fired but NO row exists for the
                    # triple in ANY state. Absence of rows is not
                    # delivery — it is an obligation with no marker
                    # (phantom conflict: delete / terminal-
                    # escalation race). Insert the marker now; the
                    # sweep/router recover it as usual.
                    logger.warning(
                        f"[ReportInjection] ensure_deferred: "
                        f"IntegrityError with ZERO rows for "
                        f"parent={parent_instance_id[:8]}..., "
                        f"child={child_instance_id[:8]}..., "
                        f"msg={child_message_id[:8]}... — phantom "
                        f"conflict (row deleted or escalated between "
                        f"INSERT and re-read); inserting DEFERRED "
                        f"marker (insert-on-missing, "
                        f"reason={deferred_reason})"
                    )
                    try:
                        return self._insert_deferred_marker(
                            parent_instance_id=parent_instance_id,
                            child_instance_id=child_instance_id,
                            child_message_id=child_message_id,
                            deferred_reason=deferred_reason,
                        )
                    except IntegrityError:
                        # Convergence: a legitimate concurrent insert
                        # raced ours — its row MUST now be visible.
                        with Session(self.engine) as session2:
                            session2.rollback()
                            existing = self._fetch_obligation_row(
                                session2,
                                parent_instance_id=parent_instance_id,
                                child_instance_id=child_instance_id,
                                child_message_id=child_message_id,
                            )
                        if existing is None:
                            # Persistent conflict with zero rows is a
                            # REAL DB failure (constraint unrelated to
                            # the triple, or storage-level fault).
                            # Re-raise — silently concluding "already
                            # delivered" here is exactly the
                            # false-positive bug class (b7ead8a4).
                            logger.error(
                                f"[ReportInjection] ensure_deferred: "
                                f"repeated IntegrityError with still "
                                f"ZERO rows for "
                                f"parent={parent_instance_id[:8]}..., "
                                f"child={child_instance_id[:8]}..., "
                                f"msg={child_message_id[:8]}... — "
                                f"persistent conflict, NOT a delivery "
                                f"race; re-raising (no silent no-op)"
                            )
                            raise
                        logger.info(
                            f"[ReportInjection] ensure_deferred: "
                            f"insert-on-missing lost a legitimate "
                            f"insert race for "
                            f"parent={parent_instance_id[:8]}..., "
                            f"child={child_instance_id[:8]}..., "
                            f"msg={child_message_id[:8]}... — winner "
                            f"row now visible; falling through to "
                            f"duplicate routing"
                        )
                        # Fall through to state routing below.
            if existing.state in (_PENDING_STATE, _DEFERRED_STATE):
                if existing.deferred_reason != deferred_reason:
                    logger.info(
                        f"[ReportInjection] ensure_deferred updating "
                        f"reason for existing row "
                        f"injection_id={existing.injection_id[:8]}... "
                        f"{existing.deferred_reason} -> {deferred_reason}"
                    )
                    # Guarded Core UPDATE (transition_deferred_to_pending
                    # style) — ``existing`` is detached (loaded in a now-
                    # closed session), so never re-attach ORM objects;
                    # state-guarded so a concurrent terminal escalation
                    # is not overwritten.
                    with Session(self.engine) as session:
                        session.execute(
                            sa_update(ReportInjection)
                            .where(
                                ReportInjection.injection_id
                                == existing.injection_id
                            )
                            .where(
                                ReportInjection.state.in_([
                                    _PENDING_STATE,
                                    _DEFERRED_STATE,
                                ])
                            )
                            .values(deferred_reason=deferred_reason)
                        )
                        session.commit()
                    existing.deferred_reason = deferred_reason
                    return existing
                logger.debug(
                    f"[ReportInjection] ensure_deferred: duplicate "
                    f"DEFERRED marker skipped (another actor already "
                    f"wrote it) — benign, for "
                    f"parent={parent_instance_id[:8]}..., "
                    f"child={child_instance_id[:8]}..., "
                    f"msg={child_message_id[:8]}... "
                    f"(reason={deferred_reason})"
                )
                return None
            # Terminal row present — POSITIVE evidence that delivery
            # happened (INJECTED by the live drain / TASK_DELIVERED by
            # the fallback task / FAILED dead-letter). This is the
            # ONLY legitimate "already delivered" conclusion.
            logger.info(
                f"[ReportInjection] ensure_deferred no-op: terminal "
                f"row present (state={existing.state}, "
                f"delivered_at={existing.delivered_at}) — positive "
                f"delivery evidence for "
                f"parent={parent_instance_id[:8]}..., "
                f"child={child_instance_id[:8]}..., "
                f"msg={child_message_id[:8]}... "
                f"(original reason={deferred_reason}) "
                f"— no action needed"
            )
            return None

    # OPS-RUNBOOK (Reviewer W3, 2026-09-08): pre-backfill DEFERRED
    # rows legitimately carry content='' — do not interpret as missing
    # report; backfill overwrites.
    def _insert_deferred_marker(
        self,
        *,
        parent_instance_id: str,
        child_instance_id: str,
        child_message_id: str,
        deferred_reason: str,
    ) -> ReportInjection:
        """Insert a fresh DEFERRED marker row and commit it.

        Single-row-creation seam used by both the fast path and the
        insert-on-missing retry in :meth:`ensure_deferred`. Kept as a
        separate method so tests can inject a phantom
        ``IntegrityError`` on the first attempt without mocking the
        engine.

        Sentinel content (incident 2026-09-08, post-mortem on
        b7ead8a4/d90b18f9): production schema has ``content NOT NULL``
        (legacy from before Phase 1 C4 made the model nullable).
        Inserting ``None`` raised
        ``psycopg.errors.NotNullViolation`` on every sweep pass and
        stranded the leader's recovery forever. The sentinel is an
        empty string (``_DEFERRED_MARKER_CONTENT_SENTINEL``) — truthful
        "no content yet, will be filled by
        ``_create_subshape_a_artifacts`` at reconciliation" — and
        satisfies both the legacy NOT NULL schema and the
        Phase-1-intended nullable schema. No consumer of ``content``
        reads a DEFERRED row (see module docstring's audit checklist).

        Returns:
            The persisted :class:`ReportInjection` row.

        Raises:
            ``IntegrityError`` when the obligation-triple partial
            unique index rejects the insert.
        """
        with Session(self.engine) as session:
            row = ReportInjection(
                parent_instance_id=parent_instance_id,
                child_instance_id=child_instance_id,
                child_message_id=child_message_id,
                report_message_id=None,
                content=_DEFERRED_MARKER_CONTENT_SENTINEL,
                state=_DEFERRED_STATE,
                deferred_reason=deferred_reason,
                delivered_at=None,
                recovery_attempted_at=None,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            logger.info(
                f"[ReportInjection] DEFERRED marker written: "
                f"parent={parent_instance_id[:8]}..., "
                f"child={child_instance_id[:8]}..., "
                f"msg={child_message_id[:8]}..., "
                f"reason={deferred_reason}"
            )
            return row

    @staticmethod
    def _fetch_obligation_row(
        session: Session,
        *,
        parent_instance_id: str,
        child_instance_id: str,
        child_message_id: str,
    ) -> ReportInjection | None:
        """Read the obligation triple across ALL states.

        Routing priority in :meth:`ensure_deferred`:

        * A NON-TERMINAL row (PENDING/DEFERRED) wins — it is the live
          obligation another actor already wrote (duplicate path).
        * Else a TERMINAL row (INJECTED/TASK_DELIVERED/FAILED) — the
          POSITIVE delivery-evidence shape.
        * Else ``None`` — genuinely zero rows (insert-on-missing
          territory).

        The previous read filtered to non-terminal states only, which
        is what conflated "no row" with "delivered" (repository.py
        read-path warning mirrored at the write path).
        """
        non_terminal = session.exec(
            select(ReportInjection)
            .where(
                ReportInjection.parent_instance_id == parent_instance_id
            )
            .where(
                ReportInjection.child_instance_id == child_instance_id
            )
            .where(
                ReportInjection.child_message_id == child_message_id
            )
            .where(
                ReportInjection.state.in_([
                    _PENDING_STATE,
                    _DEFERRED_STATE,
                ])
            )
        ).first()
        if non_terminal is not None:
            return non_terminal
        return session.exec(
            select(ReportInjection)
            .where(
                ReportInjection.parent_instance_id == parent_instance_id
            )
            .where(
                ReportInjection.child_instance_id == child_instance_id
            )
            .where(
                ReportInjection.child_message_id == child_message_id
            )
            .where(
                ReportInjection.state.in_([
                    _INJECTED_STATE,
                    _TASK_DELIVERED_STATE,
                    _FAILED_STATE,
                ])
            )
        ).first()

    def find_delivered_for_pair(
        self,
        parent_instance_id: str,
        child_instance_id: str,
    ) -> list[ReportInjection]:
        """The DELIVERED injection rows for the (parent, child) pair.

        The reconciliation sweep's DELIVERY-EVIDENCE probe
        (Proposal B PR3 — RDRS lane 7, the design's R1/R1b): "has a
        report-injection row been DELIVERED for this
        (commissioner, worker) pair?".

        **STATE FILTER (MAJ-1, the binding ruling).** DELIVERED states
        ONLY — ``INJECTED`` + ``TASK_DELIVERED``. The previous read
        (``find_any_for_pair``, now removed) was deliberately
        state-AGNOSTIC — "ANY state is positive delivery evidence".
        That rationale is **OVERTURNED by ruling**: a ``PENDING`` or
        ``DEFERRED`` row is an UNFULFILLED obligation (the delivery has
        NOT happened) and a ``FAILED`` row is a DELIVERY FAILURE —
        neither is delivery evidence. Treating them as evidence let the
        sweep SATISFY a commission whose report was never delivered (the
        D2 premature-publish harm, re-created from the far side), and
        the FAILURE state in particular was the worst offender: a row
        the delivery path explicitly gave up on read as a delivery.

        **COMMISSION LINKAGE (MAJ-1, the binding ruling).** The rows
        are returned for the CALLER's Python-side bound: a row STRICTLY
        OLDER than the commission's mint belongs to an EARLIER
        commission on the same pair, so it cannot be THIS commission's
        evidence. The bound is applied by the CALLER (the sweep),
        PYTHON-side, because the two columns carry different ISO
        shapes — the commission's ``now_utc_iso()`` vs the injection
        row's ``datetime.now(timezone.utc).isoformat()`` — and a TEXT
        comparison across shapes is not safe (the TEXT-ISO convention
        forbids a string comparison in SQL).

        NOT keyed on ``child_message_id``: the commission row does NOT
        carry the child's message id, so the pair read is the coarsest
        CORRECT evidence shape for the sweep (the same shape the
        lane-2 PREFIX ledger uses — the commissioner/worker PAIR, not a
        message triple).

        Ordered newest-first (``created_at DESC``): the newest delivered
        row is the strongest candidate, so a caller that short-circuits
        on the first qualifying row reads at most one row.

        Read-only; writes nothing.
        """
        if not parent_instance_id or not child_instance_id:
            return []
        with Session(self.engine) as session:
            return list(
                session.exec(
                    select(ReportInjection)
                    .where(
                        ReportInjection.parent_instance_id == parent_instance_id
                    )
                    .where(
                        ReportInjection.child_instance_id == child_instance_id
                    )
                    .where(
                        ReportInjection.state.in_([
                            _INJECTED_STATE,
                            _TASK_DELIVERED_STATE,
                        ])
                    )
                    .order_by(ReportInjection.created_at.desc())
                ).all()
            )

    def find_row_by_report_message_id(
        self, report_message_id: str | None
    ) -> ReportInjection | None:
        """Return the ``ReportInjection`` row for ``report_message_id``.

        Phase 2 (pause-report-recovery task 2.3) helper for the FM-1
        type-aware guard's exemption predicate. Returns ``None``
        for NULL-keyed rows (C4 — the Site-1 marker shape, handled
        by the recovery sweep / router before the FM-1 loop).

        Args:
            report_message_id: The ``message_id`` to look up; ``None``
                returns ``None`` (C4 — NULL-keyed rows are
                pre-artifact markers, not deliverable PROCESS_REPORT
                tasks).

        Returns:
            The :class:`ReportInjection` row, or ``None`` when no
            row exists for ``report_message_id``.
        """
        if report_message_id is None:
            return None
        with Session(self.engine) as session:
            return session.exec(
                select(ReportInjection).where(
                    ReportInjection.report_message_id == report_message_id
                )
            ).first()

    def find_deferred_for_parent(
        self, parent_instance_id: str
    ) -> list[ReportInjection]:
        """Return all DEFERRED markers awaiting recovery for a parent.

        Phase 2/3 recovery path: router/sweep lists DEFERRED markers
        for a parent and transitions them back to PENDING via
        :meth:`transition_deferred_to_pending`. Ordered by
        ``created_at`` ascending (oldest first) — matches the drain
        order so the recovery sweep is stable across concurrent
        recovery actors.

        Diagnostic / non-hot-path. Used by the Phase 2 router re-entry
        and the Phase 2/3 sweep service.

        Args:
            parent_instance_id: The parent whose DEFERRED markers
                should be listed.

        Returns:
            List of :class:`ReportInjection` rows with
            ``state='DEFERRED'`` for the parent, oldest first. Empty
            list when none.
        """
        with Session(self.engine) as session:
            stmt = (
                select(ReportInjection)
                .where(ReportInjection.parent_instance_id == parent_instance_id)
                .where(ReportInjection.state == _DEFERRED_STATE)
                .order_by(ReportInjection.created_at.asc())
            )
            return list(session.exec(stmt).all())

    def has_open_obligation_for_parent(
        self, parent_instance_id: str
    ) -> bool:
        """True iff the parent has at least one OPEN delivery obligation.

        An open obligation is a row in state ``PENDING`` (the report
        is enqueued but not yet delivered — the claim paths have not
        won it yet) or ``DEFERRED`` (the pause-report-recovery marker
        awaiting its recovery pass — ``daemon/services/`` lane-2/3
        recovery transitions it back to ``PENDING``). BOTH are
        UNFULFILLED obligations: the parent is still OWED a report, so
        a delivery lane still has work to do for it.

        The terminal states (``INJECTED`` / ``TASK_DELIVERED`` /
        ``FAILED``) are NOT open obligations — the delivery already
        happened (or was dead-lettered).

        Used by the WAITING_CHILDREN watchdog's wake-source gate
        (anomaly ``a370b036``): a parent with an open report
        obligation is NOT wedged — the injection lane will deliver to
        it, so the wedge backstop must stay silent.

        Args:
            parent_instance_id: The parent whose obligations are
                probed.

        Returns:
            ``True`` when at least one ``PENDING``/``DEFERRED`` row
            exists for the parent; ``False`` otherwise (including the
            no-rows case).
        """
        with Session(self.engine) as session:
            stmt = (
                select(ReportInjection)
                .where(
                    ReportInjection.parent_instance_id == parent_instance_id
                )
                .where(
                    ReportInjection.state.in_(
                        [_PENDING_STATE, _DEFERRED_STATE]
                    )
                )
                .limit(1)
            )
            return session.exec(stmt).first() is not None

    def release_open_obligations_for_parent(
        self, parent_instance_id: str
    ) -> int:
        """Phase 5 (chat-bound instance lifecycle) — R9 release.

        Move a superseded parent's OPEN delivery obligations
        (``PENDING`` / ``DEFERRED``) to the terminal ``FAILED``
        dead-letter state so the recovery sweep stops re-delivering
        into a fenced instance. A CLAIM is NOT a release
        (``claim_for_injection`` / ``claim_for_task_delivery`` guard on
        ``PENDING`` and would leave the row claimable again after a
        failed turn); this guarded UPDATE is the one-way terminal write.

        The record is NOT deleted (plan §4.7 D8: the children's
        completion records stay recorded) — only the OPEN obligation is
        neutralised.

        Idempotent: a second run matches 0 rows (both states are gone).

        Args:
            parent_instance_id: the superseded instance's id.

        Returns:
            The number of rows transitioned to ``FAILED``.
        """
        with Session(self.engine) as session:
            result = session.execute(
                sa_update(ReportInjection)
                .where(
                    ReportInjection.parent_instance_id == parent_instance_id
                )
                .where(
                    ReportInjection.state.in_(
                        [_PENDING_STATE, _DEFERRED_STATE]
                    )
                )
                .values(state=_FAILED_STATE)
            )
            count = int(result.rowcount or 0)
            session.commit()
            return count

    def transition_deferred_to_pending(
        self, injection_id: str
    ) -> bool:
        """Atomically transition DEFERRED → PENDING (guarded UPDATE).

        Recovery actor entry point. Stamps ``recovery_attempted_at``
        so the Phase 2 sweep can re-process mid-sweep-crash rows
        (FM-13). Exactly one of the concurrent recovery actors (router
        / sweep / FM-1-guarded path) wins the race; losers see
        ``rowcount=0`` and skip.

        Args:
            injection_id: The :class:`ReportInjection` to recover.

        Returns:
            ``True`` when this call atomically transitioned the row
            from DEFERRED to PENDING (caller OWNS the recovery —
            proceed to the full enqueue). ``False`` when rowcount=0 —
            another actor already recovered the row, or the row was
            never DEFERRED (terminal / missing). The caller MUST skip
            in that case.
        """
        now_iso = self._now_iso()
        with Session(self.engine) as session:
            result = session.execute(
                sa_update(ReportInjection)
                .where(ReportInjection.injection_id == injection_id)
                .where(ReportInjection.state == _DEFERRED_STATE)
                .values(
                    state=_PENDING_STATE,
                    recovery_attempted_at=now_iso,
                )
            )
            if result.rowcount == 0:
                session.rollback()
                return False
            session.commit()
            return True

    # --------------------------------------------------------
    # PHASE 2 — recovery sweep (5 lanes)
    # --------------------------------------------------------

    def find_deferred_for_parent_all(
        self,
        *,
        parent_not_terminal: bool,
        limit: int = 100,
    ) -> list[ReportInjection]:
        """Find DEFERRED rows for the periodic sweep (Lane 1 + Lane 5).

        Phase 2 (pause-report-recovery, W1). Periodic sweep Lane 1
        (DEFERRED rows for non-terminal parents — gated by
        ``has_instance_busy(parent_id)``, no age bound; age
        filtering lives on Lanes 3+4 via ``find_pending_past_age``)
        and Lane 5 (ORPHAN — DEFERRED rows whose parent is TERMINAL)
        share the same SELECT shape, parameterized by
        ``parent_not_terminal``:

        * ``parent_not_terminal=True`` — terminal parents EXCLUDED
          (the periodic sweep's Lane 1 + Lane 2 contract; Lane 5 owns
          terminal-parent rows).
        * ``parent_not_terminal=False`` — all parents (the ORPHAN lane
          and diagnostic/manual callers).

        Args:
            parent_not_terminal: ``True`` → filter to non-terminal
                parents; ``False`` → include terminal parents too.
            limit: Cap the number of rows returned (MVP growth rule —
                batch cap 100/run, remainder logged and picked up on
                the next cycle).

        Returns:
            List of :class:`ReportInjection` rows in DEFERRED state,
            oldest first. Empty list when none.
        """
        with Session(self.engine) as session:
            stmt = (
                select(ReportInjection, Instance.parent_id)
                .join(
                    Instance,
                    Instance.instance_id == ReportInjection.parent_instance_id,
                )
                .where(ReportInjection.state == _DEFERRED_STATE)
            )
            if parent_not_terminal:
                stmt = stmt.where(
                    ~Instance.status.in_(_PARENT_TERMINAL_STATUSES)
                )
            stmt = (
                stmt.order_by(ReportInjection.created_at.asc())
                .limit(limit)
            )
            rows = list(session.exec(stmt).all())
            # Returning just the ReportInjection rows — the JOIN is
            # for filtering only.
            return [row for row, _parent_id in rows]

    def count_outstanding_for_subtree(
        self,
        subtree_ids: list[str],
        *,
        exclude_child_id: str | None = None,
    ) -> int:
        """Count non-terminal obligation rows keyed to a mission subtree.

        wi-1fbee2ec (report-obligation visibility, 2026-11-01) — the
        read behind BOTH completion-gate hold inputs (the in-turn
        attestation arm and the emission-time ``_root_completion_gate``
        leg 6). "Outstanding descendant report obligation" = a
        ``report_injections`` row in a NON-TERMINAL state (``PENDING``
        or ``DEFERRED`` — the write-once index's obligation set) whose
        delivery is owed to or from a member of the gated instance's
        permanent subtree:

        * ``parent_instance_id IN subtree_ids`` — a member of the
          subtree (including the gated instance itself) is the
          RECIPIENT of an undelivered report (the 10:35 shape: the
          terminal child's report owed to the gated root).
        * ``child_instance_id IN subtree_ids`` — a DESCENDANT of the
          gated instance completed and its work product is still
          undelivered (covers cross-tree recipient routing, where the
          recipient sits outside the subtree but the obligation
          originates inside it).

        ``exclude_child_id`` drops the gated instance's OWN report
        obligation (child == gated instance, recipient == its parent
        outside the subtree): a mid-level instance's own undelivered
        upward report is its PARENT's gate concern, never a reason to
        hold this instance's emission — and counting it would deny
        the very emission that drives the delivery.

        Delivered rows (``INJECTED`` / ``TASK_DELIVERED``) and the
        ``FAILED`` dead-letter sentinel are excluded (terminal
        states — no obligation outstanding). Re-owed cycles mint a
        FRESH non-terminal row (the partial index covers PENDING /
        DEFERRED only), so a revived obligation re-arms the count
        naturally.

        Args:
            subtree_ids: Permanent-lineage tree ids (root INCLUDED —
                ``get_tree_ids_permanent`` shape). Callers apply their
                own hot-path caps before calling.
            exclude_child_id: The gated instance id (its own upward
                obligation is excluded; ``None`` counts everything).

        Returns:
            Non-negative count. Raises on DB errors — the callers'
                D1 error postures (fail-closed HOLD/DENY, error path
                isolated from every fail-open catch) own the
                conversion; this method never guesses.
        """
        from sqlalchemy import func, or_

        if not subtree_ids:
            return 0
        with Session(self.engine) as session:
            stmt = (
                select(func.count())
                .select_from(ReportInjection)
                .where(
                    ReportInjection.state.in_(
                        (_PENDING_STATE, _DEFERRED_STATE)
                    )
                )
                .where(
                    or_(
                        ReportInjection.parent_instance_id.in_(subtree_ids),
                        ReportInjection.child_instance_id.in_(subtree_ids),
                    )
                )
            )
            if exclude_child_id is not None:
                stmt = stmt.where(
                    ReportInjection.child_instance_id != exclude_child_id
                )
            return int(session.exec(stmt).one() or 0)

    def find_completed_children_without_delivery(
        self,
        *,
        parent_not_terminal: bool,
        limit: int = 100,
    ) -> list[dict[str, str]]:
        """Find children with no delivery evidence (C3 Lane 2).

        Phase 2 (pause-report-recovery, C3). The no-row backstop
        query — every row it returns is a candidate recovery
        obligation with ZERO delivery evidence: no completion_report
        row on the parent, no ``report_injections`` marker, no FIRED
        watcher.

        RESUME_ROUTER duplicate-report fix (2026-09-10, incident
        ca14e233/c3ac30f7): the previous shape joined the CHILD's
        ``message_queue`` COMPLETED rows one-to-one and checked
        delivery evidence per ANCHOR (exact
        ``internal_report:{child}:{anchor}`` source equality + a
        PENDING/DEFERRED-only injection join). That had two defects
        that jointly produced the 4× byte-identical re-delivery:

        1. **Anchor-blindness to the true terminal anchor.** The
           child's terminal report is the child's last checkpoint
           message — it is NOT a ``message_queue`` row of the child,
           so the exact-source LEFT JOIN could never see the
           already-delivered evidence keyed to it. Every child whose
           report HAD been delivered therefore still looked
           "no-row", and each of its non-report completed messages
           (initial dispatch, injected grandchild reports) became a
           fresh wrong-anchor obligation — one per ~300s sweep pass,
           each re-delivering the same terminal report content with
           a fresh ``report_message_id`` (bypassing
           ``idempotency_skip`` which keys on the anchor id, and the
           partial unique index which only gates PENDING/DEFERRED).

        2. **Per-child fan-out.** The one-to-one join returned N
           candidate rows for an N-message child in a single pass,
           creating N distinct obligation triples for ONE logical
           report.

        The corrected semantics (delivery evidence is PER CHILD,
        never per anchor; one obligation per child):

        * A child is excluded when ANY parent-side
          ``internal_report:{child}:%`` message row exists (prefix
          match — any anchor, any status). This recognizes the
          terminal report as already delivered (or in flight)
          regardless of which anchor the delivering path used.
        * A child is excluded when ANY ``report_injections`` row
          exists for (parent, child) in ANY state — non-terminal
          rows belong to recovery lanes 1/3/4, terminal rows are
          positive delivery evidence or dead-letter abandonment.
        * The FIRED-watcher exclusion is preserved (unchanged
          semantics — join via ``tasks`` stays driver-neutral).
        * Exactly ONE anchor per child is returned: the child's
          latest COMPLETED ``message_queue`` row (correlated scalar
          subquery). The anchor is a correlation handle for the
          obligation triple — the recovered content is fetched from
          the child's checkpoint terminal report at reconcile time
          (``_fetch_subshape_a_content_*``), never from the anchor.

        Join keys (verified, driver-neutral):

        * ``instances.parent_id = c.parent_id`` — the parent is the
          ``c`` row's parent.
        * ``source LIKE 'internal_report:' || c.instance_id || ':%'``
          — ``LIKE`` + ``||`` work identically on SQLite and PG
          (instance ids are UUIDs: no ``%``/``_`` wildcard chars).

        Args:
            parent_not_terminal: ``True`` → exclude terminal parents
                (the periodic sweep's contract — terminal-parent
                obligations are the ORPHAN lane's territory via their
                DEFERRED rows). ``False`` → include terminal parents
                (diagnostic / manual callers; the periodic sweep
                never passes ``False`` — the ORPHAN lane is the
                terminal-parent entry path).
            limit: Batch cap.

        Returns:
            List of
            ``{"child_id", "child_msg_id", "parent_id", "has_anchor"}``
            dicts — at most ONE row per child. ``has_anchor`` is
            ``True`` when the anchor subquery found a completed
            ``message_queue`` row (``child_msg_id`` is the anchor id)
            and ``False`` for the F-2 wedge straddle state
            (``child_msg_id`` is ``None`` — the per-row pass derives
            the id from the surviving child checkpoint, task 2.6).
            Empty list when none.
        """
        from sqlalchemy import Integer, cast as sa_cast, exists

        with Session(self.engine) as session:
            parent_inst = aliased(Instance, name="p")
            child_inst = aliased(Instance, name="c")

            # Per-child delivery evidence: ANY parent-side
            # completion_report row whose source carries this child's
            # prefix — any anchor, any status. This is the
            # already-delivered recognition the exact-anchor join
            # could never express (the true terminal anchor is the
            # child's checkpoint message, not a child message_queue
            # row).
            #
            # D1 (completion-subsystem Phase 1) — the predicate is
            # CHILD-KEYED: the parent predicate is DROPPED. The question
            # this evidence answers is "was THIS CHILD's report
            # delivered ANYWHERE?", not "was it delivered to the
            # structural parent?". With the parent predicate the
            # commissioner-addressed report (delivered to the nudger,
            # not the structural parent) read as UNDELIVERED, and the
            # backstop minted a SECOND obligation for the structural
            # parent — the §7.4 duplication firewall fired.
            delivered_report = aliased(MessageQueue, name="dr")
            source_prefix = (
                literal("internal_report:")
                + child_inst.instance_id
                + literal(":%")
            )
            has_delivery_row = exists(
                select(delivered_report.message_id)
                .where(delivered_report.source.like(source_prefix))
            ).correlate(child_inst)

            # Per-child marker evidence: ANY injection row for
            # (parent, child) in ANY state. Non-terminal rows are
            # lanes 1/3/4 territory; terminal rows are positive
            # delivery evidence (INJECTED / TASK_DELIVERED) or
            # dead-letter abandonment (FAILED). The old join keyed
            # this to the exact anchor AND to PENDING/DEFERRED only,
            # which is why a delivered child kept re-qualifying.
            #
            # D1 — CHILD-KEYED (the parent predicate is dropped) for
            # the same reason as ``has_delivery_row``: a marker written
            # against the RECIPIENT (the commissioner) is positive
            # delivery evidence for this child.
            inj = aliased(ReportInjection, name="ri")
            has_injection_row = exists(
                select(inj.injection_id)
                .where(
                    inj.child_instance_id == child_inst.instance_id
                )
            ).correlate(child_inst)

            # NOT EXISTS — driver-neutral FIRED-watcher exclusion
            # (unchanged from the C3 design). Join keys:
            #   * ``tasks.id = dependency_watchers.source_task_id``
            #     (the child's Task id, stored as String for
            #     portability — CAST ensures driver neutrality)
            #   * ``tasks.instance_id = c.instance_id``
            #   * ``dependency_watchers.target_instance_id = p.instance_id``
            #   * ``dependency_watchers.state = 'FIRED'``
            dw = aliased(DependencyWatcher, name="dw")
            task_tt = aliased(Task, name="tt")
            has_fired_watcher = exists(
                select(dw.watch_id)
                .join(
                    task_tt,
                    task_tt.id == sa_cast(dw.source_task_id, Integer),
                )
                .where(task_tt.instance_id == child_inst.instance_id)
                .where(dw.target_instance_id == parent_inst.instance_id)
                .where(
                    dw.state == DependencyWatcherState.FIRED.value
                )
            ).correlate(child_inst, parent_inst)

            # ONE deterministic anchor per child: the child's latest
            # COMPLETED message_queue row (correlated scalar
            # subquery; message_id tie-break keeps the order total).
            # NULL (child with no completed message rows) → row is
            # still admitted to the result set; the per-row pass
            # checks `has_anchor` (computed from `child_msg_id IS
            # NOT NULL` in Python below) and derives the
            # `child_message_id` from the surviving child checkpoint
            # via the `serialize_message` chain (task 2.6) when
            # `has_anchor` is False. This is the F-2 wedge straddle
            # state: the child's terminal report IS the child's
            # last checkpoint message (NOT a `message_queue` row of
            # the child), so the exact-anchor filter previously
            # excluded anchor-less children. Admitting them here
            # closes the F-2 wedge.
            anchor_msg = aliased(MessageQueue, name="am")
            anchor_subq = (
                select(anchor_msg.message_id)
                .where(anchor_msg.instance_id == child_inst.instance_id)
                .where(anchor_msg.status == _MSG_COMPLETED)
                .order_by(
                    anchor_msg.enqueued_at.desc(),
                    anchor_msg.message_id.desc(),
                )
                .limit(1)
                .scalar_subquery()
            )

            stmt = (
                select(
                    child_inst.instance_id.label("child_id"),
                    anchor_subq.label("child_msg_id"),
                    parent_inst.instance_id.label("parent_id"),
                )
                .select_from(child_inst)
                .join(
                    parent_inst,
                    parent_inst.instance_id == child_inst.parent_id,
                )
                # Only COMPLETED child instances.
                .where(child_inst.status == InstanceStatus.COMPLETED.value)
                # Periodic-sweep contract: terminal parents excluded.
                # Diagnostic/manual callers pass ``False`` and get
                # the full view incl. terminal parents. Uses
                # ``sqlalchemy.true()`` (cross-driver literal) instead
                # of the SQLite-only ``"1=1"`` (cheap-suggestion
                # 2026-08-20).
                .where(
                    ~parent_inst.status.in_(_PARENT_TERMINAL_STATUSES)
                    if parent_not_terminal
                    else true()
                )
                # NULL-evidence contract: a child with ANY of these
                # is NOT a no-row obligation.
                .where(~has_delivery_row)
                .where(~has_injection_row)
                .where(~has_fired_watcher)
                # F-2 (durability-f1-f2 / phase2): the anchor filter
                # (`.where(anchor_subq.is_not(None))`) is REMOVED.
                # Anchor-less children of non-terminal parents are
                # admitted so the per-row pass can derive the
                # `child_message_id` from the surviving child
                # checkpoint (task 2.6). The `has_anchor` flag in
                # the result dict (computed below) tells the per-row
                # pass whether to use the anchor or derive from
                # the checkpoint.
                .order_by(child_inst.last_activity_at.asc().nullslast())
                .limit(limit)
            )
            rows = list(session.exec(stmt).all())
        return [
            {
                "child_id": row.child_id,
                "child_msg_id": row.child_msg_id,
                "parent_id": row.parent_id,
                # F-2 (phase2 task 2.2): ``has_anchor`` flag derived
                # from the scalar subquery's null-state. ``False``
                # means the child has no COMPLETED message_queue row
                # → the per-row pass must derive `child_message_id`
                # from the surviving child checkpoint (task 2.6).
                "has_anchor": row.child_msg_id is not None,
            }
            for row in rows
        ]

    def find_pending_past_age(
        self,
        *,
        age_bound: timedelta,
        recovery_retry_minutes: int,
        limit: int = 100,
    ) -> list[ReportInjection]:
        """Find stranded PENDING rows past the age guard (Lane 3 + 4).

        Phase 2 (pause-report-recovery, W9/FM-13). Two lanes read the
        same query shape — Lane 3 covers stranded PENDING rows that
        were never stamped (FM-1 escape / FM-3 missing corrective
        path); Lane 4 re-processes stamped-stale rows whose
        ``recovery_attempted_at`` is past the retry interval (the
        mid-sweep-crash gap). The predicate is the union of both:

        ``state='PENDING' AND created_at < now - age_bound AND (
        recovery_attempted_at IS NULL OR recovery_attempted_at <
        now - retry_minutes )``

        Args:
            age_bound: Minimum age (``created_at < now - age_bound``).
                Skips very recent PENDING rows that might be in
                flight.
            recovery_retry_minutes: Stamps younger than this are
                skipped (Lane 4 retry guard — avoid re-processing a
                row the previous sweep just claimed). Rows with
                ``recovery_attempted_at IS NULL`` are always eligible
                (Lane 3).
            limit: Batch cap.

        Returns:
            List of :class:`ReportInjection` rows in PENDING state
            past the age guard and past the retry interval. Oldest
            first.
        """
        now = datetime.now(timezone.utc)
        cutoff_age = (now - age_bound).isoformat()
        cutoff_retry = (
            now - timedelta(minutes=recovery_retry_minutes)
        ).isoformat()
        with Session(self.engine) as session:
            stmt = (
                select(ReportInjection)
                .where(ReportInjection.state == _PENDING_STATE)
                .where(ReportInjection.created_at < cutoff_age)
                .where(
                    # IS NULL OR < cutoff — unified Lane 3 + Lane 4
                    # predicate; the partial index
                    # ``ix_report_injections_recovery_attempted``
                    # keeps the lookup cheap for the stamped-stale
                    # case.
                    (
                        ReportInjection.recovery_attempted_at.is_(None)
                    ) | (
                        ReportInjection.recovery_attempted_at < cutoff_retry
                    )
                )
                .order_by(ReportInjection.created_at.asc())
                .limit(limit)
            )
            return list(session.exec(stmt).all())

    # --------------------------------------------------------
    # CLAIM — agent-node drain (live parent turn)
    # --------------------------------------------------------

    def claim_for_injection(
        self, parent_instance_id: str
    ) -> list[dict[str, Any]]:
        """Atomically claim ALL pending reports for a parent.

        Called by the parent's live agent-node (via the
        ``ReportInjectionSlot`` factory-closure handle) right before
        its LLM call, after the user-message injection pull. Drains
        every PENDING report for the parent in one transaction,
        transitions each to ``INJECTED``, and marks the companion
        ``message_queue.completion_report`` rows ``COMPLETED`` so they
        are not counted as pending own-queue work for the parent
        (which would otherwise wedge the parent in
        ``WAITING_CHILDREN``).

        Exactly-once vs the fallback task: the guarded
        ``WHERE state = 'PENDING'`` UPDATE means a report already
        claimed by :meth:`claim_for_task_delivery` (``TASK_DELIVERED``)
        is invisible here, and a report claimed here (``INJECTED``) is
        invisible to the task. The per-instance serialization guard
        further guarantees this method and a fallback task for the
        SAME instance never run concurrently.

        The companion ``message_queue`` UPDATE is guarded by
        ``status = 'ready'``: at drain time the report's
        ``completion_report`` row is still ``ready`` (the fallback
        task — the only other writer — is blocked by the per-instance
        guard while this parent's turn is live). If the row is not
        ``ready`` for any reason (concurrent writer, manual edit), the
        guarded UPDATE is a no-op for that row and the report is
        still delivered via the injection — the message-status update
        is best-effort hygiene, not a correctness requirement.

        Args:
            parent_instance_id: The parent whose pending reports
                should be drained.

        Returns:
            A list of ``{"content": str, "report_message_id": str,
            "child_instance_id": str}`` dicts for every row transitioned
            to ``INJECTED``, in insertion order (oldest first). Empty
            list when no pending reports exist for the parent. The
            ``child_instance_id`` key (W1 batch) lets the agent_node
            drain stamp ``source="internal_report:<child_iid>"`` onto
            the injected HumanMessage — matching the FIFO-drain
            provenance pattern at ``daemon/graph.py:2894-2897``.
        """
        now_iso = self._now_iso()
        with Session(self.engine) as session:
            # ── Content-identity dedup (RESUME_ROUTER dup fix, 2026-09-10) ──
            # A PENDING row whose (parent, child, content) matches an
            # already-TERMINAL row for the same (parent, child) is a
            # DUPLICATE obligation — the wrong-anchor recovery
            # artifact class from incident ca14e233/c3ac30f7: each
            # sweep pass minted a fresh obligation (fresh anchor +
            # fresh report_message_id) for a report that had ALREADY
            # been delivered, and no existing guard absorbed it
            # (``idempotency_skip`` keys on the anchor id; the
            # obligation-triple partial unique index only gates
            # PENDING/DEFERRED; the fresh report_message_id defeated
            # FE id-dedup). Delivery evidence must be keyed on
            # CONTENT IDENTITY, not anchor id: dead-letter the
            # duplicate PENDING row (state=FAILED — the documented
            # "obligation abandoned, not delivered" terminal) + mark
            # its companion READY message row COMPLETED (same hygiene
            # the claim itself applies), THEN run the normal claim.
            # Same transaction → atomic; the guarded
            # ``WHERE state='PENDING'`` UPDATE re-checks under
            # concurrency.
            # Council 🟠 follow-up (2026-09-10, round 2): the dedup
            # carve-out (``recovery_attempted_at IS NOT NULL``) MUST
            # be applied to the DUP ROW, not the terminal twin. The
            # twin filter is on the wrong side — two windows
            # slipped through:
            #
            # (a) FALSE-SUPPRESSION — turn-1 twin delivered via
            #     sweep-recovery (STAMPED twin) + child revived +
            #     turn-2 fresh natural enqueue (NULL stamp) with
            #     byte-identical content: the previous twin-side
            #     predicate MATCHED and the legitimate second turn
            #     was silently dead-lettered.
            # (b) FIRST-RECOVERY GAP — legacy wrong-anchor markers
            #     (the primary prod shape): the dup row IS stamped
            #     (came through
            #     :meth:`transition_deferred_to_pending`) but the
            #     original natural twin is UNSTAMPED → the previous
            #     twin-side predicate MISSED → one duplicate
            #     delivered on the first recovery pass.
            #
            # Premise (re-verified, grep evidence below): the ONLY
            # production writer of ``recovery_attempted_at`` is
            # ``transition_deferred_to_pending`` (repository.py:971
            # — the second production assignment in daemon/, the
            # first at :802 is the None default on a fresh DEFERRED
            # marker). Fresh natural enqueues (``enqueue`` /
            # inline path in
            # ``child_reports._process_child_completion_db_sync``)
            # inherit the model default ``None`` (models.py:318).
            #
            # Therefore: STAMPED dup = sweep-recovered (legitimate
            # dedup target); UNSTAMPED dup = fresh natural
            # obligation (MUST always claim). Filtering the DUP
            # ROWS by ``recovery_attempted_at IS NOT NULL`` closes
            # both windows in one predicate:
            #   (a) turn-2 dup has NULL → excluded from dedup
            #       entirely → claim proceeds (no false-suppression)
            #   (b) wrong-anchor dup is stamped → included →
            #       matches the unstamped natural twin (no twin-side
            #       stamp filter) → dead-letter (no first-recovery
            #       gap).
            dup_rows = session.exec(
                select(ReportInjection)
                .where(
                    ReportInjection.parent_instance_id
                    == parent_instance_id
                )
                .where(ReportInjection.state == _PENDING_STATE)
                # Mirror the claim's own W1 claimability filter: a
                # sentinel row (report_message_id IS NULL) is not
                # claimable, so it is not dedup-eligible either.
                .where(ReportInjection.report_message_id.is_not(None))
                # Council 🟠 — stamp-side carve-out on the DUP row.
                # Only sweep-recovered dup rows are eligible for
                # terminal-twin dedup; fresh natural enqueues
                # bypass dedup and always claim.
                .where(
                    ReportInjection.recovery_attempted_at.is_not(None)
                )
            ).all()
            dup_ids: list[str] = []
            for dup in dup_rows:
                # Deterministic twin lookup (council 🟠 finding):
                # ORDER BY ``delivered_at DESC, injection_id`` so
                # multi-twin pathological states never resolve
                # non-deterministically. INJECTED/TASK_DELIVERED
                # transitions both stamp ``delivered_at`` (see
                # ``claim_for_injection`` / ``claim_for_task_delivery``),
                # so this is a clean ordering key for the terminal
                # set the dedup targets.
                terminal_twin = session.exec(
                    select(ReportInjection)
                    .where(
                        ReportInjection.parent_instance_id
                        == parent_instance_id
                    )
                    .where(
                        ReportInjection.child_instance_id
                        == dup.child_instance_id
                    )
                    .where(
                        ReportInjection.injection_id
                        != dup.injection_id
                    )
                    .where(
                        ReportInjection.state.in_([
                            _INJECTED_STATE,
                            _TASK_DELIVERED_STATE,
                        ])
                    )
                    .where(ReportInjection.content == dup.content)
                    .order_by(
                        ReportInjection.delivered_at.desc(),
                        ReportInjection.injection_id.asc(),
                    )
                ).first()
                if terminal_twin is not None:
                    dup_ids.append(dup.injection_id)
            if dup_ids:
                session.execute(
                    sa_update(ReportInjection)
                    .where(ReportInjection.injection_id.in_(dup_ids))
                    .where(ReportInjection.state == _PENDING_STATE)
                    .values(state=_FAILED_STATE, delivered_at=now_iso)
                )
                session.execute(
                    sa_update(MessageQueue)
                    .where(
                        MessageQueue.message_id.in_([
                            r.report_message_id
                            for r in dup_rows
                            if r.injection_id in dup_ids
                        ])
                    )
                    .where(MessageQueue.status == MessageStatus.READY.value)
                    .values(status=_MSG_COMPLETED)
                )
                logger.warning(
                    f"[ReportInjection] Drain content-dedup: "
                    f"dead-lettered {len(dup_ids)} duplicate obligation "
                    f"row(s) for parent {parent_instance_id[:8]}... — "
                    f"identical content already delivered for the same "
                    f"child (wrong-anchor recovery artifact class); "
                    f"states={[r.injection_id[:8] for r in dup_rows if r.injection_id in dup_ids]}"
                )

            # Single atomic ``UPDATE ... RETURNING``: transitions every
            # PENDING report for this parent to INJECTED and returns
            # ONLY the rows this call actually claimed. This is symmetric
            # with :meth:`claim_for_task_delivery`'s guarded UPDATE — a
            # row concurrently claimed by the fallback task (already
            # non-PENDING) is invisible to RETURNING, so exactly-once
            # holds without relying on the per-instance serialization
            # guard. Both SQLite (>=3.35) and PostgreSQL support
            # RETURNING.
            stmt = (
                sa_update(ReportInjection)
                .where(ReportInjection.parent_instance_id == parent_instance_id)
                .where(ReportInjection.state == _PENDING_STATE)
                # W1 (Reviewer 2026-09-08) claim-filter hardening:
                # a pre-backfill sentinel row (report_message_id=None,
                # content="") MUST NOT be claimed by the drain — the
                # terminal-INJECTED-without-report-text race. The
                # consumer's falsy guard at graph.py:4436 would skip
                # the empty content but the DB UPDATE would still
                # stamp state=INJECTED + delivered_at=now on a row
                # that was never backfilled. Only post-backfill rows
                # (recovery path's UPDATE-in-place set both
                # report_message_id + content) pass this WHERE.
                .where(ReportInjection.report_message_id.is_not(None))
                .values(state=_INJECTED_STATE, delivered_at=now_iso)
                .returning(
                    ReportInjection.content,
                    ReportInjection.report_message_id,
                    ReportInjection.created_at,
                    # W1 INTERIM RESOLUTION — surface child_instance_id so
                    # the drain consumer (graph.py agent_node report
                    # drain) can stamp the canonical
                    # ``internal_report:<child_iid>`` provenance source
                    # onto the report HumanMessage. The data is already
                    # on the row (it's the foreign key that ties the
                    # report to its child); returning it adds zero
                    # query cost.
                    ReportInjection.child_instance_id,
                )
            )
            claimed = list(session.execute(stmt).all())

            if claimed:
                report_message_ids = [r.report_message_id for r in claimed]

                # Mark companion message_queue rows COMPLETED so the
                # parent's own-queue pending count does not include
                # already-delivered reports. Best-effort / guarded by
                # ``status = 'ready'`` — see method docstring.
                session.execute(
                    sa_update(MessageQueue)
                    .where(MessageQueue.message_id.in_(report_message_ids))
                    .where(MessageQueue.status == MessageStatus.READY.value)
                    .values(status=_MSG_COMPLETED)
                )

            # Commit on BOTH paths — the content-dedup dead-letter
            # must survive even when nothing was claimed.
            session.commit()

            if not claimed:
                return []

            # Stable delivery order: oldest first. created_at is an ISO
            # timestamp (TEXT); lexicographic sort is chronological for
            # same-format ISO strings.
            claimed.sort(key=lambda r: r.created_at)
            # W1 INTERIM RESOLUTION — surface ``child_instance_id`` on
            # each drained row so the graph.py agent_node report drain
            # can stamp ``source="internal_report:<child_iid>"`` on the
            # injected HumanMessage (matches the FIFO-drain convention
            # at ``daemon/graph.py:2894-2897``). Additive: existing
            # consumers that only inspect ``content`` /
            # ``report_message_id`` continue to work unchanged.
            drained = [
                {
                    "content": r.content,
                    "report_message_id": r.report_message_id,
                    "child_instance_id": r.child_instance_id,
                }
                for r in claimed
            ]

        logger.info(
            f"[ReportInjection] Drained {len(drained)} pending "
            f"report(s) for parent {parent_instance_id[:8]}... "
            f"(marked INJECTED)"
        )
        return drained

    # --------------------------------------------------------
    # CLAIM — fallback PROCESS_REPORT task
    # --------------------------------------------------------

    def claim_for_task_delivery(
        self, report_message_id: str
    ) -> TaskDeliveryClaim:
        """Atomically claim a single report for fallback task delivery.

        Called by ``ProcessMessageProcessor`` at the start of a
        ``process_report`` task, before the normal message-processing
        pipeline runs. Returns a :class:`TaskDeliveryClaim` tri-state so
        the caller can distinguish three outcomes:

        * ``"claimed"`` — a PENDING row existed and was atomically
          transitioned to ``TASK_DELIVERED``; the task OWNS delivery and
          proceeds normally.
        * ``"already_delivered"`` — a row exists but is terminal
          (``INJECTED`` by the live agent-node drain, or
          ``TASK_DELIVERED`` by a prior run); the task MUST skip
          (dedup gate). Also returned by the content-identity dedup
          (2026-09-10): a PENDING row whose (parent, child, content)
          matches an already-terminal row for the same child is a
          duplicate obligation — it is dead-lettered (``FAILED``) and
          the task skips, so a wrong-anchor recovery artifact can
          never re-deliver a byte-identical report copy.
        * ``"missing"`` — no ``report_injections`` row exists for this
          ``report_message_id`` (a ``PROCESS_REPORT`` task from older
          code, or a path that did not enqueue); the task MUST proceed
          with normal delivery so the report is NOT lost.

        The ``"missing"`` distinction is critical: conflating it with
        ``"already_delivered"`` would silently drop reports for any
        task without a companion row. ``report_injections`` rows are
        created in the SAME transaction as the ``PROCESS_REPORT`` task
        (see ``child_reports``), so the live path always has a row;
        ``"missing"`` covers upgrade / legacy / future code paths.

        Exactly-once: the guarded ``WHERE state = 'PENDING'`` UPDATE
        means only one caller (this method or the injection drain) can
        transition a given row out of PENDING.

        Args:
            report_message_id: The ``message_id`` of the companion
                ``completion_report`` row this task is responsible for.

        Returns:
            A :class:`TaskDeliveryClaim` with ``status`` in
            ``{"claimed", "already_delivered", "missing"}`` and ``row``
            set only on ``"claimed"``.
        """
        now_iso = self._now_iso()
        with Session(self.engine) as session:
            # Does ANY row exist for this report (any state)? This
            # distinguishes "missing" (no row ever created) from
            # "already_delivered" (row exists but terminal). Rows are
            # created transactionally with the task, so for the live
            # path a row always exists by the time the task runs; the
            # missing case is upgrade/legacy.
            any_row = session.exec(
                select(ReportInjection).where(
                    ReportInjection.report_message_id == report_message_id
                )
            ).first()
            if any_row is None:
                return TaskDeliveryClaim("missing", None)

            # ── Content-identity dedup (RESUME_ROUTER dup fix,
            # 2026-09-10) ──
            # BEFORE claiming: if a TERMINAL row for the same
            # (parent, child) already carries the SAME content, this
            # row is a duplicate obligation (wrong-anchor recovery
            # artifact class — incident ca14e233/c3ac30f7). Delivering
            # it would put a byte-identical copy of the child's
            # terminal report into the parent a second time with a
            # fresh report_message_id — no existing guard absorbs that
            # (``idempotency_skip`` keys on the anchor id; the
            # obligation-triple partial unique index only gates
            # PENDING/DEFERRED). Dead-letter the duplicate row
            # (state=FAILED — "obligation abandoned, not delivered"),
            # mark its companion READY message row COMPLETED (same
            # hygiene as a claimed delivery), and return the existing
            # ``already_delivered`` tri-state so the task skips via
            # the normal dedup path (``_skip_task_as_completed``).
            #
            # Council 🟠 follow-up (2026-09-10, round 2): the carve-
            # out lives on the DUP side, not the twin side. The twin
            # is NOT filtered by ``recovery_attempted_at`` — see the
            # drain-seam block for the full re-verified premise.
            # Fresh natural enqueues (``recovery_attempted_at IS NULL``)
            # MUST always claim; only sweep-recovered dup rows (the
            # sole stamping writer is
            # :meth:`transition_deferred_to_pending`) are eligible
            # for the terminal-twin dead-letter.
            if (
                any_row.state == _PENDING_STATE
                and any_row.recovery_attempted_at is not None
            ):
                # Deterministic twin lookup (council 🟠 finding):
                # ORDER BY ``delivered_at DESC, injection_id`` — see
                # drain-seam block for the rationale.
                terminal_twin = session.exec(
                    select(ReportInjection)
                    .where(
                        ReportInjection.parent_instance_id
                        == any_row.parent_instance_id
                    )
                    .where(
                        ReportInjection.child_instance_id
                        == any_row.child_instance_id
                    )
                    .where(
                        ReportInjection.injection_id
                        != any_row.injection_id
                    )
                    .where(
                        ReportInjection.state.in_([
                            _INJECTED_STATE,
                            _TASK_DELIVERED_STATE,
                        ])
                    )
                    .where(
                        ReportInjection.content == any_row.content
                    )
                    .order_by(
                        ReportInjection.delivered_at.desc(),
                        ReportInjection.injection_id.asc(),
                    )
                ).first()
                if terminal_twin is not None:
                    result = session.execute(
                        sa_update(ReportInjection)
                        .where(
                            ReportInjection.injection_id
                            == any_row.injection_id
                        )
                        .where(ReportInjection.state == _PENDING_STATE)
                        .values(
                            state=_FAILED_STATE, delivered_at=now_iso
                        )
                    )
                    if result.rowcount:
                        if any_row.report_message_id:
                            session.execute(
                                sa_update(MessageQueue)
                                .where(
                                    MessageQueue.message_id
                                    == any_row.report_message_id
                                )
                                .where(
                                    MessageQueue.status
                                    == MessageStatus.READY.value
                                )
                                .values(status=_MSG_COMPLETED)
                            )
                        session.commit()
                        logger.warning(
                            f"[ReportInjection] Task claim content-dedup: "
                            f"report {report_message_id[:8]}... "
                            f"(child={any_row.child_instance_id[:8]}...) "
                            f"dead-lettered — identical content already "
                            f"delivered via injection "
                            f"{terminal_twin.injection_id[:8]}... "
                            f"(state={terminal_twin.state})"
                        )
                    return TaskDeliveryClaim("already_delivered", None)

            # Guarded transition — only PENDING → TASK_DELIVERED. A row
            # that is already INJECTED/TASK_DELIVERED yields rowcount 0.
            result = session.execute(
                sa_update(ReportInjection)
                .where(ReportInjection.injection_id == any_row.injection_id)
                .where(ReportInjection.state == _PENDING_STATE)
                .values(state=_TASK_DELIVERED_STATE, delivered_at=now_iso)
            )
            if result.rowcount == 0:
                # Row exists but is terminal — the live turn (or a
                # prior task run) already delivered this report.
                return TaskDeliveryClaim("already_delivered", None)

            session.commit()
            session.refresh(any_row)
            logger.info(
                f"[ReportInjection] Report {report_message_id[:8]}... "
                f"claimed for TASK delivery (parent="
                f"{any_row.parent_instance_id[:8]}...)"
            )
            return TaskDeliveryClaim("claimed", any_row)

    # --------------------------------------------------------
    # DIAGNOSTIC
    # --------------------------------------------------------

    def count_pending_for_parent(self, parent_instance_id: str) -> int:
        """Return the number of delivery-owed reports for a parent.

        Phase 1 (pause-report-recovery): the count is broadened from
        ``PENDING`` only to ``PENDING ∪ DEFERRED`` — a DEFERRED marker
        is an outstanding delivery obligation (the recovery sweep
        will turn it back to PENDING). Counting only PENDING would
        understate the delivery backlog and could mislead
        observability / idle-gate decisions.

        Diagnostic helper (observability / tests). Not used on the
        hot path.

        Args:
            parent_instance_id: The parent to query.

        Returns:
            Non-negative count of PENDING ∪ DEFERRED report-injection
            rows for the parent.
        """
        from sqlalchemy import func

        with Session(self.engine) as session:
            stmt = (
                select(func.count())
                .select_from(ReportInjection)
                .where(ReportInjection.parent_instance_id == parent_instance_id)
                .where(
                    ReportInjection.state.in_([
                        _PENDING_STATE,
                        _DEFERRED_STATE,
                    ])
                )
            )
            return int(session.exec(stmt).one() or 0)

    # --------------------------------------------------------
    # B.S.1-i (wc-wake-report-integrity Wave 2) — same-tx
    # executable declared-waiting predicate source (D2.7
    # PRIMARY signal).
    # --------------------------------------------------------

    def count_pending_for_parent_with_terminal_child(
        self,
        session: Session,
        parent_instance_id: str,
    ) -> list[dict[str, str]]:
        """Return the per-child PENDING ∪ DEFERRED rows whose child is terminal.

        B.S.1-i (decisions.md C2-D2.7 LOCKED 2026-08-30): the
        declared-waiting predicate's PRIMARY signal is a
        ``report_injections`` row in ``PENDING`` or ``DEFERRED``
        state whose child instance is in a terminal status
        (COMPLETED / FAILED / ERROR / TERMINATED). This method
        promotes the existing diagnostic
        :meth:`count_pending_for_parent` into a structured,
        per-child, same-tx-executable variant with the
        child-terminal JOIN.

        **Same-tx contract (B.S.7 binding).** The caller passes an
        already-open session; the predicate runs INSIDE the
        completion transaction so a freshly-INSERTed row (e.g.
        the report-injection write in stage ii/iii) is visible to
        the predicate without an intermediate ``session.commit()``.
        This method MUST NOT call ``session.commit()`` and MUST
        NOT open a new transaction — it is a read-only
        ``SELECT`` on the caller's session.

        **Content-blind (D2.18 LOCKED).** Reads delivery/declaration
        state ONLY — never message ``content``, never
        ``tool_calls``. The predicate is about declared-waiting
        state, not about what the report says.

        **Why not ``pending_watchers`` (D2.7 LOCKED rationale).**
        The bus's ``pending_watchers`` is the in-memory cache
        (``dependency_bus.py:960-961`` — cache-first read) and is
        PURGED post-``emit_terminal`` (``dependency_bus.py:709``).
        In the inter-report gap (between A's report consumed and
        B's terminal event), the cache is EMPTY for exactly the
        scenario the predicate must detect. The durable
        ``report_injections`` row is the source of truth — it
        survives cache eviction, restart, and the cache-purge
        window.

        Args:
            session: An open SQLModel/SQLAlchemy ``Session`` on
                the same engine that holds this repository.
                The session is owned by the caller — the method
                MUST NOT commit / rollback / close it.
            parent_instance_id: The parent whose obligations to
                evaluate.

        Returns:
            A list of ``{"injection_id", "child_instance_id",
            "state", "child_terminal_status"}`` dicts — one per
            ``PENDING ∪ DEFERRED`` row whose child is terminal.
            The ``child_terminal_status`` field carries the
            child's terminal status verbatim
            (``InstanceStatus.COMPLETED.value``,
            ``.FAILED.value``, ``.ERROR.value``, or
            ``.TERMINATED.value``) so the stage-iii enforcement
            notice can parameterize the adjudication playbook by
            terminal class (OQ-6 dispositions, decisions.md
            bottom). Empty list when no obligations are terminal.
        """
        from sqlalchemy import func

        terminal_statuses = (
            InstanceStatus.COMPLETED.value,
            InstanceStatus.FAILED.value,
            InstanceStatus.ERROR.value,
            InstanceStatus.TERMINATED.value,
        )
        child_inst = aliased(Instance, name="child_inst")
        stmt = (
            select(
                ReportInjection.injection_id,
                ReportInjection.child_instance_id,
                ReportInjection.state,
                child_inst.status.label("child_terminal_status"),
            )
            .join(
                child_inst,
                child_inst.instance_id == ReportInjection.child_instance_id,
            )
            .where(ReportInjection.parent_instance_id == parent_instance_id)
            .where(
                ReportInjection.state.in_([
                    _PENDING_STATE,
                    _DEFERRED_STATE,
                ])
            )
            .where(child_inst.status.in_(terminal_statuses))
        )
        rows = list(session.exec(stmt).all())
        return [
            {
                "injection_id": r.injection_id,
                "child_instance_id": r.child_instance_id,
                "state": r.state,
                "child_terminal_status": r.child_terminal_status,
            }
            for r in rows
        ]

    def find_stuck_wake_candidates(
        self,
        *,
        heartbeat_stale_threshold_seconds: int = 90,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Find PENDING-marker obligations whose wake row is wedged.

        Block 1 G4 wedge (durability-f1-f2 / merge-gate G4 main
        leg, evidence in
        ``.agents/tester/EVIDENCE/2026-10-04-durability-f1f2-demo/db-assertions/``).
        The captured wedge state — PENDING marker minted pre-crash,
        wake row in ``message_queue`` status ``ready`` preserved
        by the F-1 epoch-belt, wake ``task`` row still ``running``
        (claimed by the dead worker), parent in
        ``waiting_children`` — is unreachable by every existing
        RDRS lane:

        * Lane 1 (DEFERRED) skips: row is PENDING, not DEFERRED.
        * Lane 2 (no-row backstop) skips: the marker exists (the
          ``has_injection_row`` exclusion matches).
        * Lane 3 + 4 (pending-age) skip: ``age_bound_minutes=10``
          (the F-1-frozen in-flight protection) blocks the
          young-from-creation row for the first 10 minutes after
          boot — but the parent is wedged NOW, and the
          ``stale_task_recovery`` F-1 amendment (r-20260929) defers
          the dead-worker's wake task reap by another 15 minutes.
        * Lane 5 (orphan) skips: parent is waiting_children, not
          TERMINAL.

        This helper exposes the captured state to a NEW RDRS lane
        (``_run_stuck_wake_lane``) so the wedge heals within one
        sweep cadence via the existing
        ``TaskRepository.force_cancel_and_schedule_retry``
        primitive — the retry wakes the worker pool's per-instance
        claim (no RUNNING task for the parent), the worker reads
        the preserved wake row, instance_messaging flips the parent
        from waiting_children to RUNNING, and the child's report
        lands in the parent's graph state.

        Args:
            heartbeat_stale_threshold_seconds: A wake task whose
                ``last_heartbeat_at`` is older than this is treated
                as dead-worker. The 30-second heartbeat cadence is
                empirically anchored at THREE points:

                * ``daemon/services/worker_pool.py:45`` —
                  ``DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 30.0``
                  (the cadence constant the worker pool reads).
                * ``daemon/services/worker_pool.py:152`` — the
                  worker calls ``task_repo.update_heartbeat(task_id)``
                  on the cadence (the empirical writer).
                * ``daemon/repositories/task/repository.py:3015`` —
                  the heartbeat write
                  (``UPDATE task SET last_heartbeat_at = :now
                  WHERE id = :id AND status = 'running'``).

                Default 90s = 3× the heartbeat interval — comfortably
                larger than a single missed tick while smaller than
                the F-1 15-minute
                ``DEFAULT_STALE_THRESHOLD_MINUTES``
                (``daemon/services/stale_task_recovery.py:25``). The
                three-point anchor is the post-review cite (the
                reviewer noted the prior cite at line :45 alone
                was unverifiable from a wider search; this anchors
                the cadence empirically).
            limit: Batch cap.

        Returns:
            List of
            ``{"injection_id", "parent_instance_id",
            "child_instance_id", "child_message_id",
            "wake_task_id", "wake_message_id"}``
            dicts. The caller (``_run_stuck_wake_lane``) passes
            ``wake_task_id`` to ``force_cancel_and_schedule_retry``.
            ``child_message_id`` (the child's content message id,
            which differs from ``wake_message_id`` in the LIVE
            shape per the G4-r round-2 fix — the two are
            correlated via the wake row's source pattern, NOT
            equal-id joined) is included for the live-shape
            test pin.
        """
        # Naive-UTC frame (DC-A fix) — mirrors
        # ``find_stale_running_tasks`` (which the production
        # ``stale_task_recovery`` consumes) so the heartbeat
        # comparison uses the same clock frame the worker's
        # heartbeat thread writes.
        threshold_iso = (
            datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(seconds=heartbeat_stale_threshold_seconds)
        ).isoformat()

        # Join order (Block-1 G4-r round-2 fix — the prior join
        # ``mq.message_id = ri.child_message_id`` assumed the
        # wake row's own ``message_id`` is the marker-stored
        # ``child_message_id``; that is NOT what is captured in
        # production. The merge check in
        # ``.agents/tester/EVIDENCE/2026-10-04-durability-f1f2-demo/logs/r1r-reboot.log``
        # + ``db-assertions/r1r-pre-kill-assertion.txt`` (the LIVE
        # r1r capture) shows ``mq.message_id=ddbeef1d-...`` for
        # the wake row vs ``ri.child_message_id=34cedf8d-...`` for
        # the child content message — DIFFERENT ids; correlation
        # is via the wake row's ``source`` pattern per the
        # natural-completion mint sites at ``manager.py:8855`` /
        # ``:8883`` / ``:9266`` / ``:9282`` / ``:9506`` / ``:9534``
        # + ``child_reports.py:3762`` (seven mint sites; all carry
        # the colon-form ``f"internal_report:{child_instance_id}:
        # {child_message_id}"``; per the verification iter 2 prior
        # review):
        #
        #   report_injections (PENDING marker)
        #   → message_queue   (wake row in 'ready', correlated via
        #                     ``mq.source LIKE 'internal_report:' ||
        #                     ri.child_instance_id || ':%'`` and
        #                     anchored to the parent via
        #                     ``instance_id``)
        #   → task            (wake PROCESS_REPORT task in
        #                     'running', claimed by the dead
        #                     worker, instance_id=parent;
        #                     ``message_id`` is the wake row's
        #                     ``message_id`` — the worker reads
        #                     the wake row content via
        #                     ``task.message_id``).
        #
        # The source-PREFIX correlation is the same shape used
        # by the queue-side PREFIX ledger at
        # ``MessageQueueRepository.find_wake_already_delivered_
        # evidence`` (``daemon/repositories/message_queue/repository.py``
        # — the colon-form ``internal_report:{child}:%`` is the
        # documented shape). Child-boundary safety: a wake row
        # with source ``internal_report:{child_iid}2:msg``
        # (sibling child) does NOT match
        # ``internal_report:{child_iid}:%`` because the ``2``
        # is a different child id — the LIKE suffix is anchored
        # by the preceding colon.
        #
        # False-skip interaction check (per the dispatch's
        # "verification point beyond the fix"): lane 6 does NOT
        # consult the queue-side PREFIX ledger
        # (``find_wake_already_delivered_evidence``); it only
        # calls ``find_stuck_wake_candidates`` (this query) +
        # ``TaskRepository.force_cancel_and_schedule_retry``.
        # Lane 2's per-row pass DOES consult the ledger (and
        # excludes on ``has_injection_row`` first; the ledger
        # match is redundant for marker-minted candidates). The
        # stuck-wake shape: lane 2 still skips via the injection
        # check (PENDING marker exists) — the ledger result is
        # unchanged for this shape.
        sql = text(
            """
            SELECT
                ri.injection_id,
                ri.parent_instance_id,
                ri.child_instance_id,
                ri.child_message_id,
                tk.id AS wake_task_id,
                mq.message_id AS wake_message_id
            FROM report_injections ri
            JOIN message_queue mq
              ON mq.instance_id = ri.parent_instance_id
             AND mq.source LIKE (
                 'internal_report:' || ri.child_instance_id || ':%'
             )
            JOIN task tk
              ON tk.message_id = mq.message_id
             AND tk.instance_id = ri.parent_instance_id
             AND tk.task_type = :process_report_type
            WHERE ri.state = :state_pending
              AND mq.status = :status_ready
              AND tk.status = :status_running
              AND tk.last_heartbeat_at IS NOT NULL
              AND tk.last_heartbeat_at < :heartbeat_threshold
            LIMIT :limit
        """
        )
        with Session(self.engine) as session:
            rows = session.execute(
                sql,
                {
                    "state_pending": _PENDING_STATE,
                    "status_ready": "ready",
                    "status_running": "running",
                    "process_report_type": "process_report",
                    "heartbeat_threshold": threshold_iso,
                    "limit": limit,
                },
            ).all()
        return [
            {
                "injection_id": r.injection_id,
                "parent_instance_id": r.parent_instance_id,
                "child_instance_id": r.child_instance_id,
                "child_message_id": r.child_message_id,
                "wake_task_id": int(r.wake_task_id),
                "wake_message_id": r.wake_message_id,
            }
            for r in rows
        ]
