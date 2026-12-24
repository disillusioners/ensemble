"""Task repository for worker pool tasks."""

from __future__ import annotations

import json
import logging
import os
import uuid
from contextlib import nullcontext
from collections.abc import Sequence  # liveness-instrument-truth lane — P1-6: witness-batch type
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import (
    DateTime,
    String,
    bindparam,
    case,
    cast,
    delete as sql_delete,
    exists,
    func,
    literal,
    text,
)
from sqlalchemy.engine import Engine
from sqlmodel import Session as SQLModelSession, select, col

from daemon.chunking import chunked
from daemon.constants import (
    CHAT_SOURCE_PREFIXES,
    TERMINAL_INSTANCE_STATUSES,
)
from daemon.services.job_state_machine import InvalidTransitionError
from daemon.services.feature_flags import TURN_RECONCILER_DIRECT_WRITE_PARITY
from daemon.services.timestamps import (
    now_utc,
    now_utc_iso,
    now_utc_naive,
)
from daemon.services.turn_transitions import (
    _TransitionContext,
    AbortTurn,
    CompleteTurn,
    RetryTurn,
)

from ..instance.models import Instance, InstanceStatus, InstanceHierarchy
from ..job_queue.models import (
    ACTIVE_ADMISSION_STATES,
    AdmissionState,
    JobItem,
    active_admission_states_sql,
)
from ..job_queue._idle_predicate_sql import (
    IDLE_ACTIVITY_WINDOW_LEGACY,
    background_witness_union_count_binds,
    background_witness_union_count_sql,
    background_witness_union_count_statement,
    resolve_idle_activity_window_minutes,
    task_idle_witness_body,
    task_idle_witness_binds,
    task_idle_witness_exists,
)
from .models import SuspensionReason, Task, TaskStatus, TaskType
from ..message_queue.models import MessageQueue
from ..job_queue.watcher_models import JobWatcher
from ..dependency_bus.models import DependencyWatcher, DependencyWatcherState
from ..report_injection.models import ReportInjection, ReportInjectionState

logger = logging.getLogger(__name__)

# Sentinel for an *omitted* boot_epoch argument (legacy / sync /
# test callers that are not the boot-recovery discard). Distinct
# from an explicitly-passed None, which means "capture failed" and
# triggers the fail-closed refusal. See g8-discard.
_BOOT_EPOCH_UNSET = object()

@dataclass
class StrandedClassification:
    """Classification of a stranded RUNNING instance.

    ``classification`` is one of:
      * ``"1a"`` — proven dead, never dispatched (zero task rows,
        zero message rows, no active JobItem, no non-terminal
        descendant, idle past the recency bound, no delivered work).
        RETIRE is correct.
      * ``"1b"`` — proven dead, work delivered (report_injections
        with state TASK_DELIVERED). RETIRE is correct.
      * ``"2"``  — recoverable (active JobItem / active task row /
        pending watcher / live descendant / recent activity). NEVER
        retire; surface only.
      * ``"3"``  — ambiguous (fail-closed): unparseable/absent value,
        clock skew, unexpected status, or unprovable. Surface only,
        no mutation.
    """
    instance_id: str
    classification: str
    evidence: dict = field(default_factory=dict)


# Proven-dead recency bound (seconds). An instance whose last activity
# is younger than this is NEVER proven dead (in-flight-spawn hazard).
# Named + documented + configurable via env
# ENSEMBLE_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS (default 86400 = 24h).
# Aligned EXACTLY with the husk detector's DEFAULT_HUSK_MIN_AGE_SECONDS
# (86400) so the report surface and the mutation surface agree on when
# an instance is "dead": the boot pass's proven-dead set is the husk
# set INTERSECT (no active JobItem, no non-terminal descendant, no
# pending watcher). A 1h bound was REJECTED: measured spawn->task-start
# latency reaches 20 min on a loaded lane, so any unclaimed spawn older
# than 1h would be falsely labelled proven-dead in the durable report.
# Consequence: 68f04ccd (idle 5.5d, 5 deliveries) still classifies 1b
# and is surfaced retire-armed; 716908e7 (idle ~5.5h, zero evidence)
# classifies 3 (ambiguous) TODAY and becomes 1a at ~2026-11-24T14:51:31Z
# — exactly when the husk detector's 24h gate starts naming it. That
# alignment is the point, not a side effect.
DEFAULT_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS = 86400

#: Recent-activity window (seconds). An instance with activity inside
#: this window has DEMONSTRABLE liveness -> class 2 (recoverable).
#: Measured spawn->task-start latency is 5-7 min generally, 20 min on a
#: loaded lane; 1h is ~3x the worst measured case.
#: LABEL-ONLY boundary: class 2 and class 3 are BOTH non-mutating
#: (surface only, never retired), so this constant only decides which
#: label an operator sees — it is not a safety boundary. The safety
#: boundary is DEFAULT_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS (24h).
DEFAULT_STRANDED_RECENT_ACTIVITY_SECONDS = 3600

#: Checkpoint-leg evaluation states (visible in the durable payload).
#: ``evaluated``  — the ``checkpoints`` table was present and probed.
#: ``degraded_absent`` — the ``checkpoints`` table does not exist (SQLite
#:     unit-test fixtures); the leg CANNOT be evaluated, so every
#:     class-1a candidate degrades to class 3 (fail-closed, no mutation).
#: ``degraded_error`` — the probe raised; same fail-closed degradation.
CHECKPOINT_LEG_EVALUATED = "evaluated"
CHECKPOINT_LEG_DEGRADED_ABSENT = "degraded_absent"
CHECKPOINT_LEG_DEGRADED_ERROR = "degraded_error"


def _stranded_min_idle_seconds() -> int:
    raw = os.environ.get(
        "ENSEMBLE_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS", ""
    )
    try:
        v = int(raw) if raw != "" else DEFAULT_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS
        return v if v > 0 else DEFAULT_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS
    except (ValueError, TypeError):
        return DEFAULT_STRANDED_PROVEN_DEAD_MIN_IDLE_SECONDS


def _naive_utc_from_event_stamp(raw: Any) -> datetime:
    """Parse an Event.data ``created_at`` stamp into naive-UTC digits.

    Event.data carries ``now_utc_iso()`` (an ISO-8601 string, usually
    aware with ``+00:00``). The re-minted Task/MessageQueue timestamp
    columns are naive-UTC (DC-A), so the offset is stripped after UTC
    normalization. Unparseable / missing stamps fall back to
    ``now_utc_naive()`` (fail-open — a bad trace stamp must never block
    a re-mint).
    """
    if isinstance(raw, str) and raw:
        try:
            value = datetime.fromisoformat(raw)
            if value.tzinfo is not None:
                value = value.astimezone(timezone.utc).replace(tzinfo=None)
            return value
        except ValueError:
            pass
    return now_utc_naive()


# Bind-parameter chunk size for the bulk answer-handle lookup
# (``find_instances_with_answer_handle``). Keeps the rendered
# ``IN (...)`` statement inside the bind-parameter limits of both engines
# (SQLite's ``SQLITE_MAX_VARIABLE_NUMBER``, PostgreSQL's 65535).
_ANSWER_HANDLE_LOOKUP_CHUNK = 500


# F-1 (durability-f1-f2 / phase1, plan §2c, §13c) — operator
# kill-switch that gates ONLY the arm-3 ``auto_continued_at`` arm of
# the ``clear_all`` 2-arm disjunction. Default ON; ``=0`` disables arm
# 3, restoring the exact pre-F-1 wipe predicate (arm 1
# ``status IN ('running','paused')`` + the FP1 JobItem-anchor
# clause — both unchanged). Read per wipe (NOT cached) so an
# operator flip takes effect on the next daemon restart. Mirrors
# ``ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART`` at
# ``daemon/services/auto_continue_boot_pass.py:145-156``.
BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV = (
    "ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE"
)


def _boot_auto_continued_preserve_enabled() -> bool:
    """Per-wipe kill-switch read.

    Returns ``True`` unless the operator has explicitly set
    ``ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE=0``. The default is ON —
    the F-1 wedge fix is the deliverable; the kill-switch exists
    for operator opt-out, NOT default-off.
    """
    return os.environ.get(BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV, "1") != "0"


# ── Chat-source lane (chat-source-worker-lane, D1/N7/E2) ─────────────────────
#
# Lane values for :meth:`TaskRepository.claim_pending_task`. The lane
# is a routing-INTENT signal from the calling pool; the row-level
# enforcement is the source-prefix predicate folded into the claim's
# WHERE clause (below).
TASK_LANE_DEFAULT: str = "default"
TASK_LANE_CHAT: str = "chat"


def _chat_source_exists_sql() -> str:
    """Render the correlated chat-source EXISTS clause as literal SQL.

    Robust adapter-type matching (chat-pool starvation fix,
    2026-10-04): the predicate joins ``message_queue`` to
    ``source_configs`` on the source_id prefix and matches the
    row's ``source_type`` against the canonical chat-type set
    (``telegram`` / ``slack`` / ``discord``). Deployment-configured
    source_ids (e.g. ``my-discord-bot``) — NOT the canonical
    ``discord`` — now route to the chat worker pool.

    Why JOIN source_configs (audit-lean option): the
    ``source_configs`` table is the persistent record of every
    registered adapter — it carries both ``source_id`` AND
    ``source_type``, so a single JOIN resolves adapter type at
    claim time without forcing operators to register with a
    canonical source_id (the existing
    ``routers/sources.py:174-176`` validator REJECTS chat
    registrations whose ``source_id`` differs from
    ``source_type`` — but pre-existing misconfigured sources pass
    silently until re-registered, per the A7.2 forward-looking
    gate). Filtering by adapter type is the only design that
    covers both canonical and pre-existing custom source_ids.

    Prefix-match mechanism (council rework iteration 2, REQUIRED 3
    round-2 fix — INSTR pivot was incorrect on PostgreSQL):
    ``SUBSTR(source, 1, LENGTH(source_id || ':'))
        = source_id || ':'``. SUBSTR + LENGTH are native on
    BOTH PG and SQLite; the predicate is byte-for-byte prefix
    equality with zero LIKE-metachar semantics.

    Why SUBSTR/LENGTH and not INSTR (round-1 fix REJECTED):
      * PG probe 2026-10-04 (psql 16.15 → PostgreSQL 16.15,
        dev DB ensemble_dev, installed extensions = {plpgsql}
        only, orafce NOT installed) shows
        ``SELECT INSTR(...) → ERROR: function instr(unknown,
        unknown) does not exist``. ``pg_proc`` search for
        ``proname='instr'`` returns 0 rows.
      * PG natives for substring-position lookup are
        ``strpos(string, substring)`` and ``position(substring
        IN string)``. ``INSTR`` is an Oracle / SQLite / Teradata
        function, NOT a PG native. My round-1 docstring claim
        "PG has had instr since 7.x" is factually false — the
        round-1 INSTR pivot broke PG prod (every chat-pool
        claim would crash with "function does not exist", the
        starvation bug returns as a crash). The 14/14 green
        pins run on SQLite (which DOES have instr) and could
        not surface this — cross-backend probe was missing
        from round 1.
      * STRPOS is rejected as the SQLite back-end does NOT
        expose it (no STRPOS builtin; only ``instr`` and
        ``substr``). Same portability problem as INSTR but
        reversed.

    Why SUBSTR/LENGTH and not LIKE-with-ESCAPE (REJECTED
    alternative):
      * LIKE treats ``_`` and ``%`` as metachars regardless of
        ESCAPE clauses. The Pydantic validator at
        ``daemon/routers/sources.py`` admits
        ``^[a-zA-Z0-9_-]+$`` — so ``_`` is a valid character
        in a registered source_id. A registered source_id
        ``telegram_bot`` would over-match ``telegramXbot:user3``
        under the original ``source LIKE source_id || ':%'``
        predicate (LIKE ``_`` matches any single character).
      * ESCAPE '\\' + escaping at registration time leaves the
        LIKE-metachar problem in two places (validator +
        filter) — SUBSTR/LENGTH has zero metachar semantics
        so it is the durable primitive.

    Predicate shape (portable on PG and SQLite, PG-probe
    verified 2026-10-04)::

        EXISTS (SELECT 1 FROM message_queue
                JOIN source_configs
                  ON SUBSTR(message_queue.source, 1,
                            LENGTH(source_configs.source_id || ':'))
                     = source_configs.source_id || ':'
                WHERE message_queue.message_id = task.message_id
                  AND source_configs.source_type IN ('telegram','slack','discord'))

    * ``source_id || ':'`` is the prefix we want to match —
      the trailing ``:`` ensures we match the source_id
      exactly (not arbitrary substrings; a source_id of ``bot``
      would NOT match ``other-bot:user`` because the ``:``
      follows the source_id boundary).
    * ``SUBSTR(source, 1, LENGTH(prefix))`` returns the
      leftmost N characters of ``source`` where N is the
      length of the prefix. If ``source`` is shorter than N,
      SUBSTR returns ``source`` itself (per SQL standard) —
      the equality check fails because the returned value is
      shorter than the prefix.
    * Equality check is byte-for-byte, zero metachar
      semantics. LIKE-with-`_` would over-match
      ``telegramXbot:user3`` against prefix
      ``telegram_bot:``; SUBSTR/LENGTH rejects it because
      the leftmost 12 chars of ``telegramXbot:user3`` are
      ``telegramXbot`` (not ``telegram_bot``).
    * PG-probe-verified on PostgreSQL 16.15 (no instr /
      orafce present) — see the commission's REQUIRED 3
      probe evidence. SQLite-behavior pinned in
      ``tests/job_queue/test_chat_pool_starvation_pins.py::
      test_chat_lane_underscore_explicit_substr_check``.
    * ``source_configs.source_type IN (...)`` is the SAME
      derivation used by ``routers/sources.py:174`` —
      ``{prefix.rstrip(":") for prefix in CHAT_SOURCE_PREFIXES}``
      — single source of truth shared between the lane and the
      registration gate.
    * No ``deleted_at`` filter — ``source_configs`` has no
      soft-delete column; the lifecycle is
      ``enabled=True/False`` + ``status`` (see
      ``daemon/repositories/source/models.py``).

    Pre-existing behavior preserved: if a message_queue row has
    no matching source_configs row (legacy / pre-registration),
    the JOIN produces empty and the chat lane does NOT pick it
    up. The default lane (with ``is_chat_lane_active()`` True)
    excludes it via the NOT-EXISTS clause, so such rows must
    either wait for source_configs registration OR until
    chat-lane-active is False (fail-open path). This matches the
    original fail-closed semantic on disabled sources.

    LIKE case-sensitivity note: SUBSTR / LENGTH equality is
    case-sensitive on both PG and SQLite (LIKE's case-
    sensitivity quirk is irrelevant here — SUBSTR is the
    primitive now). The deployment's source_ids are
    canonical-lowercase so case-sensitivity is correct-by-
    design; the ``is_chat_source`` helper at
    ``daemon/constants.py:843`` remains a separate code path
    for legacy surfaces that still rely on LIKE.
    """
    chat_types_sql = ", ".join(
        f"'{prefix.rstrip(':')}'"  # tuple members carry the trailing
        # colon (``telegram:``); strip it for the source_type
        # column which has no colon.
        for prefix in CHAT_SOURCE_PREFIXES
    )
    return (
        "EXISTS ("
        "SELECT 1 FROM message_queue "
        # SUBSTR/LENGTH prefix equality — see docstring
        # (LIKE-wildcard exposure; INSTR/STRPOS rejected).
        "JOIN source_configs "
        "  ON SUBSTR(message_queue.source, 1, "
        "      LENGTH(source_configs.source_id || ':')) "
        "     = source_configs.source_id || ':' "
        "WHERE message_queue.message_id = task.message_id "
        f"AND source_configs.source_type IN ({chat_types_sql})"
        ")"
    )


_CHAT_SOURCE_EXISTS_SQL = _chat_source_exists_sql()

# ── B1 chat-lane-active flag (chat-source-worker-lane, B1/E2) ────────────────
#
# SINGLE shared source of truth for "is the chat worker pool live?".
# Module-level state (NOT a per-repository-instance copy): every
# TaskRepository instance — including the separate ones constructed by
# the manager's ``discard_on_startup`` and ``on_pending_task`` lambdas
# — reads the SAME value at claim time (per-claim read, never a
# construction-time snapshot, per E2).
#
# Lifecycle (Phase 2 wiring; NEVER a one-way boot latch):
#   * default False (fail-open) — Phase 1 alone behaves exactly like
#     today: default-lane claims pick chat rows up, so nothing is
#     stranded while the chat pool does not exist;
#   * set True at chat-pool construction (strict two-way per D2);
#   * set False at chat-pool teardown (fail-open restored).
# Settable from tests via :func:`set_chat_lane_active`. Phase 2 wires
# the setter from ``InstanceManager`` chat-pool construction/teardown.
_chat_lane_active: bool = False


def set_chat_lane_active(active: bool) -> None:
    """Set the shared chat-lane-active flag (B1 transport seam).

    Phase 2 calls ``set_chat_lane_active(True)`` when the chat worker
    pool constructs and ``set_chat_lane_active(False)`` at teardown.
    Idempotent; safe to call repeatedly.
    """
    global _chat_lane_active
    _chat_lane_active = bool(active)


def is_chat_lane_active() -> bool:
    """Read the shared chat-lane-active flag (per-claim read)."""
    return _chat_lane_active


# m1 (2026-10-03, report-delivery-bug-family) — cap on the
# doomed-id list rendered into the wipe JOURNAL log so a 5k-row
# wipe does not emit a 180-400KB single log line. The cap emits
# the first N ids verbatim, the TOTAL count (in the log line's
# ``%d row(s)`` field), and a truncation marker so the post-mortem
# is honest about what was logged. Both the task and message_queue
# wipe sites use the same constant so the audit-trail cardinality
# is consistent across repos.
# Log-hygiene (step 5, spec item 7): cap lowered 500 → 5 — at 500
# ids a single line still reached ~30-40KB. The level stays
# WARNING (this is a shortening, not a demotion); payload capped
# at first-5 IDs (≤ ~360 chars); full line ≤ ~420.
_DOOMED_ID_LOG_CAP: int = 5


def _capped_doomed_id_repr(ids: list[str]) -> str:
    """Render a doomed-id list for the wipe JOURNAL log, capped.

    Returns a string of the form
    ``"<first N ids>"[+ M more truncated]`` where N =
    ``_DOOMED_ID_LOG_CAP``, so the operator sees the first
    sample verbatim AND the truthful total count. The cap is
    the same constant for both wipe sites so the audit-trail
    cardinality is consistent.
    """
    total = len(ids)
    if total <= _DOOMED_ID_LOG_CAP:
        return f"{ids!r}"
    return (
        f"{ids[:_DOOMED_ID_LOG_CAP]!r}"
        f"[+ {total - _DOOMED_ID_LOG_CAP} more truncated]"
    )


# polish(...): m3 — hoist the 5-copy ``_live_instance NOT EXISTS``
# guard (FP2b) to ONE module-level constant. The guard is the
# alive-lineage / ACTIVE-job predicate the reconcile_turn_mirror
# folds into the CASE branches (admission_state, terminal_reason,
# failed_at) AND the DELETE arms (job_locks, job_watchers) so a
# finalize→reconcile race cannot stamp ``orphaned_no_task`` over a
# just-set ``terminal_reason='completed'`` (occurrence #5,
# job ``fb0cf25c``). The 5 sites previously carried the same
# ~17-line CTE block inline; divergence between the 5 copies was
# the AMPLIFIER for occurrence #5 (the pre-fix predicate missed
# the alive-lineage check on the job_watchers arm). Hoisting
# makes drift structurally impossible: a fix touches one place,
# not five.
#
# Indent: 32 spaces (matches the f-string CASE-branch sites; the
# 2 text()-site uses at :1642 and :1891 have a 6-space-shallower
# surrounding context, so the rendered inner content is 6 spaces
# DEEPER than the surrounding opening paren — semantically
# identical SQL, whitespace-only render diff at those 2 sites
# only). The DB engine normalizes SQL whitespace; the audit-trail
# bytecode is the WHERE-clause semantics, not the literal indent.
_LIVE_INSTANCE_NOT_EXISTS_GUARD: str = """\
                                WITH _live_instance AS (
                                    SELECT 1 FROM instances i
                                    WHERE (
                                        (CAST(:task_instance_id AS TEXT) IS NOT NULL
                                         AND i.instance_id = CAST(:task_instance_id AS TEXT))
                                        OR
                                        (CAST(:job_instance_id AS TEXT) IS NOT NULL
                                         AND i.instance_id = CAST(:job_instance_id AS TEXT))
                                    )
                                      AND i.status IN (
                                          :status_waiting_children,
                                          :instance_status_paused,
                                          :instance_status_running
                                      )
                                )
                                SELECT 1 FROM _live_instance\
"""


class DirectWriteError(RuntimeError):
    """Raised when a direct ``UPDATE task SET status=`` is attempted
    outside a named-transition context (Phase 4c, increment3-plan.md §6a).

    The chokepoint wrappers in this module (D8) close the
    ``complete_task`` / ``cancel_task`` / ``fail_task`` half of the
    "cascade forgot a mirror" bug class. The C7 write guard is the
    static defense against FUTURE direct writes bypassing the wrappers
    or any of the named transitions. When the guard is permanently
    enabled (Phase 4c), an UPDATE on ``task.status`` outside a
    ``TaskRepository._transition_context()`` block raises this error
    so the regression surfaces loudly in CI rather than silently
    regressing mirror consistency.

    Initial Phase 4a state: the guard is DISABLED — every direct
    UPDATE in this repo continues to work. The guard mechanism
    (thread-local via ``_TransitionContext``) is wired up but only
    enforced when ``TURN_RECONCILER_DIRECT_WRITE_PARITY`` is True.
    See increment3-plan.md §6b for the safe-rollout path.
    """


class TaskRepository:
    """Repository for Task CRUD operations with atomic claiming.

    ``retry_count`` consumer audit (usage-limit-deferral-path, review
    rev3 §1.2): the task-lane retry-budget gates live ONLY in
    ``schedule_retry`` / ``force_cancel_and_schedule_retry`` (both
    parameterized with ``bypass_retry_budget``) and the Python-side
    stale-recovery diagnostic at ``stale_task_recovery.py``
    (unreachable for live usage-limit episodes — the bypass path
    returns a child, so the force-cancel-returned-None branch is never
    episode-shaped). The worker claim path is gate-free by design
    (``next_retry_at``-based). The job-queue / message-queue /
    blueprint ``retry_count`` columns live on separate tables and are
    unaffected by task-lane bypass growth (~26/episode).
    """

    def __init__(
        self,
        engine: Engine,
        on_pending_task: Callable[[], None] | None = None,
        background_bound_provider: Callable[[], Any] | None = None,
        peak_verdict_provider: Callable[[], Any] | None = None,
    ):
        """Initialize repository with a database engine.

        Args:
            engine: SQLAlchemy database engine.
            on_pending_task: Optional callback to notify workers of new pending tasks.
            background_bound_provider: Optional callable returning the
                BACKGROUND admission bound in force (a
                ``daemon.services.background_admission.BackgroundBound``).
                The default resolves the managed key
                ``limits.background_admission_bound`` through the settings
                SSOT (a write-invalidated cache — see
                ``daemon/services/background_admission.py``). The import is
                DEFERRED (inside the method) so the repository module
                keeps no import-time dependency on the settings service.
        """
        self.engine = engine
        self._on_pending_task = on_pending_task
        # The BACKGROUND admission bound provider (bg-claim-gate-parity,
        # 2026-12-08). ``None`` ⇒ the default provider (the managed-key
        # resolution). The provider is consulted ONCE per claim call,
        # OUTSIDE the claim transaction (a resolution may read the DB —
        # it must never share the claim's transaction).
        self._background_bound_provider = (
            background_bound_provider or self._default_background_bound_provider
        )
        # The PEAK admission verdict provider (system_background_queue
        # lane, peak-claim-gate). ``None`` ⇒ the default provider (the
        # peak_hours module's ``evaluate_peak_admission``). The provider
        # is consulted ONCE per claim call, OUTSIDE the claim transaction
        # (a resolution may read the DB / metadata — it must never share
        # the claim's transaction).
        self._peak_verdict_provider = (
            peak_verdict_provider or self._default_peak_verdict_provider
        )
        # liveness-instrument-truth lane — P1-7: cumulative drift volume
        # counter; surfaced per call as ``turn_mirror_drift_count``.
        self._turn_mirror_drift_count = 0

    @staticmethod
    def _default_background_bound_provider() -> Any:
        """The DEFAULT admission-bound provider (the managed key).

        The import is deferred (call time, not import time) so the
        repository keeps no import-time coupling to the settings
        service — the same deferred-import discipline the house uses for
        the model-layer service imports.
        """
        from daemon.services.background_admission import resolve_background_bound

        return resolve_background_bound()

    def _resolve_background_bound(self) -> Any:
        """Resolve the BACKGROUND admission bound in force (defensive).

        The provider is the house's ``resolve_background_bound`` by
        default — the managed key ``limits.background_admission_bound``
        through the settings SSOT (a write-invalidated cache).

        Fail-SAFE: a provider that raises, or that returns a shape this
        repository cannot read, degrades to the STRICT registry default
        (``0`` — background work waits). A broken settings surface must
        never silently LOOSEN the gate.
        """
        provider = self._background_bound_provider
        try:
            bound = provider()
        except Exception as exc:  # noqa: BLE001 — fail-SAFE
            logger.warning(
                "event=background_admission_bound_unavailable "
                "error=%s fallback=default",
                type(exc).__name__,
            )
            return self._default_background_bound()
        return self._coerce_background_bound(bound)

    @staticmethod
    def _default_background_bound() -> Any:
        """The STRICT registry default bound (the fail-safe posture)."""
        from daemon.services.background_admission import default_background_bound

        return default_background_bound()

    @staticmethod
    def _coerce_background_bound(bound: Any) -> Any:
        """Normalise the provider's return into a ``BackgroundBound``.

        The canonical shape IS the ``BackgroundBound`` dataclass (one
        value + one source + one pool). Any object exposing the same
        three attributes is accepted (a test double); anything else
        degrades to the strict default.
        """
        from daemon.services.background_admission import BackgroundBound

        if isinstance(bound, BackgroundBound):
            return bound
        value = getattr(bound, "value", None)
        source = getattr(bound, "source", None)
        pool = getattr(bound, "pool", None)
        if isinstance(value, int) and isinstance(source, str) and isinstance(pool, int):
            return BackgroundBound(value=value, source=source, pool=pool)
        logger.warning(
            "event=background_admission_bound_unreadable "
            "fallback=default",
        )
        return TaskRepository._default_background_bound()

    @staticmethod
    def _default_peak_verdict_provider() -> Any:
        """The DEFAULT peak-verdict provider (peak_hours module).

        The import is deferred (call time, not import time) so the
        repository keeps no import-time coupling to the peak_hours
        service.
        """
        from daemon.services.peak_hours import evaluate_peak_admission

        return evaluate_peak_admission()

    def _resolve_peak_verdict(self) -> Any:
        """Resolve the PEAK admission verdict in force (defensive).

        NEVER raises: a provider that raises, or that returns a shape
        this repository cannot read, degrades to an ADMIT-shaped
        fallback (fail-OPEN — a broken peak surface must never starve
        the queue).
        """
        provider = self._peak_verdict_provider
        try:
            verdict = provider()
        except Exception as exc:  # noqa: BLE001 — fail-OPEN
            logger.warning(
                "event=peak_admission_verdict_unavailable "
                "error=%s fallback=admit",
                type(exc).__name__,
            )
            return self._default_peak_verdict()
        if not hasattr(verdict, "hold"):
            logger.warning(
                "event=peak_admission_verdict_unreadable "
                "fallback=admit",
            )
            return self._default_peak_verdict()
        return verdict

    @staticmethod
    def _default_peak_verdict() -> Any:
        """The ADMIT-shaped fallback verdict (fail-OPEN posture)."""
        from daemon.services.peak_hours import PeakVerdict

        return PeakVerdict(
            hold=False,
            decision="admit",
            reason="none",
            window=None,
            local_hour=None,
            hold_streak_seconds=0,
        )

    def _read_background_admission_count(
        self,
        conn: Any,
        *,
        windowed: bool,
    ) -> int | None:
        """Re-read the threshold population for the receipt (REPORT-ONLY).

        A SECOND, identical statement on the claim's own connection,
        inside the claim's own transaction. It exists ONLY to cite the
        count in the receipt — the DECISION was made by the claim
        STATEMENT itself (the count subquery and the bound comparison
        live inside its WHERE clause), so this read can never be
        mistaken for a decision input.

        DISCLOSURE (F-RECEIPT-2): the count is a SAME-TRANSACTION
        READ, so it may differ from the value the WHERE clause
        compared (a transaction that commits between the two statements
        moves it, and a claimed ORDINARY row is itself a witness at
        re-read time). Carrying the count out of the SAME statement
        would need a CTE or a RETURNING subquery — the latter is
        UNPROVEN on PostgreSQL in this environment (dialect-neutrality
        cannot be proven here), so the statement is KEPT and the
        difference is disclosed rather than papered over.

        D-1 UNDER-REPORTING CONSEQUENCE: because the count is a
        post-decision re-read, a genuine hold can be UNDER-REPORTED
        (no receipt emitted) when the re-read count has moved below
        the bound even though the claim held. Closing that gap would
        require a pre-claim read, which would move the probe in front
        of the decision it reports on; the probe stays post-decision
        and report-only, and the gap is named here rather than
        papered over.

        Returns:
            The count, or ``None`` when it could not be read.
        """
        try:
            raw = conn.execute(
                # The SHARED statement helper — the SAME text the claim
                # statement compares, with the two EXPANDING binds
                # declared (an undeclared expanding bind cannot be
                # rendered) and the SHARED binds vocabulary (F-HYG-6:
                # never an inline dict — an inline dict is a NEW drift
                # axis: the vocabulary could diverge from the one the
                # shared body declares without anything noticing).
                background_witness_union_count_statement(
                    windowed=windowed
                ),
                background_witness_union_count_binds(windowed=windowed),
            ).scalar()
            return int(raw) if raw is not None else None
        except Exception as exc:  # noqa: BLE001 — the receipt never breaks the claim
            logger.warning(
                "event=background_admission_count_unavailable error=%s",
                type(exc).__name__,
            )
            return None

    def _background_candidate_identity(
        self, conn: Any, *, now_str: str
    ) -> tuple[str | None, str | None, bool]:
        """REPORT-ONLY probe: ONE eligible pending BACKGROUND task.

        THE HOLD RECEIPT'S ATTRIBUTION GUARD (commit 7, 2026-12-08) and
        its IDENTITY (commit 9, 2026-12-09 — the B6 close).

        Until this probe existed, the claim gate's HOLD receipt fired on
        ANY unsuccessful claim whose count exceeded the bound — including
        ordinary-only fleets and fleets with NOTHING claimable. At the
        default ``B = 0`` every unsuccessful ordinary claim then emitted
        a WARNING asserting the BACKGROUND lane was held: false positives
        that drown the receipt (the lane's ONLY persisted evidence of a
        real background hold) and made the "BACKGROUND-ONLY" contract
        false.

        The HOLD attribution is therefore: **a background candidate
        existed AND the claim took nothing** — the BRANCH. This is NOT
        per-gate blocker attribution: the probe does not prove the
        BACKGROUND gate is what blocked the claim (the per-instance /
        pause / cross-system guards could have done so too); it only
        proves a background job was actually waiting, so the receipt is
        about the background lane and not about nothing.

        THE IDENTITY (B6). The probe returns the CANDIDATE'S ID, not
        just a boolean: a HOLD receipt that cannot name the task it
        blocked is not evidence — it is an assertion. The receipt cites
        the candidate's ``work_id`` (the queue's own id vocabulary:
        ``JobItem.job_id == Task.work_id``) and the candidate's PROJECT
        (resolved through its instance).

        NOT A DECISION INPUT: it is read AFTER the claim statement ran,
        on the claim's own connection, and NOTHING it returns flows into
        the claim's WHERE clause or its return value. The admission
        decision remains 100% inside the claim statement.

        Returns:
            ``(candidate_work_id, candidate_project_id, determined)``:

            * ``(work_id, project_id, True)`` — an eligible pending
              BACKGROUND candidate exists; its identity is returned;
            * ``(None, None, True)`` — the probe ran and there is NO
              candidate;
            * ``(None, None, False)`` — the probe could not run (the
              receipt is then SKIPPED — a receipt that cannot attribute
              its hold is worse than no receipt).
        """
        try:
            row = conn.execute(
                text(
                    "SELECT t.work_id, i.project_id"
                    " FROM task t"
                    " LEFT JOIN instances i ON i.instance_id = t.instance_id"
                    " WHERE t.status = :status_pending"
                    "    AND t.is_background = :is_background_true"
                    "    AND (t.next_retry_at IS NULL"
                    "         OR t.next_retry_at <= :now_str)"
                    " ORDER BY t.created_at ASC"
                    " LIMIT 1"
                ),
                {
                    "status_pending": TaskStatus.PENDING.value,
                    "is_background_true": True,
                    "now_str": now_str,
                },
            ).first()
        except Exception as exc:  # noqa: BLE001 — report-only, never breaks the claim
            logger.warning(
                "event=background_admission_candidate_probe_unavailable "
                "error=%s",
                type(exc).__name__,
            )
            return (None, None, False)
        if row is None:
            return (None, None, True)
        return (str(row[0]), (str(row[1]) if row[1] else None), True)

    def _peak_candidate_identity(
        self, conn: Any, *, now_str: str
    ) -> tuple[str | None, str | None, bool]:
        """REPORT-ONLY probe: ONE eligible pending task linked to the
        peak-gated queue (system_background_queue).

        Mirrors ``_background_candidate_identity``. Feeds the HOLD
        receipt's identity (work_id + project) — never the decision.

        Returns:
            ``(candidate_work_id, candidate_project_id, determined)``.
        """
        try:
            from daemon.services import peak_hours as _ph
            gated_name = _ph.PEAK_GATED_QUEUE_NAME
            row = conn.execute(
                text(
                    "SELECT t.work_id, i.project_id"
                    " FROM task t"
                    " LEFT JOIN instances i ON i.instance_id = t.instance_id"
                    " WHERE t.status = :status_pending"
                    "    AND (t.next_retry_at IS NULL"
                    "         OR t.next_retry_at <= :now_str)"
                    "    AND EXISTS ("
                    "        SELECT 1 FROM job_queue_items _pk"
                    "        JOIN job_queues _pkq ON _pk.queue_id = _pkq.queue_id"
                    "        WHERE _pk.job_id = t.work_id"
                    "          AND _pkq.queue_name = :peak_gated_queue_name"
                    "          AND _pk.deleted_at IS NULL"
                    "    )"
                    " ORDER BY t.created_at ASC"
                    " LIMIT 1"
                ),
                {
                    "status_pending": TaskStatus.PENDING.value,
                    "now_str": now_str,
                    "peak_gated_queue_name": gated_name,
                },
            ).first()
        except Exception as exc:  # noqa: BLE001 — report-only, never breaks the claim
            logger.warning(
                "event=peak_admission_candidate_probe_unavailable "
                "error=%s",
                type(exc).__name__,
            )
            return (None, None, False)
        if row is None:
            return (None, None, True)
        return (str(row[0]), (str(row[1]) if row[1] else None), True)

    def _task_project_id(self, conn: Any, instance_id: str | None) -> str | None:
        """Resolve a task's PROJECT through its instance (REPORT-ONLY).

        The ``task`` table carries no ``project_id`` — the project lives
        on the ``instances`` row the task belongs to. The receipt's
        ``project_id`` field therefore needs this one-hop lookup.

        Returns ``None`` when the instance is unknown or the read fails
        (a receipt that names the task but not its project is better
        than one that names a fabricated project).
        """
        if not instance_id:
            return None
        try:
            project_id = conn.execute(
                text(
                    "SELECT project_id FROM instances WHERE instance_id = :iid"
                ),
                {"iid": instance_id},
            ).scalar()
        except Exception as exc:  # noqa: BLE001 — report-only, never breaks the claim
            logger.warning(
                "event=background_admission_project_probe_unavailable "
                "error=%s",
                type(exc).__name__,
            )
            return None
        return str(project_id) if project_id else None

    def _emit_background_admission_receipt(
        self,
        *,
        bound: Any,
        count: int | None,
        decision: str,
        job_id: str | None = None,
        project_id: str | None = None,
    ) -> None:
        """Emit the per-decision BACKGROUND admission receipt.

        ONE flat ``logger.info`` line, house idiom (a single
        ``event=<name>`` message with lazy ``%``-args — never an
        f-string), fields IN THIS ORDER::

            event=background_admission_decided count=%s bound=%s pool=%s decision=%s source=%s gate=%s

        * ``count`` — the FLEET-WIDE count of RECENT non-background WORK
          ITEMS (the recency-windowed JOB+TASK union, de-duplicated by
          work item — R4), re-read inside the claim's OWN transaction on
          the claim's OWN connection. It is a count of TASK WITNESSES,
          NOT of occupied claim slots (a pending task with no JobItem is
          a witness yet occupies no slot).
        * ``bound`` — the admission bound in force.
        * ``pool`` — the fleet's CLAIM-SLOT count (default 7 = 5 worker
          + 2 chat; the live host overrides the worker pool to 10 ⇒ 12
          slots). A SLOT count, NOT a witness count and NOT
          ``limits.llm_concurrency`` (a daemon-wide LLM semaphore). A
          bound larger than the pool is still honoured — the mismatch is
          visible HERE.
        * ``decision`` — ``admit`` / ``hold``, DERIVED FROM THE BRANCH
          the claim actually took (the claimed row for ADMIT; the
          candidate-identity probe for HOLD), NEVER re-derived from the
          count here.
        * ``source`` — the tier the bound came from (``db`` / ``env`` /
          ``yaml`` / ``default``).
        * ``gate`` — WHICH gate decided. ``claim`` here; the two
          queue-admission gates emit ``queue_a`` / ``queue_b`` with the
          SAME field order. The trailing field makes the three-gate
          agreement observable in production logs: one bound, one
          boundary, three gates (one population, implemented twice —
          semantic agreement, not shared construction).
        * ``job_id`` / ``project_id`` — the IDENTITY of the thing that
          was decided (commit 9, 2026-12-09 — the B6 close): the
          CLAIMED task's ``work_id`` + its project on an ADMIT, the
          BLOCKED background candidate's ``work_id`` + its project on a
          HOLD. A receipt that cannot name what it decided is an
          assertion, not evidence.

        Volume: BACKGROUND-ONLY. A background ADMIT fires once; a HOLD
        fires only when a BACKGROUND candidate actually existed AND the
        claim took nothing (the attribution guard — the BRANCH, not a
        re-comparison of the count). An ordinary
        claim fires NO background receipt. The line
        IS the receipt — there is deliberately NO Prometheus metric (an
        event-value addition would be a label-vocabulary change).

        Never raises: a failing count re-read logs a warning and skips
        the receipt (a receipt citing a wrong number would be worse
        than no receipt).
        """
        # The receipt's SCHEMA is shared with the two QUEUE-admission
        # gates (``background_admission.emit_admission_receipt``) — one
        # emitter, three gates, so the field order cannot drift.
        #
        # The ``decision`` is the OUTCOME the claim actually took (it
        # is NEVER re-derived from the count here) and the HOLD branch
        # is logged at WARNING (a background hold is a real, currently
        # invisible starvation signal).
        from daemon.services.background_admission import emit_admission_receipt

        emit_admission_receipt(
            logger,
            count=count,
            bound=bound,
            decision=decision,
            gate="claim",
            job_id=job_id,
            project_id=project_id,
            level=(
                logging.WARNING if decision == "hold" else logging.INFO
            ),
        )

    # --------------------------------------------------------
    # D8 chokepoint helpers (Phase 4a, increment3-plan §6a/6b/6.5)
    # --------------------------------------------------------

    @classmethod
    def _transition_context(cls) -> _TransitionContext:
        """Return a thread-local context manager that opens a transition slot.

        The named transitions (``CompleteTurn``, ``AbortTurn``, etc.)
        call this internally so direct ``UPDATE task SET status=``
        statements executed DURING a transition's ``run(session)`` are
        permitted. Outside of such a context, direct status writes are
        FORBIDDEN by the C7 write guard (increment3-plan §6a). The guard
        is currently DISABLED by default — see
        ``TURN_RECONCILER_DIRECT_WRITE_PARITY`` (Phase 4c will enable it
        permanently).
        """
        return _TransitionContext()

    def _resolve_work_id(self, task_id: int) -> str | None:
        """Resolve a Task primary key to its ``work_id`` UUID.

        Returns ``None`` if the task does not exist. The named
        transitions are keyed on ``work_id`` (the cross-system
        correlation identifier) rather than the integer primary key —
        a non-existent task_id must short-circuit to ``None`` so the
        chokepoint wrappers (D8) preserve their existing
        "return None when task not found" semantic.

        Uses ``engine.connect()`` (NOT ``SQLModelSession``) so this
        SELECT does NOT acquire a write lock: SQLite's file-backed
        engines serialise writes aggressively across connections, and
        the prior ``SQLModelSession`` path held a connection while the
        wrapper's later ``engine.begin()`` opened a SECOND connection
        for the transition's UPDATE (regressed
        ``test_heartbeat_rejects_completed_task`` with "database is
        locked"). ``connect()`` releases the read-only connection at
        exit; PostgreSQL treats it as an auto-commit SELECT.
        """
        with self.engine.connect() as conn:
            row = conn.execute(
                text("SELECT work_id FROM task WHERE id = :id"),
                {"id": task_id},
            ).first()
        if row is None:
            return None
        # SQLAlchemy row; column access by key for portability across
        # SQLite and PostgreSQL.
        return row[0]

    # --------------------------------------------------------
    # CREATE
    # --------------------------------------------------------

    def create(
        self,
        task_type: str,
        instance_id: str,
        message_id: str | None = None,
    ) -> Task:
        """Create a new task.

        Args:
            task_type: Type of the task (e.g., 'process_message').
            instance_id: Associated instance ID.
            message_id: Optional associated message ID.

        Returns:
            Created Task object.
        """
        with SQLModelSession(self.engine) as db_session:
            task = Task(
                task_type=task_type,
                instance_id=instance_id,
                message_id=message_id,
                status=TaskStatus.PENDING.value,
                # Naive-UTC digits for the naive created_at column
                # (DC-A fix).
                created_at=now_utc_naive(),
            )
            db_session.add(task)
            db_session.commit()
            db_session.refresh(task)
            return task

    def create_one_shot_heartbeat(
        self,
        task_type: str,
        instance_id: str,
        next_retry_at: datetime,
    ) -> Task:
        """Create a FUTURE-DATED one-shot Task (wedge-guard substrate).

        Mid-flight QA channel (design §4.3, 2026-09-21). The stock
        :meth:`create` signature has no ``status`` / ``next_retry_at``
        kwargs and the Task model has NO metadata column, so the
        one-shot row is minted via direct ``Task(...)`` construction
        (precedents: ``c_revival`` at manager.py:8648-8657; the
        RetryTurn child INSERT). The row:

        * is bound to the ASKER instance (``instance_id``) — the claim
          gate's pause exclusion is bypassed for the
          ``heartbeat_emit_stuck`` type via the type-scoped carve-out
          in :meth:`claim_pending_task`, because this row's purpose is
          to observe the paused asker;
        * sits PENDING with ``next_retry_at`` ahead of time — the
          claim's ``next_retry_at <= :now`` gate holds it back until
          the moment arrives; the condition-timeout claim loop wakes
          it within ≤3s (worker_pool.py:371);
        * carries NO ``message_id`` (there is no message_queue row to
          deliver — the processor emits events, not messages).

        This is a ONE-SHOT: the caller mints exactly one link; the
        processor's re-arm clause decides whether a successor link is
        ever minted. There is no loop.

        Args:
            task_type: Must be ``TaskType.HEARTBEAT_EMIT_STUCK.value``
                (typed narrow for documentation; the carve-out binds
                this exact literal).
            instance_id: The ASKER instance the heartbeat observes.
            next_retry_at: Absolute fire time (aware UTC; stored as
                naive-UTC string digits consistent with the claim
                gate's ``now_str`` comparison).

        Returns:
            The created Task row.
        """
        now_aware = datetime.now(timezone.utc)
        # Same offset-bearing TEXT convention as ``schedule_retry``
        # (:2285-2316) and the retry-child mint — the claim gate's
        # ``next_retry_at <= :now_str`` comparison uses the identical
        # ``%Y-%m-%dT%H:%M:%S.%f%z`` shape.
        next_retry_at_str = (
            next_retry_at.strftime("%Y-%m-%dT%H:%M:%S.%f")
            + next_retry_at.strftime("%z")
        )
        with SQLModelSession(self.engine) as db_session:
            task = Task(
                task_type=task_type,
                instance_id=instance_id,
                message_id=None,
                status=TaskStatus.PENDING.value,
                next_retry_at=next_retry_at_str,
                created_at=now_utc_naive(),
            )
            db_session.add(task)
            db_session.commit()
            db_session.refresh(task)
            return task

    def has_pending_of_type_for_instance(
        self, instance_id: str, task_type: str
    ) -> bool:
        """True if a PENDING row of ``task_type`` exists for ``instance_id``.

        Mid-flight QA channel fix pass (MINOR-2/MINOR-3, 2026-09-21):
        the wedge-guard PENDING-row cap. ``mint_stuck_heartbeat_one_shot``
        consults this before minting so an asker never carries MORE THAN
        ONE pending ``heartbeat_emit_stuck`` row at a time — the re-ask
        stale-link fix (a second chain would double-fire emissions for
        the new pack id → early escalation) and the finiteness bound on
        the chain. Deliberately scoped to status ``pending`` ONLY: a
        claimed (``running``) row does not count, so the re-arm site's
        successor mint (which runs while the CURRENT link is still
        ``running``) is never self-blocked.

        Args:
            instance_id: The ASKER instance the row observes.
            task_type: Task type literal (``TaskType.HEARTBEAT_EMIT_STUCK.value``
                for the wedge guard).

        Returns:
            True if at least one PENDING row of that type exists.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(func.count())
                .select_from(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.task_type == task_type)
                .where(Task.status == TaskStatus.PENDING.value)
            )
            return bool(db_session.exec(stmt).one())

    def get(self, task_id: int) -> Task | None:
        """Get a task by ID.

        Args:
            task_id: Task ID.

        Returns:
            Task object or None if not found.
        """
        with SQLModelSession(self.engine) as db_session:
            return db_session.get(Task, task_id)

    def get_by_instance(self, instance_id: str) -> list[Task]:
        """Get all tasks for an instance.

        Args:
            instance_id: Instance ID.

        Returns:
            List of Task objects, newest first; among rows with an identical
            ``created_at`` the greatest ``id`` comes first — the tie-break
            that makes the I4(b) terminal witness and the drift sink's flavour
            deterministic.

        # liveness-instrument-truth lane — P1-6: deterministic id DESC tie-break for get_by_instance
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                # liveness-instrument-truth lane — P1-6: deterministic id DESC tie-break
                .order_by(col(Task.created_at).desc(), col(Task.id).desc())
            )
            return list(db_session.exec(stmt))

    def get_recent_work_ids(
        self, instance_id: str, limit: int = 128
    ) -> list[str]:
        """Bounded newest-first work_id scan for one instance.

        Mission-scoped QA fan-out seam
        (``feature/question-watch-fanout``, 2026-10-05): resolves the
        receipt set of a mission instance with a single indexed SELECT
        that projects ONLY ``work_id`` and caps rows at ``limit`` — a
        long-lived mission (one Task row per turn) can never turn an
        emission into an unbounded scan.

        Cap canonical home (fix-cycle-2 polish, item 8): the
        service-side ``MISSION_RECEIPT_SCAN_CAP`` constant in
        :mod:`daemon.services.midflight_qa` is the canonical
        cap-for-the-lane value. The repository's ``limit=`` parameter
        default is a backstop; callers should pass the service
        constant explicitly. The cap-equality pin in
        ``test_question_watch_fanout.py`` keeps the two in sync.

        Args:
            instance_id: The mission instance whose receipts to scan.
            limit: Maximum work_ids returned (default 128; backstop —
                see cap canonical home note above).

        Returns:
            Work_ids newest-first, capped at ``limit``.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task.work_id)
                .where(Task.instance_id == instance_id)
                .order_by(col(Task.created_at).desc())
                .limit(limit)
            )
            return [row for row in db_session.exec(stmt).all()]


    def get_by_message(self, message_id: str) -> Task | None:
        """Get task by associated message ID.

        Args:
            message_id: Message ID.

        Returns:
            Task object or None if not found.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = select(Task).where(Task.message_id == message_id)
            return db_session.exec(stmt).first()

    def get_by_work_id(self, work_id: str) -> Task | None:
        """Get a task by its stable cross-system work identifier.

        Phase 1 (Batch 2, 2026-06-27) of
        feature/virtual-job-management-surface. The ``work_id``
        column (UUID4 string, declared ``unique=True`` on the Task
        SQLModel) is the virtual job resolver's correlation key
        between a Task row and its corresponding JobItem row (or a
        logical work unit spanning both). Lookups against the unique
        index are O(log n) on both SQLite and PostgreSQL.

        Mirrors :meth:`get_by_message` (same SQLModelSession
        handling, same query style) so the data access layer stays
        uniform across all the by-foreign-key lookup helpers.

        Args:
            work_id: The UUID4 work identifier assigned at Task
                creation by the model's ``default_factory``.

        Returns:
            Task object or None if no task with that ``work_id``
            exists.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = select(Task).where(Task.work_id == work_id)
            return db_session.exec(stmt).first()

    def get_timing_by_work_ids(
        self, work_ids: list[str] | set[str]
    ) -> dict[str, tuple["datetime | None", "datetime | None"]]:
        """Batch-fetch ``(started_at, completed_at)`` per ``work_id``.

        D1 timing semantics (``feature/fix-job-queue-timestamps-tz``):
        job-view execution timing is sourced from the Task row —
        ``started_at`` is the dispatch/claim stamp (set by
        ``claim_pending_task``), ``completed_at`` is the terminal
        finalize stamp (set by ``complete_task`` / ``fail_task`` /
        cancel paths). This batch helper serves the
        ``WorkResolverService.list_work`` jobs page with ONE
        ``SELECT … WHERE work_id IN (…)`` instead of a per-row
        lookup (the S4 query-budget pattern).

        Args:
            work_ids: The work identifiers to fetch timing for.

        Returns:
            Dict keyed by ``work_id``; each value is
            ``(started_at, completed_at)``. Work ids with no Task
            row are absent from the dict (callers treat absence as
            "no timing" — a PENDING job that was never claimed).
        """
        ids = list(work_ids)
        if not ids:
            return {}
        with SQLModelSession(self.engine) as db_session:
            stmt = select(
                Task.work_id, Task.started_at, Task.completed_at
            ).where(col(Task.work_id).in_(ids))
            return {
                row[0]: (row[1], row[2])
                for row in db_session.exec(stmt).all()
            }

    def find_running_by_instance(self, instance_id: str) -> Task | None:
        """Return the first RUNNING ``task`` row for ``instance_id``,
        or None.

        Used by the cross-dispatcher pre-flight in
        ``MessageJobHandler.handle``: if a WorkerPool task is
        currently driving ``graph.astream`` for an instance, an
        incoming MESSAGE job for the same instance should back off
        rather than risk a concurrent stream. The Execution Gate's
        ``try_acquire`` is the authoritative safety net, so a
        non-None return is an optimisation, not a hard guarantee.

        Lifted from the handler so the data access pattern stays on
        the repository (consistent with the rest of the task
        access code).

        Args:
            instance_id: The langgraph thread_id / instance_id.

        Returns:
            The first RUNNING Task for the instance, or None.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.status == TaskStatus.RUNNING.value)
            )
            return db_session.exec(stmt).first()

    def find_live_by_id(
        self, execution_id: str, job_item_id: str | None = None
    ) -> bool:
        """True iff THIS execution has an in-flight delivery right now.

        The DELIVERY-scoped liveness signal (the three sources, LIVE legs
        only). It was NOT a replacement for ``find_running_by_instance``
        (instance scope) — both ran: the instance-scoped check was a
        conservative veto for a slow start on a SHARED instance.
        Currently exercised only by the b3 pins; the supervisor's live-delivery decision is `resolve_execution_delivery` (v5). Retained as the delivery-scoped liveness primitive for the pin harness.
        """
        needle = f"%{execution_id}%"
        job_match = (col(JobItem.job_id) == job_item_id) | (
            (col(JobItem.source) == "scheduler")
            & cast(JobItem.job_metadata, String).like(needle)
        )
        msg_match = (col(MessageQueue.source) == "scheduler") & cast(
            MessageQueue.message_metadata, String
        ).like(needle)
        with SQLModelSession(self.engine) as db_session:
            job_ids = (
                select(JobItem.job_id)
                .where(col(JobItem.deleted_at).is_(None))
                .where(job_match)
            )
            msg_ids = select(MessageQueue.message_id).where(msg_match)
            # (C) the Task decides the turn first.
            live_task = (
                select(Task.id)
                .where(col(Task.status).in_(("pending", "running", "paused")))
                .where(
                    (col(Task.message_id).in_(msg_ids))
                    | (col(Task.work_id).in_(job_ids))
                )
                .limit(1)
            )
            if db_session.exec(live_task).first() is not None:
                return True
            # (A) the queue's mirror of the turn.
            live_job = (
                select(JobItem.job_id)
                .where(col(JobItem.deleted_at).is_(None))
                .where(col(JobItem.admission_state).in_(("queued", "active")))
                .where(job_match)
                .limit(1)
            )
            if db_session.exec(live_job).first() is not None:
                return True
            # (B) the enqueue itself.
            live_msg = (
                select(MessageQueue.message_id)
                .where(msg_match)
                .where(
                    col(MessageQueue.status).in_(
                        ("pending", "ready", "processing", "retrying")
                    )
                )
                .limit(1)
            )
            return db_session.exec(live_msg).first() is not None

    def find_suspended_turn_for_answer(
        self, instance_id: str
    ) -> Task | None:
        """Return the explicitly suspended answer-gate ``task`` for ``instance_id``.

        Phase 3 (Increment 4). The answer-routing primitive for
        ``InstanceManager.resume_processing_job`` (or its answer-specific
        caller established by Increment 3). Replaces the
        inference-based ``find_paused_or_running_by_instance`` lookup
        with an authoritative handle lookup: only a Task that was
        SUSPENDED via ``SuspendTurn`` with
        ``suspension_reason='awaiting_answer'`` and a non-null
        ``resume_target_turn_id`` qualifies.

        The filter shape:

          * ``instance_id = :instance_id``  (correlates by the
            langgraph thread_id — see §8.1 implementation note re
            question/answer schema: answers map to instances, then
            the handle provides uniqueness; we deliberately do NOT
            key on ``answer_message_id`` because the question
            schema lives outside the ``task`` table).
          * ``suspension_reason = 'awaiting_answer'``  (the explicit
            handle set by ``SuspendTurn``; required for
            ``find_suspended_turn_for_answer`` per §7 invariant 8).
          * ``resume_target_turn_id IS NOT NULL``  (required per §7
            invariant 2 — ``awaiting_answer`` MUST carry a target).
          * ``status = 'paused'``  (a Task that already terminalised
            cannot be the suspended answer gate; the terminal
            transitions clear the handle, so this is defence in
            depth against a leaked non-null handle).

        Ambiguity policy (§8.1 return behavior): returns ``None``
        when no row matches, returns the single row when exactly
        one matches, and raises ``ValueError`` if multiple rows
        match — the answer gate has exactly one authoritative
        suspension handle per instance, so duplicates indicate an
        invariant violation that must NOT be resolved by recency.

        Args:
            instance_id: The langgraph thread_id / instance_id.

        Returns:
            The single suspended answer-gate Task (with its
            authoritative ``work_id`` and ``resume_target_turn_id``),
            or ``None`` if no such turn exists. Raises
            ``ValueError`` if multiple matching rows exist
            (ambiguity).
        """
        # Phase 3: dual-driver SQL — count(*) for ambiguity, then a
        # single-row read via the composite index. SQLModel's
        # ``session.scalar`` returns the first row; the COUNT guard
        # detects duplicates and raises ValueError so the caller
        # sees the invariant violation rather than silently picking
        # by recency.
        with SQLModelSession(self.engine) as db_session:
            count_stmt = (
                select(func.count(col(Task.id)))
                .where(Task.instance_id == instance_id)
                .where(Task.suspension_reason == SuspensionReason.AWAITING_ANSWER.value)
                .where(Task.resume_target_turn_id.isnot(None))
                .where(Task.status == TaskStatus.PAUSED.value)
            )
            match_count = db_session.exec(count_stmt).one()
            if match_count > 1:
                raise ValueError(
                    f"find_suspended_turn_for_answer({instance_id!r}) "
                    f"matched {match_count} suspended answer-gate rows "
                    f"— answer-gate routing requires exactly 0 or 1 "
                    f"(ambiguity must not be resolved by recency)."
                )
            if match_count == 0:
                return None

            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.suspension_reason == SuspensionReason.AWAITING_ANSWER.value)
                .where(Task.resume_target_turn_id.isnot(None))
                .where(Task.status == TaskStatus.PAUSED.value)
            )
            return db_session.exec(stmt).first()

    def has_open_answer_handle_for_gate(self, instance_id: str) -> bool:
        """Gate-time detection: is this instance's CURRENT turn suspended
        awaiting a user answer? (2026-09-16, incident 6a0d60c9, FIX-2.)

        Read-only predicate consumed by the leader completion
        attestation gate via ``InstanceManager.has_open_user_answer``
        (the FIFTH legitimate-pending input). DB-backed source of
        truth — the SAME ``suspension_reason='awaiting_answer'``
        handle the answer-resume selector
        (:meth:`find_suspended_turn_for_answer`) routes on — NOT the
        in-memory question pack keying.

        Filter shape (mirrors ``find_suspended_turn_for_answer``):

          * ``suspension_reason = 'awaiting_answer'``
          * ``resume_target_turn_id IS NOT NULL`` (invariant 2)
          * ``status = 'paused'`` (a consumed handle is cleared by
            ``ResumeTurn`` — ``status='paused' → 'pending'`` with the
            handle columns nulled in ONE atomic guarded UPDATE — so
            the detection self-clears the moment the answer is
            consumed; NO stale-allow window)

        Freshness guard (the false-positive half): the handle must be
        the NEWEST ``task`` row for the instance (by autoincrement
        ``id`` — monotonic insertion order). A leaked /
        never-consumed handle from an earlier era (e.g. the instance
        was terminated-while-suspended and later revived with a NEWER
        turn) must NOT arm a permanent allow bypass — the newest-row
        requirement expires it the moment any later turn exists.
        This is what keeps the plain-allow from becoming a new
        silent-completion hole.

        Ambiguity policy (conservative for the gate): 0 matches →
        False (no pending answer); MORE than 1 match → False (the
        answer gate has exactly one authoritative suspension handle
        per instance — duplicates are an invariant violation and must
        NOT be resolved by recency INTO an allow bypass). The resume
        path raises ``ValueError`` on the same shape; the gate is
        read-only and refuses the bypass instead.

        Args:
            instance_id: The langgraph thread_id / instance_id.

        Returns:
            True iff exactly one fresh open awaiting-answer handle
            exists for the instance. Never raises for the normal
            no-row shape; DB errors propagate to the caller's seam.
        """
        with SQLModelSession(self.engine) as db_session:
            handle_filter = (
                Task.instance_id == instance_id,
                Task.suspension_reason
                == SuspensionReason.AWAITING_ANSWER.value,
                Task.resume_target_turn_id.isnot(None),
                Task.status == TaskStatus.PAUSED.value,
            )
            count_stmt = select(func.count(col(Task.id))).where(*handle_filter)
            match_count = db_session.exec(count_stmt).one()
            if match_count != 1:
                # 0 = no pending answer; >1 = ambiguous invariant
                # violation — both refuse the allow bypass (False).
                return False

            handle = db_session.exec(
                select(Task).where(*handle_filter)
            ).first()
            if handle is None or handle.id is None:
                return False

            # Freshness: no NEWER task row may exist for this
            # instance (autoincrement ``id`` is the monotonic
            # insertion-order proxy — created_at is wall-clock and
            # can tie). A newer row means the suspension era is over
            # (the instance moved on to a later turn): the handle is
            # stale and must not arm the gate bypass.
            newer_stmt = (
                select(func.count(col(Task.id)))
                .where(Task.instance_id == instance_id)
                .where(col(Task.id) > handle.id)
            )
            newer_count = db_session.exec(newer_stmt).one()
            return newer_count == 0

    def find_instances_with_answer_handle(
        self, instance_ids: list[str]
    ) -> list[str]:
        """Return the instance ids that hold an authoritative awaiting-answer handle.

        BULK form of :meth:`find_suspended_turn_for_answer` — ONE query
        over the given id set instead of one query PER INSTANCE (the
        N+1 shape the mission-scoped answer resolver used: a 501-node
        mission cost 501 handle lookups).

        The filter shape is IDENTICAL to the per-instance primitive:

          * ``suspension_reason = 'awaiting_answer'`` (the explicit
            handle set by ``SuspendTurn``).
          * ``resume_target_turn_id IS NOT NULL`` (invariant 2).
          * ``status = 'paused'`` (a terminalised task cannot be the
            suspended answer gate).

        The "newest row" freshness guard of
        :meth:`has_open_answer_handle_for_gate` is deliberately NOT
        applied here: this is the answer-ROUTING lookup, and the
        per-instance primitive it mirrors does not apply it either (the
        routing consumer re-reads the handle state when it consumes it).

        The id list is chunked (``_ANSWER_HANDLE_LOOKUP_CHUNK``) so the
        rendered ``IN (...)`` stays inside the bind-parameter limits of
        both engines.

        Args:
            instance_ids: The ids to restrict the lookup to (the
                mission-scoped set). An empty list returns ``[]``
                without touching the DB.

        Returns:
            The instance ids holding at least one such handle. An id
            appears MORE THAN ONCE when the one-handle-per-instance
            invariant is violated (duplicate suspended rows) — the
            caller treats that as the ambiguity marker, exactly like
            the per-instance primitive's ``ValueError``.
        """
        if not instance_ids:
            return []
        found: list[str] = []
        with SQLModelSession(self.engine) as db_session:
            for chunk in chunked(list(instance_ids), _ANSWER_HANDLE_LOOKUP_CHUNK):
                stmt = (
                    select(Task.instance_id)
                    .where(Task.instance_id.in_(chunk))
                    .where(
                        Task.suspension_reason
                        == SuspensionReason.AWAITING_ANSWER.value
                    )
                    .where(Task.resume_target_turn_id.isnot(None))
                    .where(Task.status == TaskStatus.PAUSED.value)
                )
                rows = db_session.exec(stmt).all()
                found.extend(str(row) for row in rows if row)
        return found

    def find_paused_or_cancellable_turn(
        self, instance_id: str
    ) -> Task | None:
        """Return the most recent PAUSED-or-RUNNING ``task`` for ``instance_id``.

        Phase 3 (Increment 4). The pause-cascade selector — the
        turn that the ``SUSPEND_TURN`` / ``CANCEL_TURN`` transition
        may legally act upon. Replaces the inference-based
        ``find_paused_or_running_by_instance`` for pause-cascade
        consumers (NOT answer routing).

        The filter shape:

          * ``instance_id = :instance_id``
          * ``status IN ('paused', 'running')``  (the named
            transitions may only operate on a non-terminal Task;
            PENDING is NOT included because it is the resume
            cascade's "resumed" marker — the cascade sets the
            Task ``PAUSED → PENDING`` (Phase 4b/4c migration),
            but a PENDING task is NOT a valid pause-cascade
            target — the pause cascade acts on RUNNING / PAUSED
            tasks only).
          * ``task_type IN ('process_message', 'process_report')``
            (per plan §8.2: include ``PROCESS_REPORT`` where a
            report turn is the active checkpoint-bearing turn).
            ``SEND_REPORT`` and ``CLEANUP`` are excluded because
            they are NOT active graph turns.
          * Ordered by ``created_at`` DESC — return the most
            recent (deterministic for the typical one-turn-per-
            instance invariant).

        Ambiguity policy (§8.2): raises ``ValueError`` if more
        than one concurrently eligible turn exists for the same
        instance. The one-running-turn-per-instance invariant means
        multiple matching rows indicate an inconsistency; the
        caller MUST surface this as an invariant violation rather
        than pick a winner.

        Sister query to :meth:`find_running_by_instance` (the
        RUNNING-only narrow lookup) — same shape, widened to include
        ``PAUSED`` and broadened on ``task_type``.

        Phase 4b/4c (2026-08-12, pause/resume redesign): the
        resume cascade no longer leaves a CANCELLED marker — it
        transitions the Task ``PAUSED → PENDING`` (was
        ``PAUSED → CANCELLED`` pre-migration). The pause-cascade
        selector therefore only matches RUNNING / PAUSED tasks
        (not PENDING); the resume-cascade selector
        ``find_suspended_turn_for_answer`` uses a separate query
        keyed on the suspension handle (``resume_target_turn_id``)
        and is unaffected by this change.

        Args:
            instance_id: The langgraph thread_id / instance_id.

        Returns:
            The most recent PAUSED-or-RUNNING PROCESS_MESSAGE /
            PROCESS_REPORT Task for the instance, or ``None``.
            Raises ``ValueError`` if more than one concurrently
            eligible row exists (one-running-turn-per-instance
            invariant violation).
        """
        with SQLModelSession(self.engine) as db_session:
            # Count first — a two-concurrent-eligible-turns state
            # is an invariant violation and must surface as such, not
            # silently pick by recency (per plan §8.2).
            count_stmt = (
                select(func.count(col(Task.id)))
                .where(Task.instance_id == instance_id)
                .where(
                    Task.status.in_([
                        TaskStatus.PAUSED.value,
                        TaskStatus.RUNNING.value,
                    ])
                )
                .where(
                    Task.task_type.in_([
                        TaskType.PROCESS_MESSAGE.value,
                        TaskType.PROCESS_REPORT.value,
                    ])
                )
            )
            match_count = db_session.exec(count_stmt).one()
            if match_count > 1:
                raise ValueError(
                    f"find_paused_or_cancellable_turn({instance_id!r}) "
                    f"matched {match_count} concurrently-eligible "
                    f"turns — one-running-turn-per-instance invariant "
                    f"violated."
                )
            if match_count == 0:
                return None

            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                .where(
                    Task.status.in_([
                        TaskStatus.PAUSED.value,
                        TaskStatus.RUNNING.value,
                    ])
                )
                .where(
                    Task.task_type.in_([
                        TaskType.PROCESS_MESSAGE.value,
                        TaskType.PROCESS_REPORT.value,
                    ])
                )
                .order_by(col(Task.created_at).desc())
            )
            return db_session.exec(stmt).first()

    def find_pending_redrive_turn(self, instance_id: str) -> Task | None:
        """F2 (fix/post-outage-recovery b2): find the adjudicated wedge shape.

        The 6105e198 net: a LIVE instance holds a PENDING task anchored to a
        NON-TERMINAL JobItem, yet nothing claims it (the wake was lost or
        the slot-denial never re-evaluated) and the operator repair path
        (``resume_processing_job``) cannot see PENDING —
        :meth:`find_paused_or_cancellable_turn` selects paused/running only,
        so the verdict came back ``no_active_job`` while the task sat
        unclaimed for 11m19s.

        The selector for that shape:

          * ``status = 'pending'`` (the resume selector's blind spot),
          * ``COALESCE(cancel_requested, FALSE) = FALSE`` (a deliberate
            stop is never re-driven),
          * ``task_type IN ('process_message', 'process_report')`` (the
            same active-graph-turn scope as the pause selector),
          * the task's ``work_id`` anchors a non-terminal JobItem
            (``admission_state IN ('active','queued')`` — the FP1
            admission vocabulary; ``deleted_at IS NULL``) — a pending
            task with NO live JobItem anchor is the reconciler's /
            wipe's domain, not a re-drive target,
          * most recent first (deterministic for the
            one-running-turn-per-instance invariant).

        Read-only. The CALLER owns the re-drive: make-claimable + pool
        wake via :meth:`make_pending_task_claimable` — never a direct
        claim (the claim UPDATE in ``claim_pending_task`` is the single
        consumer CAS, F4).
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.status == TaskStatus.PENDING.value)
                # COALESCE form, matching the docstring above AND the
                # sibling ``make_pending_task_claimable`` SQL: a NULL
                # cancel_requested is NOT a deliberate stop, so it must be
                # included (a bare ``IS FALSE`` would exclude it).
                .where(text("COALESCE(cancel_requested, FALSE) = FALSE"))
                .where(
                    Task.task_type.in_([
                        TaskType.PROCESS_MESSAGE.value,
                        TaskType.PROCESS_REPORT.value,
                    ])
                )
                .where(
                    # Non-terminal JobItem anchor (FP1 admission
                    # vocabulary — mirrors the wipe's FP1 arm so the
                    # re-drive selector and the boot-wipe agree on what
                    # "anchored live work" means).
                    text(
                        "EXISTS ("
                        "SELECT 1 FROM job_queue_items jqi "
                        "WHERE jqi.job_id = task.work_id "
                        f"AND jqi.admission_state IN {active_admission_states_sql()} "
                        "AND jqi.deleted_at IS NULL)"
                    )
                )
                .order_by(col(Task.created_at).desc())
            )
            return db_session.exec(stmt).first()

    def make_pending_task_claimable(self, task_id: int) -> bool:
        """F2: clear claim-blocking backoff on a PENDING task (guarded CAS).

        ``UPDATE task SET next_retry_at = NULL WHERE id = :tid AND
        status = 'pending' AND COALESCE(cancel_requested, FALSE) = FALSE``

        The ONLY mutation the F2 re-drive performs. It does NOT flip
        status (the claim UPDATE in ``claim_pending_task`` stays the
        single pending→running consumer CAS, F4) and it never touches
        RUNNING/PAUSED/terminal rows. ``rowcount == 1`` ⇒ the row was
        pending and is now claimable; ``0`` ⇒ another actor moved it.
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "UPDATE task SET next_retry_at = NULL "
                    "WHERE id = :tid "
                    "AND status = :status_pending "
                    "AND COALESCE(cancel_requested, FALSE) = FALSE"
                ),
                {"tid": task_id, "status_pending": TaskStatus.PENDING.value},
            )
            return result.rowcount == 1

    # ---------------------------------------------------------------
    # Auto-continue boot pass (feature/auto-continue-running-after-restart)
    # ---------------------------------------------------------------
    #
    # P1 / D2 / D17 / D21 / architecture-recommendation.md Focus 1.
    #
    # Two methods back ``daemon/services/auto_continue_boot_pass.py``:
    #
    #   * ``find_auto_continue_candidates(boot_epoch)`` — pure read.
    #     Folded single-statement SELECT mirroring the claim-guard's
    #     anti-starvation invariant (``claim_pending_task`` guard at
    #     ``repository.py:2230-2294``). PAUSED/TERMINAL/COMPLETED/ERROR/FAILED
    #     instance rows are EXCLUDED via instance
    #     subquery (explicit full set per D21, not "PAUSED/terminal").
    #     WAITING_CHILDREN is NOT in that set (D1 / ari-m2-dispatch): the
    #     status is INFORMATIONAL (the bus owns liveness), and excluding
    #     it stranded a waiting_children instance's OWN queued message —
    #     the ari chat wedge (see the method docstring below).
    #     Strict ``status='running'`` task predicate (D7 / G3).
    #     ``cancel_requested=False`` mirrors ``find_cancellable_tasks`` so
    #     an in-flight STR cancel cannot double-pick the same task
    #     (D21 / M20).
    #
    #   * ``mark_task_auto_continued(task_id, boot_epoch)`` — single
    #     statement CAS mirroring the stamp contract in D2. Updates the
    #     ``auto_continued_at`` column ONLY if the row is still
    #     ``status='running'`` and either never stamped or stamped
    #     older. Returns ``rowcount == 1`` → ``True`` (caller counts
    #     the resume as scheduled); otherwise ``False`` (caller treats
    #     as skip, never retry-stamps).
    #
    # Selection is read-only — >1-candidate / multi-task-per-instance
    # defense lives in the boot service (P2 / D21), not in this repo
    # method. A read-only repo method preserves a single SQL statement
    # boundary that the test in ``M2`` can pin.

    def find_auto_continue_candidates(
        self, boot_epoch: datetime
    ) -> list[Task]:
        """Return RUNNING ``task`` rows eligible for boot auto-continue.

        Feature: auto-continue-running-after-restart. P1 / D2 / D17 / D21.

        Selection predicate (folded single-statement SELECT, claim-guard
        convention — see ``claim_pending_task``'s atomic
        ``instance_id NOT IN (...)`` at
        ``daemon/repositories/task/repository.py:2230-2294``):

          * ``task.status = 'running'`` (D7 / G3 — RUNNING-only;
            ``idle``/``queued`` have no interrupted in-flight turn)
          * ``task.task_type IN ('process_message', 'process_report')``
            (mirrors ``find_paused_or_cancellable_turn:743``; excludes
            ``SEND_REPORT`` / ``CLEANUP`` which are NOT active graph
            turns)
          * ``task.cancel_requested = False`` (D21 — mirrors
            ``find_cancellable_tasks:4469-4500`` so an in-flight STR
            cancel cannot double-pick the same task)
          * ``(task.auto_continued_at IS NULL OR
             task.auto_continued_at < :boot_epoch)`` (D17 / D2 — the
            ``< :boot_epoch`` arm re-arms per epoch; IS NULL alone
            would permanently exclude a still-RUNNING orphan after the
            first stamp, defeating the restart-storm scenario)
          * ``task.instance_id NOT IN
             (SELECT id FROM instance WHERE status IN
              ('paused', 'terminated', 'completed', 'error',
               'failed'))`` (D21 — explicit full exclusion
            set, not "PAUSED/terminal"; PAUSED = the
            ``resume_instance_cascade`` lane; terminal = bus-
            owned; never touched by this pass). WAITING_CHILDREN is
            deliberately NOT excluded (D1 / ari-m2-dispatch): the
            status is INFORMATIONAL — the bus (claim/lock set) owns
            liveness — and excluding it made a waiting_children
            instance's OWN queued message undispatchable (the ari
            chat wedge). The status is still written and still read
            elsewhere; only the dispatch selection ignores it.

        Order: ``created_at ASC, id ASC`` (deterministic; oldest first
        matches the stagger cadence in P2 T2.3 — the per-candidate
        loop runs sequentially, so oldest-first keeps the most-recent
        state of the instance at the tail of the boot window).

        Read-only. No row mutation, no instance-status writes, no
        retry_count increment. The matching ``mark_task_auto_continued``
        method is the only writer of ``auto_continued_at``.

        Args:
            boot_epoch: Process-global boot epoch captured at daemon
                startup (naive-UTC digits — see
                ``daemon/services/boot_epoch.py:91-133``). The ``<``
                comparison shares the same naive-UTC frame as the stored
                ``auto_continued_at`` digit (set by
                ``mark_task_auto_continued``).

        Returns:
            List of eligible Task rows. Empty list if no candidate.
            Order: ``created_at ASC, id ASC``.
        """
        if boot_epoch is None:
            # Defensive — the boot pass already SKIPs on boot_epoch=None
            # (Δ2 / D19). This repo method, called outside the boot
            # pass (e.g. by a unit test), returns empty rather than
            # raising; the predicate is meaningless without an epoch.
            return []
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.status == TaskStatus.RUNNING.value)
                .where(
                    Task.task_type.in_([
                        TaskType.PROCESS_MESSAGE.value,
                        TaskType.PROCESS_REPORT.value,
                    ])
                )
                .where(Task.cancel_requested == False)  # noqa: E712
                .where(
                    # (auto_continued_at IS NULL OR auto_continued_at
                    #  < :boot_epoch) — folded into a single
                    # expression. SQLAlchemy renders this as a SQL
                    # OR of two IS NULL / < comparands; the claim-
                    # guard uses the same folded-OR shape.
                    (Task.auto_continued_at.is_(None))  # type: ignore[union-attr]
                    | (Task.auto_continued_at < boot_epoch)
                )
                .where(
                    col(Task.instance_id).not_in(
                        select(Instance.instance_id).where(
                            Instance.status.in_([
                                InstanceStatus.PAUSED.value,
                                InstanceStatus.TERMINATED.value,
                                InstanceStatus.COMPLETED.value,
                                InstanceStatus.ERROR.value,
                                InstanceStatus.FAILED.value,
                            ])
                        )
                    )
                )
                .order_by(col(Task.created_at).asc(), col(Task.id).asc())
            )
            return list(db_session.exec(stmt).all())

    def find_orphaned_live_turns(
        self, *, boot_epoch: datetime
    ) -> list[str]:
        """Return ``instance_id`` rows for the boot-time orphan sweep.

        Feature: boot-orphan-sweep (D13 follow-up). NG-8 in the
        hard-reboot-recovery plan
        (``.agents/shared/planning/hard-reboot-recovery/decisions.md``
        D13 / D18). The orphan class is the conjunction:

          * ``instances.status = 'running'``
            (NOT ``idle`` — see safety analysis below)
          * NO active ``task`` row exists for the instance
            (``task.status IN ('pending', 'running', 'paused')`` returns 0)
          * An active ``JobItem`` (``job_queue_items.admission_state
            IN ('active')`` OR via the model's
            ``ACTIVE_ADMISSION_STATES``) is bound to the instance —
            without an active job the orphan has no observable
            consequence on the JobQueue lane (the JobItem is the
            surface the operator dashboards read)

        The ``running``-only status filter is a HARD safety narrowing
        relative to the commission's recommended shape
        (``status IN ('running','idle')``). An ``idle`` instance has
        its graph at the END node (terminal). A silent resume against
        a terminal checkpoint either no-ops or re-executes the END
        node — both can manufacture side effects (a spurious wake to
        the user / source adapter). The parked-parent concern named
        in the commission is bound to ``WAITING_CHILDREN`` (a distinct
        status), NOT ``idle`` — a ``WAITING_CHILDREN`` row is not
        ``'running'``, so this sweep's own ``status='running'`` filter
        excludes the parked parent directly
        (``find_auto_continue_candidates`` no longer excludes it —
        D1 / ari-m2-dispatch — but this sweep does). Therefore the
        ``running``-only narrowing preserves coverage of every
        legitimate orphan while excluding the parked-parent false
        positive. Regression test:
        ``tests/unit/services/test_boot_orphan_sweep.py`` —
        ``test_parked_parent_waiting_children_not_swept`` (the WC
        instance must NOT appear in the result list).

        The active-JobItem clause avoids sweeping instances whose
        surviving process is an internal orchestrator state (e.g. a
        SkillBank keepalive) — those rows would have a status row but
        no job surface to finalize, and silently re-dispatching them
        is observable noise without a corresponding user-visible
        surface.

        **Task-axis terminal-COMPLETED exclusion (B1 advisory,
        2026-10-19):** instances whose LATEST task row is
        terminal-COMPLETED are ALSO excluded. Without this clause,
        the sweep matches the **finalize-gap class**: an instance
        whose turn genuinely COMPLETED but whose paired JobItem
        finalize did not land before the daemon crashed (the window
        between ``complete_task`` at ``task_processor.py:1057-1062``
        and the observer finalize at
        ``job_feedback_observer.py:4508``). Resuming such an
        instance would astream from a terminal checkpoint —
        contradicting the D1 doctrine that this pass never resumes
        a completed turn. The exclusion predicate uses a correlated
        NOT-EXISTS on ``MAX(task.id)`` per instance — the canonical
        latest-per-group shape that is portable across PG and
        SQLite (integer PK, monotonic insert order, no window
        functions).

        **Terminal-status adjudication on the task axis:**

        * ``COMPLETED`` — excluded (B1). The turn is done; resuming
          is a spurious wake.
        * ``CANCELLED`` — also excluded. A cancelled turn was
          stopped by the user/operator (or by a pause cascade);
          resuming it would override that explicit action. The
          reviewer left this to the implementer; the adjudication
          here is: CANCELLED is a deliberate stop, NOT a crash
          rescue case.
        * ``FAILED`` — NOT excluded (kept resumable). A failed
          latest task is the crash-rescue case: the turn died
          mid-flight and the Task axis says "give it another shot"
          via ``astream(None)`` from the surviving checkpoint. This
          is the same rescue semantic the companion
          ``find_auto_continue_candidates`` pass applies to
          surviving ``status='running'`` task rows.

        Returns:
            Ordered list of ``instance_id`` strings (oldest-first by
            ``instances.created_at`` to match the existing
            :py:meth:`find_auto_continue_candidates` ordering). Empty
            list if no orphan exists.
        """
        if boot_epoch is None:
            # Defensive — the boot pass already SKIPs on boot_epoch=None
            # (mirrors ``find_auto_continue_candidates``).
            return []
        with SQLModelSession(self.engine) as db_session:
            active_task_subq = (
                select(Task.instance_id)
                .where(
                    Task.status.in_([
                        TaskStatus.PENDING.value,
                        TaskStatus.RUNNING.value,
                        TaskStatus.PAUSED.value,
                    ])
                )
                # DISTINCT on instance_id keeps the subquery cheap
                # for instances with many completed/historical rows.
                .group_by(Task.instance_id)
            )
            stmt = (
                select(Instance.instance_id)
                .where(Instance.status == InstanceStatus.RUNNING.value)
                .where(col(Instance.instance_id).not_in(active_task_subq))
                # B1 (2026-10-19 review advisory) — task-axis
                # terminal-COMPLETED (and terminal-CANCELLED)
                # exclusion. See the docstring above for the
                # adjudication rationale. The subquery correlates on
                # ``Task.instance_id`` and pins the row to the
                # instance's LATEST task via ``MAX(Task.id)``
                # (integer PK, monotonic insert order — the
                # portable latest-per-group shape that this
                # codebase uses throughout; no window functions).
                # The ``correlate(Instance)`` pin prevents
                # SQLAlchemy from auto-correlating the MAX subquery
                # against the outer EXISTS's ``Task`` reference
                # (which would drop the FROM task clause and emit
                # "misuse of aggregate: max()").
                .where(
                    ~exists().where(
                        col(Task.instance_id) == Instance.instance_id
                    ).where(
                        col(Task.id) == (
                            select(func.max(col(Task.id)))
                            .where(col(Task.instance_id) == Instance.instance_id)
                            .correlate(Instance)
                            .scalar_subquery()
                        )
                    ).where(
                        Task.status.in_([
                            TaskStatus.COMPLETED.value,
                            TaskStatus.CANCELLED.value,
                        ])
                    )
                )
                # Active JobItem bound to this instance
                .where(
                    exists().where(
                        col(JobItem.instance_id) == Instance.instance_id
                    ).where(
                        col(JobItem.admission_state).in_(
                            list(ACTIVE_ADMISSION_STATES)
                        )
                    # Soft-delete semantics: JobItem with ``deleted_at``
                    # set is a tombstone — its ``admission_state`` is
                    # frozen at deletion time, NOT a liveness claim.
                    # The canonical live-JobItem predicate in this
                    # codebase requires BOTH ``admission_state IN
                    # (ACTIVE_ADMISSION_STATES)`` AND
                    # ``deleted_at IS NULL``; see
                    # ``daemon/services/job_queue_service.py:2602-2608``
                    # and ``daemon/repositories/job_queue/repository.py:79-84``.
                    # Without this clause a soft-deleted JobItem row
                    # with frozen 'queued'/'active' would falsely
                    # satisfy the exists() subquery, sweeping /
                    # resuming the instance at boot (A1 review
                    # advisory on boot-orphan-sweep).
                    ).where(
                        col(JobItem.deleted_at).is_(None)
                    )
                )
                .order_by(col(Instance.created_at).asc())
            )
            # ``db_session.exec(stmt).all()`` on a single-column
            # SELECT returns a list of scalars (string values, NOT
            # Row objects). Indexing ``row[0]`` would slice the first
            # CHARACTER off the id; iterate directly instead.
            return list(db_session.exec(stmt).all())

    def _probe_checkpoint_rows(self, instance_id: str) -> tuple[int | None, str]:
        """Count the rows in the ``checkpoints`` table for one thread.

        The ``checkpoints`` table is created by the LangGraph saver, NOT
        by SQLModel metadata, so it is absent in the SQLite unit-test
        fixtures (and absent on any engine where the saver never ran).

        Returns ``(row_count, leg_state)``:
          * ``(N, CHECKPOINT_LEG_EVALUATED)`` -- the table exists and
            was probed; ``N`` is the row count for the thread.
          * ``(None, CHECKPOINT_LEG_DEGRADED_ABSENT)`` -- the table does
            not exist. The leg CANNOT be evaluated -> the caller MUST
            degrade fail-closed (class 3, no mutation).
          * ``(None, CHECKPOINT_LEG_DEGRADED_ERROR)`` -- the probe
            raised. Same fail-closed degradation.

        Detection of absence: SQLAlchemy's ``inspect(engine).has_table``
        -- engine-agnostic (works on SQLite and PostgreSQL), and it does
        NOT rely on an exception to signal "table missing" (a genuine
        query failure is caught separately and also degrades).
        """
        try:
            from sqlalchemy import inspect as _sa_inspect

            if not _sa_inspect(self.engine).has_table("checkpoints"):
                return None, CHECKPOINT_LEG_DEGRADED_ABSENT
        except Exception as exc:  # noqa: BLE001 — read-only probe
            logger.warning(
                "stranded classifier: checkpoint-leg probe could not "
                "inspect the schema — DEGRADED: %s", exc,
            )
            return None, CHECKPOINT_LEG_DEGRADED_ERROR
        try:
            from sqlalchemy import text as _sa_text

            stmt = _sa_text(
                "SELECT COUNT(*) FROM checkpoints WHERE thread_id = :tid"
            )
            with self.engine.connect() as conn:
                count = conn.execute(stmt, {"tid": instance_id}).scalar()
        except Exception as exc:  # noqa: BLE001 — read-only probe
            logger.warning(
                "stranded classifier: checkpoint-leg read failed for "
                "instance=%s — DEGRADED: %s",
                str(instance_id)[:8], exc,
            )
            return None, CHECKPOINT_LEG_DEGRADED_ERROR
        return int(count or 0), CHECKPOINT_LEG_EVALUATED

    def classify_stranded_running_instances(
        self, *, boot_epoch: datetime
    ) -> list["StrandedClassification"]:
        """Classify RUNNING instances into proven-dead / recoverable /
        ambiguous (surface-first doctrine).

        See :class:`StrandedClassification` and the design requirements
        in the commission. Returns one entry per RUNNING instance,
        classified. Instances that are structurally class 2/3 are
        included (surfaced) but never retired by the pass.
        """
        if boot_epoch is None:
            return []
        terminal_statuses = {
            InstanceStatus.COMPLETED.value,
            InstanceStatus.TERMINATED.value,
            InstanceStatus.ERROR.value,
            InstanceStatus.FAILED.value,
            InstanceStatus.CANCELLED.value if hasattr(InstanceStatus, "CANCELLED") else "cancelled",
        }
        min_idle = _stranded_min_idle_seconds()
        recent_window = DEFAULT_STRANDED_RECENT_ACTIVITY_SECONDS

        out: list[StrandedClassification] = []
        with SQLModelSession(self.engine) as db_session:
            instances = list(
                db_session.exec(
                    select(Instance).where(
                        Instance.status == InstanceStatus.RUNNING.value
                    )
                ).all()
            )
            for inst in instances:
                iid = inst.instance_id
                evidence: dict = {}
                # Fail-closed inputs
                try:
                    # recency from last_activity_at or created_at
                    activity_raw = getattr(inst, "last_activity_at", None)
                    if activity_raw is None:
                        activity_raw = getattr(inst, "created_at", None)
                    if activity_raw is None:
                        raise ValueError("no activity timestamp")
                    if isinstance(activity_raw, datetime):
                        activity_ts = activity_raw
                    else:
                        activity_ts = datetime.fromisoformat(
                            str(activity_raw).replace("Z", "+00:00")
                        )
                    if activity_ts.tzinfo is not None:
                        activity_ts = activity_ts.replace(tzinfo=None)
                    # clock skew: activity after boot_epoch => ambiguous
                    if activity_ts > boot_epoch:
                        raise ValueError("clock skew: activity after boot_epoch")
                    age_seconds = (boot_epoch - activity_ts).total_seconds()
                except (ValueError, TypeError):
                    out.append(StrandedClassification(
                        instance_id=iid, classification="3",
                        evidence={"reason": "unparseable/absent/skew timestamp"},
                    ))
                    continue

                evidence["age_seconds"] = age_seconds
                evidence["recency_bound_seconds"] = min_idle

                # Task rows (ANY state)
                task_count = db_session.exec(
                    select(func.count()).select_from(Task).where(
                        Task.instance_id == iid
                    )
                ).one()
                evidence["task_count"] = int(task_count or 0)

                # Message queue rows (ANY state)
                try:
                    mq_count = db_session.exec(
                        select(func.count()).select_from(MessageQueue).where(
                            MessageQueue.instance_id == iid
                        )
                    ).one()
                except Exception:
                    mq_count = 0
                evidence["message_queue_count"] = int(mq_count or 0)

                # Active JobItem
                active_job = db_session.exec(
                    select(func.count()).select_from(JobItem).where(
                        col(JobItem.instance_id) == iid
                    ).where(
                        col(JobItem.admission_state).in_(
                            list(ACTIVE_ADMISSION_STATES)
                        )
                    ).where(col(JobItem.deleted_at).is_(None))
                ).one()
                evidence["active_jobitem"] = bool(active_job)

                # Non-terminal descendants
                desc_rows = list(db_session.exec(
                    select(InstanceHierarchy).where(
                        InstanceHierarchy.parent_id == iid
                    )
                ).all())
                nonterm_desc = 0
                for hr in desc_rows:
                    child = db_session.get(Instance, hr.child_id)
                    if child is not None and child.status not in terminal_statuses:
                        nonterm_desc += 1
                evidence["nonterminal_descendants"] = nonterm_desc

                # Pending watcher (job lifecycle watcher)
                watcher_count = db_session.exec(
                    select(func.count()).select_from(JobWatcher).where(
                        JobWatcher.instance_id == iid
                    )
                ).one()
                evidence["pending_watchers"] = int(watcher_count or 0)

                # Pending DEPENDENCY watcher (dependency bus). A parent
                # that is still awaited by the bus is LIVE work in
                # flight -> class 2 (never retired).
                try:
                    dep_watcher_count = db_session.exec(
                        select(func.count()).select_from(DependencyWatcher).where(
                            DependencyWatcher.target_instance_id == iid
                        ).where(
                            DependencyWatcher.state
                            == DependencyWatcherState.PENDING.value
                        )
                    ).one()
                except Exception:
                    dep_watcher_count = 0
                evidence["pending_dependency_watchers"] = int(dep_watcher_count or 0)

                # Delivered work
                try:
                    delivered = db_session.exec(
                        select(func.count()).select_from(ReportInjection).where(
                            ReportInjection.parent_instance_id == iid
                        ).where(
                            ReportInjection.state == ReportInjectionState.TASK_DELIVERED.value
                        )
                    ).one()
                except Exception:
                    delivered = 0
                evidence["delivered_reports"] = int(delivered or 0)

                # Class 2 (RECOVERABLE) — a LIVE signal exists: work
                # evidence (task rows / message rows in ANY state), an
                # active JobItem, a pending watcher, or a non-terminal
                # descendant. NEVER retired.
                recoverable = (
                    int(task_count or 0) > 0
                    or int(mq_count or 0) > 0
                    or bool(active_job)
                    or nonterm_desc > 0
                    or int(watcher_count or 0) > 0
                    or int(dep_watcher_count or 0) > 0
                )
                if recoverable:
                    out.append(StrandedClassification(
                        instance_id=iid, classification="2", evidence=evidence,
                    ))
                    continue

                # No live signal at all (no rows, no job, no watcher, no
                # live descendant). The recency legs now decide:
                #   age < recent_window -> class 2 (recent activity =
                #                    demonstrable liveness)
                #   recent_window <= age < bound -> class 3 (AMBIGUOUS):
                #                    the selectors CANNOT PROVE the
                #                    instance is dead (e.g. a spawned-but-
                #                    not-yet-claimed instance whose first
                #                    turn has not created rows yet).
                #                    Surface only, no mutation.
                #   age >= bound -> class 1a / 1b (PROVEN DEAD).
                if age_seconds < recent_window:
                    out.append(StrandedClassification(
                        instance_id=iid, classification="2", evidence=evidence,
                    ))
                    continue
                if age_seconds < min_idle:
                    out.append(StrandedClassification(
                        instance_id=iid, classification="3", evidence=evidence,
                    ))
                    continue

                # Delivered work -> class 1b. THE ZERO-CHECKPOINT LEG
                # DOES NOT APPLY TO 1b (ASYMMETRY — DO NOT "HARMONISE"
                # IT AWAY): exemplar 68f04ccd is class 1b and carries 3
                # checkpoint rows + 1 blob. 1b's proof is the DELIVERED
                # WORK itself, not the absence of execution evidence.
                if int(delivered or 0) > 0:
                    out.append(StrandedClassification(
                        instance_id=iid, classification="1b", evidence=evidence,
                    ))
                    continue

                # Class 1a (never dispatched) conjunct — ALL of:
                #   * the proven-dead legs above (no task rows in ANY
                #     state, no message_queue rows in ANY state, no
                #     active JobItem, no pending watcher, no pending
                #     dependency watcher, no non-terminal descendant)
                #   * idle past the 24 h bound (husk-aligned)
                #   * ZERO rows in the ``checkpoints`` table for the
                #     thread (the instance NEVER executed a turn).
                #
                # CHECKPOINT-BLOBS: NOT required, deliberately. Reason:
                #   (a) MEASURED (2026-11-23, ensemble_prod): 1 442
                #       threads carry checkpoint_blobs rows and ALL 1 442
                #       also carry a ``checkpoints`` row -- 0 threads
                #       carry blobs WITHOUT a checkpoints row, so the
                #       blobs are a strict subset of the checkpoints
                #       threads and the checkpoints probe already
                #       excludes every blob-carrying thread that still
                #       holds its checkpoint row.
                #   (b) SCHEMA / WRITE PATH: ``checkpoint_blobs`` exists
                #       only for the PostgreSQL saver (the SQLite saver
                #       has no blobs table), so a blobs leg would be
                #       PERMANENTLY unevaluable on SQLite -- it would
                #       force a permanent fail-closed degradation and
                #       make class 1a unreachable on SQLite installs.
                #   (c) RESIDUAL (documented, not acted upon): a thread
                #       whose checkpoints rows were swept by the 168 h
                #       retention while its blobs linger is exactly the
                #       E7 admissible band the sibling lane is
                #       cross-checking. The retire arm is HELD OFF, so
                #       this residual is never acted upon.
                ckpt_rows, ckpt_leg_state = self._probe_checkpoint_rows(iid)
                evidence["checkpoint_leg"] = ckpt_leg_state
                evidence["checkpoint_rows"] = ckpt_rows
                if ckpt_leg_state != CHECKPOINT_LEG_EVALUATED:
                    # FAIL CLOSED: the leg cannot be evaluated -> the
                    # class-1a conjunct cannot be PROVEN -> class 3
                    # (ambiguous, surface only, NO MUTATION). The
                    # degradation is VISIBLE in the payload (evidence).
                    out.append(StrandedClassification(
                        instance_id=iid, classification="3",
                        evidence=evidence,
                    ))
                    continue
                if int(ckpt_rows or 0) > 0:
                    # Executed-but-evidence-free (the E7 admissible band):
                    # a turn RAN (checkpoint row), so the instance is NOT
                    # proven dead and NOT never-dispatched -> class 3
                    # (ambiguous, surface only, NO MUTATION).
                    out.append(StrandedClassification(
                        instance_id=iid, classification="3",
                        evidence=evidence,
                    ))
                    continue

                out.append(StrandedClassification(
                    instance_id=iid, classification="1a", evidence=evidence,
                ))

        return out

    # ------------------------------------------------------------------
    # Boot-consistency reconciler (fix/post-outage-recovery SCOPE b)
    # ------------------------------------------------------------------

    def find_terminal_task_on_non_terminal_instances(self, limit: int = 200) -> list[dict[str, Any]]:
        """Class-4 detection leg for the husk-recovery lane (C5b).

        Non-terminal instances whose LATEST task has a terminal status
        (completed/failed/cancelled), excluding the known-healthy turn-end
        shape (instance status == 'idle' AND latest task == 'completed').
        Newest-first, bounded by ``limit``. Status-agnostic over the task
        status — the lane classifier applies the act split. New method:
        ``classify_stranded_running_instances`` is untouched (its boot-epoch
        short-circuit would hide every class-4 row on a running daemon).
        """
        from sqlalchemy import text as _text

        sql = _text(
            """
            SELECT i.instance_id AS instance_id,
                   i.status AS instance_status,
                   i.parent_id AS parent_id,
                   i.metadata AS metadata,
                   t.id AS task_id,
                   t.work_id AS work_id,
                   t.status AS task_status,
                   t.created_at AS task_terminal_at
            FROM instances i
            JOIN task t ON t.instance_id = i.instance_id
            WHERE i.status NOT IN ('completed','error','terminated','failed')
              AND t.id = (SELECT MAX(t2.id) FROM task t2 WHERE t2.instance_id = i.instance_id)
              AND t.status IN ('completed','failed','cancelled')
              AND NOT (i.status = 'idle' AND t.status = 'completed')
              AND NOT EXISTS (
                    SELECT 1 FROM task t3
                    WHERE t3.instance_id = i.instance_id
                      AND t3.status IN ('pending','running','paused','processing')
              )
            ORDER BY t.created_at DESC
            LIMIT :limit
            """
        )
        rows: list[dict[str, Any]] = []
        with self.engine.connect() as conn:
            try:
                result = conn.execute(sql, {"limit": int(limit)})
                for r in result.mappings().all():
                    d = dict(r)
                    d.setdefault("live_task_count", 0)
                    d.setdefault("mq_ready_count", 0)
                    d.setdefault("live_jobitem", False)
                    rows.append(d)
            except Exception:
                rows = []
        return rows

    def find_boot_consistency_candidates(
        self, boot_epoch: datetime
    ) -> list[dict[str, Any]]:
        """Return 100% DB-derived boot-consistency reconciliation candidates.

        Feature: fix/post-outage-recovery SCOPE (b). The post-outage RCA:
        the boot-window queue recovery/GC leg deletes durable mq/task rows
        that RUNNING instance rows depend on, while no instance-side boot
        seam reconciles the row state — leaving ``status='running'`` with
        nothing to consume and no durable trace of the turn.

        This selector is the SOLE candidate source for the lane — there is
        deliberately NO in-memory candidate source (no ``_graph_tasks`` /
        ``_pending_injections`` / ``_live_children``). Three disjoint
        families (UNION ALL), all gated on ``status='running'`` (which
        excludes terminal / PAUSED / WAITING_CHILDREN by construction) and
        on the per-epoch CAS predicate
        ``(boot_re_drive_at IS NULL OR boot_re_drive_at < :boot_epoch)``:

          1. ``deleted_trace`` — the message_queue row AND the task row are
             both gone (the post-commit-deletion signature). The LATEST
             ``message_received`` Event is LEFT-JOINed (may be absent):
             its ``data`` JSON is the durable trace the lane re-mints from
             (Tier 1, content present) or retires from (Tier 2, Event
             absent / content empty — the no-event ghost). One row per
             instance. The ghost variant (no checkpoint) is detected in
             the LANE via ``manager._has_checkpoint`` — NOT in this query,
             because the LangGraph ``checkpoints`` table is not part of
             SQLModel metadata on SQLite.
          2. ``blocked_claim`` — a PENDING, non-cancelled task is blocked
             by a stale RUNNING task on the same instance (the exact
             per-instance claim guard at ``claim_pending_task`` ~:2960 —
             ``instance_id NOT IN (SELECT instance_id FROM task WHERE
             status='running')``). ``work_id`` carries the blocking
             RUNNING task's handle for a continue-in-place re-drive.
          3. ``completed_task`` — the instance's LATEST task is terminal
             COMPLETED with a ``completed_at`` stamp. The lane defers
             ROOTS (``parent_id IS NULL``) to ``mission_strand_healer``
             and finalizes non-roots to COMPLETED (the finalize-gap
             non-root disposition).

        ``cancel_requested`` is excluded on the task-based families
        (a deliberate stop is never re-driven). Read-only — no row
        mutation. Ordering: ``instance_id`` then family (deterministic).

        Args:
            boot_epoch: Naive-UTC process boot epoch. ``None`` returns
                empty (the lane short-circuits before calling this).

        Returns:
            List of mapping rows with keys: ``instance_id``, ``family``,
            ``parent_id``, ``agent_id``, ``agent_tag``, ``created_at``,
            ``metadata``, ``version``, ``event_data``, ``message_id``,
            ``work_id``.
        """
        if boot_epoch is None:
            return []
        statement = text(
            """
            SELECT
                i.instance_id AS instance_id,
                'deleted_trace' AS family,
                i.parent_id AS parent_id,
                i.agent_id AS agent_id,
                i.agent_tag AS agent_tag,
                i.created_at AS created_at,
                i.metadata AS metadata,
                i.version AS version,
                e.data AS event_data,
                e.message_id AS message_id,
                CAST(NULL AS TEXT) AS work_id
            FROM instances i
            LEFT JOIN event e
              ON e.id = (
                  SELECT e2.id FROM event e2
                  WHERE e2.instance_id = i.instance_id
                    AND e2.kind = 'message_received'
                  ORDER BY e2.created_at DESC, e2.id DESC LIMIT 1
              )
            WHERE i.status = 'running'
              AND (i.boot_re_drive_at IS NULL
                   OR i.boot_re_drive_at < :boot_epoch)
              AND NOT EXISTS (
                  SELECT 1 FROM message_queue mq
                  WHERE mq.instance_id = i.instance_id
              )
              AND NOT EXISTS (
                  SELECT 1 FROM task t
                  WHERE t.instance_id = i.instance_id
              )

            UNION ALL

            SELECT
                i.instance_id, 'blocked_claim', i.parent_id, i.agent_id,
                i.agent_tag, i.created_at, i.metadata, i.version,
                CAST(NULL AS TEXT), CAST(NULL AS TEXT),
                (SELECT tr.work_id FROM task tr
                 WHERE tr.instance_id = i.instance_id
                   AND tr.status = 'running' AND COALESCE(tr.cancel_requested, FALSE) = FALSE
                 ORDER BY tr.created_at ASC, tr.id ASC LIMIT 1) AS work_id
            FROM instances i
            WHERE i.status = 'running'
              AND (i.boot_re_drive_at IS NULL
                   OR i.boot_re_drive_at < :boot_epoch)
              AND EXISTS (
                  SELECT 1 FROM task tp
                  WHERE tp.instance_id = i.instance_id
                    AND tp.status = 'pending' AND COALESCE(tp.cancel_requested, FALSE) = FALSE
              )
              AND EXISTS (
                  SELECT 1 FROM task tr
                  WHERE tr.instance_id = i.instance_id
                    AND tr.status = 'running' AND COALESCE(tr.cancel_requested, FALSE) = FALSE
              )

            UNION ALL

            SELECT
                i.instance_id, 'completed_task', i.parent_id, i.agent_id,
                i.agent_tag, i.created_at, i.metadata, i.version,
                CAST(NULL AS TEXT), CAST(NULL AS TEXT), t.work_id
            FROM instances i
            JOIN task t
              ON t.id = (
                  SELECT t2.id FROM task t2
                  WHERE t2.instance_id = i.instance_id
                  ORDER BY t2.created_at DESC, t2.id DESC LIMIT 1
              )
            WHERE i.status = 'running'
              AND (i.boot_re_drive_at IS NULL
                   OR i.boot_re_drive_at < :boot_epoch)
              AND t.status = 'completed'
              AND t.completed_at IS NOT NULL
              -- N8 (review): a deliberate stop is never dispositioned —
              -- the completed_task family excludes cancel_requested just
              -- like the blocked_claim family does.
              AND COALESCE(t.cancel_requested, FALSE) = FALSE

            ORDER BY instance_id ASC, family ASC
            """
        ).bindparams(bindparam("boot_epoch", type_=DateTime))
        with self.engine.connect() as conn:
            rows = conn.execute(statement, {"boot_epoch": boot_epoch}).mappings().all()
        return [dict(row) for row in rows]

    def stamp_boot_re_drive(
        self, instance_id: str, boot_epoch: datetime,
        require_running: bool = True,
    ) -> bool:
        """CAS-stamp ``instances.boot_re_drive_at`` (mirrors mark_task_auto_continued).

        Single-statement atomic CAS:

            UPDATE instances SET boot_re_drive_at = :boot_epoch
            WHERE instance_id = :iid
              [AND status = 'running']
              AND (boot_re_drive_at IS NULL
                   OR boot_re_drive_at < :boot_epoch)

        ``require_running=True`` (default) is the resume/retire path guard
        (mirrors ``mark_task_auto_continued``'s status guard — avoids
        racing a concurrent worker-pool completion). Callers that have
        ALREADY flipped the row off 'running' (finalize, and the Tier-2
        retire whose terminate_instance ran first) pass
        ``require_running=False``.

        N3 (review) — CORRECTED rationale: exactly-once for the finalize
        disposition comes from the GUARDED TERMINALIZER STATUS FLIP
        (``finalize_boot_consistency_instance``), NOT from this epoch
        CAS. This CAS is the RE-SELECTION guard only: it keeps a
        dispositioned instance out of the next boot's candidate set
        (``boot_re_drive_at IS NULL OR < boot_epoch``). The retire path
        ALSO stamps ``require_running=False`` (N1): its
        ``terminate_instance`` has already flipped the row off 'running'
        by stamp time — the default True guard would decline a stamp
        whose disposition already happened (retire-done-but-never-stamped
        ⇒ re-selected every boot and counted refused).

        Returns ``True`` iff ``rowcount == 1``. Called ONLY AFTER the
        disposition succeeds (no marked-but-never-re-driven window).
        ``False`` is a benign idempotency outcome.
        """
        if boot_epoch is None:
            return False
        sql = (
            "UPDATE instances SET boot_re_drive_at = :boot_epoch "
            "WHERE instance_id = :iid "
        )
        if require_running:
            sql += "AND status = 'running' "
        sql += (
            "AND (boot_re_drive_at IS NULL "
            "     OR boot_re_drive_at < :boot_epoch)"
        )
        with self.engine.begin() as conn:
            result = conn.execute(
                text(sql).bindparams(bindparam("boot_epoch", type_=DateTime)),
                {"iid": instance_id, "boot_epoch": boot_epoch},
            )
            return result.rowcount == 1

    def remint_boot_consistency_work(
        self,
        instance_id: str,
        payload: dict[str, Any],
        work_id: str | None = None,
    ) -> str:
        """Re-mint Task + MessageQueue rows from a durable Event (Tier 1).

        ``payload`` is the parsed ``Event.data`` JSON (``content``,
        ``message_id``, ``role``, ``source``, ``created_at``). A surviving
        ``mission_commissions.work_id`` is reused when present; otherwise
        a fresh UUID4 work_id is minted. Returns the work_id used, for the
        lane's ``_schedule_explicit_handle_resume`` call.

        Both inserts ride ONE transaction (same shape as the normal
        enqueue at ``instance_messaging.py:2515`` / ``:2647``). Naive-UTC
        digits for the timestamp columns (DC-A).
        """
        from daemon.repositories.message_queue.models import (
            MessageQueue,
            MessageStatus,
            MessageType,
        )

        content = payload.get("content") or ""
        message_id = payload.get("message_id") or str(uuid.uuid4())
        source = payload.get("source")
        role = payload.get("role") or "user"
        msg_type = (
            MessageType.SYSTEM.value
            if role == "system"
            else MessageType.HUMAN.value
        )
        enqueued_at = _naive_utc_from_event_stamp(payload.get("created_at"))

        # Reuse a surviving commission's work_id when one exists. Fail-open
        # (the mission_commissions table is absent on some SQLite harnesses).
        if work_id is None:
            try:
                from daemon.repositories.mission_record.models import (
                    MissionCommission,
                )

                with SQLModelSession(self.engine) as s:
                    row = s.exec(
                        select(MissionCommission.work_id)
                        .where(
                            MissionCommission.worker_instance_id
                            == instance_id
                        )
                        .where(MissionCommission.work_id.isnot(None))
                        .order_by(MissionCommission.created_at.desc())
                        .limit(1)
                    ).first()
                    if row:
                        work_id = str(row)
            except Exception:  # noqa: BLE001 — fail-open to a fresh work_id
                work_id = None
        if work_id is None:
            work_id = str(uuid.uuid4())

        with SQLModelSession(self.engine) as s:
            s.add(
                MessageQueue(
                    message_id=message_id,
                    instance_id=instance_id,
                    content=content,
                    source=source,
                    type=msg_type,
                    status=MessageStatus.READY.value,
                    enqueued_at=enqueued_at,
                )
            )
            s.add(
                Task(
                    task_type=TaskType.PROCESS_MESSAGE.value,
                    instance_id=instance_id,
                    message_id=message_id,
                    status=TaskStatus.PENDING.value,
                    created_at=enqueued_at,
                    work_id=work_id,
                )
            )
            s.commit()
        return work_id

    def finalize_boot_consistency_instance(
        self, instance_id: str, expected_version: int | None
    ) -> bool:
        """Finalize-gap non-root: flip a RUNNING instance to COMPLETED.

        Guarded CAS on ``status='running'`` (+ ``version`` when supplied)
        so a concurrent terminalizer wins cleanly. Terminal-status writer
        used by the strand-healer precedent. Returns ``True`` iff one row
        flipped.
        """
        sql = (
            "UPDATE instances SET status = 'completed', "
            "updated_at = :updated_at, version = version + 1 "
            "WHERE instance_id = :iid AND status = 'running'"
        )
        params: dict[str, Any] = {
            "iid": instance_id,
            "updated_at": now_utc_naive().isoformat(),
        }
        if expected_version is not None:
            sql += " AND version = :expected_version"
            params["expected_version"] = expected_version
        with self.engine.begin() as conn:
            result = conn.execute(text(sql), params)
            return result.rowcount == 1

    def mark_task_auto_continued(
        self, task_id: int, boot_epoch: datetime
    ) -> bool:
        """Stamp ``auto_continued_at`` for a successfully resumed Task.

        Feature: auto-continue-running-after-restart. P1 / D2.

        Single-statement atomic CAS (the claim-guard convention — see
        ``claim_pending_task`` at
        ``daemon/repositories/task/repository.py:2230-2294``):

            UPDATE task
            SET auto_continued_at = :boot_epoch
            WHERE id = :task_id
              AND status = 'running'
              AND (auto_continued_at IS NULL
                   OR auto_continued_at < :boot_epoch)

        Returns ``True`` iff ``rowcount == 1`` (one row updated). Returns
        ``False`` when:

          * The Task no longer exists (id gone)
          * The Task's status changed between selection and stamp
            (e.g. the resume ran and the row is now COMPLETED via the
            standard worker-pool completion — caller treats as skip,
            never retry-stamps)
          * ``auto_continued_at`` was stamped with a newer boot epoch
            by a concurrent boot (the per-epoch re-arm: a second
            boot in the same epoch must not overwrite; a NEWER
            boot's stamp wins because ``< :boot_epoch`` is strict)

        The CAS is intentionally narrower than the selection predicate:
        the selection predicate may include ``process_report`` (D7
        sibling to ``process_message``); the stamp requires
        ``status='running'`` to avoid racing the worker-pool
        completion path. A stamp returning ``False`` is NEVER a
        failure — the caller logs INFO and moves on; the pass never
        re-stamps and never raises on ``False``.

        Args:
            task_id: Integer primary key of the Task to stamp.
            boot_epoch: Process-global boot epoch (naive-UTC digits).
                Same frame as the stored ``auto_continued_at``.

        Returns:
            ``True`` on stamp success; ``False`` otherwise.
        """
        if boot_epoch is None:
            # Defensive: never stamp with None (the column is naive-UTC;
            # None would either NULL the column or raise on PG). The
            # boot pass already SKIPs on boot_epoch=None, so this is
            # belt-and-suspenders.
            return False
        from sqlalchemy import text
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "UPDATE task "
                    "SET auto_continued_at = :boot_epoch "
                    "WHERE id = :task_id "
                    "  AND status = 'running' "
                    "  AND (auto_continued_at IS NULL "
                    "       OR auto_continued_at < :boot_epoch)"
                # Review finding #3 (forward-compat): type the bind
                # explicitly so SQLAlchemy uses the dialect's native
                # DateTime converter rather than the sqlite3 driver's
                # DEFAULT datetime adapter (deprecated since Python 3.12,
                # removal slated ~3.16 — would otherwise raise). The
                # typed bind also normalizes the stored digit format on
                # SQLite to SQLAlchemy's always-6-digit-micro shape,
                # matching the ORM selection predicate (~:965-966) so
                # lexicographic comparison stays consistent (the
                # ``< :boot_epoch`` re-arm arm still re-selects on newer
                # epochs). PG unaffected (native adapter binding). The
                # ``text`` import is left inline to mirror the prior
                # shape of this method.
                ).bindparams(bindparam("boot_epoch", type_=DateTime)),
                {"task_id": task_id, "boot_epoch": boot_epoch},
            )
            return result.rowcount == 1

    def clear_task_auto_continued(self, task_id: int) -> bool:
        """Clear the ``auto_continued_at`` marker for a terminalized Task.

        Feature: durability-f1-f2 / F-1 (plan §13b). The arm-3
        ``EXISTS instances`` co-condition on ``clear_all`` is
        bounded by instance lifetime (a terminal instance row
        un-preserves the row), but the marker LEAKED across
        boots when the instance itself remained non-terminal
        (WAITING_CHILDREN / revived / long-lived). This method
        closes the leak: at the terminalizer call site
        (``manager.py:11660-11721``, gate conjunct
        ``:11700-11702``), AFTER a successful ``complete_task``,
        the auto-continue marker is unconditionally cleared.

        Single-statement atomic UPDATE:

            UPDATE task
            SET auto_continued_at = NULL
            WHERE id = :task_id
              AND status = 'completed'

        The ``status='completed'`` guard makes the clear a
        no-op on still-running rows (the marker stays so the
        next wipe preserves the row when the instance is
        non-terminal — the intended behavior). The kill-switch
        ``ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE`` does NOT gate
        this clear: the wipe-side arm 3 is the operator's
        opt-out; the marker-clearing is the lifecycle bound
        (composition with the ``EXISTS instances`` co-condition
        per §13b). The D18 r3 / D29 RATIFIED call-site-gate
        pattern is followed: the gate is AT THE CALL SITE, and
        the shared ``complete_task`` SQL stays byte-identical.

        Args:
            task_id: Integer primary key of the Task to clear.

        Returns:
            ``True`` iff ``rowcount == 1`` (one row updated).
            ``False`` when the Task was not in ``status='completed'``
            (the guard no-ops).
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "UPDATE task "
                    "SET auto_continued_at = NULL "
                    "WHERE id = :task_id "
                    "  AND status = 'completed'"
                ),
                {"task_id": task_id},
            )
            return result.rowcount == 1

    def has_inflight_task(self, instance_id: str) -> bool:
        """Return True if any PENDING or RUNNING ``task`` row exists for ``instance_id``.

        Phase 1 (2026-06-24, report-lane decoupling). Used by
        ``daemon/api.py`` crash-recovery to decide whether to
        finalize a parent directly (no in-flight task will drive
        the natural path) or defer to the natural path (a report
        Task is still PENDING or RUNNING and will finalize the
        parent itself when it ends).

        Phase 2.5 (2026-06-27, D13 consumption-site rewrite). Also
        used by ``tools/job_queue.py:job_continue`` as the
        DB-level concurrency gate (replaces the pre-D13
        ``find_processing_message_jobs_by_instance`` check, which
        became a no-op after MESSAGE ``JobItem`` creation was
        eliminated in Phase 2).

        Sister query to :meth:`find_running_by_instance` —
        widened to include PENDING so a not-yet-claimed report
        Task is also treated as in-flight. One indexed EXISTS
        against ``ix_task_instance_id``.

        PAUSED is intentionally NOT included: paused tasks are not
        actively driving the graph — the per-instance guard should
        not block a ``job_continue`` call against a paused instance
        (the user has explicitly paused it and is now choosing to
        unpause via a separate flow). This is the inverse of
        :meth:`find_paused_or_cancellable_turn`, which DOES
        include PAUSED for the pause-cascade selector (Phase 3,
        Increment 4).

        Dual-driver SQL: pure SQLModel via ``session.scalar`` —
        the parameterized ``IN (:pending, :running)`` works on
        both SQLite and PostgreSQL (matches the pattern in
        ``has_pending_tasks_blocked_by_busy_instance`` /
        ``find_cancellable_tasks``).

        **Note — superseded for concurrency-gate callers.** This
        method remains the correct choice for the "is a Task
        *actively* driving ``graph.astream`` right now?" question
        (PENDING + RUNNING only, not PAUSED). For the broader
        "is this instance busy with any live work?" question
        used as the per-instance concurrency gate in
        ``claim_pending_task``, ``job_continue``, bus crash
        recovery, and the zombie reaper, use
        :meth:`has_instance_busy` (PENDING + RUNNING + PAUSED).
        Bug-1 fix (2026-08-12): the prior ``status='running'``
        per-instance guard inside ``claim_pending_task`` was the
        narrowest of all busy-check predicates and caused a
        concurrency leak — a PENDING or PAUSED task did not block
        a second task from being claimed for the same instance.
        ``has_instance_busy`` is the canonical replacement.

        Args:
            instance_id: The instance ID to check.

        Returns:
            True if any PENDING or RUNNING task exists for the
            instance; False otherwise (only terminal tasks, or
            none at all).
        """
        with self.engine.begin() as conn:
            stmt = text("""
                SELECT 1 FROM task
                WHERE instance_id = :instance_id
                AND status IN (:status_pending, :status_running)
                LIMIT 1
            """)
            row = conn.execute(stmt, {
                "instance_id": instance_id,
                "status_pending": TaskStatus.PENDING.value,
                "status_running": TaskStatus.RUNNING.value,
            }).fetchone()
            return row is not None

    def has_instance_busy(self, instance_id: str) -> bool:
        """Return True if any PENDING, RUNNING, or PAUSED ``task`` row exists for ``instance_id``.

        This is the **ONE canonical "is this instance busy?"** check
        for the dispatch / concurrency-gate surface. The status set
        (PENDING + RUNNING + PAUSED) is the full live-Task predicate
        the zombie-scan, defer gate, and background gate all use —
        any task in any of these three states means the instance has
        live work that must be respected before another dispatch is
        allowed to claim a task for the same instance.

        Bug-1 fix (2026-08-12, concurrency-gate review). The prior
        per-instance guard inside ``claim_pending_task`` was the
        narrowest of seven busy-check predicates
        (``status='running'`` only) and caused a concurrency leak: a
        PENDING or PAUSED task did not block a second task from
        being claimed for the same instance, allowing two
        ``graph.astream`` turns to race on the same
        ``langgraph`` ``thread_id`` and shadow channel writes in the
        Postgres checkpointer. ``has_instance_busy`` widens the
        status set to the canonical live-Task set so every gate
        caller agrees on what "busy" means.

        Used at the Python-level concurrency-gate surface by:

        * ``daemon/tools/job_queue.py:job_continue`` — the
          "should I block the follow-up enqueue?" check. A PAUSED
          task means the instance IS busy (it has live work, the
          user has explicitly paused and must unpause first).
        * ``daemon/api.py`` bus crash recovery — the "will a
          report Task drive the natural finalize path?" check.
          A PAUSED task will resume and complete, so it still
          counts as "will drive" — defer rather than finalize.
        * ``daemon/services/job_queue_service.py:_has_live_work``
          — the Bucket-5 zombie reaper's TOCTOU re-check. Replaces
          the prior 2-probe approximation (``has_inflight_task``
          + ``get_by_instance`` loop checking PAUSED) with a
          single canonical query — closing the TOCTOU gap the
          2-probe pattern had.
        * ``daemon/services/instance_lifecycle.py`` pause/quiesce
          helpers and ``daemon/api.py`` resume handlers — the
          "is it safe to pause / unpause this instance?" check.
          A PENDING Task is live work; ``has_instance_busy``
          blocks a quiescent pause from racing an in-flight
          dispatch (matches the existing
          ``claim_pending_task`` ``status_paused`` /
          ``status_terminated`` instance-status filter).

        **Not used inside the ``claim_pending_task`` per-instance
        guard SQL.** The atomic ``UPDATE...RETURNING`` inside
        :meth:`claim_pending_task` keeps its narrow
        ``status='running'`` S3 invariant — only an already-RUNNING
        Task blocks a fresh claim, and the guard is evaluated as
        part of the same atomic statement as the claim itself
        (one SQL statement, no Python pre-check race). The
        broader PENDING/PAUSED predicate (``has_instance_busy``)
        is applied at the Python call sites above where the
        guard does not need to share an atomic statement with the
        claim. Mixing the two would widen the claim guard past
        the S3 invariant and reopen the concurrency leak.

        Status set rationale (mirrors the existing patterns):

        * **PENDING** — a not-yet-claimed task is live work the
          worker pool will pick up.
        * **RUNNING** — actively driving ``graph.astream``.
        * **PAUSED** — explicitly quiesced by the user, but the
          instance still holds the per-instance serialization
          slot. The pause gate (the ``status_paused`` /
          ``status_terminated`` instance-status filter in
          ``claim_pending_task``) keeps new claims off a paused
          instance, but ``has_instance_busy`` is the
          in-instance check — a paused instance may still be
          queried from non-claim paths (bus recovery, zombie
          reaper) and PAUSED Tasks must count as live work.

        Contrast with :meth:`has_inflight_task`, which checks
        PENDING + RUNNING only. The two have different semantics
        and are not interchangeable:

        * ``has_inflight_task`` answers "is a Task *actively*
          driving ``graph.astream`` right now?" — used by code
          paths that specifically need the PENDING+RUNNING
          subset (e.g. error-path comments that mention "the
          task in flight" must not flip meaning when PAUSED is
          added elsewhere).
        * ``has_instance_busy`` answers "is this instance busy
          with any live work?" — used by the concurrency-gate
          surface (``claim_pending_task``, ``job_continue``,
          bus crash recovery, zombie reaper).

        Dual-driver SQL: pure ``text()`` via
        ``self.engine.begin()`` + ``conn.execute(text(...))`` —
        the parameterized ``IN (:pending, :running, :paused)``
        works on both SQLite and PostgreSQL (matches the
        pattern in the existing ``status IN (:pending,
        :running, :paused)`` defer/background gates in
        ``claim_pending_task`` lines 992 and 1034).

        Args:
            instance_id: The instance ID to check.

        Returns:
            True if any PENDING, RUNNING, or PAUSED task exists
            for the instance; False otherwise (only terminal
            tasks — COMPLETED, CANCELLED, FAILED — or no tasks
            at all).
        """
        with self.engine.begin() as conn:
            stmt = text("""
                SELECT 1 FROM task
                WHERE instance_id = :instance_id
                AND status IN (:status_pending, :status_running, :status_paused)
                LIMIT 1
            """)
            row = conn.execute(stmt, {
                "instance_id": instance_id,
                "status_pending": TaskStatus.PENDING.value,
                "status_running": TaskStatus.RUNNING.value,
                "status_paused": TaskStatus.PAUSED.value,
            }).fetchone()
            return row is not None

    def count_live_tasks_in_instances(self, instance_ids: list[str]) -> int:
        """Count PENDING/RUNNING ``task`` rows across a SET of instances.

        f1-misfire batch (incident 2026-08-31, JobItem 69a34b35):
        the Pattern-f1 subtree-alive guard's leg 1. ``has_instance_busy``
        answers the question for ONE instance; the guard must
        aggregate the whole permanent lineage (root + descendants via
        ``get_tree_ids_permanent``) because the misfire class is
        exactly "the JobItem's own instance row looks quiet while a
        descendant's Task is mid-flight".

        Status set is PENDING + RUNNING (the f1 guard's "live work"
        predicate — PAUSED Tasks are handled by the dedicated
        ``orphan_active_skipped_paused`` sub-shape one status at a
        time via ``get_by_work_id``; a PAUSED Task on a DIFFERENT
        tree member does not block the zombie cleanup of an
        unrelated JobItem).

        Args:
            instance_ids: Instance IDs to scan (the lineage tree).

        Returns:
            Number of PENDING/RUNNING tasks across the set (0 when
            the set is empty).
        """
        if not instance_ids:
            return 0
        with SQLModelSession(self.engine) as db_session:
            stmt = select(func.count()).select_from(Task).where(
                Task.instance_id.in_(instance_ids),
                Task.status.in_([
                    TaskStatus.PENDING.value,
                    TaskStatus.RUNNING.value,
                ]),
            )
            return db_session.exec(stmt).one()

    def find_work_ids_on_active_jobs_with_alive_instances(
        self,
    ) -> list[str]:
        """Work_ids whose Task rows sit on ACTIVE JobItems with alive instances.

        Restart-wipe coherence probe (f1-misfire batch, Point 5).
        ``discard_on_startup`` wipes backlog task rows; a wiped PENDING
        task whose JobItem is still ``admission_state='active'`` and
        whose instance is alive leaves that JobItem with nothing to
        drive it — exactly the 802095d8 / f1-misfire surface. Callers
        run this BEFORE the wipe and log a joined WARNING naming the
        job ids (``task.work_id == job_queue_items.job_id`` is the
        linkage key, so each work_id IS the affected job id).

        "Alive instance" = instance row exists with a non-terminal
        status (terminal set: completed / error / terminated / failed).
        NULL ``work_id`` tasks are skipped (no linkage to correlate).

        Returns:
            Deduplicated list of work_ids (== job ids) whose wipe
            would strand an ACTIVE JobItem on an alive instance.
        """
        terminal = [
            InstanceStatus.COMPLETED.value,
            InstanceStatus.ERROR.value,
            InstanceStatus.TERMINATED.value,
            InstanceStatus.FAILED.value,
        ]
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task.work_id)
                .join(
                    JobItem,
                    JobItem.job_id == Task.work_id,
                )
                .join(
                    Instance,
                    Instance.instance_id == JobItem.instance_id,
                )
                .where(
                    Task.work_id.isnot(None),
                    JobItem.admission_state
                    == AdmissionState.ACTIVE.value,
                    Instance.status.notin_(terminal),
                    # The wipe this probe warns about is
                    # ``clear_all(preserve_in_flight=True)`` — it
                    # PRESERVES RUNNING/PAUSED rows. Filter them
                    # out here too so the joined WARNING names
                    # only rows actually being deleted (otherwise
                    # preserved in-flight work is over-reported
                    # as "will be stranded").
                    Task.status.notin_([
                        TaskStatus.RUNNING.value,
                        TaskStatus.PAUSED.value,
                    ]),
                )
                .distinct()
            )
            return list(db_session.exec(stmt).all())

    def find_completed_tasks_on_active_jobs(self) -> list[str]:
        """Work_ids whose COMPLETED Task rows anchor ACTIVE JobItems.

        FP1 observability probe (2026-10-03,
        report-delivery-bug-family): a Task row in terminal state
        (``completed``) paired with a JobItem in non-terminal
        admission state (``active`` or ``queued``) is a data
        integrity issue — the Task is finished, the JobItem is
        not, and the system is mid-mission. The new
        ``clear_all(preserve_in_flight=True)`` predicate (FP1)
        PRESERVES these rows by virtue of the ``EXISTS ... non-
        terminal JobItem`` clause, so the wipe itself is safe —
        but the condition itself is a smell the operator needs
        to see. The boot-wipe logs a joined WARNING naming the
        affected work_ids so the integrity issue is observable
        even though the wipe does not strand the JobItem.

        Returns:
            Deduplicated list of work_ids (== job ids) whose
            COMPLETED Task row anchors a non-terminal JobItem.
            Sorted for stable WARN output.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task.work_id)
                .join(
                    JobItem,
                    JobItem.job_id == Task.work_id,
                )
                .where(
                    Task.work_id.isnot(None),
                    Task.status == TaskStatus.COMPLETED.value,
                    JobItem.admission_state.in_(
                        list(ACTIVE_ADMISSION_STATES)
                    ),
                    JobItem.deleted_at.is_(None),
                )
                .distinct()
                .order_by(Task.work_id)
            )
            return [str(w) for w in db_session.exec(stmt).all() if w]

    def list_running_tasks(self) -> list[Task]:
        """Return every RUNNING ``task`` row.

        Used by the periodic drift reconciler (F5/F10, Phase 3 of
        defer-seam bugfix) to find RUNNING tasks whose backing JobItem
        already terminated (F10 zombie) or whose heartbeat is NULL (P1
        pattern deadlock candidate). Unlike ``find_stale_running_tasks``,
        this query is NOT filtered by a heartbeat age threshold — the
        reconciler needs the full set so it can apply its own age
        predicates (``min_pending_age_seconds`` etc.) per case.

        Ordered by ``created_at`` ascending so the oldest RUNNING
        tasks are reconciled first — they are most likely to be the
        drift victims.

        Returns:
            List of RUNNING ``Task`` rows.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.status == TaskStatus.RUNNING.value)
                .order_by(col(Task.created_at).asc())
            )
            return list(db_session.exec(stmt))

    def list_pending_tasks_older_than(
        self, age_seconds: int, exclude_task_types: list[str] | None = None, *, limit: int | None = None
    ) -> list[Task]:
        """Return PENDING ``task`` rows whose ``created_at`` is older than
        ``age_seconds`` ago AND whose ``last_heartbeat_at`` IS NULL.

        Used by the periodic drift reconciler (F5, P1-pattern deadlock
        detection) to find tasks that have been PENDING without a
        heartbeat for a long time — the canonical signature of a
        task that was never claimed by a worker (P1 self-deadlock).
        The NULL-heartbeat filter ensures freshly-enqueued tasks that
        haven't been picked up yet are NOT considered drift
        (heartbeat for PENDING tasks is NULL by design — only RUNNING
        tasks heart-beat; a PENDING+NULL-heartbeat is only stale if
        it's been waiting longer than the threshold).

        Mid-flight QA channel (leader decision 3, 2026-09-21): the
        wedge-guard ``heartbeat_emit_stuck`` rows sit PENDING >300s
        with a NULL heartbeat BY DESIGN (future-dated one-shots) —
        without exclusion they would trigger a Pattern (a) WARNING
        on every 300s drift-reconciler cycle. Safe but noisy; the
        caller excludes the type (registered in the reconciler's
        type table via ``exclude_task_types``).

        Args:
            age_seconds: Minimum age in seconds for a task to be
                considered drift-eligible.
            exclude_task_types: Task types to exclude from the drift
                scan (default: the wedge-guard heartbeat type only).
            limit: Optional keyword-only cap on the number of rows
                returned (oldest-first). ``None`` (default) returns
                the full set — preserves the reconciler's need for
                the complete candidate set. Used by the eligible-
                PENDING sweep to bound its scan to claim capacity.

        Returns:
            List of PENDING ``Task`` rows older than ``age_seconds``
            with a NULL ``last_heartbeat_at``, minus excluded types.
        """
        if exclude_task_types is None:
            exclude_task_types = [TaskType.HEARTBEAT_EMIT_STUCK.value]
        # Naive-UTC frame (DC-A fix) — created_at stores naive-UTC
        # digits; comparing against an aware threshold makes PG cast
        # the column through the session TimeZone (+07).
        threshold = now_utc_naive() - timedelta(seconds=age_seconds)
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.status == TaskStatus.PENDING.value)
                .where(Task.last_heartbeat_at.is_(None))
                .where(Task.created_at < threshold)
            )
            if exclude_task_types:
                stmt = stmt.where(
                    col(Task.task_type).notin_(exclude_task_types)
                )
            stmt = stmt.order_by(col(Task.created_at).asc())
            if limit is not None:
                stmt = stmt.limit(limit)
            return list(db_session.exec(stmt))

    def list_live_delivery_tasks_for_instance(
        self, instance_id: str
    ) -> list[Task]:
        """Return every live Task row for ``instance_id`` — ANY kind.

        liveness-instrument-truth lane — P1-4: RESTORED 2026-11-28 from
        93da27b29 (removed by 5f28bd29b — "surface-first doctrine (retire
        proven-dead by default)").

        Wedge-fix backstop helper (waiting_children_watchdog): the GENERIC
        "can anything still deliver to this instance?" probe. Duck-typed by
        the watchdog's Leg 1, so its absence was indistinguishable from
        "no live delivery task" — anomaly a370b036's class (four false wedge
        notices on root 77ddcb9f, 2026-11-21→22).

        "Live" = ``status IN ('pending', 'running')`` — the SAME vocabulary
        as the carrier helper (PAUSED is NOT live: a paused task row cannot
        deliver on its own). Unlike
        :meth:`list_live_process_report_carriers_for_instance`, ANY task_type
        counts here — a live process_message row can deliver too.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.status.in_([
                    TaskStatus.PENDING.value,
                    TaskStatus.RUNNING.value,
                ]))
                .order_by(col(Task.created_at).desc())
            )
            return list(db_session.exec(stmt))

    def list_live_process_report_carriers_for_instance(
        self, instance_id: str
    ) -> list[Task]:
        """Return every live PROCESS_REPORT Task for ``instance_id``.

        Wedge-fix backstop helper (waiting_children_watchdog): used
        to detect the wedge signature — a ``WAITING_CHILDREN``
        parent with zero non-terminal children AND zero live
        carrier. Returns the live set so callers can both count and
        inspect (e.g. distinguish PENDING-with-NULL-heartbeat from
        RUNNING-with-heartbeat). Cheap read — single indexed
        lookup on ``instance_id``.

        "Live" = ``status IN ('pending', 'running')``. Terminal
        statuses (COMPLETED / CANCELLED / FAILED) are excluded —
        those are the wedge case (carrier was killed but the parent
        is still parked).

        Args:
            instance_id: The parent instance ID whose live carriers
                we are enumerating.

        Returns:
            List of live PROCESS_REPORT Task rows (possibly empty).
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(Task)
                .where(Task.instance_id == instance_id)
                .where(
                    Task.task_type == TaskType.PROCESS_REPORT.value
                )
                .where(
                    Task.status.in_([
                        TaskStatus.PENDING.value,
                        TaskStatus.RUNNING.value,
                    ])
                )
                .order_by(col(Task.created_at).desc())
            )
            return list(db_session.exec(stmt))

    def child_has_recent_heartbeat(
        self,
        instance_id: str,
        threshold_seconds: int,
    ) -> bool:
        """Return True iff any ``task`` row for ``instance_id`` carries a
        ``last_heartbeat_at`` fresher than ``threshold_seconds`` ago.

        True liveness evidence predicate (W-B fix, 2026-09-11, on
        ``feature/fix-wc-wake-resilience``). Backs the watchdog's B3
        escalation / release liveness gate — see
        ``daemon/services/waiting_children_watchdog.py::_has_recent_heartbeat``
        for the calling predicate and the rationale.

        Why this predicate (not ``instances.last_activity_at``): only
        ``task.last_heartbeat_at`` is refreshed by the worker's
        heartbeat thread during a running turn. ``instances.last_activity_at``
        is touched by a subset of lifecycle writers (terminal
        transitions, instance.status flips) and is NOT updated by
        in-flight tool calls, LLM turns, or background subprocess
        activity. A genuinely-working-but-DB-silent child turn can
        therefore have a very stale ``last_activity_at`` while its
        task row carries a freshly-beating heartbeat. Using the
        heartbeat closes that gap.

        Predicate:
            ``EXISTS (SELECT 1 FROM task
              WHERE task.instance_id = :instance_id
                AND task.last_heartbeat_at IS NOT NULL
                AND task.last_heartbeat_at > :threshold)``

        Index: ``Task.last_heartbeat_at`` is indexed (see
        :class:`daemon.repositories.task.models.Task` — ``index=True``
        on the column). For the typical hot path (one watchdog pair
        per tick) the query plan is a single index probe with a
        covering predicate on ``instance_id`` (also indexed). Both
        SQLite and PG serialize the comparison the same way; the
        bound parameter is a Python ``datetime`` and SQLAlchemy
        renders it as a ``?`` placeholder on SQLite and a ``$1``
        psycopg bind on PG.

        Args:
            instance_id: The child's instance ID. Typically the
                ``child_id`` argument in a watchdog (parent, child)
                pair — the child whose terminal commit the watchdog
                is waiting on.
            threshold_seconds: Maximum age (in seconds) of the most
                recent heartbeat that still counts as "live". A
                child whose newest heartbeat is older than this is
                considered silent. Typical value: the watchdog's
                ``hang_threshold_seconds`` (default 3600s).

        Returns:
            True iff at least one task row for ``instance_id`` has a
            ``last_heartbeat_at`` newer than ``threshold_seconds``
            ago. False when:
              * no task rows exist for ``instance_id``,
              * every task row has ``last_heartbeat_at IS NULL``,
              * or the most-recent ``last_heartbeat_at`` is older
                than the threshold.

        Notes:
            * No task statuses are filtered — even COMPLETED / FAILED
              task rows count, because the worker's heartbeat thread
              updates ``last_heartbeat_at`` during the run, then the
              task is finalized. A COMPLETED task with a fresh
              heartbeat still indicates "the worker was alive within
              the window" — exactly the signal the watchdog wants.
            * Heartbeat age is computed in Python via
              ``datetime.now(timezone.utc) - timedelta(...)`` and
              bound as a parameter, NOT via SQL ``now()`` — keeps the
              SQL dialect-portable (SQLite's ``julianday`` quirks
              are not in play here) and matches the
              ``list_pending_tasks_older_than`` precedent (W-B shares
              the same per-instance predicate shape).
        """
        if threshold_seconds < 0:
            raise ValueError(
                f"threshold_seconds must be >= 0; got "
                f"{threshold_seconds!r}"
            )
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # last_heartbeat_at digits.
        threshold = (
            now_utc_naive()
            - timedelta(seconds=threshold_seconds)
        )
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(func.count())
                .select_from(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.last_heartbeat_at.isnot(None))
                .where(Task.last_heartbeat_at > threshold)
            )
            count = db_session.exec(stmt).one()
            return int(count or 0) > 0

    def child_has_recent_live_heartbeat(
        self,
        instance_id: str,
        threshold_seconds: int,
    ) -> bool:
        """Like child_has_recent_heartbeat, but only LIVE task rows count.

        liveness-instrument-truth lane — P1-5: ADDITIVE 2026-11-28. The
        sibling helper has NO status filter, so a COMPLETED/FAILED row's
        last_heartbeat_at satisfies it — a dead child reads as "recently
        alive" and suppresses the watchdog's hang notice. This helper adds
        ``Task.status IN ('pending','running')`` to the predicate, nothing
        else. The sibling is left byte-identical: a different population of
        callers depends on its current semantics.
        """
        if threshold_seconds < 0:
            raise ValueError(
                f"threshold_seconds must be >= 0; got "
                f"{threshold_seconds!r}"
            )
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # last_heartbeat_at digits; bound as a parameter (NOT SQL now())
        # so the SQL stays dialect-portable, exactly as in the sibling.
        threshold = (
            now_utc_naive()
            - timedelta(seconds=threshold_seconds)
        )
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(func.count())
                .select_from(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.status.in_([
                    TaskStatus.PENDING.value,
                    TaskStatus.RUNNING.value,
                ]))
                .where(Task.last_heartbeat_at.isnot(None))
                .where(Task.last_heartbeat_at > threshold)
            )
            count = db_session.exec(stmt).one()
            return int(count or 0) > 0

    def freshest_witness_at(
        self, instance_id: str
    ) -> datetime | None:
        """The freshest WITNESS row for ``instance_id`` — or None.

        liveness-instrument-truth lane — P1-6: witness primitive
        (POK idle-gate-01-witness-recency-anchor). Witness columns are:
          task.created_at, task.started_at, task.last_heartbeat_at,
          message_queue.enqueued_at
        NEVER ``instances.last_activity_at`` — that column is stamped only
        at enqueue and at turn end, so it freezes while an instance works.

        ``None`` means "there is NO witness row at all" ⇒ UNKNOWN, never
        "stale". The MAX is computed in Python over the fetched values
        (portable across SQLite and PostgreSQL), in the naive-UTC frame
        consistent with the sibling readers. The raw datetime (not a
        string) is returned so the classifier can use it as its I4(a)
        recency anchor.
        """
        with SQLModelSession(self.engine) as db_session:
            task_witnesses = db_session.exec(
                select(
                    Task.created_at,
                    Task.started_at,
                    Task.last_heartbeat_at,
                ).where(Task.instance_id == instance_id)
            ).all()
            queue_witnesses = db_session.exec(
                select(MessageQueue.enqueued_at).where(
                    MessageQueue.instance_id == instance_id
                )
            ).all()

        candidates: list[datetime] = []
        for created_at, started_at, last_heartbeat_at in task_witnesses:
            for value in (created_at, started_at, last_heartbeat_at):
                if value is not None:
                    candidates.append(value)
        for enqueued_at in queue_witnesses:
            if enqueued_at is not None:
                candidates.append(enqueued_at)
        return max(candidates) if candidates else None

    def freshest_witness_at_batch(
        self, instance_ids: Sequence[str]
    ) -> dict[str, datetime | None]:
        """The fleet form of :meth:`freshest_witness_at`.

        liveness-instrument-truth lane — P1-6: a key is returned for EVERY
        requested id; a missing key ⇒ None ⇒ UNKNOWN.
        """
        return {
            instance_id: self.freshest_witness_at(instance_id)
            for instance_id in instance_ids
        }

    def reconcile_turn_mirror(
        self,
        work_id: str,
        connection: Any | None = None,
        *,
        # liveness-instrument-truth lane — P1-7: optional keyword-only drift feed
        drift_sink: Callable[[dict], None] | None = None,
    ) -> dict[str, Any]:
        """Reconcile one Task's cross-system turn mirrors atomically.

        The Task row is authoritative.  Its status and secondary link keys are
        read once, and every mutation is guarded by that snapshot so a racing
        lifecycle transition turns the reconciliation writes into no-ops.
        When ``connection`` is supplied, reconciliation joins the caller's
        transaction instead of opening a nested transaction.

        liveness-instrument-truth lane — P1-7: ``drift_sink`` is an OPTIONAL
        keyword-only, read-side feed (default ``None`` ⇒ existing callers
        unaffected). A raising sink is logged and swallowed — the reconciler
        never fails because of the feed channel, and NEVER writes
        ``instances.status``.
        """
        terminal_statuses = (
            TaskStatus.COMPLETED.value,
            TaskStatus.CANCELLED.value,
            TaskStatus.FAILED.value,
        )
        inflight_statuses = (
            TaskStatus.PENDING.value,
            TaskStatus.RUNNING.value,
            TaskStatus.PAUSED.value,
        )
        updated_counts: dict[str, int] = {}
        drift_flags: dict[str, Any] = {}
        # liveness-instrument-truth lane — P1-7: additive truth surface.
        # ``drift_flags`` and its two-key shape stay untouched; the new
        # dict holds the SAME record objects handed to the sink.
        turn_mirror_drift: dict[str, Any] = {}
        pending_drift_records: list[dict[str, Any]] = []

        transaction = (
            nullcontext(connection) if connection is not None else self.engine.begin()
        )
        with transaction as conn:
            task_sql = """
                SELECT id, status, message_id, instance_id
                FROM task
                WHERE work_id = :work_id
            """
            if self.engine.dialect.name == "postgresql":
                task_sql += " FOR UPDATE"
            snapshot = conn.execute(text(task_sql), {"work_id": work_id}).mappings().first()

            found = snapshot is not None
            snapshot_status = snapshot["status"] if snapshot else None
            result = {
                "work_id": work_id,
                "found": found,
                "snapshot_status": snapshot_status,
                "updated_counts": updated_counts,
                "drift_flags": drift_flags,
                # liveness-instrument-truth lane — P1-7: strict superset.
                "turn_mirror_drift": turn_mirror_drift,
                "turn_mirror_drift_count": self._turn_mirror_drift_count,
            }

            terminal = not found or snapshot_status in terminal_statuses
            if found and snapshot_status not in terminal_statuses + inflight_statuses:
                raise ValueError(
                    f"Unknown Task status for turn mirror reconciliation: {snapshot_status}"
                )
            terminal_reason = snapshot_status if found else "orphaned_no_task"
            # FP2 (2026-10-03, report-delivery-bug-family) — when
            # ``found=False`` the Task row is GONE; the JobItem is the
            # only remaining source of authority. The
            # ``NOT EXISTS (instances i WHERE i.instance_id =
            # :task_instance_id ...)`` liveness guard was VACUOUSLY TRUE
            # for the ``task_instance_id IS NULL`` case (no row can
            # match NULL on equality), so a finalized JobItem
            # (``terminal_reason='completed'``) was silently overwritten
            # with ``orphaned_no_task`` by the post-finalize reconciler
            # pass — the occurrence-#5 root cause
            # (job ``fb0cf25c``).
            #
            # The corrected liveness consults the JobItem's own
            # ``instance_id`` (the job that owns the Task) when the
            # Task-side ``instance_id`` is NULL. A live JobItem-side
            # instance (RUNNING / WAITING_CHILDREN / PAUSED) holds the
            # mission — the orphan stamp MUST be deferred until the
            # instance reaches a terminal state, NOT the first
            # ``Task.missing`` instant. This single lookup closes both
            # occurrence #5 (finalize→reconcile overwrite) and the
            # c264aa8a R3 force-finalize arm (active JobItem + zero
            # Task rows + mission live).
            job_instance_id_row = conn.execute(
                text("""
                    SELECT instance_id FROM job_queue_items
                    WHERE job_id = :work_id
                    LIMIT 1
                """),
                {"work_id": work_id},
            ).first()
            job_instance_id = (
                job_instance_id_row[0] if job_instance_id_row else None
            )
            params = {
                "work_id": work_id,
                "task_exists": found,
                "snapshot_status": snapshot_status,
                "task_status": snapshot_status,
                "terminal": terminal,
                "terminal_reason": terminal_reason,
                "task_id": snapshot["id"] if snapshot else None,
                "task_message_id": snapshot["message_id"] if snapshot else None,
                "task_instance_id": snapshot["instance_id"] if snapshot else None,
                # FP2 — JobItem-side instance linkage for the liveness
                # guard fallback. ``job_instance_id`` is fetched above
                # in the same transaction; NULL when the JobItem has
                # never started (no instance linkage yet). The
                # liveness guard below OR's both linkages so the
                # vacuous-true bug at occurrence #5 cannot recur.
                "job_instance_id": job_instance_id,
                "status_pending": TaskStatus.PENDING.value,
                "status_running": TaskStatus.RUNNING.value,
                "status_paused": TaskStatus.PAUSED.value,
                "status_waiting_children": InstanceStatus.WAITING_CHILDREN.value,
                # Paused-race guard (Inc 2026-08-24 "resume stamps live
                # Job cancelled"): during ``resume_processing_job``,
                # ``cancel_task`` on the superseded task fires this
                # reconciliation post-commit while the parent instance is
                # still ``paused`` (or already flipped back to ``running``
                # before the replacement task is scheduled via the outbox).
                # Alive-but-transitioning instance statuses suppress the
                # terminal job write exactly like ``waiting_children``
                # (D13); only terminal instance statuses let it through.
                # Bound from ``InstanceStatus`` — these compare against
                # ``instances.status``, unlike the ``TaskStatus``-sourced
                # ``status_running``/``status_paused`` above which guard
                # task-liveness predicates.
                "instance_status_paused": InstanceStatus.PAUSED.value,
                "instance_status_running": InstanceStatus.RUNNING.value,
                # Timestamp binds (tz fix, feature/fix-job-queue-timestamps-tz):
                # SQL CURRENT_TIMESTAMP renders in the PostgreSQL session
                # TimeZone (+07 in production) — these bound params replace
                # it so stored values follow the UTC standard (TEXT columns
                # get aware ISO, the naive message_queue.completed_at column
                # gets naive-UTC digits).
                "now_failed_at_iso": now_utc_iso(),
                "now_completed_at_naive": now_utc_naive(),
                "now_delivered_at_iso": now_utc_iso(),
            }
            snapshot_guard = """
                (:task_exists = false OR EXISTS (
                    SELECT 1 FROM task
                    WHERE work_id = :work_id AND status = :snapshot_status
                ))
            """

            updated_counts["job_queue_items"] = conn.execute(
                text(f"""
                    UPDATE job_queue_items
                    SET -- FP2 (2026-10-03, report-delivery-bug-family):
                        -- (a) non-destructive terminal_reason write —
                        -- only stamp when the current terminal_reason
                        -- IS NULL, so a finalize-then-reconcile race
                        -- (occurrence #5) cannot overwrite
                        -- 'completed' / 'failed' / 'cancelled' with
                        -- 'orphaned_no_task';
                        -- (b) version bump on terminal writes — the
                        -- previous text said "on every write" but the
                        -- M1a narrow (see the WHERE below) restricts
                        -- the UPDATE to non-settled rows under
                        -- terminal intent, so a no-op pass (no
                        -- terminal intent, or the row already
                        -- admission_state='done' with a non-null
                        -- terminal_reason) does NOT bump the
                        -- version. The occ5 pin still holds: the
                        -- CASE branches resolve to the row's current
                        -- value when the narrow excludes the row, so
                        -- an existing 'completed' terminal_reason
                        -- cannot be silently overwritten by a later
                        -- 'orphaned_no_task' stamp;
                        -- (c) the ``_live_instance_or_job_instance``
                        -- CTEs below close the vacuous-true bug
                        -- (task_instance_id NULL) by falling back to
                        -- the JobItem's own ``instance_id`` linkage.
                        admission_state = CASE
                            WHEN :terminal AND NOT EXISTS (
                                {_LIVE_INSTANCE_NOT_EXISTS_GUARD}
                            ) THEN 'done'
                            ELSE admission_state
                        END,
                        terminal_reason = CASE
                            WHEN :terminal AND terminal_reason IS NULL
                                 AND NOT EXISTS (
                                {_LIVE_INSTANCE_NOT_EXISTS_GUARD}
                            ) THEN :terminal_reason
                            ELSE terminal_reason
                        END,
                        failed_at = CASE
                            WHEN :task_status IN ('failed', 'cancelled')
                                 AND terminal_reason IS NULL
                                 AND NOT EXISTS (
                                {_LIVE_INSTANCE_NOT_EXISTS_GUARD}
                            ) THEN COALESCE(failed_at, :now_failed_at_iso)
                            ELSE failed_at
                        END,
                        version = version + 1
                    -- M1a (2026-10-03, report-delivery-bug-family):
                    -- narrow the WHERE so no-op passes (terminal
                    -- intent False, or row already fully-settled to
                    -- our intent) do NOT bump the version. The
                    -- CASE statements in the SET clause resolve to
                    -- the row's current value when (a) the terminal
                    -- bind is false (no terminal intent), or (b) the
                    -- row is already admission_state='done' with a
                    -- non-null terminal_reason (the CASE writes are
                    -- guarded on terminal_reason IS NULL / no-live-
                    -- instance so they wouldn't change anything
                    -- anyway). The pre-narrow UPDATE bumped version
                    -- on every pass — a 100% no-op cost on the
                    -- reconcile hot path. The narrow preserves the
                    -- occ5 pin: a 'completed' terminal_reason
                    -- already on the row still wins because the
                    -- terminal-true arm is the only one that
                    -- actually writes, and a row already 'done' is
                    -- excluded by the second conjunct.
                    WHERE job_id = :work_id
                      AND {snapshot_guard}
                      AND :terminal = true
                      AND (
                          admission_state != 'done'
                          OR terminal_reason IS NULL
                      )
                """),
                params,
            ).rowcount

            updated_counts["job_locks"] = conn.execute(
                text(f"""
                    DELETE FROM job_locks
                    WHERE job_id = :work_id
                      AND :terminal
                      AND {snapshot_guard}
                      AND NOT EXISTS (
                          {_LIVE_INSTANCE_NOT_EXISTS_GUARD}
                      )
                """),
                params,
            ).rowcount

            # W3 (2026-08-12, concurrency-gate review): the cleanup
            # in ``_schedule_explicit_handle_resume`` first calls
            # ``complete(msg.message_id)`` (sets
            # ``message_queue.status='completed'``) and only THEN
            # ``cancel_task``, which triggers
            # ``reconcile_turn_mirror``. Without the
            # ``status != 'completed'`` guard below, the
            # reconciler's CASE statement (CANCELLED → 'failed')
            # would silently overwrite the 'completed' status that
            # was just set explicitly upstream. The guard is
            # technically redundant with ``status IN ('pending',
            # 'ready', 'processing', 'retrying')`` (which already
            # excludes 'completed') but is kept as an explicit
            # protection so future changes to the IN-list cannot
            # regress this race.
            #
            # FP3 (2026-10-03, report-delivery-bug-family) — the
            # previous ``orphaned_no_task → 'failed'`` branch
            # mislabeled the system-level orphan stamp as a worker
            # failure. The orphan case (Task row gone, JobItem being
            # finalized as a system-side data loss) is not a worker
            # error; the message_queue vocabulary has no dedicated
            # "orphaned" status, so the CASE falls through to ELSE
            # ``'completed'`` — the least-misleading terminal
            # available. (For the orphan case the WHERE clause's
            # ``message_id = :task_message_id`` is NULL when
            # ``task_message_id`` is NULL — the message-queue row is
            # never reached in practice; the branch removal is a
            # vocabulary-correctness fix, not a behaviour change for
            # the live orphan path.)
            updated_counts["message_queue"] = conn.execute(
                text(f"""
                    UPDATE message_queue
                    SET status = CASE
                            WHEN :terminal_reason = 'completed' THEN 'completed'
                            WHEN :terminal_reason = 'failed' THEN 'failed'
                            WHEN :terminal_reason = 'cancelled' THEN 'failed'
                            ELSE 'completed'
                        END,
                        processing_task_id = NULL,
                        completed_at = COALESCE(completed_at, :now_completed_at_naive)
                    WHERE message_id = :task_message_id
                      AND status IN ('pending', 'ready', 'processing', 'retrying')
                      AND status != 'completed'
                      AND :terminal
                      AND {snapshot_guard}
                """),
                params,
            ).rowcount

            # Child-instance-liveness guard (Inc 2026-08-02 "leader completed
            # while tester child still running"). The OLD guard checked the
            # PARENT's (target_instance_id) task liveness via ``NOT EXISTS
            # task WHERE target_task.instance_id = parent``. A parent that is
            # ``waiting_children`` has ZERO pending/running/paused tasks BY
            # DESIGN (it is idle, waiting for the child's report), so the guard
            # fired on every idle-waiting parent and cancelled the still-live
            # child's watcher the instant the child's first task completed.
            #
            # The correctly-keyed question is "is the CHILD instance still
            # non-terminal?" — resolved through the watcher's
            # ``follow_up_payload->'metadata'->>'child_id'`` (stamped by
            # ``send_message`` at ``daemon/tools/instance.py``). A watcher is
            # only cancelled here when the child instance has reached a
            # terminal status (completed/error/terminated/failed). It survives
            # while the child is running / waiting_children / paused / idle
            # (the multi-turn gap between the child's first task completing
            # and the child instance reaching its own terminal turn).
            #
            # NULL ``child_id`` fallback: production watchers always carry
            # ``child_id`` (the sole registration site
            # ``daemon/tools/instance.py:_register_completion_watcher`` stamps
            # it). Legacy / test rows lacking it fall back to the OLD parent
            # task-liveness guard, preserving prior behavior for any row that
            # has not been migrated — no silent regression.
            #
            # Dialect-aware JSON access: ``->>`` is PostgreSQL JSONB; SQLite
            # uses ``json_extract`` (``->``/``->>`` need SQLite ≥ 3.38 and are
            # not universally bundled). Mirrors the convention in
            # ``daemon/repositories/source/repository.py`` and
            # ``daemon/repositories/infra/repository.py``.
            if self.engine.dialect.name == "postgresql":
                child_id_expr = (
                    "dependency_watchers.follow_up_payload"
                    "->'metadata'->>'child_id'"
                )
            else:
                child_id_expr = (
                    "CAST(json_extract("
                    "dependency_watchers.follow_up_payload, "
                    "'$.metadata.child_id') AS TEXT)"
                )
            child_liveness_guard = f"""
                AND CASE
                    WHEN {child_id_expr} IS NOT NULL THEN
                        NOT EXISTS (
                            SELECT 1 FROM instances ci
                            WHERE ci.instance_id = {child_id_expr}
                              AND ci.status NOT IN (
                                  'completed', 'error',
                                  'terminated', 'failed'
                              )
                        )
                    ELSE
                        NOT EXISTS (
                            SELECT 1 FROM task AS target_task
                            WHERE target_task.instance_id =
                                  dependency_watchers.target_instance_id
                              AND target_task.status IN (
                                  :status_pending, :status_running,
                                  :status_paused
                              )
                        )
                END
            """
            # ``source_task_id = CAST(:task_id AS TEXT)`` — the
            # ``dependency_watchers.source_task_id`` column is TEXT
            # (Phase 1 schema, cross-driver literal) while
            # ``Task.id`` is INTEGER on SQLite (rowid-backed) and
            # INTEGER/BIGINT on PostgreSQL. The CAST is the canonical
            # cross-driver cross-type join key (cheap-suggestion
            # 2026-08-20 — explicit contract comment at the CAST
            # site for future readers).
            updated_counts["dependency_watchers"] = conn.execute(
                text(f"""
                    UPDATE dependency_watchers
                    SET state = 'CANCELLED'
                    WHERE source_task_id = CAST(:task_id AS TEXT)
                      AND state = 'PENDING'
                      AND :terminal
                      AND {snapshot_guard}
                      {child_liveness_guard}
                """),
                params,
            ).rowcount

            updated_counts["report_injections"] = conn.execute(
                text(f"""
                    UPDATE report_injections
                    SET state = 'TASK_DELIVERED',
                        delivered_at = COALESCE(
                            delivered_at, :now_delivered_at_iso
                        )
                    WHERE report_message_id = :task_message_id
                      AND state = 'PENDING'
                      AND :terminal
                      AND {snapshot_guard}
                """),
                params,
            ).rowcount

            if found:
                instance_row = conn.execute(
                    text("""
                        SELECT i.status,
                               EXISTS (
                                   SELECT 1 FROM task t
                                   WHERE t.instance_id = :task_instance_id
                                     AND t.status IN (
                                         :status_pending, :status_running, :status_paused
                                     )
                               ) AS has_inflight
                        FROM instances i
                        WHERE i.instance_id = :task_instance_id
                    """),
                    params,
                ).mappings().first()
                if (
                    instance_row
                    and instance_row["status"] == InstanceStatus.RUNNING.value
                    and not bool(instance_row["has_inflight"])
                ):
                    drift_flags["instance_running_without_inflight_task"] = {
                        "instance_id": params["task_instance_id"],
                        "status": instance_row["status"],
                    }
                    # 2026-08-02 rationale (P2 fix): this drift is a KNOWN
                    # transient window artifact of the pause→resume
                    # transition. The resume cascade cancels the old Task
                    # (PAUSED→CANCELLED) and flips the instance to RUNNING
                    # before the new resume task is scheduled via the
                    # outbox; the gap self-heals within ~1 second.
                    # liveness-instrument-truth lane — P1-7: level raised
                    # to WARNING + structured payload because the drift was
                    # invisible at DEBUG and the reconciler never writes
                    # instances.status (so nothing else surfaces it).
                    drift_record = {
                        "instance_id": params["task_instance_id"],
                        "status": instance_row["status"],
                        "work_id": work_id,
                        "detected_at": now_utc_iso(),
                    }
                    turn_mirror_drift[
                        "instance_running_without_inflight_task"
                    ] = drift_record
                    self._turn_mirror_drift_count += 1
                    result["turn_mirror_drift_count"] = (
                        self._turn_mirror_drift_count
                    )
                    logger.warning(
                        "Turn mirror drift: instance %s is running without in-flight tasks "
                        "(work_id=%s)",
                        params["task_instance_id"],
                        work_id,
                        # liveness-instrument-truth lane — P1-7: structured drift payload
                        extra={"liveness_drift": drift_record},
                    )
                    # Feed AFTER the transaction closes (see the sink loop
                    # below): a sink may open its own DB session, and on a
                    # StaticPool that would share the open connection.
                    # liveness-instrument-truth lane — P1-7: the feed runs after the transaction
                    pending_drift_records.append(drift_record)

            # FP2b (2026-10-03, report-delivery-bug-family) — guard
            # the job_watchers DELETE arm with the same alive-
            # lineage / ACTIVE-job condition the sibling arms
            # (job_queue_items, job_locks) already use. The pre-fix
            # predicate (``AND NOT EXISTS (SELECT 1 FROM task
            # WHERE work_id = :work_id)``) deleted the watcher as
            # soon as the Task row vanished — the amplifier for
            # occurrence #5 (job ``fb0cf25c``): the
            # dev-boot-on-prod wipe deleted the COMPLETED Task
            # row, the post-wipe reconcile_turn_mirror fired this
            # UNGUARDED arm and removed the job_watchers row
            # mid-mission, the finalize then notified
            # ``job_watchers == 0`` → silent no-op, and the
            # Site-2 additive pass stamped ``orphaned_no_task`` over
            # the just-set ``terminal_reason='completed'``.
            #
            # The corrected predicate folds in BOTH the
            # taskless-already check AND the alive-lineage /
            # ACTIVE-job condition: a taskless-but-live job KEEPS
            # its watcher (the mission is still in flight, the
            # watcher must stay registered for the eventual
            # terminal fire). The arms the same condition is
            # applied to above (job_queue_items, job_locks) were
            # correctly suppressed for fb0cf25c; the watcher
            # arm was the missing piece.
            updated_counts["job_watchers"] = conn.execute(
                text(f"""
                    DELETE FROM job_watchers
                    WHERE job_id = :work_id
                      AND NOT EXISTS (
                          SELECT 1 FROM task WHERE work_id = :work_id
                      )
                      AND NOT EXISTS (
                          {_LIVE_INSTANCE_NOT_EXISTS_GUARD}
                      )
                      -- polish(...): m6 — ``admission_state IN
                      -- ('queued', 'active')`` here is
                      -- VOCABULARY-IDENTICAL to the canonical
                      -- helper ``active_admission_states_sql()``
                      -- (defined in
                      -- ``daemon/repositories/job_queue/models.py``
                      -- over the ``ACTIVE_ADMISSION_STATES``
                      -- frozenset = ``{'queued', 'active'}``).
                      -- If the canonical set ever gains a
                      -- member, BOTH this hardcode AND the
                      -- frozenset must be updated in lockstep;
                      -- the preserved-predicate arm in
                      -- ``clear_all`` (line 4153) already routes
                      -- through the helper, so a drift here
                      -- would re-open ``force_finalize`` for
                      -- the missed admission state.
                      AND NOT EXISTS (
                          SELECT 1 FROM job_queue_items jqi
                          WHERE jqi.job_id = :work_id
                            AND jqi.admission_state IN (
                                'queued', 'active'
                            )
                            AND jqi.deleted_at IS NULL
                      )
                """),
                params,
            ).rowcount

            invariant = conn.execute(
                text("""
                    SELECT admission_state,
                           (admission_state = 'active') AS is_active,
                           EXISTS (
                               SELECT 1 FROM job_locks jl
                               WHERE jl.job_id = job_queue_items.job_id
                           ) AS has_lock
                    FROM job_queue_items
                    WHERE job_id = :work_id
                """),
                {"work_id": work_id},
            ).mappings().first()
            if invariant and bool(invariant["is_active"]) != bool(invariant["has_lock"]):
                error = InvalidTransitionError(
                    work_id,
                    invariant["admission_state"],
                    "active_with_lock",
                )
                error.args = (
                    f"Turn mirror invariant failed for work_id={work_id}: "
                    f"admission_state={invariant['admission_state']}, "
                    f"has_lock={bool(invariant['has_lock'])}",
                )
                raise error

        # liveness-instrument-truth lane — P1-7: the feed runs AFTER the
        # transaction block. A sink may open its own repository session;
        # calling it inside an open engine.begin() would share the
        # connection on SQLite StaticPool and could roll this work back.
        # FAIL-OPEN: a raising sink is logged and swallowed — the feed is
        # observability only and never changes reconciliation outcomes.
        for drift_record in pending_drift_records:
            if drift_sink is not None:
                try:
                    drift_sink(drift_record)
                except Exception:
                    logger.exception(
                        "Turn mirror drift sink failed (work_id=%s)", work_id
                    )

        return result

    # --------------------------------------------------------
    # CLAIM (Atomic)
    # --------------------------------------------------------

    def claim_pending_task(
        self,
        worker_id: str,
        lane: str = "default",
    ) -> Task | None:
        """Atomically claim the next eligible pending task.

        Only claims tasks that are ready (no backoff delay remaining).
        Uses UPDATE-RETURNING pattern for SQLite compatibility.
        Only one worker can claim a task at a time.

        Lane routing (chat-source-worker-lane, D1/D2 — note (d)):
        ``lane`` is a routing-INTENT signal from the calling pool
        (``"default"`` or ``"chat"`` — the pool declares which work
        family it wants). The actual row-level enforcement lives in
        the source-prefix predicate folded into the WHERE clause
        below (a correlated EXISTS on ``message_queue.source``
        against ``CHAT_SOURCE_PREFIXES``); without that predicate
        the parameter has no effect on claimability. Enforcement
        semantics:

        * ``lane="chat"``: the candidate row MUST carry a
          chat-prefixed source (EXISTS required — strict; the chat
          pool is the chat-only consumer, D2).
        * ``lane="default"``: the candidate row must NOT carry a
          chat-prefixed source (NOT EXISTS) — BUT only when the B1
          chat-lane-active flag (``is_chat_lane_active()``) is True.
          When the flag is False (fail-open default), the NOT EXISTS
          clause is OMITTED and default-lane claims pick chat rows up
          exactly like the pre-lane code did — no telegram:/slack:/
          discord: row can be stranded while the chat pool does not
          exist. The flag is a SINGLE shared source of truth (module
          state in this module — settable via
          :func:`set_chat_lane_active`), read PER-CLAIM (never a
          construction-time snapshot), flipped True at chat-pool
          construction and False at chat-pool teardown (Phase 2
          wiring) — NEVER a one-way boot latch.

        Concurrency invariants (D1/A1.2 — PRE-EXISTING, unchanged by
        the lane predicate, explicitly OUT OF SCOPE): the claim shape
        is a scalar subquery with NO ``FOR UPDATE SKIP LOCKED``; two
        concurrent claimers can project the same candidate id and
        the outer UPDATE's row lock arbitrates (the loser gets 0
        rows and returns None even when other eligible rows exist).
        This property predates the lane change (single-pool code has
        had it since the 2026-07 queue-awareness fix); the lane
        predicate preserves it, and a second pool adds a second
        concurrent claimer class but NO new failure mode. Do NOT
        attempt to fix in this code path.

        Claim order (terminal-report wake, 2026-09-07): FIFO within
        tier — PROCESS_REPORT candidates rank FIRST (the wake lane,
        incident 7807e521), every other task type ranks second;
        ``created_at ASC`` decides within each tier. See the ORDER BY
        comment at the bottom of the gate cascade for the full
        rationale and the starvation bound.

        Per-instance guard: a pending task is only claimable if no other task
        for the same ``instance_id`` is currently ``RUNNING`` AND no MESSAGE
        job for the same instance is *actively* ``PROCESSING`` (i.e. the
        job is still driving ``graph.astream`` for this instance, not just
        sitting in PROCESSING because the instance is WAITING_CHILDREN).
        This prevents two workers from concurrently processing tasks for the
        same langgraph thread_id, which would race on ``graph.astream`` and
        shadow channel writes in the Postgres checkpointer.

        Cross-system coordination uses
        :meth:`_active_jobitem_with_inflight_task_sql`: an active JobItem
        blocks only while its backing Task is PENDING, RUNNING, or PAUSED.
        Orphan cleanup belongs to ``reconcile_turn_mirror``. The retained
        WAITING_CHILDREN exception prevents child-report deadlock.

        ``deleted_at IS NULL`` matches the canonical job-side query
        (a soft-deleted PROCESSING job never auto-completes and would
        otherwise permanently block the instance).

        Heartbeat init: ``last_heartbeat_at`` is set to the same value as
        ``started_at`` on claim, so the recovery service can distinguish
        a freshly-claimed task (heartbeat fresh) from a crashed one
        (heartbeat stale). The worker's heartbeat thread keeps updating
        ``last_heartbeat_at`` every ``task_heartbeat_interval_seconds``
        while the task is in flight; the recovery predicate compares
        ``last_heartbeat_at`` to the threshold.

        Defer queue idle gate (Phase 3 Part B2, 2026-06-27):
        deferred tasks (``is_deferred=True``) are gated on the
        project having no active non-deferred work, mirroring the job
        defer queue's ``count_active_jobs_in_non_defer_queues == 0``
        semantics. The gate is folded INTO the atomic claim's inner
        SELECT (NOT a separate Python pre-check) so it shares the
        same WHERE-clause evaluation as the pause gate, per-instance
        guard, and cross-system guard — closing the deterministic
        starvation window that the prior pre-check had when the
        oldest PENDING task was deferred AND its instance was paused
        or terminated. Non-deferred tasks bypass the gate entirely;
        only deferred candidates are held back while non-deferred
        work is active in the same project.

        Args:
            worker_id: ID of the worker claiming the task.
            lane: Routing-intent signal from the calling pool
                (``"default"`` or ``"chat"``). The row-level
                enforcement lives in the source-prefix predicate
                folded into the WHERE clause; without that predicate
                this parameter has no effect on claimability (note
                (d)). Unknown values raise ``ValueError`` — a typo'd
                lane must fail loud, not silently claim like
                ``"default"``.

        Returns:
            Claimed Task object or None if no pending tasks ready.

        Raises:
            ValueError: If ``lane`` is not ``"default"`` or ``"chat"``.
        """
        if lane not in (TASK_LANE_DEFAULT, TASK_LANE_CHAT):
            raise ValueError(
                f"Unknown lane {lane!r} — expected "
                f"'{TASK_LANE_DEFAULT}' or '{TASK_LANE_CHAT}'"
            )
        # B1 lane gate: composed PER-CLAIM (the flag is read here,
        # not at construction time — E2). lane="chat" requires the
        # EXISTS; lane="default" requires NOT EXISTS only when the
        # chat lane is active (fail-open otherwise — the empty gate
        # string renders as today's behavior).
        if lane == TASK_LANE_CHAT:
            lane_gate_sql = f"AND {_CHAT_SOURCE_EXISTS_SQL}"
        elif is_chat_lane_active():
            lane_gate_sql = f"AND NOT {_CHAT_SOURCE_EXISTS_SQL}"
        else:
            lane_gate_sql = ""
        now_aware = now_utc()
        # Naive-UTC digits for naive timestamp binds (DC-A fix —
        # unaware binds into naive cols are stored verbatim; aware
        # binds render in the PG session TimeZone and drop the offset).
        now_naive = now_utc_naive()
        now_str = now_aware.strftime("%Y-%m-%dT%H:%M:%S.%f") + now_aware.strftime("%z")
        # R4: the threshold count's recency-window variant is chosen IN
        # PYTHON (the house's two-body split — never a NULL-typed
        # ``:p IS NULL`` bind, the PG AmbiguousParameter trap). The
        # window is read per evaluation, so an operator retunes it
        # WITHOUT a daemon restart.
        background_count_windowed = (
            resolve_idle_activity_window_minutes()
            != IDLE_ACTIVITY_WINDOW_LEGACY
        )

        # Cross-system guard scope: the report lane (PROCESS_REPORT)
        # bypasses the job-coordination exclusion entirely — reports
        # have no JobItem to collide with, so the original guard is
        # irrelevant for them. We pass the literal directly (a fixed
        # enum string, not user input) so the predicate is identical
        # on both backends.

        # The BACKGROUND admission bound ``B`` (bg-claim-gate-parity,
        # 2026-12-08). Resolved BEFORE the claim transaction opens: the
        # provider may read the settings DB tier on a cache miss, and
        # that read must NEVER share the claim's transaction (a nested
        # connection on the same engine would be a self-deadlock on a
        # single-connection SQLite pool). The resolved value is a NAMED
        # bind — it is never interpolated into the SQL text and never
        # clamped.
        background_bound = self._resolve_background_bound()

        # The PEAK admission verdict (system_background_queue lane,
        # peak-claim-gate). Resolved BEFORE the claim transaction opens:
        # the provider may read the settings DB / metadata and must never
        # share the claim's transaction. The resolved value feeds a NAMED
        # bind (``:peak_holds``) — it is never interpolated into the SQL
        # text.
        peak_verdict = self._resolve_peak_verdict()
        from daemon.services import peak_hours as _peak_hours

        with self.engine.begin() as conn:
            # The defer queue idle gate is folded INTO the atomic
            # claim's inner SELECT (not a separate Python pre-check).
            # Folding the gate into the same SQL statement closes the
            # deterministic starvation window that the prior
            # pre-check had: when the oldest PENDING task was deferred
            # AND its instance was paused/terminated, the pre-check
            # (which did NOT apply the pause gate) would still pick the
            # deferred task as the candidate, see ``is_deferred=True``,
            # find the project's active non-deferred count > 0, and
            # return None for the entire method — starving a younger,
            # non-deferred, eligible task. With the gate in the same
            # SQL, the pause gate and the defer gate evaluate together
            # for every candidate: a paused deferred task is filtered
            # out by the pause gate, and the next eligible non-deferred
            # task is selected.
            #
            # The defer predicate uses a correlated subquery on
            # ``task.instance_id`` (the candidate row's instance) to
            # resolve the candidate's project_id via ``instances``.
            # This preserves the original gate's project-scoping and
            # NULL-fallback semantics:
            #   * A non-deferred candidate (``is_deferred = false``)
            #     bypasses the gate entirely.
            #   * A deferred candidate whose instance has no
            #     ``instances`` row resolves to project_id = NULL;
            #     ``i2.project_id = NULL`` is UNKNOWN in SQL, so
            #     EXISTS returns FALSE and the candidate is allowed —
            #     the original "no project context → allow" fallback.
            #
            # The two idle-gate witness bodies are rendered from the
            # SHARED definition (``_idle_predicate_sql
            # .task_idle_witness_body``) — the same one the standalone
            # admission probes (``has_active_non_deferred_work`` /
            # ``has_active_non_background_work``) and the recency-bounded
            # witness bodies consume. Rendering (rather than calling a
            # probe method) is deliberate: the claim stays ONE atomic
            # statement, so there is no TOCTOU window between "probe the
            # blocker set" and "claim the candidate". The fragments are
            # plain SQL text with NAMED binds only — no value is ever
            # interpolated into the statement.
            defer_witness_sql = task_idle_witness_body(
                task_alias="t2",
                instance_alias="i2",
                flag_column="is_deferred",
                flag_bind=":is_deferred_false",
                # Project scope — UNCHANGED from the pre-shared inline
                # copy: the witness must share the CANDIDATE's project,
                # resolved through the candidate's instance. NULL
                # fallback preserved (a candidate whose instance has no
                # ``instances`` row resolves to project_id = NULL ->
                # ``i2.project_id = NULL`` is UNKNOWN -> EXISTS is FALSE
                # -> the candidate is allowed).
                scope_sql=(
                    " AND i2.project_id = ("
                    " SELECT i_cand.project_id"
                    " FROM instances i_cand"
                    " WHERE i_cand.instance_id = task.instance_id"
                    " )"
                ),
            )
            # THRESHOLD (2026-12-08, R4 2026-12-08): the admission
            # COUNT inside the claim's WHERE clause, and the
            # per-decision RECEIPT count (a SECOND, identical
            # statement on the SAME connection, inside the SAME
            # transaction), are rendered from ONE shared SQL text — the
            # RECENCY-WINDOWED JOB+TASK UNION over the shared witness
            # definition (``_idle_predicate_sql
            # .background_witness_union_count_sql``).
            #
            # R4 — THE POPULATION IS THE RECENCY-WINDOWED WITNESS SET
            # AT ALL THREE GATES. Gate A's recency window IS the
            # 2026-11-24 starvation cure (52 of 67 witnesses were two
            # always-on ari sessions; the background queue had not
            # drained since 2026-11-14). An unbounded task-only count
            # at the default bound would silently REMOVE that cure and
            # make Gate A STRICTER than today — a regression. So the
            # count is the recency-windowed witness set, at the CLAIM
            # gate and at BOTH queue gates, and all three agree.
            #
            # DE-DUPLICATED BY WORK ITEM (the ``UNION``, not
            # ``UNION ALL``): a running unit is BOTH a job row and a
            # task row (the same ``work_id``), so a naive SUM would
            # double-count every running unit (10 running tasks + their
            # 10 active jobs = 20 ⇒ a bound of 8 would hold EVERYTHING,
            # while the bound was calibrated on 11 live TASKS).
            #
            # The window variant is chosen IN PYTHON (the house's
            # two-body split — never a NULL-typed ``:p IS NULL`` bind).
            background_witness_sql = background_witness_union_count_sql(
                windowed=background_count_windowed
            )
            stmt = text(f"""
                UPDATE task
                SET status = :status_running,
                    worker_id = :worker_id,
                    started_at = :started_at,
                    last_heartbeat_at = :started_at
                WHERE id = (
                    SELECT id FROM task
                    WHERE status = :status_pending
                    AND (next_retry_at IS NULL OR next_retry_at <= :now_str)
                    -- Defer queue idle gate (Phase 3 Part B2
                    -- starvation-fix revision, 2026-06-27). Held back
                    -- when this candidate is deferred AND there is
                    -- active non-deferred work in the same project.
                    -- Evaluated in the same SQL as the pause gate,
                    -- per-instance guard, and cross-system guard so a
                    -- paused deferred task can never starve a younger
                    -- non-deferred task.
                    --
                    -- The witness predicate below is rendered from the
                    -- SHARED definition
                    -- (``daemon.repositories.job_queue._idle_predicate_sql
                    -- .task_idle_witness_body``) — the SAME one the
                    -- standalone probe
                    -- (:meth:`has_active_non_deferred_work`) and the
                    -- recency-bounded witness bodies consume. The
                    -- inline copy that used to live here was STRICTER
                    -- than the probe (it lacked the FIX 2A "pending +
                    -- still-queued JobItem" exclusion and the Phase-2
                    -- "already-terminal JobItem" exclusion), so the
                    -- claim path and the admission probe COULD disagree
                    -- even though the comment claimed they could not.
                    -- LATENT class, not a measured live backlog — the
                    -- fix removes the class, it does not drain a pile.
                    --
                    -- The project scope is UNCHANGED: the witness must
                    -- share the CANDIDATE's project (resolved through
                    -- the candidate's instance). The NULL-fallback
                    -- semantics are preserved — a deferred candidate
                    -- whose instance has no ``instances`` row resolves
                    -- to project_id = NULL, ``i2.project_id = NULL`` is
                    -- UNKNOWN in SQL, so EXISTS returns FALSE and the
                    -- candidate is allowed (the original "no project
                    -- context -> allow" fallback).
                    AND NOT (
                        task.is_deferred = :is_deferred_true
                        AND EXISTS (
                            SELECT 1{defer_witness_sql}
                        )
                    )
                    -- Background queue idle gate (Phase 3 background
                    -- seam, 2026-07-14). Held back when this candidate
                    -- is a background task AND there is active
                    -- non-background work ANYWHERE in the system. Scope
                    -- is system-wide (NO project_id filter) — this is
                    -- the documented asymmetry from the defer gate:
                    -- background work waits for ALL projects to be idle
                    -- on their non-background lanes, not just the
                    -- candidate's project. Rendered from the SAME shared
                    -- definition as the defer gate above and as the
                    -- standalone probe
                    -- (:meth:`has_active_non_background_work`), so the
                    -- claim path and the admission probe cannot
                    -- disagree.
                    --
                    -- Defer-leak bug fix (2026-07-23): the predicate
                    -- fix (Phase 2) removed ``is_deferred = false``
                    -- from the standalone
                    -- ``has_active_non_background_work`` so defer
                    -- work IS counted as non-background work. The
                    -- inline copy of the gate had the same defect (the
                    -- ``t3.is_deferred = false`` clause was removed
                    -- from the inner EXISTS) which made defer tasks
                    -- invisible to the background gate via the atomic
                    -- claim path — admitting background work while
                    -- defer tasks were active. The shared definition
                    -- preserves that: it filters on the lane flag ONLY
                    -- (``is_background = false``), never on
                    -- ``is_deferred``.
                    --
                    -- THRESHOLD ADMISSION (bg-claim-gate-parity,
                    -- 2026-12-08): the gate is no longer a boolean
                    -- "is the fleet idle" test — it is a COUNT
                    -- comparison against a managed bound ``B``:
                    --
                    --   AND ( task.is_background = <is_background_false bind>
                    --         OR <shared COUNT(*)<witness body>> <= <background_bound bind> )
                    --
                    --   * A NON-BACKGROUND candidate: the FIRST disjunct
                    --   is TRUE, so the conjunct is TRUE whatever the
                    --   count says. Ordinary admission is therefore
                    --   UNCHANGED for every bound (0 included). The
                    --   guarantee is about the RESULT, not the PLAN:
                    --   SQL does not promise that a disjunction
                    --   short-circuits, so the count subquery MAY still
                    --   be evaluated for a non-background candidate (a
                    --   performance property, never a semantic one).
                    --   * A BACKGROUND candidate: admitted iff the
                    --   FLEET-WIDE count of RECENT non-background WORK
                    --   ITEMS is AT OR BELOW ``B``. THE POPULATION
                    --   (R4, 2026-12-08 — CORRECTED): the RECENCY-
                    --   WINDOWED JOB+TASK witness UNION, DE-DUPLICATED
                    --   by work item (:func:`background_witness_union_count_sql`).
                    --   The JOB side is the background busy-set minus the
                    --   background lane; the TASK side is the shared
                    --   task-side idle-witness definition; a running unit
                    --   (a job row AND a task row, same ``work_id``)
                    --   counts ONCE.
                    --
                    --   THIS COMMENT PREVIOUSLY ASSERTED THE SUPERSEDED
                    --   TASK-ONLY POPULATION (and "JOB-ONLY WITNESSES
                    --   ARE NOT IN THE COUNT" / "no recency/window
                    --   filter"). Those statements were FALSE as shipped
                    --   — R4 overturned them. JOB-ONLY witnesses DO
                    --   count now, and the count IS recency-windowed.
                    --
                    --   * ``B = 0`` ⇒ ``count <= 0`` ≡ ``NOT EXISTS``
                    --   over the R4 union witness set. This is NOT the
                    --   pre-threshold boolean gate verbatim: the boolean
                    --   gate was the TASK-side set WITHOUT the recency
                    --   window and WITHOUT the job side, so at B=0 the
                    --   claim gate changed BOTH WAYS (bg-claim-gate-
                    --   parity, commit 9, 2026-12-09 — the B3
                    --   correction; the earlier wording here said
                    --   "STRICTER on the recency axis" and then
                    --   concluded "gate LOOSER", which was
                    --   self-contradictory):
                    --     - LOOSER on the recency axis: older task
                    --       witnesses now age out ⇒ fewer witnesses ⇒ a
                    --       LOWER count ⇒ the gate holds LESS often.
                    --     - STRICTER on the job-only axis: a
                    --       queued/active non-background JobItem with
                    --       NO task (a JOB-ONLY witness) IS in the R4
                    --       union and therefore HOLDS the background
                    --       candidate at B=0, where the pre-threshold
                    --       task-side boolean did NOT. This STRICTER
                    --       direction was UNDISCLOSED until this
                    --       correction; it is pinned by a test
                    --       (tests/job_queue/test_background_admission_
                    --       threshold.py::TestJobOnlyWitnessBlocksAt
                    --       BoundZero).
                    --   ``0`` remains the registry default so the deploy
                    --   is inert until an operator sets a bound; the
                    --   claim-path behavioural parity at B=0 is NOT
                    --   asserted (only the boundary ``count <= 0`` is).
                    --   * The count subquery is UNCORRELATED with the
                    --   candidate: it references ONLY its own aliases
                    --   (``j`` / ``i`` / ``t`` / ``_qi`` and the ``w_``
                    --   renamed binds) and never the outer ``task`` — so
                    --   it is ONE fleet-wide evaluation per statement,
                    --   not one per candidate row.
                    --   * ``COUNT(*)`` enumerates the FULL witness set
                    --   and carries NO ``IDLE_WITNESS_LIMIT`` cap: a
                    --   capped count would under-report a busy fleet and
                    --   admit background work early (fail-OPEN); the
                    --   strict direction is the safe one — a huge
                    --   witness set means a busy fleet means HOLD.
                    --   * The recency window IS present (Gate A's
                    --   2026-11-24 starvation cure). The variant is
                    --   chosen IN PYTHON (the two-body split — never a
                    --   NULL-typed bound-parameter trick, the PG
                    --   ``AmbiguousParameter`` trap).
                    AND (
                        task.is_background = :is_background_false
                        OR ({background_witness_sql}) <= :background_bound
                    )
                    -- Peak-hours admission gate (system_background_queue
                    -- lane, peak-claim-gate). Folded into the SAME atomic
                    -- claim statement (no Python pre-check). A NO-OP for
                    -- every candidate not linked to the peak-gated queue
                    -- and for any ``peak_holds=False``: SQL may still
                    -- evaluate the EXISTS for non-matching candidates (a
                    -- performance property, never a semantic one). The
                    -- reserved queue NAME is the lane identity because the
                    -- Task row carries no queue identity. Key on the
                    -- NAME, never on queue_type.
                    AND NOT (
                        :peak_holds
                        AND EXISTS (
                            SELECT 1 FROM job_queue_items _pk
                            JOIN job_queues _pkq ON _pk.queue_id = _pkq.queue_id
                            WHERE _pk.job_id = task.work_id
                              AND _pkq.queue_name = :peak_gated_queue_name
                              AND _pk.deleted_at IS NULL
                        )
                    )
                    -- Queue-awareness guard (FIFO concurrency fix,
                    -- 2026-07-26). The Task-claim path is
                    -- queue-concurrency-blind by default: a Task's
                    -- PENDING status is independent of whether its
                    -- linked JobItem holds a ``concurrency_limit``
                    -- slot. Without this guard, a FIFO-denied
                    -- JobItem (admission_state='queued', slot
                    -- denied by ``start_job_atomic_with_lock``)
                    -- would let the Task race the slot and bypass
                    -- the queue's concurrency enforcement.
                    --
                    -- Contract: a Task is claimable only when its
                    -- linked JobItem (matched via
                    -- ``job_queue_items.job_id == task.work_id``)
                    -- is ``admission_state='active'`` (slot held)
                    -- or there is no linked JobItem at all (the
                    -- legacy / report-task path). A queued linked
                    -- JobItem means the slot is denied — the Task
                    -- MUST wait for the slot to free up (the
                    -- sibling job to complete, which triggers
                    -- ``notify_work`` and re-evaluates the claim).
                    --
                    -- A queued linked JobItem still enforces FIFO
                    -- admission. Cross-system orphan cleanup is handled by
                    -- reconcile_turn_mirror rather than this task-scoped gate.
                    AND NOT EXISTS (
                        SELECT 1 FROM job_queue_items _qi
                        WHERE _qi.job_id = task.work_id
                          AND _qi.admission_state = '{AdmissionState.QUEUED.value}'
                          AND _qi.deleted_at IS NULL
                    )
                    -- Chat-source lane gate (chat-source-worker-lane,
                    -- D1/D2/B1 — Tasks #6-7). Composed in Python per
                    -- claim:
                    --   * lane="chat"                    -> AND EXISTS (...chat-prefix...)
                    --   * lane="default", flag active    -> AND NOT EXISTS (...chat-prefix...)
                    --   * lane="default", flag inactive  -> renders EMPTY (fail-open,
                    --     B1: default lane claims chat rows like the pre-lane code)
                    -- Strict two-way isolation: neither lane ever
                    -- overflows into the other (D2). No index on
                    -- message_queue.source — the correlated subquery
                    -- is driven by the message_id PK probe; source is
                    -- a residual filter on the already-fetched row
                    -- (D1/A1.3). Pre-existing claim-skew invariant
                    -- (no SKIP LOCKED) unchanged — see the method
                    -- docstring.
                    {lane_gate_sql}
                    AND instance_id NOT IN (
                        -- Per-instance concurrency gate.
                        -- A pending task is claimable only if NO
                        -- OTHER task for the same instance is
                        -- currently ``RUNNING``. PAUSED is
                        -- INTENTIONALLY EXCLUDED — see the S3
                        -- invariant in
                        -- ``tests/test_report_lane_phase2.py::
                        -- test_s3_paused_task_does_not_block_sibling_pending_claim``
                        -- (regression test for the operational
                        -- deadlock that would occur if a stale
                        -- PAUSED task from a prior pause/resume
                        -- cycle blocked a fresh PENDING candidate
                        -- on a RUNNING instance).
                        --
                        -- Bug-1 fix (2026-08-12, concurrency-gate
                        -- review): the architecture recommendation
                        -- proposed widening this guard to
                        -- ``IN (PENDING, RUNNING, PAUSED)`` to
                        -- mirror the defer/background gate status
                        -- set. That fix is rejected here because
                        -- the S3 regression test pins the
                        -- invariant that PAUSED must NOT block.
                        -- Instead, the concurrency leak is closed
                        -- at the call-site surface via
                        -- :meth:`has_instance_busy` (PENDING +
                        -- RUNNING + PAUSED) which is now used by
                        -- ``daemon/api.py`` bus crash recovery,
                        -- ``daemon/tools/job_queue.py:job_continue``
                        -- concurrency gate, and the
                        -- ``_has_live_work`` zombie reaper. The
                        -- claim path itself remains
                        -- ``status='running'`` to preserve the
                        -- FIFO ordering within tier (the
                        -- PROCESS_REPORT wake lane claims first
                        -- among pending candidates — see the
                        -- ORDER BY comment at the bottom of the
                        -- gate cascade; oldest PENDING claims
                        -- within its own tier, even when other
                        -- PENDING tasks exist for the same
                        -- instance) and the S3
                        -- operational-deadlock-prevention
                        -- invariant.
                        --
                        -- The cross-queue race that the
                        -- architecture recommendation was
                        -- concerned about (a PENDING FIFO task
                        -- not blocking a deferred candidate) is
                        -- already handled by the existing defer
                        -- gate at lines 988-1000 — the defer
                        -- gate widens to PENDING+RUNNING+PAUSED
                        -- for DEFERRED candidates only, which is
                        -- the correct scope.
                        --
                        -- The guard MUST remain inside the atomic
                        -- UPDATE...RETURNING so it shares the
                        -- same WHERE-clause evaluation as the
                        -- pause gate, cross-system guard, defer
                        -- gate, background gate, and
                        -- queue-awareness guard — folding all
                        -- gates into the same statement is the
                        -- anti-starvation invariant.
                        SELECT instance_id FROM task
                        WHERE status = :status_running_guard
                    )
                    AND (
                        -- Mid-flight QA channel (2026-09-21, design
                        -- §4.3 / §1.4 — R2 mitigation): type-scoped
                        -- carve-out WRAPPING the pause gate. The
                        -- ``heartbeat_emit_stuck`` one-shot row exists
                        -- precisely to OBSERVE a paused asker, so the
                        -- pause exclusion must not hold it back.
                        -- Precedent: the cross-system guard below is
                        -- already type-scoped (task_type !=
                        -- process_message literal OR ...). Deliberately
                        -- broad over TERMINATED as well — the
                        -- processor's terminal no-op IS the cleanup
                        -- path, making invisible-row orphans
                        -- impossible by construction. The per-instance
                        -- concurrency gate above is UNTOUCHED
                        -- (status='running'-only) — it is what makes
                        -- the resume race deterministic (OQ-4 #3).
                        -- RUNNING-asker protection lives in the
                        -- per-instance concurrency gate above; this
                        -- disjunct widens claim eligibility ONLY for
                        -- the heartbeat_emit_stuck type over
                        -- PAUSED/TERMINATED instances.
                        task.task_type = :heartbeat_emit_stuck
                        OR instance_id NOT IN (
                            -- Phase 1 (2026-06-24, report-lane decoupling):
                            -- Pause gate. Excludes instances whose status is
                            -- PAUSED or TERMINATED for ALL task types. Before
                            -- this change, pause protection for report tasks
                            -- was accidental — it fell out of the cross-system
                            -- job guard (the instance's status was checked
                            -- inside that guard against ``waiting_children``,
                            -- which is orthogonal to pause). Now that the
                            -- cross-system guard is scoped to PROCESS_MESSAGE
                            -- only (see below), pause protection for reports
                            -- would have been lost. This explicit gate
                            -- restores it uniformly for every task type —
                            -- user messages and reports alike — and mirrors
                            -- the existing recovery exclusions in
                            -- ``find_stale_running_tasks`` /
                            -- ``find_cancellable_tasks`` (parameterized
                            -- ``IN (status_paused, status_terminated)`` works
                            -- on both SQLite and PostgreSQL).
                            SELECT instance_id FROM instances
                            WHERE status IN (:status_paused, :status_terminated)
                        )
                    )
                    AND (
                        -- Cross-system guard: JOB COORDINATION ONLY —
                        -- scoped to ``process_message`` tasks. Report
                        -- tasks (``process_report`` and any future
                        -- non-message types) bypass the guard entirely.
                        -- A report's ``message_id`` matches no
                        -- ``JobItem``, so the guard would (a) block the
                        -- report's claim forever (the report Task waits
                        -- for the job that never references its
                        -- ``message_id`` to terminate) and (b) orphan
                        -- the report — the report is the only thing
                        -- that would deliver the child's result to the
                        -- parent. Bypassing the guard restores
                        -- independent-turn delivery: each child
                        -- completion becomes its own parent graph turn.
                        --
                        -- The per-instance serialization guard above
                        -- (one RUNNING task per instance) still applies
                        -- — that is the only invariant reports need.
                        --
                        -- claim-gate-sibling-deadlock fix
                        -- (2026-10-04): the ``j.job_type != 'message'``
                        -- filter is added BACK to the subquery's
                        -- WHERE clause. Two rapid external messages
                        -- to the same instance each mint a
                        -- ``job_type='message'`` JobItem mirror
                        -- (``daemon/services/instance_messaging.py:2648-2666``
                        -- — verified at v0.16.12) AND a backing Task
                        -- row. The previous guard (which scoped to
                        -- any ACTIVE JobItem for the instance)
                        -- therefore saw the SIBLING message-JobItem
                        -- as evidence of in-flight work and
                        -- blocked the second Task's claim forever —
                        -- the worker pool's claim path returned None,
                        -- both message-JobItems sat ACTIVE, the
                        -- per-instance parallel-queue slot allowed
                        -- multiple ACTIVE rows, and the queue would
                        -- wedge. Excluding message-type JobItems from
                        -- the blocking set removes the self-induced
                        -- sibling deadlock.
                        --
                        -- SAFETY ARGUMENT — this relaxation CANNOT
                        -- create concurrent same-instance turns:
                        -- the per-instance RUNNING-task guard
                        -- already serializes at the Task layer (one
                        -- ``status='running'`` task per instance).
                        -- A TASK-type JobItem still blocks per the
                        -- original D13 invariant — only the
                        -- message-mirror sibling protection is
                        -- invalidated. Per-instance belt at
                        -- ``daemon/services/job_queue_service.py:start_job``
                        -- — start_job declines message jobs whose
                        -- instance holds another ACTIVE message
                        -- JobItem — provides defense-in-depth so the
                        -- JobItem-level invariant (at most one ACTIVE
                        -- message JobItem per instance) holds, and
                        -- FIFO ordering via the queue-awareness gate
                        -- keeps the second task held back until the
                        -- first turn completes.
                        task_type != :process_message_type
                        OR instance_id NOT IN (
                            SELECT j.instance_id FROM job_queue_items j
                            LEFT JOIN instances i ON j.instance_id = i.instance_id
                            -- claim-gate-sibling-deadlock fix
                            -- (iteration 3, council rework round 3,
                            -- REQUIRED 3 round-2): the round-1
                            -- unconditional ``j.job_type != 'message'``
                            -- filter is REPLACED with a
                            -- STATE-DISCRIMINATED NOT EXISTS clause.
                            -- The discriminator (audited in T2): the
                            -- backing task's STATE, not job_type
                            -- alone. Two shapes:
                            --   (a) original deadlock: message JobItem
                            --       with backing Task PENDING
                            --       (sibling-mirror queued state, NOT
                            --       genuine in-flight work) -> exclusion
                            --       fires (backing Task with matching
                            --       work_id is PENDING) -> no block
                            --       -> claim proceeds -> drain in order
                            --   (b) regression case: message JobItem
                            --       with backing Task PAUSED or RUNNING
                            --       (genuine in-flight work; the
                            --       per-instance RUNNING-only guard
                            --       does not cover PAUSED) -> exclusion
                            --       does NOT fire (backing Task is not
                            --       PENDING) -> helper's blocking
                            --       predicate holds -> claim blocked
                            -- Pin evidence:
                            --   * tests/job_queue/test_claim_gate_sibling_deadlock_pins.py::test_two_rapid_messages_both_drain_in_order
                            --     (case a: backing Tasks PENDING -> drain in order)
                            --   * tests/test_report_lane_phase2.py::test_process_message_blocked_by_cross_system_guard
                            --     (case b: backing Task PAUSED -> claim blocked)
                            -- Literal ``'message'`` is the value stamped at
                            -- ``daemon/services/instance_messaging.py:2661``
                            -- (``job_type="message"``) -- the ONLY place
                            -- a JobItem is born as a message mirror
                            -- (audit-verified at v0.16.12). Same change
                            -- applied to has_pending_tasks_blocked_by_busy_instance
                            -- below (mirror site per FOLD-IN 5).
                            WHERE j.admission_state IN {active_admission_states_sql()}
                              AND j.instance_id IS NOT NULL
                              AND j.deleted_at IS NULL
                              AND NOT (
                                j.job_type = 'message'
                                AND EXISTS (
                                    SELECT 1 FROM task t_pending_mirror
                                    WHERE t_pending_mirror.work_id = j.job_id
                                      AND t_pending_mirror.status = 'pending'
                                )
                              )
                              -- Self-deadlock fix (2026-08-02): exclude the candidate task's
                              -- own row from the in-flight check — otherwise the guard
                              -- matches the task being claimed and blocks it forever.
                              -- The outer candidate task's table alias is ``task``.
                              AND {self._active_jobitem_with_inflight_task_sql("j", exclude_task_alias="task")}
                        )
                    )
                    -- ORDER BY (Debug Phase 4 fix #1, terminal-report
                    -- wake, 2026-09-07): PROCESS_REPORT tasks claim
                    -- FIRST (wake lane), created_at FIFO within each
                    -- tier. Incident 7807e521: a parent's completion
                    -- report Task sat 14m49s in strict FIFO behind
                    -- older queued partition tasks while the worker
                    -- pool was saturated (WORKER_POOL_SIZE=4) — the
                    -- bus is a pure state machine (FIRED watchers are
                    -- bookkeeping only, never enqueued), so the
                    -- PROCESS_REPORT claim IS the parent wake; FIFO
                    -- position therefore directly gated wake latency.
                    -- Priority is bounded and exactly-once-safe:
                    --  * every gate above (defer / background /
                    --    queue-awareness / per-instance / pause /
                    --    cross-system) still filters candidates BEFORE
                    --    ranking — the lane only re-orders survivors;
                    --  * report Tasks are finite (one per child
                    --    completion), so the lane drains and plain
                    --    FIFO resumes; no indefinite starvation;
                    --  * starvation bound (dynamic invariant,
                    --    review cycle-1 W2): reports are DOWNSTREAM
                    --    of tier-1 execution — a report Task row is
                    --    only created when a child's task actually
                    --    runs. A sustained wake lane starves those
                    --    children → no new completions → no new
                    --    report rows → the lane drains by itself
                    --    (self-limiting, not self-sustaining).
                    --    Retries are bounded (``schedule_retry``
                    --    caps at 3), so even a repeatedly-failing
                    --    report cannot hold the lane open
                    --    indefinitely;
                    --  * the atomic UPDATE...RETURNING still hands
                    --    each Task to exactly one worker, and the
                    --    report_injections PENDING→TASK_DELIVERED /
                    --    INJECTED guarded flips still arbitrate
                    --    delivery — wake vs natural-FIFO claim cannot
                    --    double-deliver.
                  ORDER BY
                    CASE WHEN task_type = :report_wake_task_type THEN 0 ELSE 1 END,
                    created_at ASC
                  LIMIT 1
                )
                AND status = :status_pending
                RETURNING *
            """).bindparams(
                # The JOB-side half of the threshold union uses the two
                # IN-list binds; they are DECLARED here (the house's
                # ``_declare_expanding_binds`` pattern) so the parameter
                # contract cannot drift from the body text. SQLAlchemy
                # renders an ``expanding=True`` bind as a bound IN-list
                # on BOTH dialects (the house already ships this pattern
                # on the defer/background busy bodies).
                bindparam("terminal_statuses", expanding=True),
                bindparam("excluded_queue_types", expanding=True),
            )
            row = conn.execute(stmt, {
                # The THRESHOLD union's binds (R4): the two EXPANDING
                # IN-list binds the job-side half uses, the renamed task
                # vocabulary, and the recency cutoffs. They come from the
                # ONE shared helper — never an inline dict — so the claim
                # statement and the receipt's re-read can never bind a
                # DIFFERENT vocabulary than the shared body declares.
                **background_witness_union_count_binds(
                    windowed=background_count_windowed
                ),
                "status_running": TaskStatus.RUNNING.value,
                "worker_id": worker_id,
                "started_at": now_naive,
                "status_pending": TaskStatus.PENDING.value,
                # Per-instance guard (line ~1074) keeps
                # ``status='running'`` semantics to preserve the
                # S3 invariant (see the guard's full comment).
                # ``status_running_guard`` is the same value as
                # ``status_running`` — kept as a separate bind
                # for readability and to mirror the prior
                # param name.
                "status_running_guard": TaskStatus.RUNNING.value,
                "status_waiting_children": InstanceStatus.WAITING_CHILDREN.value,
                "status_paused": TaskStatus.PAUSED.value,
                "status_terminated": InstanceStatus.TERMINATED.value,
                "process_message_type": TaskType.PROCESS_MESSAGE.value,
                # Mid-flight QA channel (§1.4 carve-out): the fixed
                # literal for the type-scoped pause-gate bypass. Same
                # bind-literal convention as ``:process_message_type``
                # (an enum value, not user input; dual-driver safe as
                # a plain string bind).
                "heartbeat_emit_stuck": TaskType.HEARTBEAT_EMIT_STUCK.value,
                # PROCESS_REPORT wake lane (Debug Phase 4 fix #1) —
                # see the ORDER BY comment above for the full
                # rationale. Enum value (a fixed literal, not user
                # input); dual-driver safe as a plain string bind.
                "report_wake_task_type": TaskType.PROCESS_REPORT.value,
                "now_str": now_str,
                # Defer queue idle gate (Phase 3 Part B2). Python
                # booleans so the comparison works on both SQLite
                # (INTEGER 0/1) and PostgreSQL (BOOLEAN false/true) —
                # matches the dual-driver pattern used elsewhere in
                # this repository (e.g. schedule_retry).
                "is_deferred_true": True,
                "is_deferred_false": False,
                # Background queue idle gate (Phase 3 background seam,
                # 2026-07-14). Same Python-boolean dual-driver pattern
                # as the defer gate above. The background predicate is
                # folded into the SAME atomic claim's inner SELECT (not
                # a Python pre-check) so it shares the pause gate,
                # per-instance guard, cross-system guard, and defer
                # gate evaluation — closing the deterministic starvation
                # window that the prior pre-check pattern had for
                # defer. The same anti-starvation guarantee applies to
                # background: a paused background task is filtered out
                # by the pause gate, and the next eligible non-
                # background task is selected instead.
                #
                # THRESHOLD (bg-claim-gate-parity, 2026-12-08): the
                # background gate is now a COUNT comparison against the
                # managed bound ``B``. The first disjunct
                # (``task.is_background = :is_background_false``) is
                # TRUE for every ORDINARY candidate — ordinary
                # admission is unchanged for every bound. The old
                # ``:is_background_true`` bind is GONE with the boolean
                # gate it served (the lane flag is now tested against
                # the FALSE value instead).
                "is_background_false": False,
                # Peak-hours admission gate (system_background_queue
                # lane, peak-claim-gate): NAMED binds only. ``peak_holds``
                # is the resolved verdict's hold flag; the gated queue
                # name is the reserved constant. Neither is interpolated
                # into the SQL text.
                "peak_holds": bool(getattr(peak_verdict, "hold", False)),
                "peak_gated_queue_name": _peak_hours.PEAK_GATED_QUEUE_NAME,
                # The admission bound ``B`` (managed key
                # ``limits.background_admission_bound``). A NAMED bind —
                # the value is NEVER interpolated into the SQL text, and
                # it is NEVER clamped here: an operator-set bound is
                # honoured as written (a bound unsafe for the pool is
                # visible in the receipt's ``pool`` field instead).
                "background_bound": background_bound.value,
                # Shared idle-gate witness vocabulary (the two folded
                # gates above render their witness bodies from
                # ``_idle_predicate_sql.task_idle_witness_body``). The
                # same three binds serve the claim path AND the
                # standalone admission probes, so the two can never
                # disagree on what "still queued" / "already terminal"
                # mean:
                #   * ``qi_queued`` — a PENDING task whose linked JobItem
                #     is still ``queued`` is UNCLAIMABLE (the claim's own
                #     queue-awareness guard below refuses it), so it must
                #     NOT count as a blocker (FIX 2A, 2026-08-10).
                #   * ``qi_done`` / ``qi_dead`` — a task whose linked
                #     JobItem is already terminal is an ORPHAN; counting
                #     it would wedge the gate forever (Phase-2
                #     defensive, 2026-08-11).
                # Enum values (fixed literals, not user input).
                "qi_queued": AdmissionState.QUEUED.value,
                "qi_done": AdmissionState.DONE.value,
                "qi_dead": AdmissionState.DEAD.value,
            }).fetchone()

            # ── The BACKGROUND admission RECEIPT (bg-claim-gate-parity) ──
            # ONE flat log line per claim call, on BOTH branches — the
            # claim took a row (ADMIT) and the claim took nothing
            # (HOLD). The receipt records the count, the bound, the
            # pool, the decision and the source of the bound in force.
            #
            # THE COUNT COMES FROM THE SAME TRANSACTION AS THE
            # DECISION: the claim's ``RETURNING *`` yields task columns
            # only, so it cannot surface the count; the count is
            # therefore RE-READ on the SAME connection, inside the SAME
            # ``with self.engine.begin()`` block (the None-path
            # diagnostic precedent). READ COMMITTED DISCLOSURE: the
            # second statement takes its OWN snapshot, so the recorded
            # count is a SAME-TRANSACTION RE-READ — not necessarily the
            # exact value the WHERE clause compared (a transaction that
            # commits between the two statements moves it). The
            # re-read population is rendered from the SAME shared
            # witness body the gate used, so the receipt can never
            # cite a DIFFERENT population than the decision used.
            # REPORT-ONLY: which BACKGROUND candidate was waiting?
            # Feeds the HOLD receipt's attribution GUARD and its IDENTITY
            # — never the decision (the claim statement already ran
            # above). Read on the SAME connection, inside the SAME
            # transaction.
            #
            # B6 (commit 9): the probe returns the CANDIDATE'S IDENTITY
            # (work_id + project), not just a boolean — a receipt that
            # cannot name the task it blocked is an assertion, not
            # evidence.
            (
                background_candidate_id,
                background_candidate_project_id,
                background_candidate_determined,
            ) = self._background_candidate_identity(
                conn, now_str=now_str
            )

            # REPORT-ONLY: which PEAK-GATED candidate was waiting?
            # Mirrors the background probe above. Feeds the HOLD receipt's
            # attribution + identity — never the decision.
            (
                peak_candidate_id,
                peak_candidate_project_id,
                peak_candidate_determined,
            ) = self._peak_candidate_identity(
                conn, now_str=now_str
            )

            if row is None:
                # Diagnostic observability (P5, 2026-08-02): the
                # cross-system guard chain is pure SQL inside the
                # atomic claim's WHERE clause — when it blocks a
                # task there is no Python branch to log the reason.
                # This post-hoc diagnostic runs ONLY on the
                # "nothing claimed" path and counts PENDING tasks
                # that are eligible by the next_retry_at gate but
                # did not win the claim — i.e. were filtered out by
                # the pause / per-instance / cross-system / defer /
                # background gates. When that count is >0, log a
                # single DEBUG line so production telemetry shows
                # the guard pattern without polling noise (DEBUG
                # level keeps it off the hot ops dashboard; turn
                # it on to investigate claim starvation). The
                # SELECT reuses the same connection's transaction
                # (no-op commit on exit) and is wrapped in
                # try/except so it NEVER affects the hot path —
                # a diagnostic failure cannot fail the claim.
                try:
                    blocked_eligible = conn.execute(
                        text("""
                            SELECT COUNT(*) FROM task
                            WHERE status = :status_pending
                              AND (
                                  next_retry_at IS NULL
                                  OR next_retry_at <= :now_str
                              )
                        """),
                        {
                            "status_pending": TaskStatus.PENDING.value,
                            "now_str": now_str,
                        },
                    ).scalar()
                    if blocked_eligible and blocked_eligible > 0:
                        logger.debug(
                            "[GUARD] claim_pending_task returned None — "
                            "%d eligible task(s) blocked by guard "
                            "(pause/running/queue-admission/defer/"
                            "background). Worker will retry.",
                            blocked_eligible,
                        )
                except Exception:
                    # Diagnostic only — never fail the claim path.
                    pass
                # NB: the HOLD path does NOT return from here — the
                # receipt must be emitted AFTER the transaction has
                # committed (M1 / F-RECEIPT-1), so the return moves
                # below the ``with`` block.
                claimed_task = None
                claimed_task_project_id: str | None = None
            else:
                claimed_task = self._row_to_task(row)
                # B6: the claimed task's PROJECT, resolved inside the
                # claim's OWN transaction (the receipt is emitted after
                # the commit, so the lookup cannot run there).
                claimed_task_project_id = self._task_project_id(
                    conn, getattr(claimed_task, "instance_id", None)
                )

            # ── The BACKGROUND admission DECISION + COUNT ─────────────
            # (computed INSIDE the claim's own transaction: the count
            # read runs on the OPEN connection — a SAME-TRANSACTION
            # READ, the disclosed approximation.)
            #
            # THE DECISION IS DERIVED FROM THE ROW / THE BRANCH — never
            # re-derived from the count here (bg-claim-gate-parity,
            # commit 9, 2026-12-09 — the B7 correction: the HOLD branch
            # used to ALSO require ``count > bound``, which made the
            # decision PARTLY count-derived and the comment claiming
            # "never re-derived from the count here" FALSE). The ADMIT
            # branch stays row-derived; the HOLD branch requires the
            # candidate-identity probe (and a probe that could not
            # determine anything emits NO receipt at all).
            background_decision: str | None = None
            background_receipt_job_id: str | None = None
            background_receipt_project_id: str | None = None
            if row is not None and getattr(row, "is_background", False):
                background_decision = "admit"
                # B6: name the CLAIMED task and its project.
                background_receipt_job_id = getattr(
                    claimed_task, "work_id", None
                )
                background_receipt_project_id = claimed_task_project_id
            elif (
                row is None
                and background_candidate_determined
                and background_candidate_id is not None
            ):
                background_decision = "hold"
                # B6: name the BLOCKED candidate and its project.
                background_receipt_job_id = background_candidate_id
                background_receipt_project_id = (
                    background_candidate_project_id
                )

            # ── The PEAK admission DECISION (peak-claim-gate) ────────
            # Mirrors the background decision above: ADMIT when the
            # CLAIMED task is linked to the peak-gated queue; HOLD when
            # the claim took nothing AND a pending peak-gated candidate
            # exists. No count re-read — the peak receipt carries the
            # window/hour from the resolved verdict instead.
            peak_decision: str | None = None
            peak_receipt_job_id: str | None = None
            peak_receipt_project_id: str | None = None
            if row is not None:
                claimed_task_peak_gated = False
                try:
                    linked = conn.execute(
                        text(
                            "SELECT 1 FROM job_queue_items _pk "
                            "JOIN job_queues _pkq ON _pk.queue_id = _pkq.queue_id "
                            "WHERE _pk.job_id = :job_id "
                            "  AND _pkq.queue_name = :peak_gated_queue_name "
                            "  AND _pk.deleted_at IS NULL "
                            "LIMIT 1"
                        ),
                        {
                            "job_id": getattr(claimed_task, "work_id", None),
                            "peak_gated_queue_name": _peak_hours.PEAK_GATED_QUEUE_NAME,
                        },
                    ).first()
                    claimed_task_peak_gated = linked is not None
                except Exception:  # noqa: BLE001
                    claimed_task_peak_gated = False
                if claimed_task_peak_gated:
                    peak_decision = "admit"
                    peak_receipt_job_id = getattr(claimed_task, "work_id", None)
                    peak_receipt_project_id = claimed_task_project_id
            elif (
                bool(getattr(peak_verdict, "hold", False))
                and peak_candidate_determined
                and peak_candidate_id is not None
            ):
                # The HOLD receipt is emitted only when the gate HELD:
                # the verdict is resolved PRE-decision and is exact here
                # (unlike the background lane's disclosed post-decision
                # re-read approximation), so the conjunct is exact — no
                # false peak-hold signal for a candidate blocked by
                # another guard (e.g. the queue-awareness guard).
                peak_decision = "hold"
                peak_receipt_job_id = peak_candidate_id
                peak_receipt_project_id = peak_candidate_project_id

            # D-1 UNDER-REPORTING CONSEQUENCE: because the count is a
            # post-decision re-read, a genuine hold can be UNDER-REPORTED
            # (no receipt emitted) when the re-read count has moved below
            # the bound even though the claim held. Closing that gap
            # would require a pre-claim read, which would move the probe
            # in front of the decision it reports on; the probe stays
            # post-decision and report-only, and the gap is named here.
            #
            # THE COUNT IS READ ONLY WHEN THE RECEIPT WILL BE EMITTED
            # (bg-claim-gate-parity, commit 10, 2026-12-09 — item 2).
            #
            # The count is an UNCAPPED union count over the whole fleet:
            # it is the most expensive statement in the claim path. It
            # used to run on EVERY claim — including the ORDINARY ones,
            # which never emit a background receipt at all. "Background-
            # only means it" is now true in the CODE as well as in the
            # contract: an ordinary claim (one that took a NON-background
            # row, or one that took nothing with no background candidate
            # waiting) issues NO count query.
            background_admission_count: int | None = None
            if background_decision is not None:
                background_admission_count = (
                    self._read_background_admission_count(
                        conn, windowed=background_count_windowed
                    )
                )

        # ── The BACKGROUND admission RECEIPT (M1 / F-RECEIPT-1) ───────
        # EMITTED AFTER THE BRANCH AND AFTER THE COMMIT: the receipt can
        # never describe a state the claim did not take, and never a
        # state that was rolled back.
        #
        # BACKGROUND-ONLY: an ORDINARY task must not emit a background
        # receipt. The receipt fires when a BACKGROUND candidate was
        # actually ADMITTED (the claimed row carries ``is_background``)
        # or actually HELD — where a HOLD now ALSO requires that a
        # BACKGROUND candidate EXISTED (commit 7, 2026-12-08).
        #
        # THE HOLD ATTRIBUTION GUARD: before it, an ordinary-only fleet
        # (or a fleet with nothing claimable at all) emitted a HOLD
        # WARNING on every unsuccessful claim whose count exceeded the
        # bound. At the default ``B = 0`` that meant a WARNING per
        # ordinary claim misclaiming a background hold. The receipt is
        # the background lane's ONLY persisted evidence of a real hold,
        # so a false positive per ordinary claim destroys it.
        #
        # THE ATTRIBUTION IS THE BRANCH (B7, commit 9, 2026-12-09):
        # **a background candidate existed AND the claim took nothing.**
        #
        # THE COUNT CONJUNCT IS GONE. At the reviewed HEAD the HOLD
        # branch ALSO required ``count > bound``, which made the
        # decision PARTLY count-derived — and the comment claiming
        # "never re-derived from the count here" was therefore FALSE
        # (a comment claiming a property the code does not have is the
        # same class of defect as a false docstring). Dropping the
        # conjunct makes the comment TRUE and closes the residual the
        # review named: a GENUINE background hold whose re-read count
        # had fallen to ``<= bound`` emitted NO receipt at all (the
        # hold was real, the re-read count had moved, and the receipt
        # stayed silent).
        #
        # WHAT THE RECEIPT NOW MEANS: "a background candidate was
        # waiting and the claim did not admit it". It is NOT per-gate
        # blocker attribution — the threshold was a POSSIBLE blocker,
        # and the cited count is a same-transaction READ (it may be
        # at or below the bound).
        #
        # THE DECISION IS DERIVED FROM THE ROW / THE BRANCH — never
        # re-derived from the count here. The ADMIT branch stays
        # row-derived; the HOLD branch requires the candidate-identity
        # probe (and a probe that could not determine anything emits NO
        # receipt at all).
        if background_decision is not None:
            self._emit_background_admission_receipt(
                bound=background_bound,
                count=background_admission_count,
                decision=background_decision,
                job_id=background_receipt_job_id,
                project_id=background_receipt_project_id,
            )

        # ── The PEAK admission RECEIPT (M1 / F-RECEIPT-1) ──────────
        # EMITTED AFTER THE BRANCH AND AFTER THE COMMIT. Mirror of the
        # background receipt above. The peak receipt carries the
        # window/hour from the resolved verdict instead of count/bound.
        # Never emit when no peak-gated candidate was involved (an
        # ordinary-only fleet stays silent).
        if peak_decision is not None:
            _peak_hours.emit_peak_receipt(
                logger,
                verdict=peak_verdict,
                gate="claim",
                job_id=peak_receipt_job_id,
                project_id=peak_receipt_project_id,
                level=(
                    logging.WARNING if peak_decision == "hold" else logging.INFO
                ),
            )

        if claimed_task is None:
            return None

        # Additive reconciler pass (Site 1: claim). Runs AFTER the claim
        # commits so the Task snapshot the reconciler reads reflects the
        # newly-claimed row. CATCH per increment1-plan §5.1 — blocking the
        # claim on a mirror desync would deadlock the worker pool, because
        # the claim path is the only path that can eventually retry the
        # reconciliation. The reconciler's writes already ran (or
        # correctly no-op'd); the exception is diagnostic. Log at WARNING
        # with ``work_id`` so desyncs are diagnosable in production
        # telemetry.
        # Claim-time reconciliation is defense-in-depth; the primary orphan
        # prevention is via cascade + periodic sweep (reconcile_drift_states).
        # If an orphaned JobItem blocks the claim query, the reconciler never
        # fires here — but the periodic sweep catches any orphans the
        # event-driven paths miss.
        try:
            self.reconcile_turn_mirror(claimed_task.work_id)
        except InvalidTransitionError as e:
            logger.warning(
                "Reconciler invariant violation after claim for work_id=%s: %s",
                claimed_task.work_id,
                e,
            )

        return claimed_task

    def _active_jobitem_with_inflight_task_sql(
        self, job_alias: str, exclude_task_alias: str | None = None
    ) -> str:
        """Single-source-of-truth simplified cross-system predicate.

        Post-Increment 2, orphan reconciliation belongs to
        ``reconcile_turn_mirror``. Active JobItems block only while their
        backing Task is in flight. The WAITING_CHILDREN exception is retained
        because those JobItems intentionally semaphore child-completion reports.
        Both claim and busy-probe gates call this helper (P1/F11 invariant).

        Self-deadlock fix (2026-08-02): the guard checks for OTHER in-flight
        work for this instance; the candidate task being claimed/inspected
        must NOT count itself as evidence of in-flight work. Without the
        exclusion, ``claim_pending_task`` would match the candidate task's
        own backing JobItem (linkage contract: ``JobItem.job_id ==
        Task.work_id``) and the claim would be blocked forever.

        Args:
            job_alias: The ``job_queue_items`` table alias used by the
                caller (e.g. ``"j"`` in ``claim_pending_task``,
                ``"j_running"`` in ``has_pending_tasks_blocked_by_busy_instance``).
            exclude_task_alias: When provided, append
                ``AND t.id != {exclude_task_alias}.id`` to the EXISTS
                subquery so the candidate task row (correlated via its
                primary key) is excluded from the in-flight check. Pass
                the outer query's task-table alias (e.g. ``"task"``,
                ``"t_pending"``).
        """
        # Self-deadlock fix (2026-08-02): when the caller is evaluating a
        # candidate task (claim) or a candidate pending task (busy-probe),
        # the EXISTS subquery would otherwise match the candidate's own
        # row — because the linkage contract guarantees
        # ``JobItem.job_id == Task.work_id`` for the candidate. Exclude
        # the candidate by primary key (precise — work_id could collide
        # in edge cases; id is unique).
        exclusion_clause = (
            f"      AND t.id != {exclude_task_alias}.id\n"
            if exclude_task_alias is not None
            else ""
        )
        return (
            f"EXISTS (\n"
            f"    SELECT 1 FROM task t\n"
            f"    WHERE t.work_id = {job_alias}.job_id\n"
            f"      AND t.status IN (:status_pending, :status_running, :status_paused)\n"
            f"{exclusion_clause}"
            f")\n"
            f"AND (i.status IS NULL OR i.status != :status_waiting_children)"
        )

    def requeue_task_with_backoff(
        self, task_id: int, min_delay_seconds: float = 0.5, max_delay_seconds: float = 2.0
    ) -> Task | None:
        """Re-queue a RUNNING task back to PENDING with a jittered backoff.

        Like ``requeue_task`` but sets ``next_retry_at`` to
        ``now + uniform(min, max)`` so the task is not eligible for
        re-claim until that time. ``claim_pending_task`` already
        filters on ``next_retry_at <= now_str``, so the worker poll
        will see the task as "not yet ready" and move on to a
        different pending task. This prevents a tight CPU spin when
        a sibling MESSAGE job holds the lease for minutes at a
        time and the worker would otherwise re-claim the same task
        immediately, re-run, hit contention again, and re-queue —
        looping at the speed of the DB.

        The delay is stored as a string in the same format
        ``claim_pending_task`` parses (ISO-8601 with fractional
        seconds and timezone offset).

        Atomicity: same as ``requeue_task`` — the UPDATE is
        conditional on ``status='running'``. A task that was
        concurrently completed/failed/cancelled is left alone.

        Args:
            task_id: The Task ID to re-queue.
            min_delay_seconds: Lower bound for the jittered delay.
            max_delay_seconds: Upper bound for the jittered delay.

        Returns:
            The updated Task in PENDING status, or None if the task
            was not in RUNNING status when we tried to re-queue.
        """
        import random
        delay = random.uniform(min_delay_seconds, max_delay_seconds)
        next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
        next_retry_at_str = (
            next_retry_at.strftime("%Y-%m-%dT%H:%M:%S.%f")
            + next_retry_at.strftime("%z")
        )
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    """
                    UPDATE task
                    SET status = :status_pending,
                        worker_id = NULL,
                        started_at = NULL,
                        last_heartbeat_at = NULL,
                        next_retry_at = :next_retry_at
                    WHERE id = :task_id
                      AND status = :status_running
                    RETURNING id
                    """
                ),
                {
                    "task_id": task_id,
                    "status_pending": TaskStatus.PENDING.value,
                    "status_running": TaskStatus.RUNNING.value,
                    "next_retry_at": next_retry_at_str,
                },
            )
            row = result.first()
            if row is None:
                return None
            # Don't notify workers — the task is intentionally not
            # claimable yet, and a wake-up would just be ignored
            # (claim_pending_task will skip it on next_retry_at).
            # Notify the next time something else makes the task
            # claimable (e.g. a manual clear, a sibling completion).
            return self.get(task_id)

    def update_heartbeat(self, task_id: int) -> bool:
        """Update a task's heartbeat timestamp.

        Called by the worker's heartbeat thread every
        ``task_heartbeat_interval_seconds`` while the task is being
        processed. The recovery service reads this column to distinguish
        a live task (heartbeat fresh) from a crashed one (heartbeat stale).

        The UPDATE is atomic and conditional on status='running' — a task
        that has been CANCELLED or COMPLETED by recovery while the
        heartbeat thread was racing will not have its heartbeat
        refreshed, and the worker will see the cancellation on its
        next read of the task.

        Args:
            task_id: ID of the task to heartbeat.

        Returns:
            True if the heartbeat was applied, False if the task no
            longer exists or is no longer RUNNING.
        """
        # Naive-UTC digits for the naive last_heartbeat_at column
        # (DC-A fix: aware binds render in the PG session TimeZone).
        now = now_utc_naive()
        with self.engine.begin() as conn:
            result = conn.execute(
                text("""
                    UPDATE task
                    SET last_heartbeat_at = :now
                    WHERE id = :id
                    AND status = :status_running
                """),
                {
                    "now": now,
                    "id": task_id,
                    "status_running": TaskStatus.RUNNING.value,
                },
            )
            return result.rowcount > 0

    def backfill_heartbeats(self) -> int:
        """Backfill last_heartbeat_at = started_at for tasks that lack it.

        Run on startup so that tasks inserted by older code paths
        (before last_heartbeat_at existed) aren't immediately flagged as
        stale by the recovery service. Also covers the rare case of a
        daemon restart while tasks are in flight.

        Returns:
            Number of rows backfilled.
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text("""
                    UPDATE task
                    SET last_heartbeat_at = COALESCE(started_at, created_at)
                    WHERE last_heartbeat_at IS NULL
                    AND status = :status_running
                """),
                {"status_running": TaskStatus.RUNNING.value},
            )
            return result.rowcount

    def _row_to_task(self, row) -> Task:
        """Convert a database row to a Task object.

        Direct attribute access: every column referenced here MUST be
        present on ``row``. The prior ``hasattr`` fallbacks for
        ``work_id`` (random UUID) and ``is_deferred`` (False) silently
        masked migration gaps — a row from a missing-column DDL would
        yield a Task with a random work_id, breaking the
        unique-indexed virtual-job correlation. Letting ``AttributeError``
        surface makes migration gaps immediately debuggable. The
        ``bool()`` coercion on ``cancel_requested`` / ``retry_scheduled``
        is kept because INTEGER 0/1 (SQLite) and BOOLEAN false/true
        (PostgreSQL) both coerce to proper Python bools inside
        ``Task()``'s Pydantic validator; tests rely on ``is True`` /
        ``is False`` for those flags.

        Args:
            row: Raw database row from UPDATE-RETURNING query.

        Returns:
            Task object.
        """
        return Task(
            id=row.id,
            task_type=row.task_type,
            instance_id=row.instance_id,
            message_id=row.message_id,
            work_id=row.work_id,
            status=row.status,
            worker_id=row.worker_id,
            retry_count=row.retry_count if hasattr(row, 'retry_count') else 0,
            next_retry_at=row.next_retry_at if hasattr(row, 'next_retry_at') else None,
            cancel_requested=bool(row.cancel_requested) if hasattr(row, 'cancel_requested') else False,
            cancel_requested_at=row.cancel_requested_at if hasattr(row, 'cancel_requested_at') else None,
            retry_scheduled=bool(row.retry_scheduled) if hasattr(row, 'retry_scheduled') else False,
            is_deferred=row.is_deferred,
            is_background=row.is_background,
            result=row.result,
            error=row.error,
            created_at=row.created_at,
            started_at=row.started_at,
            completed_at=row.completed_at,
            last_heartbeat_at=row.last_heartbeat_at if hasattr(row, 'last_heartbeat_at') else None,
        )

    # --------------------------------------------------------
    # UPDATE STATUS
    # --------------------------------------------------------

    def complete_task(self, task_id: int, result: dict[str, Any]) -> Task | None:
        """Mark task as completed with result.

        Phase 4a (D8 chokepoint, increment3-plan §6.5): this method is
        a THIN WRAPPER around the ``CompleteTurn`` named transition.
        The transition owns the atomic UPDATE on the task row; the
        chokepoint then delegates to ``reconcile_turn_mirror`` to
        update the 7 mirror tables in a SEPARATE post-commit
        transaction (matching the production invocation pattern in
        ``daemon/services/job_feedback_observer.py:3410`` — the
        reconciler opens its own ``engine.begin()``, it does NOT share
        the caller's transaction).

        Behavioral notes for Phase 4a (zero behavior change, C6 fix):

          * ``_resolve_work_id`` (no-op read) uses
            ``engine.connect()`` (not a session) so it doesn't acquire
            a SQLite write lock — file-backed test engines can
            serialise aggressively across connections
            (regression in ``test_heartbeat_rejects_completed_task``
            if a heavyweight session was opened).
          * The transition's atomic UPDATE on ``task`` is followed by
            a follow-up UPDATE for the auxiliary columns (``result``,
            ``completed_at``) — both inside the SAME
            ``engine.begin()`` so a crash mid-wrapper leaves no
            half-written terminal row.
          * Mirror reconciliation (``reconcile_turn_mirror``) runs in
            a SEPARATE ``engine.begin()`` AFTER the task UPDATE
            commits. This matches the established pattern in the
            cascade helpers.

        Returns ``None`` if the task was not found OR was already in
        a terminal status (the transition's ``WHERE status='running'``
        guard makes the UPDATE no-op for terminal tasks). Callers
        handle ``None`` as "already transitioned by another worker".

        Args:
            task_id: Task ID.
            result: Result dictionary to store.

        Returns:
            Updated Task object or None if not found or already transitioned.
        """
        work_id = self._resolve_work_id(task_id)
        if work_id is None:
            return None

        # Naive-UTC digits for the naive completed_at column (DC-A fix).
        now = now_utc_naive()
        result_json = json.dumps(result)

        with self.engine.begin() as session:
            # Read prior status INSIDE the same transaction so the
            # transition's ``WHERE status='running'`` guard is honored
            # exactly when it actually fires (idempotency for
            # already-terminal tasks returns None).
            prior_row = session.execute(
                text("SELECT status FROM task WHERE id = :id"),
                {"id": task_id},
            ).first()
            if prior_row is None:
                return None
            if prior_row[0] != TaskStatus.RUNNING.value:
                # Already terminal (or pending/paused); the transition
                # would no-op, so return None to preserve the original
                # semantic.
                return None

            transition = CompleteTurn(
                work_id=work_id,
                result=result,
                task_repo=self,
            )
            # Invoke the transition's atomic UPDATE directly without
            # its built-in ``_reconcile()`` — the reconciler opens its
            # OWN ``engine.begin()``, which on file-based SQLite
            # serialises against the outer transaction's held write
            # lock ("database is locked" regressions in
            # ``test_heartbeat_rejects_completed_task``). We instead
            # run ``reconcile_turn_mirror`` ourselves AFTER the outer
            # transaction commits — same shape as the post-commit
            # pattern in ``daemon/services/job_feedback_observer.py:3410``.
            transition._write(session, "completed", "running")
            # Auxiliary writes (must run inside the same transaction as
            # the transition's UPDATE so a crash mid-wrapper leaves no
            # half-written terminal row). The reconciler-owned mirror
            # updates (mirrors 2-8) run AFTER this transaction commits,
            # in their own engine.begin() — see below.
            session.execute(
                text(
                    "UPDATE task "
                    "SET result = :result, "
                    "    completed_at = :completed_at "
                    "WHERE id = :task_id AND status = :status_completed"
                ),
                {
                    "task_id": task_id,
                    "status_completed": TaskStatus.COMPLETED.value,
                    "result": result_json,
                    "completed_at": now,
                },
            )
            row = session.execute(
                text("SELECT * FROM task WHERE id = :id"),
                {"id": task_id},
            ).fetchone()
            if row is None:
                return None
            updated = self._row_to_task(row)
        # Transition committed above. Now reconcile all 7 mirror
        # tables in a separate post-commit transaction (matches the
        # pattern in daemon/services/job_feedback_observer.py:3410).
        # NOTE: reconcile_turn_mirror opens its own engine.begin();
        # calling it INSIDE the transition transaction above would
        # double-up connections and trip SQLite file-based locking.
        try:
            self.reconcile_turn_mirror(work_id)
        except InvalidTransitionError as e:  # pragma: no cover - invariant trip
            logger.warning(
                "Reconciler invariant violation after complete_task "
                "for task_id=%s work_id=%s: %s",
                task_id, work_id, e,
            )

        # Notify workers that a pending task may now be claimable.
        self._notify_pending_task()

        return updated

    def fail_task(self, task_id: int, error: str) -> Task | None:
        """Mark task as failed with error message.

        Phase 4a (D8 chokepoint, increment3-plan §6.5): this method is
        a THIN WRAPPER around ``AbortTurn(reason='failed')``. The
        transition owns the atomic UPDATE + mirror reconciliation
        (delegated to ``reconcile_turn_mirror``).

        **B1 critical**: ``fail_task`` MUST route through
        ``AbortTurn(reason='failed')`` — NOT ``reason='cancelled'`` —
        so the task discriminator survives into the JobItem
        ``terminal_reason`` mirror. A regression that routed this
        through ``reason='cancelled'`` would lose the failure
        discriminator and corrupt observability (jobs that genuinely
        failed would appear as cancellations).

        Atomic UPDATE with WHERE status=running guard + mirror
        reconciliation: the named transition handles both. Returns
        ``None`` if the task was not found OR was already in a
        terminal status. Callers handle ``None`` as "already
        transitioned by another worker".

        Args:
            task_id: Task ID.
            error: Error message.

        Returns:
            Updated Task object or None if not found or already transitioned.
        """
        work_id = self._resolve_work_id(task_id)
        if work_id is None:
            return None

        # Naive-UTC digits for the naive completed_at column (DC-A fix).
        now = now_utc_naive()

        with self.engine.begin() as session:
            # Read prior status INSIDE the same transaction so we know
            # whether the transition will actually flip status='running'
            # → 'failed'. The transition's guard
            # ``WHERE work_id=:work_id AND status='running'`` no-ops
            # for non-running tasks; matching the original semantic,
            # we return ``None`` in that case (idempotent re-fail is
            # a no-op).
            prior_row = session.execute(
                text("SELECT status FROM task WHERE id = :id"),
                {"id": task_id},
            ).first()
            if prior_row is None:
                return None
            if prior_row[0] != TaskStatus.RUNNING.value:
                # Already terminal (or pending/paused); the transition
                # would no-op, so we return None to match original
                # semantics. Idempotency: a second fail_task on an
                # already-failed task returns None.
                return None

            transition = AbortTurn(
                work_id=work_id,
                reason="failed",
                task_repo=self,
                error=error,
            )
            # See ``complete_task`` — call the transition's atomic
            # UPDATE directly so the reconciler's nested ``engine.begin()``
            # doesn't serialise against the outer transaction on
            # file-based SQLite. Mirror reconciliation happens
            # post-commit below.
            transition._write(session, "failed", "running")
            # Auxiliary writes inside the same transaction as the
            # transition (error / completed_at). Preserves the
            # pre-refactor single-UPDATE behavior.
            session.execute(
                text(
                    "UPDATE task "
                    "SET error = :error, "
                    "    completed_at = :completed_at "
                    "WHERE id = :task_id AND status = :status_failed"
                ),
                {
                    "task_id": task_id,
                    "status_failed": TaskStatus.FAILED.value,
                    "error": error,
                    "completed_at": now,
                },
            )
            row = session.execute(
                text("SELECT * FROM task WHERE id = :id"),
                {"id": task_id},
            ).fetchone()
            if row is None:
                return None
            updated = self._row_to_task(row)
        # Post-commit mirror reconciliation (matches the pattern in
        # daemon/services/job_feedback_observer.py:3410). The
        # reconciler opens its own engine.begin() — calling it inside
        # the transition transaction above would double-up connections
        # and trip SQLite file-based locking.
        try:
            self.reconcile_turn_mirror(work_id)
        except InvalidTransitionError as e:  # pragma: no cover - invariant trip
            logger.warning(
                "Reconciler invariant violation after fail_task "
                "for task_id=%s work_id=%s: %s",
                task_id, work_id, e,
            )

        # Notify workers (see complete_task for rationale).
        self._notify_pending_task()

        return updated

    def cancel_pending_tasks_for_instance(self, instance_id: str) -> int:
        """Cancel every PENDING ``task`` row for ``instance_id``.

        F12 fix (Phase 3, 2026-07-01): on retry, ``atomic_retry`` flips the
        JobItem back to ``queued`` and the orchestrator will call
        ``start_job`` to spawn a fresh instance/Task. A leftover PENDING
        retry child on the same ``instance_id`` from a previous
        failed-start path would otherwise survive — ``claim_pending_task``'s
        per-instance guard blocks only RUNNING tasks, not PENDING ones, so
        the stale PENDING and the fresh retry Task can both become
        claimable and contest the same LangGraph checkpoint (the
        ``graph.astream`` call drives writes to the Postgres checkpointer
        keyed on ``thread_id`` which is the ``instance_id``; two
        concurrent streams shadow each other's channel writes).

        The cancellation here is **best-effort** — it transitions stale
        PENDING tasks to CANCELLED so the next ``claim_pending_task`` will
        ignore them, but does NOT touch RUNNING tasks (those are protected
        by ``claim_pending_task``'s per-instance guard already, and a
        concurrent RUNNING task is by definition a sibling that's
        legitimately executing — killing it would be a regression). The
        RUNNING case is handled separately by F10 / recovery paths.

        Atomic SQL UPDATE with a row-count return: the WHERE clause
        matches ``status = 'pending'`` only, so a RUNNING task on the
        same instance (which would be a sibling still executing) is
        never touched. The UPDATE is a single-statement transaction so
        the transition is race-free against concurrent
        ``claim_pending_task`` calls — the row-level write lock on the
        candidate row (acquired by the candidate's UPDATE … SET
        status='running') serialises with this bulk UPDATE.

        Args:
            instance_id: The instance whose stale PENDING tasks should
                be cancelled before retry re-admission.

        Returns:
            Number of PENDING task rows transitioned to CANCELLED. Zero
            is a valid no-op (instance had no PENDING tasks, or they
            were already claimed/cancelled by a concurrent caller).
        """
        # Naive-UTC digits for the naive cancel_requested_at column
        # (DC-A fix).
        now = now_utc_naive()
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    """
                    UPDATE task
                    SET status = :status_cancelled,
                        cancel_requested = :cancel_requested_true,
                        cancel_requested_at = :now,
                        completed_at = :now
                    WHERE instance_id = :instance_id
                      AND status = :status_pending
                    """
                ),
                {
                    "instance_id": instance_id,
                    "status_cancelled": TaskStatus.CANCELLED.value,
                    "status_pending": TaskStatus.PENDING.value,
                    "cancel_requested_true": True,
                    "now": now,
                },
            )
            return result.rowcount

    # --------------------------------------------------------
    # RECOVERY
    # --------------------------------------------------------

    def find_stale_running_tasks(
        self,
        threshold_minutes: int = 15,
        boot_epoch: datetime | None = None,
    ) -> list[Task]:
        """Find tasks that have been running too long.

        Used for crash recovery to detect tasks that may have been
        abandoned by crashed workers.

        Liveness signal: the predicate is on ``last_heartbeat_at`` rather
        than ``started_at``, with a fallback to ``started_at`` for rows
        that have ``last_heartbeat_at IS NULL`` (e.g. legacy rows predating
        the heartbeat column, or rows that the startup backfill has not
        yet touched). A live task's heartbeat is updated every
        ``task_heartbeat_interval_seconds`` by the worker; a crashed task's
        heartbeat stops being updated, so the recovery service can
        distinguish them within the configured threshold (default 5 min)
        without false-positively flagging long-running live tasks.

        Stop-frozen heartbeat amnesty (incident r-20260929-170301-0cb2):
        ``boot_epoch`` clamps the effective last-beat floor to the daemon
        boot epoch, so startup recovery cannot instantly reap a task whose
        beat froze minutes before the boot (the promote-stop shape) — it
        reaps ~boot+threshold instead. ``None`` keeps pre-amnesty
        behavior. Same task-independent short-circuit as
        ``find_cancellable_tasks``: a daemon younger than the threshold
        has no stale evidence.

        Args:
            threshold_minutes: Minutes after which a running task is
                considered stale. Sized for *time since last heartbeat*,
                not *time since started*.
            boot_epoch: Naive-UTC daemon boot epoch
                (``daemon.services.boot_epoch.get_boot_epoch``), or None
                to disable the amnesty clamp.

        Returns:
            List of stale running tasks.
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # heartbeat/started digits.
        threshold = now_utc_naive() - timedelta(minutes=threshold_minutes)

        # Amnesty arm — see docstring. max(beat, boot) < threshold
        # requires boot < threshold; a young daemon short-circuits.
        if boot_epoch is not None and boot_epoch >= threshold:
            return []

        with SQLModelSession(self.engine) as db_session:
            stmt = select(Task).where(
                Task.status == TaskStatus.RUNNING.value,
                # COALESCE falls back to started_at for legacy rows.
                func.coalesce(Task.last_heartbeat_at, Task.started_at) < threshold,
                # Skip tasks belonging to paused/terminated instances: pause
                # intentionally leaves the task RUNNING so resume can continue
                # from the same row. Recovery must not auto-resume such tasks.
                Task.instance_id.notin_(
                    select(Instance.instance_id).where(
                        Instance.status.in_([
                            InstanceStatus.PAUSED.value,
                            InstanceStatus.TERMINATED.value,
                        ])
                    )
                ),
            )
            return list(db_session.exec(stmt))

    def reset_stale_tasks(self, threshold_minutes: int = 15) -> int:
        """Reset stale running tasks to pending status.

        Used for crash recovery to make abandoned tasks available again.

        Liveness signal: predicate is on ``COALESCE(last_heartbeat_at,
        started_at)`` so live long-running tasks aren't reset.
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # heartbeat/started digits.
        threshold = now_utc_naive() - timedelta(minutes=threshold_minutes)
        count = 0

        with SQLModelSession(self.engine) as db_session:
            stmt = text("""
                UPDATE task
                SET status = :status_pending,
                    worker_id = NULL,
                    started_at = NULL
                WHERE status = :status_running
                AND COALESCE(last_heartbeat_at, started_at) < :threshold
            """)

            result = db_session.exec(stmt, params={
                "status_pending": TaskStatus.PENDING.value,
                "status_running": TaskStatus.RUNNING.value,
                "threshold": threshold,
            })

            count = result.rowcount
            db_session.commit()
            return count

    # --------------------------------------------------------
    # STATS
    # --------------------------------------------------------

    def get_pending_count(self) -> int:
        """Count pending tasks.

        Returns:
            Number of pending tasks.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = select(func.count()).select_from(Task).where(
                Task.status == TaskStatus.PENDING.value
            )
            return db_session.exec(stmt).one()

    def count_pending_and_running_by_instance_ids(
        self, instance_ids: list[str]
    ) -> dict[str, dict[str, int]]:
        """Grouped count of PENDING + RUNNING tasks per instance — ONE batched query.

        Backs the ``subtree_status`` tool (#5, agent-instance-tools
        follow-up; #4 stability-backlog row 4, Finding-3) — the tool
        now emits TWO counts per row (``queued`` + ``running``) so a
        busy RUNNING child does not render as 0. ONE batched GROUP BY
        over the whole subtree instead of N per-instance lookups; both
        counts ride the same SELECT, same ``NOT EXISTS`` guard, same
        DB round-trip.

        Read model choice: agent-to-agent dispatch (``send_message`` →
        ``enqueue_message``, ``instance_messaging.py:1472``) inserts
        Task rows directly (D13 — Task is the dispatch primitive)
        WITHOUT JobItems, and JobItem.instance_id is bound at enqueue
        time (``instance_messaging.py:2060-2077`` →
        ``job_queue_service.py:803-815``), not at claim time. The
        ``task`` table is therefore the authoritative work read model
        for subtree overviews; ``job_queue_items`` would miss
        agent-to-agent sends entirely (JAFP: only the 4 public entry
        points create JobItems).

        Terminal-job orphan guard (reviewer Finding 1, 2026-08-28):
        JobItem terminal-write paths (``JobQueueService.cancel_job`` →
        ``_finalize_terminal``, and ``_finalize_job_db_sync``) update
        ONLY ``job_queue_items``; the paired Task stays ``pending``
        until the drift reconciler runs (60s loop,
        ``min_pending_age_seconds=300``). Without this guard the
        read-side window up to ~5 min showed ``pending=N`` while
        actionable work was 0. The ``NOT EXISTS`` clause below
        mirrors the terminal predicate in
        ``has_active_non_deferred_work`` at
        terminal-JobItem predicate (job_id == work_id, admission_state IN (DONE, DEAD), deleted_at IS NULL) — same
        (``job_queue_items.job_id = task.work_id``) and same
        terminal-state set (``DONE``, ``DEAD``). Tasks with NO paired
        JobItem at all — agent-to-agent direct dispatch via
        ``send_message`` → ``enqueue_message`` (JAFP) — have no
        matching ``job_queue_items`` row, so ``NOT EXISTS`` is true
        and they STILL COUNT (they are genuinely claimable). The
        guard closes the read-side window instantly; the reconciler
        remains the writer-side cleanup (orphan row eventually
        marked terminal on the next reconcile pass). The guard
        applies to BOTH buckets deliberately (RUNNING + terminal
        JobItem = crash orphan between the job's terminal write and
        task reconciliation, not a live child).

        Both ``status='pending'`` (queued) and ``status='running'``
        are counted in their respective columns via conditional
        aggregation (``COUNT(CASE WHEN status=… THEN 1 END)``) — the
        ``WHERE status IN ('pending', 'running')`` filter scopes the
        work; the conditional splits the bucket. PAUSED tasks belong
        to a paused instance (the instance's own ``status`` column
        already surfaces that state to the tool) and are NOT counted
        here.

        Read-only: no writes, no transitions, no lock acquisition.

        Args:
            instance_ids: The instance IDs to group-count. Duplicates
                are collapsed by the GROUP BY. Instances with zero
                pending AND zero running tasks are OMITTED from the
                result — callers default to
                ``{"pending": 0, "running": 0}`` via ``dict.get``.

        Returns:
            ``{instance_id: {"pending": N, "running": M}}`` for
            instances with at least one PENDING or RUNNING task.
            Empty input short-circuits to ``{}`` without a DB
            round-trip.
        """
        if not instance_ids:
            return {}
        # Terminal-job orphan guard — see docstring above. The
        # correlated ``NOT EXISTS`` is the same predicate the sibling
        # ``has_active_non_deferred_work`` uses (repository.py:
        # 2443-2448): match by ``job_id == work_id``, restrict to
        # terminal ``admission_state`` (``DONE`` / ``DEAD``), and
        # ignore soft-deleted JobItem rows. Tasks whose paired
        # JobItem is still ``QUEUED`` or ``ACTIVE`` are unaffected —
        # the guard only fires on terminal mirrors, which is the
        # exact drift window we close. One batched query, no N+1, no
        # Python-side filtering.
        terminal_jobitem_subq = (
            select(literal(1))
            .where(
                col(JobItem.job_id) == Task.work_id,
                col(JobItem.admission_state).in_([
                    AdmissionState.DONE.value,
                    AdmissionState.DEAD.value,
                ]),
                col(JobItem.deleted_at).is_(None),
            )
        )
        with SQLModelSession(self.engine) as db_session:
            stmt = (
                select(
                    Task.instance_id,
                    # Conditional aggregation: ``COUNT(CASE WHEN … THEN
                    # 1 END)`` — ``COUNT`` skips NULLs, so non-matching
                    # rows contribute 0 to the bucket. Two counts in
                    # one GROUP BY pass; the ``WHERE status IN
                    # ('pending','running')`` predicate scopes the
                    # input to the two buckets we care about (PAUSED
                    # tasks excluded — see docstring).
                    func.count(
                        case((Task.status == TaskStatus.PENDING.value, 1))
                    ).label("pending"),
                    func.count(
                        case((Task.status == TaskStatus.RUNNING.value, 1))
                    ).label("running"),
                )
                .where(
                    col(Task.instance_id).in_(instance_ids),
                    col(Task.status).in_([
                        TaskStatus.PENDING.value,
                        TaskStatus.RUNNING.value,
                    ]),
                    ~exists(terminal_jobitem_subq),
                )
                .group_by(Task.instance_id)
            )
            rows = db_session.exec(stmt).all()
            return {
                iid: {"pending": int(pending), "running": int(running)}
                for iid, pending, running in rows
            }

    def count_pending_by_instance_ids(
        self, instance_ids: list[str]
    ) -> dict[str, int]:
        """Backward-compat wrapper: pending counts only (legacy shape).

        Delegates to :meth:`count_pending_and_running_by_instance_ids`
        and extracts the ``pending`` column. Preserves the v1
        ``Manager.count_pending_tasks_by_instance`` facade contract
        (``{instance_id: pending_count}``) without a separate DB
        round-trip — the wrapped query already issues ONE grouped
        SELECT.

        New callers should prefer
        :meth:`count_pending_and_running_by_instance_ids` directly
        (the ``subtree_status`` tool uses it to render BOTH ``queued``
        and ``running`` columns — stability-backlog row 4, Finding-3).

        Args:
            instance_ids: The instance IDs to group-count. Empty
                input short-circuits to ``{}``.

        Returns:
            ``{instance_id: pending_count}`` for instances with a
            pending count > 0.
        """
        combined = self.count_pending_and_running_by_instance_ids(
            instance_ids
        )
        # Preserve the v1 "only positive counts" semantics — the old
        # query had ``status == 'pending'`` and GROUP BY naturally
        # omitted zero-count groups; the new combined query includes
        # running-only instances. The wrapper re-imposes the v1
        # ``> 0`` filter so callers see the legacy ``{iid: count}``
        # shape with the same set membership.
        return {
            iid: counts["pending"]
            for iid, counts in combined.items()
            if counts["pending"] > 0
        }

    def has_pending_tasks_blocked_by_busy_instance(self) -> bool:
        """Return whether pending work is held by an in-flight sibling.

        The task-level RUNNING guard and shared JobItem predicate mirror
        ``claim_pending_task``. JobItems block only when their backing Task is
        PENDING, RUNNING, or PAUSED; the reconciler owns orphan cleanup. The
        WAITING_CHILDREN exception remains part of the shared predicate.

        claim-gate-sibling-deadlock (council rework 2026-10-04,
        FOLD-IN 5): the JobItem subquery now excludes
        ``job_type='message'`` to MATCH the ``claim_pending_task``
        predicate. Without this exclusion the diagnostic would
        over-report "blocked by busy instance" for any instance
        holding ACTIVE message JobItems (the same production
        trigger the claim-gate relaxation fixed). Drift-trap
        fix — today the impact is diagnostics-only; tomorrow a
        consumer could gate recovery on this and reintroduce
        the deadlock via a different route.
        """
        with self.engine.begin() as conn:
            stmt = text(f"""
                SELECT 1
                WHERE EXISTS (
                    SELECT 1 FROM task t_pending
                    WHERE t_pending.status = :status_pending
                    AND (
                        EXISTS (
                            SELECT 1 FROM task t_running
                            WHERE t_running.status = :status_running
                            AND t_running.instance_id = t_pending.instance_id
                        )
                        OR EXISTS (
                            SELECT 1 FROM job_queue_items j_running
                            LEFT JOIN instances i ON j_running.instance_id = i.instance_id
                            -- Phase 3 admission-decision migration: mirrors
                            -- ``claim_pending_task`` — MUST use the SAME
                            -- predicate (see docstring above). The legacy
                            -- ``status = 'processing'`` excluded PAUSED
                            -- jobs that hold the lock
                            -- (admission_state='active'); the IN-list also
                            -- covers the B1 single-transaction window.
                            -- See ``_ACTIVE_JOB_IDS_SUBQUERY`` in
                            -- lock_repository.py for the canonical form.
                            -- claim-gate-sibling-deadlock (council rework
                            -- iteration 3, 2026-10-04, FOLD-IN 5): the
                            -- round-1 unconditional
                            -- ``j_running.job_type != 'message'``
                            -- filter is REPLACED with the same
                            -- STATE-DISCRIMINATED NOT EXISTS clause
                            -- as the claim_pending_task cross-system
                            -- guard above. Discriminator (audited in
                            -- T2): the backing task's STATE, not
                            -- job_type alone. Message JobItems with
                            -- backing Task PENDING (sibling-mirror
                            -- queued state) are excluded; backing
                            -- Task PAUSED/RUNNING (genuine in-flight
                            -- work) are NOT excluded. Drift-trap fix:
                            -- the diagnostic no longer over-reports
                            -- "blocked by busy instance" for any
                            -- instance holding ACTIVE message
                            -- JobItems whose backing task is the
                            -- sibling-mirror PENDING shape.
                            WHERE j_running.admission_state IN {active_admission_states_sql()}
                              AND j_running.instance_id = t_pending.instance_id
                              AND j_running.deleted_at IS NULL
                              AND NOT (
                                j_running.job_type = 'message'
                                AND EXISTS (
                                    SELECT 1 FROM task t_pending_mirror_running
                                    WHERE t_pending_mirror_running.work_id = j_running.job_id
                                      AND t_pending_mirror_running.status = 'pending'
                                )
                              )
                              -- Self-deadlock fix (2026-08-02): exclude the outer pending
                              -- task's own row from the in-flight check — otherwise the
                              -- guard matches the pending task's own backing JobItem
                              -- and reports the instance as blocked when it isn't.
                              AND {self._active_jobitem_with_inflight_task_sql("j_running", exclude_task_alias="t_pending")}
                        )
                    )
                )
                LIMIT 1
            """)
            row = conn.execute(stmt, {
                "status_pending": TaskStatus.PENDING.value,
                "status_running": TaskStatus.RUNNING.value,
                "status_paused": TaskStatus.PAUSED.value,
                "status_waiting_children": InstanceStatus.WAITING_CHILDREN.value,
            }).fetchone()
            return row is not None

    def has_active_non_deferred_work(self, project_id: str | None = None) -> bool:
        """Return True if there is any non-deferred in-flight task.

        Phase 3 Part B2 (2026-06-30, defer-seam bugfix Phase 1). The
        shared predicate backing the defer-queue idle gate: returns
        True iff at least one row exists in ``task`` with status
        ``pending``, ``running``, OR ``paused`` and ``is_deferred =
        false``. ``paused`` counts as non-idle (the pause-fix,
        2026-07-01): a paused instance is suspended-but-occupying, so
        the defer queue and maintenance must treat it as still-active
        work, not as a free admission slot. The gate is shared by:

        * :meth:`claim_pending_task` — folds the predicate into the
          atomic claim's inner SELECT so deferred candidates are held
          back while non-deferred work is active in the same project.
        * Job-queue call sites that admit deferred jobs into the
          dispatch queue (e.g. the project-scoped probe used by the
          defer-queue idle gate in
          ``daemon/services/job_queue_mgmt_service.py``) — they use
          this helper instead of re-implementing the same EXISTS
          query so the claim path and the admission probe never
          disagree.

        Args:
            project_id: Optional project scope.

              * ``project_id=None`` (default): system-wide probe — the
                project filter is omitted entirely. Any non-deferred
                in-flight task in any project triggers a True return.
                This is the conservative gate for the worker pool's
                claim path (it must never starve a non-deferred task
                in any project).
              * ``project_id="abc"``: only count tasks whose
                ``instance_id`` belongs to an instance in that project.
                Tasks whose instance has no ``instances`` row do not
                match the INNER JOIN and are excluded — consistent with
                the defer-queue idle gate's project resolution in
                :meth:`claim_pending_task` (which resolves a deferred
                candidate's project via ``instances`` and falls back
                to NULL when no row exists).

        Returns:
            True if at least one non-deferred RUNNING or PAUSED task
            exists (scoped per ``project_id``), OR a PENDING non-deferred
            task exists whose linked JobItem is NOT still queued
            (i.e. it is genuinely claimable). False otherwise.

        FIX 2A (idle-gate deadlock, 2026-08-10): a PENDING task whose
        linked JobItem is still ``admission_state='queued'`` is
        UNCLAIMABLE — the queue-awareness guard in
        :meth:`claim_pending_task` blocks it until the JobItem leaves
        the queued bucket. The pre-fix predicate counted such a task
        as active non-deferred work, which held the defer-queue idle
        gate forever and deadlocked the queue. The shared witness
        definition excludes that case while keeping the "claimable
        PENDING counts" semantics for direct-queue tasks (no JobItem at
        all → the exclusion is vacuous → still counted).

        SHARED DEFINITION (2026-12-08): the probe is no longer a
        hand-written pair of ``SELECT EXISTS`` statements — it renders
        the SAME task-side idle-witness predicate the atomic claim path
        folds into its DEFER gate (``_idle_predicate_sql
        .task_idle_witness_body``). The claim path used to carry an
        inline copy that lacked the FIX-2A and Phase-2 exclusions
        below, so the claim and the probe could disagree even though
        the code comment claimed they could not. The two are now one
        definition by construction.

        Dialect notes:
            * ``t.is_deferred = :is_deferred_false`` with a Python
              ``False`` bound parameter — matches the existing
              dual-driver pattern in :meth:`claim_pending_task` and
              :meth:`schedule_retry` so the boolean comparison works
              on both SQLite (INTEGER 0/1) and PostgreSQL (BOOLEAN
              false/true).
            * ``SELECT EXISTS(...)`` returns a single boolean column
              (0/1 on both backends) and is wrapped in ``bool()`` so
              the return type is invariant across drivers.
            * The status set is parameterised: ``running`` / ``paused``
              count as non-idle for the defer gate and maintenance
              (pause-fix, 2026-07-01) and ``pending`` counts only when
              the task is not excluded by the never-admitted /
              already-terminal JobItem rules above. Note this is
              deliberately NARROWER than
              :meth:`has_pending_tasks_blocked_by_busy_instance`, which
              answers a different question (is a pending task blocked
              by a *running* task) and must stay two-state.
        """
        with self.engine.begin() as conn:
            # ONE statement, rendered from the SHARED task-side idle
            # witness definition (``_idle_predicate_sql
            # .task_idle_witness_body``) — the same definition the atomic
            # claim path's folded DEFER gate consumes. Before this
            # change the probe ran TWO ``SELECT EXISTS`` statements
            # (running/paused branch + pending branch) and the claim path
            # carried an INLINE COPY of the predicate; the two copies
            # had already drifted (the inline copy lacked BOTH
            # exclusions below), which is what made the "the claim path
            # and the admission probe cannot disagree" comment false.
            # Collapsing the two branches into one rendered statement is
            # logically IDENTICAL to the old union — the running/paused
            # branch carries no queued-exclusion and the pending branch
            # carries both, so folding them into one disjunction with
            # the terminal-exclusion lifted to the top preserves the
            # truth table exactly. It is also ONE round-trip instead of
            # two.
            #
            # FIX 2A (idle-gate deadlock, 2026-08-10): a PENDING task
            # whose linked JobItem is still ``admission_state='queued'``
            # is UNCLAIMABLE — the queue-awareness guard in
            # :meth:`claim_pending_task` blocks it until the JobItem
            # leaves the queued bucket. Counting such a task as active
            # non-deferred work held the defer-queue idle gate forever
            # and deadlocked the queue. The exclusion mirrors the claim
            # guard so the predicate and the claim cannot disagree.
            #
            # Phase 2 defensive idle-gate (2026-08-11): exclude
            # RUNNING/PAUSED tasks whose linked JobItem is already
            # terminal (done/dead). Such a task is an orphan — Phase 1
            # reconciliation should have cleaned it up, but if a race,
            # transient DB failure, or pre-Phase-1 data left the task
            # row while the JobItem went terminal, counting it as
            # active work would block the defer-queue idle gate
            # forever. The NOT EXISTS subquery is the defense-in-depth
            # twin of Phase 1 reconciliation.
            #
            # The two NOT EXISTS clauses are COMPLEMENTARY and must stay
            # separate (W4/Reviewer C2): one excludes queued (pending
            # branch only), one excludes done/dead (every branch).
            # A task with NO linked JobItem row counts in EVERY branch
            # (both NOT EXISTS are vacuously true) — correct: a
            # direct-queue task with no JobItem is genuinely claimable.
            #
            # Project scope: ``project_id=None`` -> system-wide (no
            # scope conjunct); ``project_id="abc"`` -> the witness's
            # instance must belong to that project. The INNER JOIN on
            # ``instances`` means a task whose instance row is missing
            # is NOT a witness — unchanged.
            scope_sql = (
                ""
                if project_id is None
                else " AND i.project_id = :project_id"
            )
            stmt = text(
                task_idle_witness_exists(
                    task_alias="t",
                    instance_alias="i",
                    flag_column="is_deferred",
                    flag_bind=":is_deferred_false",
                    scope_sql=scope_sql,
                )
            )
            row = conn.execute(
                stmt,
                task_idle_witness_binds(
                    flag_bind=":is_deferred_false",
                    flag_value=False,
                    project_id=project_id,
                ),
            ).fetchone()
            return bool(row[0])

    def has_active_non_background_work(self, project_id: str | None = None) -> bool:
        """Return True if there is any non-background in-flight task.

        Phase 3 background-seam (2026-07-14): the shared predicate backing
        the background-queue idle gate. Sister query to
        :meth:`has_active_non_deferred_work` — the two gates share the
        SAME atomic claim SQL pattern (see
        :meth:`claim_pending_task` for the defer predicate this mirrors)
        so the claim path and the admission probe can never disagree.

        Defer-work inclusion (defer-leak bug fix, 2026-07-23):
        ``is_deferred`` is INTENTIONALLY NOT filtered out — a defer
        task MUST count as non-background work so it blocks the
        background gate. The defer predicate
        :meth:`has_active_non_deferred_work` excludes defer work
        (defer queues should not block themselves), but the
        background predicate excludes ONLY background work. They are
        not symmetric. ``TaskRepository.has_active_non_background_work``
        and :meth:`JobRepository.has_active_non_background_work` agree:
        defer work is non-background work and blocks the background
        gate.

        Scope difference from the defer predicate:

        * DEFER is **project-scoped** — a project's defer queue only
          waits for non-deferred work in the SAME project.
        * BACKGROUND is **system-wide** — a background task waits for
          non-background work across ALL projects. This is the
          documented scope asymmetry from
          ``feature/virtual-job-management-surface`` Phase 3 background
          seam (2026-07-14).

        The ``project_id`` parameter is accepted for signature symmetry
        with :meth:`has_active_non_deferred_work` but is **ignored** —
        the predicate is always system-wide. The parameter is preserved
        in the signature so callers that pass ``queue.project_id`` for
        symmetry with the defer path can do so without raising, and so
        ``getattr(task_repo, "has_active_non_background_work", None)``
        lookups in callers stay uniform.

        Returns:
            True if at least one ``is_background=false`` task exists
            with status ``running`` or ``paused`` across ANY project
            (defer tasks included), OR a PENDING ``is_background=false``
            task exists whose linked JobItem is NOT still queued
            (genuinely claimable); False otherwise.

        FIX 2A (idle-gate deadlock, 2026-08-10): a PENDING task whose
        linked JobItem is still ``admission_state='queued'`` is
        UNCLAIMABLE and must not count as active non-background work —
        otherwise the gate would stay wedged forever and the queue
        would deadlock. Mirrors the exclusion in
        :meth:`has_active_non_deferred_work`.

        SHARED DEFINITION (2026-12-08): this probe renders the SAME
        task-side idle-witness predicate the atomic claim path folds
        into its BACKGROUND gate (``_idle_predicate_sql
        .task_idle_witness_body``). The claim path used to carry an
        inline copy that lacked the FIX-2A and Phase-2 exclusions, so
        the claim and the probe could disagree even though the code
        comment claimed they could not. The two are now one definition
        by construction.

        Dialect notes mirror :meth:`has_active_non_deferred_work`
        exactly — Python ``False`` booleans as bound parameters so the
        comparison works on both SQLite (INTEGER 0/1) and PostgreSQL
        (BOOLEAN false/true), ``SELECT EXISTS(...)`` wrapped in
        ``bool()`` for a backend-invariant return type, and the
        parameterised status set (``running`` / ``paused``, plus
        ``pending`` subject to the never-admitted / already-terminal
        JobItem exclusions) so a paused instance counts as non-idle
        (matches the pause-fix semantics from 2026-07-01).
        """
        with self.engine.begin() as conn:
            # Background gate is ALWAYS system-wide (Phase 3 background
            # seam, 2026-07-14). Mark the parameter as intentionally
            # unused so a future reader does not silently add a project
            # filter without understanding the documented scope
            # asymmetry — background work waits across projects, not
            # within them.
            del project_id
            # ONE statement, rendered from the SHARED task-side idle
            # witness definition (``_idle_predicate_sql
            # .task_idle_witness_body``) — the same definition the
            # atomic claim path's folded BACKGROUND gate consumes, and
            # the same one the DEFER probe above uses (only the lane
            # flag differs). Before this change the probe ran TWO
            # ``SELECT EXISTS`` statements and the claim path carried an
            # INLINE COPY of the predicate; the copies had already
            # drifted (the inline copy lacked BOTH exclusions below),
            # which made the "the claim path and the admission probe
            # cannot disagree" comment false. Collapsing the two
            # branches into one rendered statement is logically
            # IDENTICAL to the old union (see the DEFER probe above for
            # the truth-table argument) and is ONE round-trip instead of
            # two.
            #
            # FIX 2A (idle-gate deadlock, 2026-08-10): mirror the
            # exclusion logic from
            # :meth:`has_active_non_deferred_work` — a PENDING task
            # whose linked JobItem is still ``admission_state='queued'``
            # is UNCLAIMABLE (the queue-awareness guard in
            # :meth:`claim_pending_task` blocks it) and must NOT count
            # as active non-background work. The exclusion is shared
            # with the defer predicate so the two cannot drift on the
            # deadlock case. RUNNING + PAUSED tasks always count
            # (unchanged); only the PENDING branch gets the exclusion.
            #
            # Phase 2 defensive idle-gate (2026-08-11): exclude
            # RUNNING/PAUSED tasks whose linked JobItem is already
            # terminal (done/dead). Same defense-in-depth as the defer
            # predicate — an orphaned task blocks the background-queue
            # idle gate forever if reconciliation missed it. See the
            # full rationale in has_active_non_deferred_work above.
            #
            # SCOPE: system-wide — NO project conjunct (the documented
            # asymmetry against the DEFER gate, which is project-scoped).
            # The INNER JOIN on ``instances`` means a task whose
            # instance row is missing is NOT a witness — unchanged.
            stmt = text(
                task_idle_witness_exists(
                    task_alias="t",
                    instance_alias="i",
                    flag_column="is_background",
                    flag_bind=":is_background_false",
                    scope_sql="",
                )
            )
            row = conn.execute(
                stmt,
                task_idle_witness_binds(
                    flag_bind=":is_background_false",
                    flag_value=False,
                ),
            ).fetchone()
            return bool(row[0])

    def count_non_background_witnesses(
        self, window_minutes: int | None = None
    ) -> int | None:
        """The count of DISTINCT RECENT non-background WORK ITEMS.

        THE SAME implementation (and therefore the SAME population) as
        :meth:`JobRepository.count_non_background_witnesses` — the
        shared module-level function
        ``job_queue.repository.count_recent_non_background_work_items``.
        Both repositories read the SAME population, so whichever one a
        gate happens to hold, the count is identical.

        THE POPULATION (R4, commit 6): the recency-windowed JOB-side
        witnesses (the background busy-set) UNION the recency-windowed
        TASK-side witnesses (the shared task-side idle-witness
        definition), DE-DUPLICATED BY WORK ITEM (a running unit is
        both a job row and a task row — the same ``work_id`` — and
        counts ONCE).

        WHY THE RECENCY WINDOW: Gate A's recency window IS the
        2026-11-24 starvation cure; an unbounded task-only count would
        silently remove it and make Gate A STRICTER than today.

        FAIL-CLOSED: the count is ``None`` when it cannot be
        determined (an enumeration overflow, an unreadable anchor, or a
        DB error). The caller MUST map ``None`` to HOLD — a returned
        ``0`` would mean "the fleet is idle" and would silently OPEN
        the gate.

        Returns:
            The count (an ``int`` >= 0), or ``None`` when it cannot be
            determined.
        """
        from daemon.repositories.job_queue.repository import (
            count_recent_non_background_work_items,
        )

        return count_recent_non_background_work_items(
            self.engine, window_minutes=window_minutes
        )

    def reconcile_terminal_task(self, work_id: str) -> int:
        """Reconcile an orphaned Task to terminal status when its linked
        JobItem is already terminal. Best-effort — caller wraps in try/except.

        Self-contained: the WHERE clause verifies the JobItem is terminal
        (admission_state IN 'done','dead' AND deleted_at IS NULL) before
        cancelling the Task. The call site does NOT need to pre-check.

        Guards against touching running tasks or already-terminal tasks:
        - Running tasks are excluded by the `status IN ('paused','pending')` guard.
        - Already-terminal tasks (completed/failed/cancelled) need no transition.
        - The AND EXISTS subquery ensures we only reconcile when the linked
          JobItem is truly terminal — prevents accidental cancellation of
          Tasks whose JobItem is still active/queued (pause-first crash recovery).

        Returns the count of updated rows (0 or 1 in normal operation).
        """
        # Naive-UTC digits for the naive cancel_requested_at /
        # completed_at columns (DC-A fix).
        now = now_utc_naive()
        with self.engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE task SET status = :status_cancelled,
                                cancel_requested = :cancel_requested_true,
                                cancel_requested_at = :now,
                                completed_at = :now
                WHERE work_id = :work_id
                  AND status IN (:status_paused, :status_pending)
                  AND EXISTS (SELECT 1 FROM job_queue_items ji
                              WHERE ji.job_id = task.work_id
                                AND ji.admission_state IN (:qi_done, :qi_dead)
                                AND ji.deleted_at IS NULL)
            """), {
                "status_cancelled": TaskStatus.CANCELLED.value,
                "cancel_requested_true": True,
                "now": now,
                "work_id": work_id,
                "status_paused": TaskStatus.PAUSED.value,
                "status_pending": TaskStatus.PENDING.value,
                "qi_done": AdmissionState.DONE.value,
                "qi_dead": AdmissionState.DEAD.value,
            })
            count = result.rowcount
        if count > 0:
            logger.info(
                "task.reconciled_to_cancelled",
                extra={"work_id": work_id, "count": count},
            )
        return count

    # --------------------------------------------------------
    # Phase 4: bad-state visibility + batch reconciliation
    # --------------------------------------------------------

    def count_bad_state_tasks(
        self,
        queue_id: str | None = None,
        project_id: str | None = None,
    ) -> int:
        """Count Tasks in bad state — paused/pending whose linked JobItem is terminal.

        "Bad state" definition is identical to Phase 1
        (:meth:`reconcile_terminal_task`) and Phase 2 (the defensive NOT
        EXISTS predicate in the idle gates): ``task.status IN
        ('paused','pending')`` AND a non-deleted ``job_queue_items`` row
        exists with ``jqi.job_id = task.work_id`` AND
        ``jqi.admission_state IN ('done','dead')``.

        Self-contained SYNC method using raw-SQL ``text()``. Optional
        ``queue_id`` and ``project_id`` filters (both on the JobItem side)
        scope the count to a single queue or project. With neither
        filter, returns the system-wide count.

        Uses ``COUNT(DISTINCT t.id)`` so a Task with two terminal JobItem
        rows (race / soft-delete + recreate) is counted once.

        Args:
            queue_id: Optional queue filter (``job_queue_items.queue_id``).
            project_id: Optional project filter
                (``job_queue_items.project_id``).

        Returns:
            Count of bad-state Task rows.
        """
        params: dict[str, Any] = {
            "status_paused": TaskStatus.PAUSED.value,
            "status_pending": TaskStatus.PENDING.value,
            "qi_done": AdmissionState.DONE.value,
            "qi_dead": AdmissionState.DEAD.value,
        }
        queue_clause = ""
        project_clause = ""
        if queue_id is not None:
            queue_clause = " AND jqi.queue_id = :queue_id"
            params["queue_id"] = queue_id
        if project_id is not None:
            project_clause = " AND jqi.project_id = :project_id"
            params["project_id"] = project_id
        stmt = text(f"""
            SELECT COUNT(DISTINCT t.id) FROM task t
            WHERE t.status IN (:status_paused, :status_pending)
              AND EXISTS (
                  SELECT 1 FROM job_queue_items jqi
                  WHERE jqi.job_id = t.work_id
                    AND jqi.admission_state IN (:qi_done, :qi_dead)
                    AND jqi.deleted_at IS NULL{queue_clause}{project_clause}
              )
        """)
        with self.engine.begin() as conn:
            row = conn.execute(stmt, params).fetchone()
        return int(row[0]) if row else 0

    def batch_reconcile_bad_state_tasks(
        self,
        queue_id: str | None = None,
        project_id: str | None = None,
    ) -> int:
        """Batch-reconcile ALL bad-state Tasks to CANCELLED.

        Mirrors the SET clause of Phase 1's :meth:`reconcile_terminal_task`
        exactly (status, cancel_requested, cancel_requested_at,
        completed_at) but operates on every matching row in a single
        UPDATE instead of one per ``work_id``. The WHERE clause is the
        same bad-state definition: ``status IN ('paused','pending')`` AND
        a non-deleted terminal JobItem exists.

        Idempotent: the WHERE clause only matches bad-state rows, so a
        second call after all rows are reconciled returns 0.

        Args:
            queue_id: Optional queue filter (``job_queue_items.queue_id``).
            project_id: Optional project filter
                (``job_queue_items.project_id``).

        Returns:
            Number of Task rows transitioned to CANCELLED
            (``result.rowcount``).
        """
        # Naive-UTC digits for the naive cancel_requested_at /
        # completed_at columns (DC-A fix).
        now = now_utc_naive()
        params: dict[str, Any] = {
            "status_cancelled": TaskStatus.CANCELLED.value,
            "cancel_requested_true": True,
            "now": now,
            "status_paused": TaskStatus.PAUSED.value,
            "status_pending": TaskStatus.PENDING.value,
            "qi_done": AdmissionState.DONE.value,
            "qi_dead": AdmissionState.DEAD.value,
        }
        queue_clause = ""
        project_clause = ""
        if queue_id is not None:
            queue_clause = " AND jqi.queue_id = :queue_id"
            params["queue_id"] = queue_id
        if project_id is not None:
            project_clause = " AND jqi.project_id = :project_id"
            params["project_id"] = project_id
        with self.engine.begin() as conn:
            result = conn.execute(text(f"""
                UPDATE task SET status = :status_cancelled,
                                cancel_requested = :cancel_requested_true,
                                cancel_requested_at = :now,
                                completed_at = :now
                WHERE status IN (:status_paused, :status_pending)
                  AND EXISTS (
                      SELECT 1 FROM job_queue_items jqi
                      WHERE jqi.job_id = task.work_id
                        AND jqi.admission_state IN (:qi_done, :qi_dead)
                        AND jqi.deleted_at IS NULL{queue_clause}{project_clause}
                  )
            """), params)
            count = result.rowcount
        if count > 0:
            # NB: structlog-style kwargs (`count=`, `queue_id=`, `project_id=`)
            # would crash stdlib ``Logger._log`` with
            # ``TypeError: Logger._log() got an unexpected keyword argument
            # 'count'``. stdlib only accepts ``exc_info``/``stack_info``/
            # ``stacklevel``/``extra`` as kwargs — positional %-args are the
            # local convention here (cf. lines 1193, 1664, 2164).
            logger.info(
                "task.reconciled_bad_state_batch count=%d "
                "queue_id=%s project_id=%s",
                count, queue_id, project_id,
            )
        return count

    def count_by_status(self) -> dict[str, int]:
        """Get count of tasks by status.

        Returns:
            Dictionary mapping status to count.
        """
        counts = {}
        with SQLModelSession(self.engine) as db_session:
            for status in TaskStatus:
                stmt = select(func.count()).select_from(Task).where(
                    Task.status == status.value
                )
                counts[status.value] = db_session.exec(stmt).one()
        return counts

    # --------------------------------------------------------
    # DELETE
    # --------------------------------------------------------

    def delete(self, task_id: int) -> bool:
        """Delete a task.

        Args:
            task_id: Task ID.

        Returns:
            True if deleted, False if not found.
        """
        with SQLModelSession(self.engine) as db_session:
            task = db_session.get(Task, task_id)
            if task is None:
                return False

            db_session.delete(task)
            db_session.commit()
            return True

    def delete_by_instance(self, instance_id: str) -> int:
        """Delete all tasks for an instance.

        Args:
            instance_id: Instance ID.

        Returns:
            Number of tasks deleted.
        """
        with SQLModelSession(self.engine) as db_session:
            stmt = sql_delete(Task).where(Task.instance_id == instance_id)
            result = db_session.exec(stmt)
            db_session.commit()
            return result.rowcount

    def clear_all(
        self,
        preserve_in_flight: bool = False,
        *,
        boot_epoch: Any = _BOOT_EPOCH_UNSET,
    ) -> int:
        """Delete tasks, optionally preserving resumable / in-flight work.

        Args:
            preserve_in_flight: When ``False`` (default) every task row is
                deleted — the legacy "nuclear wipe" used outside the
                startup path. When ``True``, only **backlog** work is
                discarded: tasks whose status is neither ``running`` nor
                ``paused``, AND whose ``work_id`` is not anchoring a
                non-terminal ``JobItem`` (admission_state IN
                ``'queued' / 'active'``). RUNNING tasks (in-flight,
                recovered by StaleTaskRecovery after restart), PAUSED
                tasks (suspended-but-resumable), and PENDING tasks that
                anchor a live JobItem are kept so that:

                  * the defer-queue idle gate
                    (``has_active_non_deferred_work``) still sees a
                    paused instance's task and blocks ``system_defer_queue``;
                  * a paused instance can still be resumed after restart;
                  * an ACTIVE JobItem whose driving Task is PENDING is
                    not orphaned by the boot-wipe (FP1 — occurrence
                    family: dev-boot-on-prod wipe was stranding live
                    JobItems whose only Task was PENDING; the legacy
                    preserve predicate missed the non-RUNNING / non-PAUSED
                    live anchor case).

                F-1 (durability-f1-f2 / phase1, plan §2, §13b): the
                preserve predicate gains a third arm — terminal task
                rows carrying an ``auto_continued_at`` marker whose
                owning instance is still non-terminal
                (``instances.status NOT IN TERMINAL_INSTANCE_STATUSES``)
                are preserved across the boot-wipe. This closes the
                F-1 wedge where a child mid-``discard_on_startup``
                terminal → ``Outcome(status='error', error=None)`` →
                ``_parent_errored=True`` flip stranded the next boot's
                auto-continue pass at ``candidates == 0``. The arm is
                gated by
                ``ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE`` (default
                ON; ``=0`` restores the exact pre-F-1 predicate).
                The composition with the terminalizer-side marker
                clearing (plan §13b, ``clear_task_auto_continued``)
                bounds the marker lifetime to instance lifetime.

                This is the mode the ``discard_on_startup`` startup hook
                uses: a clean backlog slate without orphaning resumable
                state.

            boot_epoch: Captured boot epoch (naive-UTC, ``None`` when
                capture failed). Consumed by the g8-discard wipe-level
                refusal (fail-closed on a live heartbeat at/after the
                epoch, or on ``None``) and by the per-row second arm.
                Passing ``None`` triggers the ``boot_epoch_unavailable``
                refusal when ``preserve_in_flight=True``.

        Returns:
            Number of tasks deleted.
        """
        # PP1-adjacent (2026-10-03, report-delivery-bug-family) —
        # JOURNAL the doomed-id list BEFORE the wipe so the
        # env-poison dev-boot-on-prod incident family
        # (occurrence #5 producer-deleter) leaves an audit trail
        # even though the underlying rows are gone. Pure
        # observability, zero behavior change. The doomed set is
        # the preserve-complement of the keep-set keying
        # (linked TASK status ∈ (running, paused) AND not
        # anchoring an ACTIVE JobItem — survivor task 5803
        # lived because it was RUNNING). Logging BEFORE the
        # DELETE means a wipe that crashes mid-flight still
        # has the audit line; the post-delete rowcount alone
        # is not enough to reconstruct the impact.
        #
        # m1 (2026-10-03, report-delivery-bug-family) — cap the
        # doomed-id list in the JOURNAL log so a 5k-row wipe does
        # not emit a 180-400KB single log line. The cap emits the
        # first ~500 ids verbatim (the operator can correlate the
        # most-recent wipe by sample), the TOTAL count, and a
        # truncation marker so the post-mortem is honest about
        # what was logged. Behaviour preserved on the wipe path;
        # only the audit-trail cardinality is bounded.
        with SQLModelSession(self.engine) as db_session:
            # F-1 (durability-f1-f2 / phase1) — read the arm-3
            # kill-switch ONCE per wipe so the mirror SQL and the
            # DELETE predicate agree (avoids the rare race where an
            # operator flips the env var between the two reads).
            arm3_active = _boot_auto_continued_preserve_enabled()
            if preserve_in_flight:
                # g8-discard (occ#8 root fix) — WIPE-LEVEL REFUSAL.
                # Fail-closed: refuse the boot-recovery discard when
                # the DB carries a heartbeat at/after this boot's epoch
                # (a foreign/live writer owns the DB) OR when the boot
                # epoch is unavailable (unverified destructive action).
                # On refusal: delete NOTHING, return 0, journal the
                # reason + boot epoch + freshest heartbeat.
                if boot_epoch is not _BOOT_EPOCH_UNSET:
                    _freshest_hb_row = db_session.exec(
                        text("SELECT MAX(last_heartbeat_at) FROM task")
                    ).first()
                    _freshest_hb = _freshest_hb_row[0] if _freshest_hb_row else None
                    if boot_epoch is None:
                        logger.warning(
                            "JOURNAL: TaskRepository.clear_all "
                            "discard_refused:boot_epoch_unavailable "
                            "(boot_epoch=None; freshest_heartbeat=%s) — "
                            "refusing boot-recovery discard; deleting NOTHING.",
                            _freshest_hb,
                        )
                        return 0
                    _live_writer_row = db_session.exec(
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
                            "JOURNAL: TaskRepository.clear_all "
                            "discard_refused:live_heartbeat_at_or_after_boot_epoch "
                            "(boot_epoch=%s; freshest_heartbeat=%s) — "
                            "refusing boot-recovery discard; deleting NOTHING.",
                            boot_epoch,
                            _freshest_hb,
                        )
                        return 0
                # g8-discard: per-row second arm availability.
                if boot_epoch is not _BOOT_EPOCH_UNSET and boot_epoch is not None:
                    _hb_arm_sql = (
                        " AND NOT ("
                        "task.last_heartbeat_at IS NOT NULL "
                        "AND task.last_heartbeat_at >= :boot_epoch"
                        ")"
                    )
                    _hb_params = {"boot_epoch": boot_epoch}
                else:
                    _hb_arm_sql = ""
                    _hb_params = {}
                # Capture doomed work_ids BEFORE the wipe. The
                # doomed set is the preserve-complement: every
                # task row that the preserve predicate would
                # NOT save (not RUNNING/PAUSED AND not
                # anchoring a non-terminal JobItem AND not
                # F-1-arm-3-stamped on a non-terminal instance).
                # The arm-3 mirror keeps the doomed-id list
                # honest so the audit log is not over-broad
                # when the kill-switch is ON.
                _terminal_instance_statuses_sql = (
                    "(" + ",".join(
                        f"'{s}'" for s in sorted(TERMINAL_INSTANCE_STATUSES)
                    ) + ")"
                )
                if arm3_active:
                    _arm3_mirror_sql = (
                        "AND NOT ("
                        "auto_continued_at IS NOT NULL "
                        "AND EXISTS ("
                        "SELECT 1 FROM instances "
                        "WHERE instances.instance_id = task.instance_id "
                        f"AND instances.status NOT IN {_terminal_instance_statuses_sql}"
                        ")"
                        ")"
                    )
                else:
                    # Kill-switch OFF: arm 3 is disabled; the doomed
                    # set reverts to the exact pre-F-1 mirror.
                    _arm3_mirror_sql = ""
                    logger.warning(
                        "JOURNAL: TaskRepository.clear_all "
                        "kill-switch %s=0 — arm 3 DISABLED; "
                        "preserve predicate reverts to pre-F-1 "
                        "(arms 1 + FP1 only).",
                        BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV,
                    )
                doomed_rows = db_session.exec(
                    text(
                        "SELECT work_id FROM task "
                        "WHERE status NOT IN ('running', 'paused') "
                        "AND NOT EXISTS ("
                        "SELECT 1 FROM job_queue_items jqi "
                        "WHERE jqi.job_id = task.work_id "
                        f"AND jqi.admission_state IN {active_admission_states_sql()} "
                        "AND jqi.deleted_at IS NULL)"
                        # F3 (fix/post-outage-recovery b2) — the Event
                        # receipt arm's AUDIT MIRROR: a PENDING task whose
                        # message has a surviving ``message_received``
                        # Event is NOT doomed (the Event is the
                        # receipt-of-truth — the enqueue committed). The
                        # mirror keeps the doomed-id audit list honest
                        # (the audit and the DELETE must agree, F-1
                        # contract).
                        " AND NOT ("
                        "task.status = 'pending' "
                        "AND EXISTS ("
                        "SELECT 1 FROM event e "
                        "WHERE e.message_id = task.message_id "
                        "AND e.kind = 'message_received'"
                        ")"
                        ")"
                        # Render the arm-3 suffix only when present —
                        # with the kill-switch OFF the suffix is ""
                        # and the unconditional f-string rendered a
                        # trailing space into the audit SQL string
                        # (post-review green #4).
                        + (f" {_arm3_mirror_sql}" if _arm3_mirror_sql else "")
                        + _hb_arm_sql
                    ),
                    params=_hb_params,
                ).all()
                doomed_work_ids = [r[0] for r in doomed_rows if r[0] is not None]
                logger.warning(
                    "JOURNAL: TaskRepository.clear_all "
                    "preserve_in_flight=True about to DELETE "
                    "%d task row(s) (env-poison family audit). "
                    "doomed_work_ids=%s",
                    len(doomed_work_ids),
                    _capped_doomed_id_repr(doomed_work_ids),
                )
                # FP1 (2026-10-03, report-delivery-bug-family) — extend
                # the preserve predicate to cover PENDING tasks that
                # anchor a non-terminal JobItem. The legacy predicate
                # only preserved RUNNING/PAUSED rows, so a PENDING
                # driving task was wiped by the boot-wipe while the
                # JobItem survived, stranding the JobItem with no
                # driver (the env-poison dev-boot-on-prod incident
                # family).
                #
                # Cross-dialect preservation: the ``admission_state``
                # check uses the canonical ``ACTIVE_ADMISSION_STATES``
                # SQL IN-list (``'active','queued'``) so the predicate
                # stays in lockstep with the queue-side admission
                # vocabulary. Both SQLite and PostgreSQL accept the
                # same IN-list literal (no dialect shim required).
                #
                # F-1 (durability-f1-f2 / phase1, plan §2, §13b) —
                # wipe-side ownership block:
                # ``daemon/services/instance_lifecycle.py`` (boot
                # step 1: ``InstanceManager`` constructor's
                # ``discard_on_startup`` wipe; plan §5). The
                # ``_parent_errored`` flip in ``dependency_bus.py``
                # and this wipe are the F-1 contract's two seams.
                stmt = sql_delete(Task).where(
                    Task.status.notin_([
                        TaskStatus.RUNNING.value,
                        TaskStatus.PAUSED.value,
                    ])
                ).where(
                    text(
                        "NOT EXISTS ("
                        "SELECT 1 FROM job_queue_items jqi "
                        "WHERE jqi.job_id = task.work_id "
                        f"AND jqi.admission_state IN {active_admission_states_sql()} "
                        "AND jqi.deleted_at IS NULL"
                        ")"
                    )
                ).where(
                    # F3 (fix/post-outage-recovery b2) — the Event RECEIPT
                    # arm. Shape A of the adjudicated post-outage wedge
                    # pair: the plain-revive enqueue (``enqueue_message``,
                    # NOT job-driven) creates Task PENDING + a
                    # ``message_received`` Event but NO JobItem, so the
                    # FP1 arm above was inapplicable and the boot-wipe
                    # DELETED a committed, unconsumed enqueue whose
                    # durable receipt survived. The wipe's contract is
                    # "discard doomed orphans" — a committed enqueue with
                    # a surviving receipt is NOT doomed. Scoped to
                    # PENDING only: terminal backlog (completed/failed/
                    # cancelled) stays doomed so the backlog-clear keeps
                    # its pruner role (the live host's volume discipline
                    # depends on it).
                    text(
                        "NOT ("
                        "task.status = 'pending' "
                        "AND EXISTS ("
                        "SELECT 1 FROM event e "
                        "WHERE e.message_id = task.message_id "
                        "AND e.kind = 'message_received'"
                        ")"
                        ")"
                    )
                )
                if arm3_active:
                    # F-1 arm 3 (plan §2, §13b) — terminal task rows
                    # with an ``auto_continued_at`` marker whose
                    # owning instance is still non-terminal are
                    # PRESERVED. The negation here is the
                    # delete-eligibility complement: delete the row
                    # only when the marker is missing OR the
                    # instance is already terminal. The
                    # ``instances`` join is the FIRST instance-join
                    # introduced into ``clear_all`` SQL — the table
                    # is read-only here and the join is a
                    # correlated-EXISTS so the wipe stays
                    # single-statement. Gated by
                    # ``ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE``;
                    # kill-switch OFF (=0) restores the exact
                    # pre-F-1 predicate.
                    stmt = stmt.where(
                        text(
                            "NOT ("
                            "auto_continued_at IS NOT NULL "
                            "AND EXISTS ("
                            "SELECT 1 FROM instances "
                            "WHERE instances.instance_id = task.instance_id "
                            f"AND instances.status NOT IN {_terminal_instance_statuses_sql}"
                            ")"
                            ")"
                        )
                    )
                if _hb_arm_sql:
                    stmt = stmt.where(
                        text(
                            "NOT ("
                            "task.last_heartbeat_at IS NOT NULL "
                            "AND task.last_heartbeat_at >= :boot_epoch"
                            ")"
                        )
                    )
            else:
                doomed_rows = db_session.exec(
                    text("SELECT work_id FROM task")
                ).all()
                doomed_work_ids = [r[0] for r in doomed_rows if r[0] is not None]
                logger.warning(
                    "JOURNAL: TaskRepository.clear_all "
                    "preserve_in_flight=False about to DELETE "
                    "%d task row(s) (nuclear wipe — env-poison "
                    "family audit). doomed_work_ids=%s",
                    len(doomed_work_ids),
                    _capped_doomed_id_repr(doomed_work_ids),
                )
                stmt = sql_delete(Task)
            if preserve_in_flight and _hb_params:
                result = db_session.exec(stmt, params=_hb_params)
            else:
                result = db_session.exec(stmt)
            db_session.commit()
            return result.rowcount

    # --------------------------------------------------------
    # RETRY & CANCELLATION
    # --------------------------------------------------------

    def schedule_retry(
        self,
        task_id: int,
        max_retries: int,
        backoff_base: int = 60,
        backoff_max: int = 3600,
        *,
        next_retry_at: datetime | None = None,
        bypass_retry_budget: bool = False,
        rearm_watchers: bool = False,
    ) -> Task | None:
        """Phase 5 (DQ increment3-plan §5.7 / §6.5 / §9 Phase 5):
        thin wrapper around the ``RetryTurn`` named transition.

        Marks the parent task as CANCELLED with retry_scheduled=True and
        creates a new PENDING task with incremented retry_count and a
        calculated next_retry_at. All operations are in a single
        transaction — crash-safe.

        The wrapper owns the conditional UPDATE-with-guard (the race
        gate that prevents duplicate retry children) and the backoff
        calculation. ``RetryTurn`` owns the child INSERT + mirror
        reconciliation + watcher migration (F6 fix).

        Atomicity / concurrency: the parent UPDATE carries the full
        guard (``retry_scheduled = false``, ``retry_count < max_retries``,
        and ``status IN ('running','failed','cancelled')``) directly in
        the SQL WHERE clause. The ``RetryTurn.run(session)`` call is
        gated on ``UPDATE.rowcount == 1`` inside the same
        ``engine.begin()`` transaction, so two concurrent callers cannot
        both pass the check and create duplicate retry children — only
        the first UPDATE will match the row and produce a rowcount of 1,
        and only that caller will then construct the child. If the UPDATE
        returns 0 rows (already retried, max retries exceeded, status
        not eligible, or task not found), this method returns None and
        does not construct the child.

        ``cancelled`` is included in the eligible set on purpose: an
        orphaned CANCELLED task (``status=cancelled, retry_scheduled=false``,
        no child) is exactly the crash-recovery case
        ``find_orphaned_cancelled_tasks()`` detects on startup. The
        double-retry guard (``retry_scheduled = false``) and the
        ``retry_count < max_retries`` guard together still prevent
        duplicate retry creation. The terminal states ``completed`` and
        ``failed`` (when the worker already reported outcome) are
        excluded — a terminal task must never get a retry child.

        Deadline-bounded caller parameters
        (docs/plans/usage-limit-deferral-path.md W2; the dedicated
        usage-limit path passes both, every other caller passes
        neither — byte-identical defaults):

        * ``next_retry_at`` — explicit schedule override. When provided,
          the ``2**retry_count`` exponential backoff derivation is
          SKIPPED and the child is stamped with the caller's timestamp
          (the usage-limit W5 schedule).
        * ``bypass_retry_budget`` — drop ONLY the
          ``retry_count < :max_retries`` term from the gate UPDATE's
          WHERE. The ``retry_scheduled = false`` double-retry guard and
          the status guard STAY — concurrency safety is not
          negotiable. ``retry_count`` still increments monotonically on
          the child (observability; the episode grows ~26/episode — the
          consumer audit lives in the plan's risk table).
        * ``rearm_watchers`` — Option A (fix e8a61da3): pass ``True``
          ONLY from the usage-limit deferral lane. Threads through to
          ``RetryTurn`` so the F6 re-key transaction ALSO quarantines
          each re-keyed watcher into ``stored_watches`` and arms
          ``mission_terminal`` onto the row (survival event set). All
          other callers keep the default ``False`` — the M2 opt-in
          contract stays opt-in outside the single recovery path.

        Returns the new retry task, or None if no retry was scheduled.
        """
        retry_task = None

        # Deadline-bounded deferral (usage-limit path): drop ONLY the
        # budget term; the double-retry and status guards stay.
        budget_term = (
            "" if bypass_retry_budget else "AND retry_count < :max_retries"
        )

        with self.engine.begin() as conn:
            # Atomic UPDATE-with-guard: the race condition gate. The
            # status guard (``IN ('running','failed','cancelled')``)
            # replaces the prior Python-side check and prevents
            # clobbering a concurrent terminal-state write (e.g. a
            # parallel `complete_task` that set status to 'completed').
            # Use Python booleans as bound values so the comparison
            # works on both SQLite (INTEGER 0/1) and PostgreSQL (BOOLEAN
            # false/true). `cancelled` is included so the orphan-recovery
            # path (CANCELLED + retry_scheduled=false) can schedule a
            # retry child; see method docstring.
            gate_params: dict[str, object] = {
                "task_id": task_id,
                # One binding serves BOTH the SET clause and the
                # WHERE IN entry (the original code's single-key shape).
                "status_cancelled": TaskStatus.CANCELLED.value,
                "cancel_requested_true": True,
                "retry_scheduled_true": True,
                "retry_scheduled_false": False,
                "status_running": TaskStatus.RUNNING.value,
                "status_failed": TaskStatus.FAILED.value,
                # Naive-UTC digits for the naive cancel_requested_at /
                # completed_at gate binds (DC-A fix; twin of the
                # force-cancel gate below).
                "now": now_utc_naive(),
            }
            if not bypass_retry_budget:
                gate_params["max_retries"] = max_retries
            parent_row = conn.execute(
                text(f"""
                    UPDATE task
                    SET status = :status_cancelled,
                        cancel_requested = :cancel_requested_true,
                        cancel_requested_at = :now,
                        completed_at = :now,
                        retry_scheduled = :retry_scheduled_true
                    WHERE id = :task_id
                      AND retry_scheduled = :retry_scheduled_false
                      {budget_term}
                      AND status IN (:status_running, :status_failed, :status_cancelled)
                    RETURNING *
                """),
                gate_params,
            ).fetchone()

            if parent_row is None:
                # Either task not found, already retried, max retries
                # exceeded, or status not in ('running','failed','cancelled').
                # In all cases the safe action is the same: do nothing,
                # return None.
                return None

            # The UPDATE didn't modify retry_count, so the RETURNING row
            # still has the parent's current retry_count.
            current_retry_count = parent_row.retry_count
            new_retry_count = current_retry_count + 1

            # Calculate the child's next_retry_at. Default: exponential
            # backoff — the ``2 ** current_retry_count`` delay is capped
            # at ``backoff_max`` so a long-running retry chain doesn't
            # produce multi-day delays. Deadline-bounded callers
            # (usage-limit W5) pass an explicit schedule derived from
            # the episode anchor instead.
            # Aware instant for the offset-bearing next_retry_at TEXT
            # arithmetic (%z strftime needs tzinfo); naive-UTC digits
            # for the child row's naive created_at column (DC-A fix).
            now_aware = now_utc()
            now_naive = now_utc_naive()
            if next_retry_at is not None:
                scheduled_at = next_retry_at
            else:
                delay_seconds = min(
                    backoff_base * (2 ** current_retry_count),
                    backoff_max,
                )
                scheduled_at = now_aware + timedelta(seconds=delay_seconds)
            next_retry_at_str = (
                scheduled_at.strftime("%Y-%m-%dT%H:%M:%S.%f")
                + scheduled_at.strftime("%z")
            )

            # Mint fresh child work_id. Reusing the parent's work_id
            # would violate the UNIQUE constraint on ``task.work_id``
            # (the parent row is only cancelled, not deleted) — the
            # retry is a fresh logical work attempt and gets its own
            # virtual-job identifier.
            child_work_id = str(uuid.uuid4())

            # Build child INSERT kwargs (all NOT NULL columns except
            # work_id, status, instance_id — those are method-level
            # defaults on ``RetryTurn``). ``message_id`` is inherited
            # from the parent (the retry rides the same message lane);
            # ``is_deferred`` and ``is_background`` are inherited so the
            # retry child stays in the same defer/background queue lane
            # (Phase 3 Part B1 2026-06-27 / Part B2 2026-07-14).
            child_kwargs = {
                "task_type": parent_row.task_type,
                "message_id": parent_row.message_id,
                "retry_count": new_retry_count,
                "next_retry_at": next_retry_at_str,
                "created_at": now_naive,
                "cancel_requested": False,
                "retry_scheduled": False,
                "is_deferred": bool(parent_row.is_deferred)
                if hasattr(parent_row, "is_deferred")
                else False,
                "is_background": bool(parent_row.is_background)
                if hasattr(parent_row, "is_background")
                else False,
            }

            # Run the RetryTurn transition. This performs:
            #   1. Defensive parent UPDATE (status='cancelled').
            #   2. INSERT child Task with all configured columns.
            #   3. Reconcile parent mirrors via reconcile_turn_mirror.
            #   4. Reconcile child mirrors via reconcile_turn_mirror.
            #   5. Migrate job_watchers from parent to child work_id (F6).
            # All inside the same ``engine.begin()`` transaction as the
            # gate UPDATE above, so the gate-pass + child-insert commit
            # atomically or both roll back.
            transition = RetryTurn(
                parent_work_id=parent_row.work_id,
                child_work_id=child_work_id,
                task_repo=self,
                instance_id=parent_row.instance_id,
                child_kwargs=child_kwargs,
                rearm_watchers=rearm_watchers,
            )
            transition.run(conn)

            # Re-read the child Task row to return as a Task object
            # (matches the prior implementation's contract — callers
            # receive the row that was INSERTed, not a TransitionResult).
            child_row = conn.execute(
                text("SELECT * FROM task WHERE work_id = :work_id"),
                {"work_id": child_work_id},
            ).fetchone()
            retry_task = self._row_to_task(child_row)

        # AFTER commit — safe to notify workers (see complete_task for
        # rationale). The notification is fired only when a retry child
        # was actually inserted; an empty-result gate UPDATE returns
        # None above and skips the notify.
        if retry_task is not None:
            self._notify_pending_task()

        return retry_task

    def _notify_pending_task(self) -> None:
        """Notify workers that a pending task was created."""
        if self._on_pending_task:
            try:
                self._on_pending_task()
            except Exception:
                logger.warning("Failed to notify workers of pending task", exc_info=True)

    def request_cancel(self, task_id: int) -> bool:
        """Atomically request cancellation of a running task.

        Sets cancel_requested=True on the task. The worker thread
        checks this flag periodically and will stop gracefully.

        Returns True if the flag was set, False if task not found,
        already cancelled, or retry already scheduled.
        """
        # Naive-UTC digits for the naive cancel_requested_at column
        # (DC-A fix).
        now = now_utc_naive()

        with self.engine.begin() as conn:
            # Use bound parameters with Python booleans so the boolean
            # comparisons work on both SQLite (INTEGER 0/1) and PostgreSQL
            # (BOOLEAN false/true).
            result = conn.execute(
                text("""
                    UPDATE task
                    SET cancel_requested = :cancel_requested_true,
                        cancel_requested_at = :cancelled_at
                    WHERE id = :id
                    AND status = :status_running
                    AND cancel_requested = :cancel_requested_false
                    AND retry_scheduled = :retry_scheduled_false
                """),
                {
                    "cancel_requested_true": True,
                    "cancelled_at": now,
                    "id": task_id,
                    "status_running": TaskStatus.RUNNING.value,
                    "cancel_requested_false": False,
                    "retry_scheduled_false": False,
                }
            )
            return result.rowcount > 0

    def find_cancellable_tasks(
        self,
        threshold_minutes: int,
        boot_epoch: datetime | None = None,
    ) -> list[Task]:
        """Find running tasks that have exceeded the timeout threshold
        and haven't been marked for cancellation yet.

        Liveness signal: predicate is on ``COALESCE(last_heartbeat_at,
        started_at)`` so live long-running tasks aren't flagged.

        Stop-frozen heartbeat amnesty (incident r-20260929-170301-0cb2):
        ``boot_epoch`` clamps every task's effective last-beat floor to
        the daemon boot epoch — the stale clock for a task whose beat
        predates the boot runs from the BOOT, not the beat (reaped
        ~boot+threshold, never instantly after a promote's daemon
        stop). Equivalent predicate: ``max(beat, boot) < threshold``,
        and the ``boot < threshold`` arm is task-independent, so a
        daemon younger than the threshold short-circuits to no stale
        tasks at all. ``None`` keeps the pre-amnesty behavior (the
        floor is -∞); callers that never captured an epoch are
        unaffected.
        """
        # Naive-UTC frame (DC-A fix) — same frame as the stored
        # heartbeat/started digits.
        threshold = now_utc_naive() - timedelta(minutes=threshold_minutes)

        # Amnesty arm: max(beat, boot) < threshold requires
        # boot < threshold. A daemon up less than the threshold has no
        # stale evidence yet — post-boot beats cannot have aged past
        # it, and pre-boot beats are stop-frozen (readiness excludes
        # them; recovery waits for the boot clock).
        if boot_epoch is not None and boot_epoch >= threshold:
            return []

        with self.engine.begin() as conn:
            # Use bound parameter with Python False so the boolean
            # comparison works on both SQLite (INTEGER 0) and PostgreSQL
            # (BOOLEAN false).
            # Exclude tasks whose instance is PAUSED/TERMINATED: pause
            # intentionally leaves the task RUNNING so resume can continue
            # from the same row. Recovery must not auto-resume such tasks.
            stmt = text("""
                SELECT t.* FROM task t
                LEFT JOIN instances i ON i.instance_id = t.instance_id
                WHERE t.status = :status_running
                AND COALESCE(t.last_heartbeat_at, t.started_at) < :threshold
                AND t.cancel_requested = :cancel_requested
                AND (i.status IS NULL OR i.status NOT IN (:paused, :terminated))
            """)
            rows = conn.execute(stmt, {
                "status_running": TaskStatus.RUNNING.value,
                "threshold": threshold,
                "cancel_requested": False,
                "paused": InstanceStatus.PAUSED.value,
                "terminated": InstanceStatus.TERMINATED.value,
            }).fetchall()
            return [self._row_to_task(row) for row in rows]

    def cancel_task(self, task_id: int, reason: str = "") -> Task | None:
        """Directly cancel a task (mark as CANCELLED).

        Phase 4a (D8 chokepoint, increment3-plan §6.5): this method is
        a THIN WRAPPER around ``AbortTurn(reason='cancelled')``. The
        transition owns the atomic UPDATE on the task row; the
        chokepoint then delegates to ``reconcile_turn_mirror`` to
        update the 7 mirror tables in a SEPARATE post-commit
        transaction (matches the production invocation pattern in
        ``daemon/services/job_feedback_observer.py:3410``).

        The transition's ``AbortTurn._write`` gates on
        ``status='running'`` (the common case — a task being cancelled
        mid-execution). For cancellation of PENDING or PAUSED tasks
        (race condition where the task hasn't started yet or was just
        paused by the cascade), this wrapper falls back to an inline
        atomic UPDATE with the broader ``WHERE status IN (running,
        pending, paused)`` guard, mirroring the pre-refactor
        behavior. Mirror reconciliation runs in a SEPARATE post-commit
        ``engine.begin()`` for both branches.

        Used by StaleTaskRecovery when worker doesn't respond to
        cancel_requested flag within grace period. Also called by the
        rest of the codebase (worker_pool.py is the production caller)
        — preserving the public signature here is the whole point of
        the D8 chokepoint wrapper.

        Args:
            task_id: Task ID.
            reason: Free-form cancellation reason (recorded on the
                task's ``error`` column for observability).

        Returns:
            Updated Task object or None if not found or already terminal.
        """
        work_id = self._resolve_work_id(task_id)
        if work_id is None:
            return None

        # Naive-UTC digits for the naive cancel_requested_at /
        # completed_at columns (DC-A fix).
        now = now_utc_naive()
        error_text = f"Task cancelled: {reason}" if reason else None

        with self.engine.begin() as session:
            # Phase 4a behavior preservation: read the prior status to
            # pick the right UPDATE branch. The running→cancelled
            # path goes through the named transition (mirror reconcile
            # happens in a separate post-commit transaction — see
            # below). The pending/paused→cancelled path goes through a
            # legacy-shape UPDATE for backward compatibility; the
            # wrapper then explicitly calls reconcile_turn_mirror.
            prior_row = session.execute(
                text("SELECT status FROM task WHERE work_id = :wid"),
                {"wid": work_id},
            ).first()
            if prior_row is None:
                return None
            prior_status = prior_row[0]

            if prior_status == TaskStatus.RUNNING.value:
                # Hot path: route through the named transition's
                # atomic UPDATE. We bypass the transition's
                # built-in ``_reconcile()`` (same SQLite-locking
                # reason as in ``complete_task`` / ``fail_task``:
                # the reconciler opens its own ``engine.begin()``
                # which serialises against the outer transaction on
                # file-based engines). Mirror reconciliation runs
                # post-commit, below.
                transition = AbortTurn(
                    work_id=work_id,
                    reason="cancelled",
                    task_repo=self,
                    error=error_text,
                )
                transition._write(session, "cancelled", "running")
                # Auxiliary writes (cancel_requested bookkeeping,
                # completed_at) — kept inside the same transaction as
                # the transition's UPDATE for atomicity.
                session.execute(
                    text(
                        "UPDATE task "
                        "SET cancel_requested = :cancel_requested_true, "
                        "    cancel_requested_at = :cancelled_at, "
                        "    completed_at = :completed_at, "
                        "    error = :error "
                        "WHERE id = :task_id AND status = :status_cancelled"
                    ),
                    {
                        "task_id": task_id,
                        "status_cancelled": TaskStatus.CANCELLED.value,
                        "cancel_requested_true": True,
                        "cancelled_at": now,
                        "completed_at": now,
                        "error": error_text,
                    },
                )
            elif prior_status in (
                TaskStatus.PENDING.value,
                TaskStatus.PAUSED.value,
            ):
                # Cold path: legacy-shape atomic UPDATE for
                # pending/paused cancellation.
                row = session.execute(
                    text(
                        "UPDATE task SET "
                        "status = :status_cancelled, "
                        "cancel_requested = :cancel_requested_true, "
                        "cancel_requested_at = :cancelled_at, "
                        "completed_at = :completed_at, "
                        "error = :error "
                        "WHERE id = :id "
                        "  AND status IN (:status_running, :status_pending, :status_paused) "
                        "RETURNING *"
                    ),
                    {
                        "status_cancelled": TaskStatus.CANCELLED.value,
                        "cancel_requested_true": True,
                        "cancelled_at": now,
                        "completed_at": now,
                        "error": error_text,
                        "id": task_id,
                        "status_running": TaskStatus.RUNNING.value,
                        "status_pending": TaskStatus.PENDING.value,
                        "status_paused": TaskStatus.PAUSED.value,
                    },
                ).fetchone()
                if row is None:
                    return None
            else:
                # Already terminal (completed/failed/cancelled) or
                # unknown status — match original behavior: return
                # None (no-op).
                return None

            row = session.execute(
                text("SELECT * FROM task WHERE id = :id"),
                {"id": task_id},
            ).fetchone()
            if row is None:
                return None
            result = self._row_to_task(row)
        # Post-commit mirror reconciliation. The reconciler opens
        # its own engine.begin(); calling it inside the transaction
        # above would double-up connections and trip SQLite
        # file-based locking.
        try:
            self.reconcile_turn_mirror(work_id)
        except InvalidTransitionError as e:  # pragma: no cover - invariant trip
            logger.warning(
                "Reconciler invariant violation after cancel_task "
                "for task_id=%s work_id=%s: %s",
                task_id, work_id, e,
            )

        # Notify workers (see complete_task for rationale). Notification
        # is safe after the commit; the worst case is a spurious wakeup
        # that finds nothing to claim.
        self._notify_pending_task()

        return result

    def force_cancel_and_schedule_retry(
        self,
        task_id: int,
        max_retries: int,
        reason: str,
        backoff_base: int = 60,
        backoff_max: int = 3600,
        *,
        next_retry_at: datetime | None = None,
        bypass_retry_budget: bool = False,
    ) -> Task | None:
        """Phase 4b.14 (DQ increment3-plan §5.7 / §6.5 / §9 Phase 4b):
        thin wrapper around ``RetryTurn`` (with the parent ``error``
        column set to the force-cancel reason).

        Atomically cancels a task and schedules a retry in a single
        transaction. Combines ``cancel_task()`` + ``schedule_retry()``
        to prevent the window where a crash would leave an orphaned
        CANCELLED task with no retry child.

        The wrapper owns the conditional UPDATE-with-guard (the race
        gate that prevents duplicate retry children) and the backoff
        calculation. ``RetryTurn`` owns the child INSERT + mirror
        reconciliation + watcher migration (F6 fix). The parent cancel
        and ``error`` recording are achieved by the gate UPDATE; the
        ``RetryTurn`` parent UPDATE is a defensive idempotent
        operation that re-records the error (same value) and the
        cancelled status (no-op).

        Differences from ``schedule_retry``:

          * The eligible parent status set is smaller
            (``('running','failed')`` only) — ``cancelled`` is NOT
            eligible because the force-cancel path is reached after
            ``request_cancel`` was already set, and a cancelled parent
            is not a force-cancel candidate.
          * The parent's ``error`` column is set to
            ``f"Force cancelled: {reason}"`` for observability
            (caller-supplied ``reason`` string).
          * Both ``cancel_requested`` and ``cancel_requested_at`` are
            set on the parent (the same as ``schedule_retry``).

        Atomicity / concurrency: same atomic-UPDATE-with-guard pattern
        as ``schedule_retry``. The parent UPDATE is conditional on
        ``retry_scheduled = False AND retry_count < max_retries AND
        status IN ('running','failed')`` so concurrent callers can only
        create one retry child. The ``RetryTurn.run(session)`` call is
        gated on ``UPDATE.rowcount == 1`` inside the same
        ``engine.begin()`` transaction.

        Deadline-bounded caller parameters
        (docs/plans/usage-limit-deferral-path.md W2/W8 — identical
        contract to ``schedule_retry``; used by stale recovery when the
        instance has a LIVE usage-limit anchor, so a bypass-grown
        ``retry_count`` neither closes the gate nor burns up to 60 min
        of the episode window on the ``2**retry_count`` backoff cap):

        * ``next_retry_at`` — explicit schedule override (the usage-limit
          W5 schedule; skips the exponential backoff derivation).
        * ``bypass_retry_budget`` — drop ONLY the
          ``retry_count < :max_retries`` term from the gate UPDATE's
          WHERE; the double-retry and status guards stay.

        Returns the new retry task, or None if the parent is missing,
        already has ``retry_scheduled=True``, has
        ``retry_count >= max_retries``, or is not in
        ``('running', 'failed')`` status.
        """
        retry_task = None
        # Naive-UTC digits for the naive cancel_requested_at /
        # completed_at gate binds (DC-A fix); the aware instant is
        # kept for the offset-bearing next_retry_at TEXT arithmetic.
        now_naive = now_utc_naive()
        now_aware = now_utc()
        parent_error = f"Force cancelled: {reason}"

        # Deadline-bounded deferral (usage-limit path via stale recovery
        # W8): drop ONLY the budget term; the double-retry and status
        # guards stay.
        budget_term = (
            "" if bypass_retry_budget else "AND retry_count < :max_retries"
        )

        with self.engine.begin() as conn:
            # Force-cancel parent and set retry_scheduled guard in a
            # single atomic UPDATE. Only one concurrent caller wins the
            # row update; the rest see rowcount=0 and return None.
            gate_params: dict[str, object] = {
                "task_id": task_id,
                "status_cancelled": TaskStatus.CANCELLED.value,
                "cancel_requested_true": True,
                "now": now_naive,
                "error": parent_error,
                "retry_scheduled_true": True,
                "retry_scheduled_false": False,
                "status_running": TaskStatus.RUNNING.value,
                "status_failed": TaskStatus.FAILED.value,
            }
            if not bypass_retry_budget:
                gate_params["max_retries"] = max_retries
            parent_row = conn.execute(
                text(f"""
                    UPDATE task
                    SET status = :status_cancelled,
                        cancel_requested = :cancel_requested_true,
                        cancel_requested_at = :now,
                        completed_at = :now,
                        error = :error,
                        retry_scheduled = :retry_scheduled_true
                    WHERE id = :task_id
                      AND retry_scheduled = :retry_scheduled_false
                      {budget_term}
                      AND status IN (:status_running, :status_failed)
                    RETURNING *
                """),
                gate_params,
            ).fetchone()

            if parent_row is None:
                # Parent missing, already has retry_scheduled, retry
                # budget exhausted, or status outside (running, failed).
                # No child inserted; transaction commits empty.
                return None

            # The UPDATE didn't modify retry_count, so the RETURNING row
            # still has the parent's current retry_count.
            current_retry_count = parent_row.retry_count
            new_retry_count = current_retry_count + 1

            # Calculate the child's next_retry_at. Default: same
            # exponential formula as ``schedule_retry``. Deadline-bounded
            # callers (usage-limit W5 via stale recovery W8) pass an
            # explicit schedule derived from the episode anchor instead.
            if next_retry_at is not None:
                scheduled_at = next_retry_at
            else:
                delay_seconds = min(
                    backoff_base * (2 ** current_retry_count),
                    backoff_max,
                )
                scheduled_at = now_aware + timedelta(seconds=delay_seconds)
            next_retry_at_str = (
                scheduled_at.strftime("%Y-%m-%dT%H:%M:%S.%f")
                + scheduled_at.strftime("%z")
            )

            # Mint fresh child work_id.
            child_work_id = str(uuid.uuid4())

            # Build child INSERT kwargs (same as ``schedule_retry``).
            child_kwargs = {
                "task_type": parent_row.task_type,
                "message_id": parent_row.message_id,
                "retry_count": new_retry_count,
                "next_retry_at": next_retry_at_str,
                "created_at": now_naive,
                "cancel_requested": False,
                "retry_scheduled": False,
                "is_deferred": bool(parent_row.is_deferred)
                if hasattr(parent_row, "is_deferred")
                else False,
                "is_background": bool(parent_row.is_background)
                if hasattr(parent_row, "is_background")
                else False,
            }

            # Run the RetryTurn transition with parent_error to
            # record the force-cancel reason on the parent task. The
            # gate UPDATE above already set the same error value;
            # ``RetryTurn`` re-records it (idempotent — same value).
            transition = RetryTurn(
                parent_work_id=parent_row.work_id,
                child_work_id=child_work_id,
                task_repo=self,
                instance_id=parent_row.instance_id,
                child_kwargs=child_kwargs,
                parent_error=parent_error,
            )
            transition.run(conn)

            # Re-read the child Task row to return as a Task object.
            child_row = conn.execute(
                text("SELECT * FROM task WHERE work_id = :work_id"),
                {"work_id": child_work_id},
            ).fetchone()
            retry_task = self._row_to_task(child_row)

        # AFTER commit — safe to notify workers (see ``complete_task``
        # for rationale). The notification is fired only when a retry
        # child was actually inserted; an empty-result gate UPDATE
        # returns None above and skips the notify.
        if retry_task is not None:
            self._notify_pending_task()

        return retry_task

    def find_orphaned_cancelled_tasks(self) -> list[Task]:
        """Find CANCELLED tasks that never got a retry child.

        These are tasks where:
        - status = 'cancelled'
        - retry_scheduled = False (or the retry_scheduled flag was set but child doesn't exist)
        - retry_count < max_retries (retry should have been scheduled)
        - message_id IS NOT NULL (tasks with NULL message_id don't have associated messages)

        Used by startup recovery to detect crash-before-retry scenarios.
        """
        with self.engine.begin() as conn:
            # Use bound parameter with Python False so the boolean
            # comparison works on both SQLite (INTEGER 0) and PostgreSQL
            # (BOOLEAN false). The previous hard-coded `= 0` raised
            # `psycopg.errors.UndefinedFunction: operator does not exist:
            # boolean = integer` on PostgreSQL.
            stmt = text("""
                SELECT t1.* FROM task t1
                WHERE t1.status = :status_cancelled
                AND t1.retry_scheduled = :retry_scheduled
                AND t1.message_id IS NOT NULL
                AND NOT EXISTS (
                    SELECT 1 FROM task t2
                    WHERE t2.instance_id = t1.instance_id
                    AND t2.message_id = t1.message_id
                    AND t2.retry_count > t1.retry_count
                )
            """)
            rows = conn.execute(stmt, {
                "status_cancelled": TaskStatus.CANCELLED.value,
                "retry_scheduled": False,
            }).fetchall()
            return [self._row_to_task(row) for row in rows]

    def get_retry_chain(self, instance_id: str, message_id: str) -> list[Task]:
        """Get all tasks in a retry chain for debugging."""
        with self.engine.begin() as conn:
            stmt = text("""
                SELECT * FROM task
                WHERE instance_id = :instance_id
                AND message_id = :message_id
                ORDER BY retry_count ASC
            """)
            rows = conn.execute(stmt, {
                "instance_id": instance_id,
                "message_id": message_id,
            }).fetchall()
            return [self._row_to_task(row) for row in rows]

    # --------------------------------------------------------
    # C7 — _status_write_guard (Phase 4c, increment3-plan §6a)
    # --------------------------------------------------------
    # The chokepoint wrappers (D8) close the *accidental* bypass — but
    # a determined future developer writing a one-off UPDATE on
    # ``task.status`` could still reintroduce the bug class. The
    # repository-level write guard is the static defense: it RAISES
    # ``DirectWriteError`` if ``UPDATE task SET status=`` is executed
    # outside a transition context (the thread-local flag in
    # ``turn_transitions._TransitionContext``).
    #
    # Initial Phase 4a state: the guard is DISABLED by default — every
    # direct UPDATE in this repo continues to work. The
    # ``_status_write_guard`` method exists so tests and the eventual
    # Phase 4c rollout can opt in / verify. The flag that controls the
    # global on/off is the module-level ``TURN_RECONCILER_DIRECT_WRITE_PARITY``
    # boolean (see ``daemon.services.feature_flags``).
    #
    # Tests (planned, ships with Phase 4c):
    #   * ``tests/unit/test_write_guard.py::test_direct_status_update_raises``
    #   * ``tests/unit/test_write_guard.py::test_in_transition_context_allows_write``
    #
    # ``_status_write_guard(op)`` is intended to be CALLED from the
    # atomic status-UPDATE helper inside this repository
    # (``complete_task``, ``fail_task``, ``cancel_task``, the various
    # claim / heartbeat / state-change methods). The current Phase 4a
    # implementation does NOT call it from inside the named
    # transitions themselves — the named transitions set the thread-
    # local flag during their ``run()`` execution and the auxiliary
    # column writes inside the chokepoint wrappers naturally inherit
    # that flag.

    @staticmethod
    def _status_write_guard(op: str) -> None:
        """Raise ``DirectWriteError`` if a direct status write is
        attempted outside a transition context AND the global feature
        flag is enabled.

        Phase 4a behavior: NO-OP. The flag is OFF, so the only way to
        trigger this raise is to (a) enable ``TURN_RECONCILER_DIRECT_WRITE_PARITY``
        AND (b) be outside a ``_TransitionContext``. Both are required
        — the flag opt-in keeps the rollout safe (see increment3-plan
        §6a / §6b).

        Reads the flag via ``daemon.services.feature_flags`` module
        reference (NOT a copied module-level binding) so a runtime
        ``monkeypatch.setattr(feature_flags,
        'TURN_RECONCILER_DIRECT_WRITE_PARITY', True)`` flips behavior
        without re-importing the repository module. The same indirection
        handles the thread-local guard read in ``turn_transitions``.

        Args:
            op: Short description of the attempted operation, included
                in the error message (e.g. ``"complete_task direct UPDATE"``).
        """
        # Runtime lookup of the flag (allows tests / deployment
        # scripts to flip the flag without reloading the module).
        try:
            from daemon.services import feature_flags as _ff
        except ImportError:  # pragma: no cover - import path is fixed
            return
        if not getattr(_ff, "TURN_RECONCILER_DIRECT_WRITE_PARITY", False):
            return
        # When the flag is on, check the thread-local guard from
        # ``turn_transitions._TransitionContext``.
        try:
            from daemon.services import turn_transitions as _tt_module
        except ImportError:  # pragma: no cover - import path is fixed
            return
        enabled = getattr(_tt_module._guard, "enabled", False)
        if not enabled:
            raise DirectWriteError(
                f"Direct {op} on task.status is forbidden (C7 write guard). "
                f"Use CompleteTurn / AbortTurn / RetryTurn / BeginTurn / "
                f"ClaimTurn / SuspendTurn / ResumeTurn instead. "
                f"See increment3-plan.md §6a."
            )
