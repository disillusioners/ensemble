"""Work resolver service — Virtual Job Management Surface.

Phase 1 (Batch 3, 2026-06-27) of
``feature/virtual-job-management-surface``. The single read API that
collapses the worker pool's ``task`` table and the dependency bus's
``job_queue_items`` table onto a unified ``WorkRecord`` view keyed by
the stable cross-system ``work_id`` (a UUID4 string assigned at Task /
JobItem creation).

The resolver is **read-only** — it never mutates either backing table.
The two-path architecture (WorkerPool task vs. JobQueue job) is hidden
behind one vocabulary (``work_status.canonicalize_status``) and one
identifier (``work_id``) so callers (HTTP routes, MCP tools, future UI
surfaces) don't need to branch on which table backs a given handle.

P-C(i) (2026-06-27): ``list_work`` additionally dedupes Task turns
whose ``instance_id`` matches a JobItem (the ``job_create`` flow emits
both rows for the same logical work unit). Single-record lookups via
``resolve_work`` are not affected.

Why a separate service
----------------------

* Keeps ``daemon/repositories`` dependency-free (the resolver sits on
  top of three repositories, none of which know about it).
* Mirrors the constructor-injection pattern used by the rest of
  ``daemon/services/`` (``JobQueueService``,
  ``JobQueueMgmtService``, ``JobRetryEngine``, …) so wiring it in
  ``daemon/api.py`` follows the same recipe.
* Centralises the ``task.result`` JSON-parse rule so every
  resolver consumer agrees on the ``result_summary`` shape. (It
  DIVERGES from the legacy inline rule at
  ``daemon/routers/messages.py:854-866`` since the DEFECT-1
  clean-content fix — see :func:`_parse_task_result_summary`.)

Read-side SQL posture
---------------------

The resolver runs through ``TaskRepository`` / ``JobRepository`` /
``SQLModelInstanceRepository`` (the public data-access layer) — no
private ``engine.begin()`` SQL. The lookup path is bounded by indexed
columns (``task.work_id`` is ``unique=True, index=True``; ``job_id`` is
the JobItem PK; ``task.instance_id`` and ``job_queue_items.instance_id``
carry indexes on their respective tables), so the cost is a constant
handful of indexed SELECTs per ``resolve_work`` call. Note that
``Task`` has no ``project_id`` column — the resolver pulls project
identity transitively from the matching ``instances`` row in
``_lookup_instance``, and the ``list_work(project_id=...)`` filter is
applied post-fetch on the Task side. ``JobItem`` carries ``project_id``
directly and keeps its SQL-level filter.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable

from sqlmodel import col, select
from sqlmodel import Session as SQLModelSession
from daemon.constants import (
    LIVE_TASK_STATE_GONE,
    LIVE_TASK_STATE_UNKNOWN,
    MEASUREMENT_SOURCE_NONE,
    MEASUREMENT_SOURCE_PRESERVED,
    OWNER_RESOLVABLE_LOOKUP_ERROR,
    OWNER_RESOLVABLE_NOT_FOUND,
    OWNER_RESOLVABLE_RESOLVED,
    RECONCILER_ACTOR,
    RECONCILIATION_RESERVED_KEY,
)
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

from daemon.repositories.instance.models import Instance
from daemon.repositories.job_queue.models import AdmissionState, JobItem
from daemon.repositories.task.models import Task

# M1 (mission-class, 2026-09-02) — the additive ``mission_*`` payload
# helper is shared with the resolver module so all Fix-C read surfaces
# emit the same keys in lock-step. Always-on since WS3 (the
# M1 mission-projection kill-switch was removed).
from daemon.services.timestamps import coerce_to_aware_utc, to_utc_iso
from daemon.services.mission_resolver import (
    mission_projection_to_dict as _mission_projection_to_dict,
)

from .work_status import (
    _STATUS_CANONICAL_MAP,
    canonicalize_status,
)

if TYPE_CHECKING:
    from daemon.repositories.instance.repository import SQLModelInstanceRepository
    from daemon.repositories.job_queue.repository import JobRepository
    from daemon.repositories.task.repository import TaskRepository

logger = logging.getLogger(__name__)

# Tie-break padding for the SQL pushdown on the badge leg (jbh-m1a). When ``list_work`` is called with an explicit ``limit``, the JobItem SELECT is capped at ``limit + len(ensure_job_ids or ()) + TIE_PAD`` so the batch lookups and row loop run over a bounded set; the Python stable sort + slice at list_work stays authoritative. TIE_PAD covers append-order ties that the SQL ORDER BY (created_at desc only) cannot preserve, plus a small safety margin.
TIE_PAD = 8
BADGE_TIE_PAD = TIE_PAD
_TIE_PAD = TIE_PAD
_BADGE_TIE_PAD = TIE_PAD


# ── Admission-state → representative status map ───────────────────────────
# Phase 4: the ``status`` column is frozen at the INSERT default. When
# the Instance is unavailable (job not yet dequeued or Instance row
# missing), we derive a representative legacy status from
# ``admission_state`` and pass it through ``canonicalize_status`` so
# the WorkRecord carries an accurate status instead of always
# reporting ``"pending"``.
# Phase 7b: the canonical admission→legacy-status map lives in
# ``daemon.repositories.job_queue.models._ADMISSION_TO_LEGACY_STATUS``.
# Import it (rather than re-declaring it here) so the work-resolver
# stays in sync with the canonical definition. The local
# Uses the module-level ``_ADMISSION_TO_LEGACY_STATUS`` map (Phase 7b).
# call sites at lines ~1138 / ~1148 so the migration is a pure
# rename.
from daemon.repositories.job_queue.models import _ADMISSION_TO_LEGACY_STATUS


# ── Kind discrimination within the Task side ─────────────────────────────
# The Task table carries a ``task_type`` column that distinguishes
# report tasks (child→parent completion report) from the now-removed
# message turns (which are JobItems in Phase 3+). The WorkRecord
# exposes this as ``kind="report"`` — the only remaining Task-side kind
# after Phase 4 partial collapse. ``kind="job"`` continues to model
# JobItem-backed records.
#
# Phase 4 partial collapse (2026-07-06): the previous turn/report
# split is gone. ``TURN_TASK_TYPES`` was deleted because message
# turns now flow through ``job_create`` and surface as JobItems
# (``kind="job"``); the Task table only carries report rows
# (``kind="report"``). ``_kind_from_task_type`` is retained for
# defensive use by ``_task_to_record`` (e.g. legacy data ingested
# before the collapse) but only the ``"report"`` branch is exercised
# by the live code path.

REPORT_TASK_TYPES: frozenset[str] = frozenset({
    "process_report",
    "send_report",
})


def _kind_from_task_type(task_type: str | None) -> str:
    """Map a ``Task.task_type`` to a WorkRecord ``kind`` value.

    Phase 4 partial collapse (2026-07-06): only ``"report"`` is
    produced for known TaskType values. The previous
    ``"process_message"`` → ``"turn"`` mapping is gone (turns are
    now JobItems). Unknown / ``None`` defensively maps to
    ``"report"`` so a stale row ingested before the collapse still
    surfaces as a Task-backed record rather than ``None`` (callers
    expect a non-empty kind).

    * ``"process_report"``, ``"send_report"`` → ``"report"``
    * Unknown / ``None`` → ``"report"`` (defensive fallback)

    Args:
        task_type: The Task.task_type string value.

    Returns:
        The corresponding WorkRecord ``kind`` value. Always
        ``"report"`` post-collapse (Task rows are report-only).
    """
    if task_type in REPORT_TASK_TYPES:
        return "report"
    return "report"


# ── Defensive work-id normalization (resolver boundary) ───────────────────
# Agents routinely paste a ``work_id`` out of markdown / JSON tool output.
# That text drags along surrounding whitespace and one or more layers of
# quote / bracket / backtick punctuation (e.g. ``"`abc`"`` or ``['abc']``).
# A raw lookup with such a handle misses the indexed column and surfaces a
# spurious "Job not found" even though the work exists. Normalize ONCE at the
# resolver boundary so every lookup surface (resolve_work /
# per_kind_status_for / the job tools / watch reconciliation) shares the same
# rule. Matched wrappers are peeled repeatedly for doubly-pasted handles;
# a non-string or empty-after-cleaning input degrades to ``None`` (fail-soft,
# matching the read-only resolver contract) rather than raising.
_WORK_ID_WRAPPERS: tuple[tuple[str, str], ...] = (
    ("`", "`"),
    ('"', '"'),
    ("'", "'"),
    ("[", "]"),
    ("(", ")"),
    ("{", "}"),
)


def _normalize_work_id(work_id: Any) -> str | None:
    """Return a clean, non-empty work-id string, or ``None``.

    Strips leading/trailing whitespace and any matched quote, bracket or
    backtick wrappers (repeatedly, for handles pasted with nested
    punctuation). Non-string input and input that is empty after cleaning
    return ``None`` so callers fall back to "not found" / default instead of
    raising on malformed agent-supplied identifiers.
    """
    if not isinstance(work_id, str):
        return None
    cleaned = work_id.strip()
    while cleaned:
        changed = False
        for left, right in _WORK_ID_WRAPPERS:
            if len(cleaned) >= 2 and cleaned[0] == left and cleaned[-1] == right:
                cleaned = cleaned[1:-1].strip()
                changed = True
                break
        if not changed:
            break
    return cleaned or None


# ── WorkRecord ─────────────────────────────────────────────────────────────
# The unified view-model. Mirrors the fields the virtual job UI surface
# wants to display (work_id, kind, status, instance/project/agent
# identity, terminal-state payload, creation timestamp) — i.e. one row
# per logical work unit regardless of which backing table it lives on.


@dataclass
class WorkRecord:
    """Unified view of a Task or JobItem resolved by ``work_id``.

    Fields:

    * ``work_id`` — stable cross-system UUID4 handle (the same value
      callers use to look the row up).
    * ``kind`` — ``"report"`` (child completion report — the only
      Task-side kind after Phase 4 partial collapse; report rows
      ride the same delivery pipeline as the legacy turns) or
      ``"job"`` (job queue). The resolver normalises away which
      table backs the row. Phase 4 (2026-07-06) removed the
      previous ``"turn"`` / ``"task"`` values; message turns are
      now JobItems (``kind="job"``) by way of the
      ``job_create`` → JobItem enqueue path. Report Tasks
      (``process_report`` / ``send_report``) are retained as
      ``kind="report"`` per AD-6 (RF2).
    * ``status`` — canonical status string (see ``work_status``). Task
      ``"running"`` becomes ``"processing"``; JobItem ``"processing"``
      stays ``"processing"``; both ``"paused"`` map onto ``"paused"``;
      ``"dead_letter"`` only ever appears on the JobItem side.
    * ``instance_id`` / ``project_id`` / ``agent_id`` — the three
      identity columns the virtual job surface needs to route callers
      to the right instance view. All optional because a JobItem
      created before instance spawn (``instance_id IS NULL``) or a
      task that outlived its instance (very rare) can have None.
    * ``result_summary`` — task-side parse of ``Task.result`` JSON, or
      direct copy of ``JobItem.result_summary`` (string).
    * ``error`` — task-side copy of ``Task.error``, or JobItem copy of
      ``JobItem.error_message``.
    * ``created_at`` — parsed ``datetime`` for both backing tables
      (Task stores ``datetime``; JobItem stores an ISO-8601 string).
      Stored as ``datetime | None`` because the ``_normalize_created_at``
      helper returns ``None`` for unparseable JobItem strings rather
      than raise.
    * ``started_at`` / ``completed_at`` — execution-timing fields
      sourced from the linked TASK row (D1, tz fix Phase 3).
      ``Task.started_at`` is the dispatch/claim stamp (set atomically
      by ``TaskRepository.claim_pending_task``); ``Task.completed_at``
      is the terminal finalize stamp (complete/fail/cancel paths).
      PENDING work (no Task row or unclaimed Task) surfaces ``None``
      for ``started_at``; non-terminal work surfaces ``None`` for
      ``completed_at``. The Instance columns are deliberately NOT
      consulted — ``last_activity_at`` is overwritten by unrelated
      instance activity and drifted from true work-start under the
      previous (Phase 1) sourcing. ISO-8601 strings on the wire via
      the shared ``to_utc_iso`` boundary.
    * ``job_type`` / ``mission_liveness`` — Fix C read-model split.
      ``job_type`` is the JobItem-side discriminator (``"task"`` for
      mission, ``"message"`` for mirror; ``None`` for Task-backed
      rows). ``mission_liveness`` is the canonical status of the
      linked instance, populated ONLY for mirror rows so the renderer
      can distinguish a completed message-receipt from a still-running
      mission (I3, proxy-per-kind; closes the 28c6421b
      false-"everything finished" read). See the field-level
      docstring below for the degradation contract.
    """

    work_id: str
    kind: str          # "report" | "job" (Phase 4 partial collapse)
    status: str        # canonical status (via work_status.canonicalize_status)
    instance_id: str | None
    project_id: str | None
    agent_id: str | None
    result_summary: str | None
    error: str | None
    created_at: datetime | None
    started_at: str | None = None
    completed_at: str | None = None
    # Cross-system correlation key (Bug F1 fix, Phase 1, 2026-06-30).
    # JobItems populate this from ``metadata.message_id`` (stamped by
    # ``JobRepository.stamp_message_id`` in Phase 1 of the defer-seam
    # bugfix); Tasks populate this from the native ``task.message_id``
    # column. Both sides are string UUIDs assigned by ``MessageQueue``
    # at message-send time. Used as the second half of the
    # ``(instance_id, message_id)`` dedup key so a standalone Task turn
    # on an instance that also has a JobItem is no longer incorrectly
    # dropped by the ``list_work`` dedup (Bug F1).
    message_id: str | None = None
    # Fix C — read-model split (mission vs mirror rendering). Two
    # additive fields that complete the read model without changing any
    # existing ``status`` semantics:
    #
    # * ``job_type`` — the JobItem-side discriminator (``"task"`` for
    #   mission / spawn-instance work, ``"message"`` for the
    #   per-message mirror receipts). ``None`` for Task-backed records
    #   (reports) where the concept does not apply. ``kind`` above
    #   collapses both ``task`` and ``message`` JobItems onto
    #   ``"job"``; ``job_type`` is the second discriminator that lets
    #   consumers tell the two JobItem kinds apart without consulting
    #   the raw ``JobItem`` row. Mirrors the ``JobItem.job_type``
    #   column directly so the wire value is the same string callers
    #   already see in the SQLModel.
    #
    # * ``mission_liveness`` — the canonical status of the linked
    #   ``Instance`` row, ONLY meaningful for mirror (message-type)
    #   JobItems. For mission (task-type) JobItems the row's own
    #   ``status`` IS the liveness signal (Phase 1, Job as Queue
    #   Proxy), so this field stays ``None``. For mirror rows the
    #   receipt (``status``) and the mission (``mission_liveness``)
    #   are two different answers (I3 — proxy-per-kind) and the
    #   renderer needs both to avoid the 28c6421b false-"everything
    #   finished" read. ``None`` when there is no linked instance
    #   (``instance_id IS NULL`` on a queue-stage row) or when the
    #   instance lookup degraded (degradation-safe contract —
    #   read fails soft per the message_metadata precedent).
    job_type: str | None = None
    mission_liveness: str | None = None
    # M1 (mission-class, 2026-09-02) — three additive mission-projection
    # fields that complete the read model without changing any existing
    # ``status`` semantics. Always-on since WS3 (the
    # M1 mission-projection kill-switch was removed):
    # they are populated by
    # :class:`daemon.services.mission_resolver.MissionResolver` at
    # projection time (pure read-model; no writes, no JobItem
    # creation):
    #
    # * ``mission_id`` — ``instance_id`` (identity == instance_id per
    #   spec §3 adjudicated under pressure-test).
    # * ``mission_epoch`` — current epoch number (1 today; precise
    #   ``epoch_count`` + ``last_epoch_at`` come with M4(ii)'s
    #   ``mission_events`` log).
    # * ``mission_terminal_reason`` — the mission-side terminal
    #   discriminator (``completed`` / ``failed`` / ``cancelled`` /
    #   ``dead_letter``). W4-hazard path: a linked DEAD JobItem
    #   flips this to ``dead_letter`` regardless of a since-revived
    #   instance.
    #
    # The values are surfaced on the four Fix-C read surfaces
    # (this ``WorkRecord``, :class:`daemon.routers.schemas.JobResponse`,
    # :class:`daemon.routers.jobs_streaming._ResolvedWork`, and the
    # jobs_crud delegation) — all four use the same WorkRecord
    # derivation so the four surfaces stay in lock-step on the
    # additive fields.
    mission_id: str | None = None
    mission_epoch: int | None = None
    mission_terminal_reason: str | None = None
    # M2 (mission-class, 2026-09-02, ``feature/mission-class``) —
    # anti-trap guardrails. ``outcome`` is ALWAYS ``None`` on the
    # transport (work) read surface (contract draft §3.2:
    # ``outcome: null`` on transport = "NOT done" by construction;
    # the mission tools carry the value when terminal). ``mission_ref``
    # is the cross-reference payload tying the work row to its linked
    # mission — same shape as the JobResponse M2 addition. Derivation
    # lives in ``daemon/routers/jobs_crud.py::_derive_m2_mission_ref``;
    # the WorkRecord keeps the fields so all four Fix-C read surfaces
    # (§8.2: WorkRecord + JobResponse + _ResolvedWork + jobs_management
    # delegation) emit them in lock-step via ``to_dict`` /
    # ``to_payload``.
    outcome: str | None = None
    mission_ref: dict[str, Any] | None = None
    # 7d4a3bd9 false-completion fix (2026-09-26) — Fix 1 unverified
    # surface. True when the linked Instance row carries
    # ``completion_gate_escalated=True`` (the gate ended the mission
    # via ``terminal_after_bound`` without an attested completion —
    # the completion is UNVERIFIED). Read-side consumers render the
    # DISTINCT status string ``completed (gate escalated —
    # unverified)`` (``daemon.constants.COMPLETION_GATE_ESCALATED_DISPLAY``)
    # instead of plain ``completed`` when this flag is set AND the
    # status is terminal-completed. ``False`` when the row has no
    # linked instance or the lookup degraded (same fail-soft contract
    # as ``mission_liveness``).
    completion_gate_escalated: bool = False
    # F10 drift-reconciler receipt block (additive). Machine-readable
    # reconciliation discriminator derived from the linked Task row's
    # reserved ``_ensemble_reconciliation`` key. ``None`` for
    # naturally-completed tasks. The THREE fields alias the SAME dict
    # object (F6: parsed once per record) so an in-place enrichment
    # mutation (the flag sync in ``daemon/tools/job_queue.py``) is
    # broadcast through all three aliases — INTENDED (documented).
    reconciliation: dict[str, Any] | None = None
    reconciliation_block: dict[str, Any] | None = None
    drift_reconciliation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this :class:`WorkRecord` to a JSON-friendly dict.

        Canonical shape for the virtual job surface — used by both
        :mod:`daemon.routers.work` (GET /api/work) and the
        :mod:`daemon.tools.job_queue` MCP tools. Field naming follows
        the JobItem.to_dict() convention (``work_id`` instead of
        ``job_id``; ``error`` for JobItem's ``error_message``) so the
        same dict shape works regardless of which table backs the row;
        ``kind`` distinguishes the two.

        ``created_at`` is normalised to an ISO-8601 string. Naive
        datetimes are coerced to UTC first so the output always
        carries the ``+00:00`` offset — frontend code can rely on
        tz-awareness without parsing the string.

        ``started_at`` / ``completed_at`` are ISO-8601 strings sourced
        from the linked Task row (D1, tz fix Phase 3):
        ``task.started_at`` is the dispatch/claim stamp and
        ``task.completed_at`` the terminal finalize stamp. A pending
        job (no claimed Task row) surfaces no ``started_at``; a
        non-terminal job surfaces no ``completed_at``.
        ``Instance.last_activity_at`` is deliberately not consulted.

        Fix C: ``job_type`` and ``mission_liveness`` are emitted on
        every record (``None`` for Task-backed records, by design —
        the values are not meaningful there). The renderer's split
        semantics are encoded in these two fields so the read model
        finally answers "is the work done?" with one answer per
        question instead of one ambiguous field.

        Returns:
            A plain ``dict`` mirroring the WorkRecord fields, with
            ``created_at`` coerced to ISO-8601 (or ``None``).
        """
        result = {
            "work_id": self.work_id,
            "kind": self.kind,
            "status": self.status,
            "instance_id": self.instance_id,
            "project_id": self.project_id,
            "agent_id": self.agent_id,
            "result_summary": self.result_summary,
            "error": self.error,
            "created_at": _serialize_created_at(self.created_at),
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            # Phase 1 F1: ``message_id`` is the cross-system correlation
            # key (JobItem → Task matching). Surface it so callers can
            # correlate a WorkRecord back to the original message that
            # drove it (matches the ``message_id`` field on
            # ``MessageQueue`` / ``Task`` / ``JobItem.job_metadata``).
            "message_id": self.message_id,
            # Fix C — read-model split (additive). See the field
            # docstring above. ``None`` for Task-backed records.
            "job_type": self.job_type,
            "mission_liveness": self.mission_liveness,
            # M1 (mission-class, 2026-09-02) — additive projection
            # fields. Always-on since WS3: the three keys surface
            # verbatim from the WorkRecord state (the architecture-
            # recommendation §5 M1 row says additive only, zero
            # writers, bit-for-bit status preserved). See the
            # field declarations and ``mission_resolver.py`` for the
            # truthmaker (Instance + W4-hazard).
            **_mission_projection_to_dict(
                mission_id=self.mission_id,
                mission_epoch=self.mission_epoch,
                mission_terminal_reason=self.mission_terminal_reason,
            ),
            # M2 (mission-class) — anti-trap guardrails on the work
            # (transport) surface. Both keys surface verbatim from
            # the WorkRecord state; ``outcome`` stays ``None`` on
            # transport (draft §3.2), ``mission_ref`` is populated
            # by ``_job_to_record`` so consumers can read the linked
            # mission's liveness in a single payload.
            "outcome": self.outcome,
            "mission_ref": self.mission_ref,
            # 7d4a3bd9 Fix 1 — unverified-surface flag (additive).
            "completion_gate_escalated": self.completion_gate_escalated,
        }
        # F10 — reconciliation block (additive). Surfaced ONLY when
        # present, so a naturally-completed receipt serializes
        # byte-for-byte as it did before this change (no reconciliation
        # keys at all).
        if self.reconciliation is not None:
            result["reconciliation"] = self.reconciliation
            result["reconciliation_block"] = self.reconciliation_block
            result["drift_reconciliation"] = self.drift_reconciliation
        return result


@dataclass(frozen=True)
class _TaskResultView:
    """Read-only Task columns the reconciliation block derivation needs.

    A duck-typed stand-in for the full ``Task`` row on the BATCHED
    list path: ``list_work`` issues ONE ``SELECT … WHERE work_id IN
    (…)`` per page and threads this view into
    ``_parse_task_reconciliation``. It carries exactly the attributes
    the block derivation reads (``result``, ``id``, ``status``,
    ``work_id``, ``instance_id``) — nothing more, so the list path
    stays one query and the block can ride a LIST surface, not only
    the detail path.

    It ALSO carries the D1 execution timing (``started_at`` /
    ``completed_at``) so the same single fetch can serve the timing
    the frozen ``TaskRepository.get_timing_by_work_ids`` used to
    supply — merging the two keeps the task leg at ONE SELECT per
    page (the S4 query budget the resolver's budget pins assert).

    W-1 constraint: ``daemon/repositories/task/repository.py`` is
    FROZEN, so the batch query is issued from the resolver against
    the engine handle the resolver already holds (``self._task_repo.
    engine``) — no method is added to the frozen repository.
    """
    id: int | None
    work_id: str | None
    status: str | None
    instance_id: str | None
    result: str | None
    started_at: datetime | None = None
    completed_at: datetime | None = None


def _serialize_created_at(value: datetime | None) -> str | None:
    """Return an ISO-8601 string for ``value``, or ``None``.

    Thin delegate to the shared serialization boundary
    (``daemon.services.timestamps.to_utc_iso``) so every read surface
    emits the SAME wire shape: aware values serialize as UTC with the
    explicit ``+00:00`` offset; naive values follow the documented
    assume-UTC policy (legacy +07-digit rows render 7h-off until the
    backfill repairs them — repair is centralized, not per-site).

    Wire-nuance (documented, not normalized): this boundary
    re-serializes parsed datetimes to the canonical ``+00:00``
    ISO shape, so a stored ``Z``-suffixed TEXT ``created_at`` can
    read back as ``...+00:00`` on ``GET /api/work`` (which emits
    :meth:`WorkRecord.to_dict`) — while the ``/api/jobs`` family
    passes the raw stored strings through verbatim. Same instant,
    different suffix rendering; aligning the two would be a wire
    contract change, not a tidy.

    Args:
        value: A ``datetime`` (tz-aware or naive) or ``None``.

    Returns:
        An ISO-8601 string, or ``None`` if ``value`` is ``None``.
    """
    return to_utc_iso(value)


# ── Reverse canonical → source status map ─────────────────────────────────
# The DB stores the *original* per-table status strings (Task
# ``running``, JobItem ``processing``, JobItem ``dead_letter``); the
# resolver's public surface speaks the canonical vocabulary. The
# ``status`` filter on ``list_work`` therefore needs the reverse map
# so a caller passing canonical ``"processing"`` finds both Task rows
# with ``status='running'`` and JobItem rows with
# ``status='processing'``. We precompute the map once from the
# forward map defined in ``work_status`` so adding a new status is a
# one-line change in ``work_status._STATUS_CANONICAL_MAP`` (the
# reverse map is rebuilt automatically on import — Python evaluates
# the module body once per process).
#
# ``dead_letter`` is the only canonical status with a single source
# (JobItem) — tasks don't have a dead-letter state, so a status filter
# for ``"dead_letter"`` excludes the Task side of the union.


def _build_canonical_to_sources() -> dict[str, set[str]]:
    """Build reverse map: canonical status → set of source status strings.

    Phase 4 cleanup: the JobItem source set is no longer used by the
    JobItem-side query (``_query_jobs`` consults ``admission_state``
    directly via ``_JOB_CANONICAL_TO_ADMISSION`` below). The map is
    still built for completeness and is used by ``_query_tasks`` to
    translate canonical status filters into ``Task.status IN (...)``
    predicates. Phase 4 cleanup removed the JobItem-only source keys
    ``"processing"`` and ``"dead_letter"`` from
    ``_STATUS_CANONICAL_MAP`` (the legacy ``JobItem.status`` column
    is no longer written in Phase 4+), so a canonical filter for
    ``"processing"`` now resolves to ``{"running"}`` (Task-only) and
    ``"dead_letter"`` resolves to ``{"dead"}`` (JobItem
    ``admission_state='dead'``, surfaced via the new
    ``_JOB_CANONICAL_TO_ADMISSION`` map).
    """
    out: dict[str, set[str]] = {}
    for source, canon in _STATUS_CANONICAL_MAP.items():
        out.setdefault(canon, set()).add(source)
    return out


_CANONICAL_TO_SOURCES: dict[str, set[str]] = _build_canonical_to_sources()


# ── Canonical → JobItem admission_state map ──────────────────────────────
# Phase 4 cleanup (Job as Queue Proxy): the JobItem query path
# (``_query_jobs``) consults the canonical ``admission_state`` column
# instead of the legacy ``status`` column. ``_CANONICAL_TO_SOURCES``
# above is keyed on the legacy source-status spelling; this parallel
# map is keyed on the canonical vocabulary and produces the set of
# ``AdmissionState`` values to feed into ``WHERE
# job_queue_items.admission_state IN (...)``.
#
# Mapping rationale (mirrors the dual-write invariant that Phase 2
# established):
#   ``pending``        → ``{'queued'}``   (PENDING    → QUEUED)
#   ``processing``     → ``{'active'}``   (PROCESSING → ACTIVE)
#   ``paused``         → ``{'active'}``   (PAUSED     → ACTIVE — pause
#                                          is an Instance concern; the
#                                          JobItem's lock is still held
#                                          and admission_state stays
#                                          ACTIVE per Plan §8.1)
#   ``completed``      → ``{'done'}``    (COMPLETED  → DONE)
#   ``failed``         → ``{'done'}``    (FAILED     → DONE)
#   ``cancelled``      → ``{'done'}``    (CANCELLED  → DONE)
#   ``dead_letter``    → ``{'dead'}``    (DEAD_LETTER → DEAD)
#
# This map is the JobItem-side analog of ``_CANONICAL_TO_SOURCES``: the
# Task-side resolver path uses ``_CANONICAL_TO_SOURCES`` to build a
# ``Task.status IN (...)`` filter (Task keeps its ``status`` column),
# while the JobItem-side resolver path uses ``_JOB_CANONICAL_TO_ADMISSION``
# to build a ``JobItem.admission_state IN (...)`` filter.
_JOB_CANONICAL_TO_ADMISSION: Final[dict[str, set[str]]] = {
    "pending": {AdmissionState.QUEUED.value},
    "processing": {AdmissionState.ACTIVE.value},
    "paused": {AdmissionState.ACTIVE.value},
    "completed": {AdmissionState.DONE.value},
    "failed": {AdmissionState.DONE.value},
    "cancelled": {AdmissionState.DONE.value},
    "dead_letter": {AdmissionState.DEAD.value},
}


# ── Per-token JobItem status filter (Bug F3 fix) ──────────────────────────
# Phase 2 of the defer-seam bugfix (F3): the canonical→admission map
# above is lossy (``completed`` / ``failed`` / ``cancelled`` all collapse
# onto ``admission_state='done'``), so a ``list_work(status="failed")``
# filter currently returns ZERO rows (the SQL ``WHERE admission_state IN
# ('done')`` matches done rows but the resolver has no further way to
# disambiguate the cause). The :class:`JobStatusFilter` dataclass carries
# the admission_state + an OPTIONAL ``terminal_reason`` discriminator so
# the JobItem query can build a precise ``WHERE admission_state = ? AND
# terminal_reason = ?`` (or ``... OR terminal_reason IS NULL`` for the
# completed-semantics default) per canonical status token.
#
# ``terminal_reason_null_allowed=True`` is reserved for the
# ``completed`` semantic: pre-7c rows with NULL ``terminal_reason`` are
# treated as completed per the lossy ``done → completed`` legacy map.
# ``failed`` / ``cancelled`` filters are strict — only rows whose
# ``terminal_reason`` was explicitly written by the terminal-write
# boundary match (a NULL ``terminal_reason`` on a done row is no longer
# ambiguous once the backfill has run; pre-backfill rows simply surface
# under completed and that is acceptable).
#
# Callers passing raw ``admission_state`` strings (e.g. ``"active"``)
# fall through to the backward-compat branch which builds a
# ``JobStatusFilter(admission_state=<value>)`` with NO ``terminal_reason``
# predicate — preserving the pre-F3 behaviour for those callers.
#
# M3 (mission-class, 2026-09-03, ``feature/mission-class``) — per-kind
# dispatch (ADR-MISSION-01 §6.6 I3 amendment). ``completed`` now means
# TASK terminal only; ``settled`` means MIRROR terminal. The
# :class:`JobStatusFilter` carries an OPTIONAL ``job_type`` predicate
# so the canonical-token → SQL filter mapping disambiguates the kind.
# ``completed`` filters task rows; ``settled`` filters mirror rows;
# pre-7c hedge (NULL terminal_reason) stays on ``completed`` only —
# pre-7c rows predate the rename and never carry
# ``job_type='message'``, so they surface under ``completed`` (not
# ``settled``).
@dataclass(frozen=True)
class JobStatusFilter:
    """A single predicate on the JobItem side of ``list_work``.

    Carries the ``admission_state`` value to filter on and an optional
    ``terminal_reason`` discriminator for the disambiguation done in
    F3 (see module docstring). Multiple filters are combined with OR
    semantics; each filter's two/three clauses are ANDed.

    Attributes:
        admission_state: The ``JobItem.admission_state`` value to
            filter on (one of ``"queued"``, ``"active"``, ``"done"``,
            ``"dead"``).
        terminal_reason: Optional ``JobItem.terminal_reason`` value to
            AND with ``admission_state``. ``None`` means "no
            terminal_reason filter" — used for non-terminal canonical
            statuses (``pending`` / ``processing`` / ``paused`` /
            ``dead_letter``) and for the backward-compat raw
            ``admission_state`` fallback.
        terminal_reason_null_allowed: When True, a NULL
            ``terminal_reason`` on the row also satisfies this filter
            (used only for the ``completed`` semantic so pre-7c
            backfill rows with NULL ``terminal_reason`` still surface
            under ``status="completed"``).
        job_type: Optional ``JobItem.job_type`` value to AND with
            ``admission_state``. ``None`` means "no job_type filter"
            — used for non-terminal canonical statuses and the
            backward-compat raw ``admission_state`` fallback. M3: set
            to ``"task"`` for the ``completed`` semantic (per-kind
            matching — mirror rows now match ``settled``, not
            ``completed``) and to ``"message"`` for the ``settled``
            semantic (mirror-receipt terminal; ADR-MISSION-01 §6.6 I3
            amendment).
    """

    admission_state: str
    terminal_reason: str | None = None
    terminal_reason_null_allowed: bool = False
    job_type: str | None = None


def _canonical_to_job_filters(canonical_statuses: list[str]) -> list[JobStatusFilter]:
    """Translate canonical-status tokens into :class:`JobStatusFilter` rows.

    Each canonical token maps to one (or more, for ``paused``) filter
    rows. The result is what :meth:`_query_jobs` consumes — replacing
    the pre-F3 plain ``admission_state`` set with a structured
    per-token predicate that carries the ``terminal_reason``
    discriminator.

    Backward compatibility: tokens that are NOT canonical statuses
    (e.g. a caller passing ``"active"`` or ``"done"`` directly) are
    treated as raw ``admission_state`` values and produce a filter
    row WITHOUT a ``terminal_reason`` predicate — matching the pre-F3
    behaviour for those call sites. This is the
    "Maintain backward compatibility: Callers that pass raw
    ``admission_state`` strings must continue to work." contract
    from the F3 spec.

    Args:
        canonical_statuses: The deduplicated, lowercased tokens from
            the caller-supplied ``status`` filter (already split on
            ``,`` and stripped by the caller in :meth:`list_work`).

    Returns:
        A list of :class:`JobStatusFilter` — empty when the input is
        empty (caller did not pass a status filter).
    """
    filters: list[JobStatusFilter] = []
    for token in canonical_statuses:
        if token == "completed":
            # F3: completed semantics — admission_state='done' AND
            # (terminal_reason='completed' OR terminal_reason IS NULL).
            # The OR-NULL branch is the legacy compatibility hedge:
            # pre-7c rows have NULL ``terminal_reason`` and are
            # treated as completed per the lossy ``done → completed``
            # mapping in ``_ADMISSION_TO_LEGACY_STATUS``.
            #
            # M3 (mission-class, 2026-09-03) — per-kind dispatch
            # (ADR-MISSION-01 §6.6 I3 amendment). ``completed`` now
            # means TASK terminal only — mirror rows (job_type=
            # ``"message"``) match ``settled`` instead. The
            # ``job_type="task"`` predicate is added here so a
            # ``list_jobs(status="completed")`` filter returns TASK
            # rows only. Mirror rows need ``status="settled"`` to
            # match. Pre-7c hedge (NULL terminal_reason) stays for
            # backward compat (pre-7c rows never carry
            # ``job_type="message"``).
            filters.append(JobStatusFilter(
                admission_state=AdmissionState.DONE.value,
                terminal_reason="completed",
                terminal_reason_null_allowed=True,
                job_type="task",
            ))
        elif token == "settled":
            # M3 (mission-class, 2026-09-03) — the mirror-receipt
            # terminal. Strict — no NULL hedge (pre-7c rows never
            # carry ``job_type="message"`` and the rename is CLEAN
            # per the ADR-MISSION-01 §6.6 "Directed modifications"
            # spec). Matches JobItem rows with
            # ``admission_state='done'`` AND
            # ``terminal_reason='completed'`` AND
            # ``job_type='message'``. Task rows (with
            # ``terminal_reason='completed'``) match ``completed``
            # (not ``settled``); the per-kind split is the whole
            # point of the rename.
            filters.append(JobStatusFilter(
                admission_state=AdmissionState.DONE.value,
                terminal_reason="completed",
                terminal_reason_null_allowed=False,
                job_type="message",
            ))
        elif token == "failed":
            # F3: failed semantics — admission_state='done' AND
            # terminal_reason='failed' (strict, no NULL). M3
            # preserves this — both task and mirror rows can fail
            # (e.g. DLQ via admission_state='dead' is handled below;
            # ``failed`` is a kind-agnostic terminal reason).
            filters.append(JobStatusFilter(
                admission_state=AdmissionState.DONE.value,
                terminal_reason="failed",
                terminal_reason_null_allowed=False,
            ))
        elif token == "cancelled":
            # F3: cancelled semantics — admission_state='done' AND
            # terminal_reason='cancelled' (strict, no NULL). Same
            # kind-agnostic rationale as ``failed`` above.
            filters.append(JobStatusFilter(
                admission_state=AdmissionState.DONE.value,
                terminal_reason="cancelled",
                terminal_reason_null_allowed=False,
            ))
        elif token in _JOB_CANONICAL_TO_ADMISSION:
            # pending / processing / paused / dead_letter — no
            # terminal_reason filter (non-terminal canonical statuses).
            for adm in _JOB_CANONICAL_TO_ADMISSION[token]:
                filters.append(JobStatusFilter(admission_state=adm))
        elif token in {s.value for s in AdmissionState}:
            # Backward-compat: caller passed a raw admission_state
            # value (e.g. ``"active"``). No terminal_reason filter —
            # matches the pre-F3 behaviour for these callers.
            filters.append(JobStatusFilter(admission_state=token))
        else:
            # Unknown token — defensive fallback. Pre-F3 this was
            # passed straight through as an admission_state value
            # (which produced zero matches on a strict schema). Keep
            # the same behaviour here so unknown tokens don't silently
            # start matching more rows after the F3 fix.
            filters.append(JobStatusFilter(admission_state=token))
    return filters


def _parse_iso_datetime(value: Any) -> datetime | None:
    """Parse a JobItem-style ISO-8601 string into a ``datetime``.

    JobItem stores ``created_at`` as ``datetime.now(timezone.utc).isoformat()``
    which yields strings like ``"2026-06-27T13:09:05.827319+00:00"``. We
    use ``datetime.fromisoformat`` (Python 3.11+ handles the
    microsecond + timezone-offset form natively). Returns ``None`` for
    ``None`` input or unparseable strings so callers can degrade
    gracefully instead of raising out of ``list_work``.

    Args:
        value: A value expected to be an ISO-8601 string (or None).

    Returns:
        Parsed ``datetime`` with tzinfo, or ``None`` if the input was
        None or unparseable.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return coerce_to_aware_utc(value)
    try:
        return coerce_to_aware_utc(datetime.fromisoformat(value))
    except (ValueError, TypeError):
        logger.debug("work_resolver: unparseable created_at value %r", value)
        return None


def _normalize_sort_key(value: datetime | None) -> datetime:
    """Return a tz-aware UTC ``datetime`` suitable as a sort key.

    The :class:`WorkRecord` ``created_at`` field mixes two storage
    shapes: Task rows give us a SQLAlchemy-loaded ``datetime`` (SQLite
    strips tz info on round-trip, so it comes back naive), while
    JobItem rows give us a parsed ISO string (always tz-aware). Python
    refuses to compare naive and aware datetimes, so we coerce every
    sort key to aware-UTC here. ``None`` sorts as
    ``datetime.min`` (tz-aware) so missing timestamps sink to the end
    on a newest-first sort.

    Args:
        value: A ``datetime`` (tz-aware or naive) or ``None``.

    Returns:
        A tz-aware UTC ``datetime``. Never raises.
    """
    floor = datetime.min.replace(tzinfo=timezone.utc)
    if value is None:
        return floor
    coerced = coerce_to_aware_utc(value)
    return coerced if coerced is not None else floor


def _parse_task_result_summary(task: Task) -> str | None:
    """Convert ``Task.result`` (JSON string) into a ``result_summary`` string.

    DIVERGES (intentionally) from the legacy rule in
    ``daemon/routers/messages.py`` — the ``GET /messages/{id}/status``
    route still ``json.dumps`` the WHOLE parsed payload (that route is
    filtered separately so the reconciler's reserved block does not
    leak there), while this helper extracts the v0.13.9 envelope's
    clean ``content`` text (DEFECT-1 fix, commit 1e12944a). This
    helper's shape:

    * If ``Task.result`` is empty/None → ``None``.
    * If ``Task.result`` is not JSON → the raw string, verbatim.
    * If ``Task.result`` parses to a dict and carries a ``content``
      key with a non-None value (the guard is ``is not None`` —
      ``"content": null`` falls through to the whole-dict dump below;
      the v0.13.9 ``complete_task`` producer stamp shape
      ``{"success": True, "message_id": "x", "content": "<text>"}``
      normally carries text) →
      surface the ``content`` text verbatim. This is the agent's
      last assistant message — the durable home per the v0.13.9 fix
      (commit 540a5f16, ``fix/job-completed-result-arm``).
    * If ``Task.result`` parses to a RECONCILER-SETTLED payload (it
      carries the reserved reconciliation key, the reconciler actor
      marker, or a top-level ``reconciled: true``) AND carries no
      ``content`` → ``""`` (the EMPTY STRING).
    * If ``Task.result`` parses to a dict WITHOUT a ``content`` key
      (or with ``"content": null``) and is NOT reconciler-settled →
      ``json.dumps`` the whole dict (the prior fallback) so callers
      still receive a string. This is BASE behaviour — e.g. an empty
      dict ``{}`` renders ``"{}"``, NOT ``None``.
    * If ``Task.result`` parses to any non-dict JSON value →
      ``json.dumps`` it (so the frontend always receives a string)
      for scalars, or return verbatim if it parses to a string.

    TWO SENTINELS, ONE MEANING EACH
    -------------------------------
    ``None`` means "there is NO RESULT AT ALL" (no ``task.result``).
    ``""`` means "the result is KNOWN-EMPTY" — a reconciler-settled
    task whose lane measurement the reconciler never had. The two
    read surfaces key off the distinction:

    * ``daemon/services/work_notifier.py`` (the watcher body builder):
      the job-kind terminal branch fetches the authoritative
      last-assistant-message ONLY when ``effective_result is not
      None``. With ``None`` the branch is unreachable and the
      reconciled receipt loses the measurement the lane actually
      produced. With ``""`` the branch fires, the fetch replaces the
      empty slot with the real measurement, and when the fetch yields
      nothing the body renders NO ``Result:`` block (the envelope
      builder tests truthiness) — an EMPTY summary, never the
      reconciler's bookkeeping JSON.
    * ``daemon/tools/job_queue.py`` (``_enrich_terminal_record``):
      the ``needs_result`` gate tests ``result_summary is None`` OR
      ``(result_summary == "" and the record carries a reconciliation
      block)``. The gate is scoped (see that file) so a record carrying
      a reconciliation block and an EMPTY summary still enriches.

    Both surfaces therefore recover the lane's real measurement at
    read time, and neither can render the reconciler's JSON.

    LEGACY-COMPAT (accepted, deliberate): the reconciler detection is
    BROAD — ANY top-level ``reconciled: true`` classifies a payload
    as reconciler-settled, not just the reserved key / actor marker.
    A pre-reserved-key reconciler payload (written by an older
    reconciler) is still a reconciler payload, so the broad test is
    the compatible one. The reserved key remains the WRITE-side
    canonical location.

    Args:
        task: The Task row whose ``result`` field to parse.

    Returns:
        A string summary; ``None`` ONLY when ``task.result`` is empty
        (no result at all). A non-JSON ``task.result`` renders
        verbatim; a dict renders its ``content`` value, or ``""`` for a
        reconciler-settled payload, or the whole-dict JSON otherwise.
    """
    raw = task.result
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return raw
    if isinstance(parsed, dict):
        content_value = parsed.get("content")
        if content_value is not None:
            if isinstance(content_value, str):
                return content_value
            return json.dumps(content_value)

        if _is_reconciler_payload(parsed):
            return ""

        # Whole-dict fallback — BASE behaviour. The reserved key is
        # NOT stripped here, and that is DELIBERATE, not an oversight:
        # the branch above already returned for ANY payload carrying
        # it (``_is_reconciler_payload`` tests
        # ``RECONCILIATION_RESERVED_KEY in parsed`` FIRST), so a strip
        # below this point could never remove anything. The old
        # comprehension was a SEMANTIC NO-OP that LOOKED load-bearing
        # — and its comment described a behaviour the code did not
        # have. The block therefore cannot leak here.
        #
        # NOTE: an EMPTY dict ``{}`` renders ``"{}"`` here — BASE
        # behaviour, deliberately NOT ``None`` (the ``""`` sentinel
        # applies ONLY to a reconciler payload).
        return json.dumps(parsed)
    return parsed if isinstance(parsed, str) else json.dumps(parsed)


def _is_reconciler_payload(parsed: dict) -> bool:
    """True when ``parsed`` is a reconciler-settled ``task.result`` envelope.

    LEGACY-COMPAT (accepted, deliberate): the detection is BROAD —
    ANY top-level ``reconciled: true`` classifies the payload, not
    just the reserved key / actor marker. A payload written by an
    older reconciler (before the reserved key existed) is still a
    reconciler payload, so the broad test is the compatible one. The
    reserved key remains the WRITE-side canonical location.
    """
    return (
        RECONCILIATION_RESERVED_KEY in parsed
        or parsed.get("completed_by") == RECONCILER_ACTOR
        or parsed.get("reconciled") is True
    )


@dataclass(frozen=True)
class _ReconciliationObserver:
    """Read-time observations the reconciliation block needs.

    Split out of :func:`_parse_task_reconciliation` so the LIST path can
    serve BOTH observations from per-page BATCHED maps. W-1's hard
    constraint: the list path issues ONE query per page (plus at most
    ONE conditional owner-existence query) — NEVER a per-row ``get``
    (the N+1 shape).

    * ``live_task_state(task_id)`` -> ``(status, present)``:
      ``status`` is a Task status string, ``LIVE_TASK_STATE_GONE``
      (``"gone"``) or ``LIVE_TASK_STATE_UNKNOWN`` (``"unknown"``);
      ``present`` is True / False / None (None == unknown — no
      observation was made).
    * ``owner_state(owner_job_id)`` -> one of the
      ``OWNER_RESOLVABLE_*`` constants.

    NO state is produced without an observation: a lookup that was never
    made (or that failed) yields ``"unknown"`` / ``"lookup_error"``, NOT
    ``"gone"`` / ``"not_found"``.
    """

    live_task_state: Callable[[int], "tuple[str | None, bool | None]"]
    owner_state: Callable[[str | None], str]


def _default_reconciliation_observer(
    task_repo: "TaskRepository | None",
    job_repo: "JobRepository | None",
) -> _ReconciliationObserver:
    """Build the DETAIL-path observer (direct repository lookups).

    The DETAIL path resolves ONE record at a time, so a per-record
    lookup is not an N+1 (accepted). The LIST path builds its own
    observer from the per-page batched maps — see
    :func:`_list_reconciliation_observer`.
    """

    def live_task_state(task_id: int) -> "tuple[str | None, bool | None]":
        if task_repo is None:
            return (LIVE_TASK_STATE_UNKNOWN, None)
        try:
            live_task = task_repo.get(task_id)
        except Exception as exc:
            # M6 / W-3: log the exception CLASS ONLY — the raw text can
            # carry query fragments / connection strings.
            logger.warning(
                "work_resolver: live-task re-resolution failed for "
                "task_id=%s (%s) — status is unknown",
                task_id,
                type(exc).__name__,
            )
            return (LIVE_TASK_STATE_UNKNOWN, None)
        if live_task is None:
            return (LIVE_TASK_STATE_GONE, False)
        status = getattr(live_task, "status", None)
        if status is None:
            return (LIVE_TASK_STATE_UNKNOWN, None)
        return (status, True)

    def owner_state(owner_job_id: str | None) -> str:
        if job_repo is None:
            # NO OBSERVATION WAS MADE — the repository handle is
            # absent, so there is NO evidence about the owner one way
            # or the other. Ruling 4: no state without an observation.
            # ``not_found`` is a POSITIVE claim of absence ("I looked
            # and it was not there"); "I could not look" is not that
            # claim. The live-task leg already reports ``unknown`` for
            # the same no-observation case — the owner leg must agree.
            return OWNER_RESOLVABLE_LOOKUP_ERROR
        if not owner_job_id:
            # Same class: there is no id to look up, so no lookup was
            # made and no observation exists.
            return OWNER_RESOLVABLE_LOOKUP_ERROR
        try:
            owner_job = job_repo.get(owner_job_id)
        except Exception as exc:
            logger.warning(
                "work_resolver: owner resolution failed for owner_job_id=%s "
                "(%s) — owner resolvability is unknown",
                owner_job_id,
                type(exc).__name__,
            )
            return OWNER_RESOLVABLE_LOOKUP_ERROR
        if owner_job is None:
            return OWNER_RESOLVABLE_NOT_FOUND
        return OWNER_RESOLVABLE_RESOLVED

    return _ReconciliationObserver(live_task_state, owner_state)


def _list_reconciliation_observer(
    task_status_by_id: "dict[int, str | None]",
    known_job_ids: "set[str]",
    existing_owner_ids: "set[str]",
    owner_lookup_degraded: bool,
) -> _ReconciliationObserver:
    """Build the LIST-path observer from the per-page BATCHED maps.

    W-1: the list path must not issue a per-row ``get``. Both
    observations are therefore served from data the page ALREADY
    fetched:

    * the live task's read-time status comes from the page's batched
      task payload (the same row the block was read from — the
      reconciler writes the block INTO the live task's ``result``, so
      ``live_task_id`` is that row's own id);
    * the owner's resolvability comes from the job ids the page already
      holds (every one of them is a real JobItem) plus the ids the
      CONDITIONAL owner-existence batch confirmed.

    A task id the page never observed is ``"unknown"`` — NOT
    ``"gone"``: absence from a page is not evidence of absence from the
    table.
    """

    def live_task_state(task_id: int) -> "tuple[str | None, bool | None]":
        if task_id not in task_status_by_id:
            return (LIVE_TASK_STATE_UNKNOWN, None)
        status = task_status_by_id[task_id]
        if status is None:
            return (LIVE_TASK_STATE_UNKNOWN, None)
        return (status, True)

    def owner_state(owner_job_id: str | None) -> str:
        if not owner_job_id:
            # NO OBSERVATION — there is no id to look up. ``not_found``
            # would be a positive claim of absence (Ruling 4 forbids a
            # state without an observation).
            return OWNER_RESOLVABLE_LOOKUP_ERROR
        if owner_job_id in known_job_ids or owner_job_id in existing_owner_ids:
            return OWNER_RESOLVABLE_RESOLVED
        if owner_lookup_degraded:
            return OWNER_RESOLVABLE_LOOKUP_ERROR
        # The conditional owner-existence batch QUERIED this id and did
        # not find it — a REAL observation of absence, so
        # ``not_found`` is truthful here (unlike the branches above).
        return OWNER_RESOLVABLE_NOT_FOUND

    return _ReconciliationObserver(live_task_state, owner_state)


def _owner_job_ids_in_result(result_text: str | None) -> "set[str]":
    """Collect the owner job ids named by the reconciliation block.

    Used by the LIST path to decide WHICH owner ids need a batched
    existence check (the page's own job ids are already proven to
    exist). Returns an empty set for anything that is not a
    reconciler-settled payload.
    """
    if not result_text:
        return set()
    try:
        parsed = json.loads(result_text)
    except (ValueError, TypeError):
        return set()
    if not isinstance(parsed, dict):
        return set()
    block = parsed.get(RECONCILIATION_RESERVED_KEY)
    if not isinstance(block, dict):
        return set()
    owner_job_id = block.get("owner_job_id")
    if isinstance(owner_job_id, str) and owner_job_id:
        return {owner_job_id}
    return set()


def _parse_task_reconciliation(
    task: Task,
    task_repo: "TaskRepository | None" = None,
    job_repo: "JobRepository | None" = None,
    *,
    observer: "_ReconciliationObserver | None" = None,
) -> "dict[str, Any] | None":
    """Extract the reconciliation block from ``Task.result``, if any.

    Returns the block dict persisted under the reserved key
    ``RECONCILIATION_RESERVED_KEY``, normalised so all aliases carry
    the same value. Returns ``None`` when the task row has no result
    or no reconciliation block (natural completion).

    Ruling 4: the block carries BOTH the historical claim
    (``live_task_status_at_reconciliation`` — the task's status at
    reconciliation time, a claim about then, not now) AND the
    read-time re-derived state (``live_task_status_now`` /
    ``live_task_present_now``). The latter is re-resolved through an
    OBSERVER (see :class:`_ReconciliationObserver`): the DETAIL path's
    observer reads the task row directly; the LIST path's observer is
    backed by the per-page batched maps, so the list path issues no
    per-row ``get`` (W-1).

    The three read-time states are EXACTLY:

    * a Task status string — the task row was OBSERVED.
    * ``LIVE_TASK_STATE_GONE`` (``"gone"``) — the RECORDED task id no
      longer resolves to a task row. STRUCTURAL NOTE: the block
      itself lives INSIDE ``task.result``, so a DELETED task row
      means there is NO receipt left to read at all. ``"gone"``
      therefore means "the task id recorded in this block no longer
      resolves", NOT "the row vanished under us".
    * ``LIVE_TASK_STATE_UNKNOWN`` (``"unknown"``) — the lookup FAILED
      (a DB error). A bare ``except`` used to label every DB failure
      as ``"gone"``, which fabricated an observation that never
      happened. NO state is produced without an observation.

    ``owner_resolvable`` (W-2) carries the read-time owner-resolution
    outcome: ``"resolved"`` / ``"not_found"`` / ``"lookup_error"``.
    Computed ONLY when a block is present (the owner lookup fires
    only for reconciler-settled records — never on the normal path).

    ACCEPTED (documented, not defects):

    * TWO JSON parses per record — this helper and
      ``_parse_task_result_summary`` each parse ``Task.result`` once.
      Kept: they are independent surfaces (the summary is the lane's
      measurement, the block is the reconciler's discriminator) and
      merging them would couple two different contracts.
    * INNER-TYPE NORMALIZATION ASYMMETRY — ``_parse_task_result_summary``
      coerces a non-string ``content`` value to JSON text; the block's
      ``measurement`` keeps the raw value. Kept: the summary is a
      display string, the block is machine-readable.
    * N+1 ON RECONCILED DETAIL ROWS — the DETAIL path re-resolves the
      live task and the owner per record (one record, so it is not an
      N+1 in the page sense). The LIST path resolves BOTH from the
      page's batched maps instead (see :func:`_list_reconciliation_
      observer`) — W-1's batching does not worsen the detail cost.
    """
    raw = getattr(task, "result", None)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    block = parsed.get(RECONCILIATION_RESERVED_KEY)
    if not isinstance(block, dict):
        if _is_reconciler_payload(parsed):
            block = {
                "reconciled": parsed.get("reconciled", True),
                "completed_by": parsed.get("completed_by", RECONCILER_ACTOR),
                "live_task_id": getattr(task, "id", None),
                "live_task_status_at_reconciliation": parsed.get(
                    "live_task_status", getattr(task, "status", None)
                ),
                "owner_job_id": getattr(task, "work_id", None),
                "owner_instance_id": getattr(task, "instance_id", None),
                "reason": parsed.get("reason"),
                "measurement_recovered_at_reconciliation": bool(
                    parsed.get("content") is not None
                ),
                "measurement_recovered": bool(parsed.get("content") is not None),
                "measurement": parsed.get("content"),
                "measurement_source": (
                    MEASUREMENT_SOURCE_PRESERVED
                    if parsed.get("content") is not None
                    else MEASUREMENT_SOURCE_NONE
                ),
            }
        else:
            return None

    historical = block.get("live_task_status_at_reconciliation")
    if historical is None:
        historical = block.get("live_task_status")  # legacy INPUT only
    if historical is None:
        historical = getattr(task, "status", None)

    live_task_id = block.get("live_task_id", getattr(task, "id", None))

    # W-1 / W-3: the read-time observations come from an OBSERVER. The
    # DETAIL path uses the repository-backed default (one record, so a
    # per-record lookup is not an N+1); the LIST path injects a
    # page-scoped observer backed by per-page BATCHED maps, so the list
    # path never issues a per-row ``get``.
    if observer is None:
        observer = _default_reconciliation_observer(task_repo, job_repo)
        has_live_observer = task_repo is not None
    else:
        has_live_observer = True

    if has_live_observer and live_task_id is not None:
        current_status, present_now = observer.live_task_state(live_task_id)
    else:
        current_status = getattr(task, "status", None)
        present_now = True
        if current_status is None:
            present_now = None
            current_status = LIVE_TASK_STATE_UNKNOWN

    owner_job_id = block.get("owner_job_id", getattr(task, "work_id", None))
    owner_instance_id = block.get(
        "owner_instance_id", getattr(task, "instance_id", None)
    )
    owner_resolvable = observer.owner_state(owner_job_id)

    normalised = {
        "reconciled": block.get("reconciled", True),
        "completed_by": block.get("completed_by", RECONCILER_ACTOR),
        "live_task_id": live_task_id,
        "live_task_status_at_reconciliation": historical,
        "live_task_status_now": current_status,
        "live_task_present_now": present_now,
        "owner_job_id": owner_job_id,
        "owner_instance_id": owner_instance_id,
        "owner_resolvable": owner_resolvable,
        "reason": block.get("reason"),
        "measurement_recovered_at_reconciliation": bool(
            block.get(
                "measurement_recovered_at_reconciliation",
                block.get("measurement_recovered", parsed.get("content") is not None),
            )
        ),
        "measurement_recovered": bool(
            block.get("measurement_recovered", parsed.get("content") is not None)
            or parsed.get("content") is not None
        ),
        "measurement": block.get("measurement", parsed.get("content")),
        # W-3: WHERE the measurement came from. ``"preserved"`` — a
        # pre-existing ``content`` survived the reconciler's write;
        # ``"none"`` — no measurement existed; ``"recovered_at_read"``
        # — the read-time enrichment seam recovered it. A legacy block
        # with no marker is derived: a payload that DID carry a
        # ``content`` had it preserved.
        "measurement_source": block.get(
            "measurement_source",
            (
                MEASUREMENT_SOURCE_PRESERVED
                if parsed.get("content") is not None
                else MEASUREMENT_SOURCE_NONE
            ),
        ),
    }
    return normalised


def _serialize_instance_datetime(value: Any) -> str | None:
    """Return an ISO-8601 string for an Instance timestamp value, or ``None``.

    The Instance table mixes ``datetime`` (``last_activity_at``) and
    ``str`` (``created_at`` / ``updated_at`` / ``paused_at``) timestamp
    shapes. ``JobResponse.started_at`` / ``JobResponse.completed_at``
    expect ISO-8601 strings. ``datetime`` values are coerced to UTC
    then formatted; ISO-8601 strings are returned verbatim; ``None`` or
    other types return ``None``.

    Args:
        value: A ``datetime``, ISO-8601 string, or ``None``.

    Returns:
        An ISO-8601 string, or ``None``.
    """
    return to_utc_iso(value)


def _task_started_at(
    task_timing: "tuple[datetime | None, datetime | None] | None",
) -> str | None:
    """Resolve the ``started_at`` value for a WorkRecord (D1).

    D1 timing semantics (``feature/fix-job-queue-timestamps-tz``,
    Phase 3): job-view ``started_at`` is TRUE WORK-START sourced
    from the Task row — ``task.started_at`` is the dispatch/claim
    stamp (set atomically by ``TaskRepository.claim_pending_task``
    when a worker takes the task; it is RETAINED across retries
    only insofar as each retry mints a fresh Task row with its own
    claim stamp). A PENDING job (no Task row yet, or a Task whose
    ``started_at`` is NULL because no worker has claimed it) shows
    NO ``started_at``.

    The previous Phase-5 sourcing (``Instance.last_activity_at``
    with ``Instance.created_at`` fallback) was WRONG for job
    timing: ``last_activity_at`` is bumped by unrelated instance
    activity (revives, terminal mirrors, parent cascades), so it
    drifted arbitrarily from the actual work-start. Its writers are
    now naive-UTC digits (commit 3) but the column is no longer
    consulted for job timing at all.

    Args:
        task_timing: Optional ``(started_at, completed_at)`` tuple
            from the linked Task row (``work_id`` linkage). ``None``
            means no Task row exists for this work unit.

    Returns:
        An ISO-8601 string, or ``None`` (pending / unclaimed).
    """
    if task_timing is None:
        return None
    return to_utc_iso(task_timing[0])


def _task_completed_at(
    task_timing: "tuple[datetime | None, datetime | None] | None",
) -> str | None:
    """Resolve the ``completed_at`` value for a WorkRecord (D1).

    D1: job-view ``completed_at`` is the Task row's terminal finalize
    stamp — ``task.completed_at`` (set by ``complete_task`` /
    ``fail_task`` / the cancel paths in the same transaction as the
    terminal status flip). A non-terminal work unit (no Task row, or
    a Task with NULL ``completed_at``) surfaces ``None`` — a
    non-terminal job never reports a completion time.

    The previous Phase-5 sourcing (``Instance.updated_at`` on
    terminal instances) conflated "the instance row was last
    written" with "this work unit finished" — the instance keeps
    receiving writes (attestation counters, mission fields) after a
    work unit settles, so the value drifted forward over time.

    Args:
        task_timing: Optional ``(started_at, completed_at)`` tuple
            from the linked Task row. ``None`` means no Task row
            exists for this work unit.

    Returns:
        An ISO-8601 string, or ``None`` (not yet terminal).
    """
    if task_timing is None:
        return None
    return to_utc_iso(task_timing[1])


# ── WorkResolverService ────────────────────────────────────────────────────
# Constructor-injected service (mirrors ``JobQueueService`` /
# ``JobQueueMgmtService`` in this package). Wired in ``daemon/api.py``
# during application startup using the same ``manager.engine`` /
# ``create_job_repository`` plumbing the JobQueue services already use.


def _derive_m2_mission_ref_on_work(
    *,
    work_record_status: str | None,
    job_type: str | None,
    mission_liveness: str | None,
    mission_id: str | None,
    agent_id: str | None,
) -> dict[str, Any] | None:
    """Compose the M2 ``mission_ref`` cross-reference on the work surface.

    M2 (mission-class, 2026-09-02, ``feature/mission-class``) — the
    work (transport) surface mirrors the JobResponse M2 addition. The
    cross-reference ties a :class:`WorkRecord` to its linked mission
    so an agent can read ``mission_ref.liveness`` from a single
    payload (mandatory on terminal payloads per contract draft §3.3;
    surfaced uniformly on every payload for shape uniformity with the
    JobResponse surface).

    The derivation mirrors ``_derive_m2_mission_ref`` in
    ``daemon/routers/jobs_crud.py`` — same shape, same fields. Both
    helpers source from the same resolver-backed fields and stay in
    lock-step on the four Fix-C read surfaces (§8.2).

    Args:
        work_record_status: The :class:`WorkRecord` ``status`` (the
            row's canonical work-side status — derived from
            ``_derive_legacy_status``).
        job_type: The ``job_type`` discriminator (``"task"`` /
            ``"message"`` / ``None`` for Task-backed records).
        mission_liveness: The Fix-C split-semantics field; canonical
            mission vocabulary for mirror rows, ``None`` for task
            rows (where ``status`` IS the liveness).
        mission_id: The mission identity (``== instance_id``). May be
            ``None`` when the resolver degraded.
        agent_id: The agent on whose behalf the mission is working.
            May be ``None`` when the resolver degraded.

    Returns:
        A ``dict`` with the three keys (``mission_id``, ``agent_id``,
        ``liveness``) — ``None`` when the resolver degraded across all
        three fields (the renderer falls back to the receipt-only
        view per §8.2).
    """
    if job_type == "task":
        # Task row: ``status`` IS the canonical mission liveness
        # (the row IS its own mission — task job `completed` STAYS,
        # §6.7). ``mission_liveness`` is intentionally ``None`` by
        # the Fix C split-semantics contract.
        liveness = work_record_status
    else:
        # Mirror row (or unknown / degraded): ``mission_liveness``
        # is the canonical view. Fall back to ``status`` only when
        # the resolver degraded to ``None`` (the §8.2 "split
        # semantics unavailable" degrade — surface the row's own
        # status so the renderer still has a value to display).
        liveness = (
            mission_liveness if mission_liveness is not None
            else work_record_status
        )
    if mission_id is None and agent_id is None and liveness is None:
        return None
    return {
        "mission_id": mission_id,
        "agent_id": agent_id,
        "liveness": liveness,
    }


class WorkResolverService:
    """Resolve and list virtual-job work records across Task and JobItem tables.

    The resolver is the single read API for the virtual job management
    surface. It treats ``task`` and ``job_queue_items`` as one logical
    collection of "work units", each identified by a stable ``work_id``
    (a UUID4 string assigned at row creation), and exposes them through
    the :class:`WorkRecord` view-model that speaks the canonical status
    vocabulary.

    Construction pattern matches ``JobQueueService``: caller passes the
    repositories directly. The service does not hold any state — every
    method call hits the DB through the underlying repositories.
    """

    def __init__(
        self,
        task_repo: "TaskRepository",
        job_repo: "JobRepository",
        instance_repo: "SQLModelInstanceRepository",
        mission_resolver: "MissionResolver | None" = None,
    ) -> None:
        """Initialize the resolver with the three repositories it needs.

        Args:
            task_repo: ``TaskRepository`` for ``task`` table lookups
                (used for the ``task`` side of ``resolve_work`` and
                ``list_work``). Must already be wired against the same
                engine the rest of the services use — sharing the
                engine avoids SQLite WAL lock contention.
            job_repo: ``JobRepository`` for ``job_queue_items`` lookups
                (the ``job`` side of the resolver).
            instance_repo: ``SQLModelInstanceRepository`` for the
                ``agent_id`` lookup on Task rows (Task has no
                ``agent_id`` column — agent identity lives on the
                instance). JobItem rows carry ``agent_id`` directly, so
                this repo is only consulted on the Task branch.
            mission_resolver: M1 (mission-class, 2026-09-02). When
                supplied, the work resolver threads mission projection
                through ``_job_to_record`` and the batched
                ``list_work`` path. ``None`` (the default for older
                tests that wire the resolver standalone) falls back to
                a lazy-constructed ``MissionResolver`` backed by the
                same ``instance_repo`` / ``job_repo`` repos; the
                kill-switch still gates whether mission values
                surface. Pass an explicit instance to share a single
                ``MissionResolver`` across multiple consumers (e.g.
                the lifespan wiring in ``daemon/api.py``).
        """
        self._task_repo = task_repo
        self._job_repo = job_repo
        self._instance_repo = instance_repo
        # M1 mission-projection wiring: the kill-switch-gated lazy
        # accessor ``_mission_resolver`` constructs a ``MissionResolver``
        # on first ON-state call; the explicit seed (when provided by
        # the lifespan wiring in ``daemon/api.py``) is reused
        # verbatim. ``_mission_resolver_obj`` memoises the
        # construction.
        self._mission_resolver_seed: "MissionResolver | None" = mission_resolver
        self._mission_resolver_obj: "MissionResolver | None" = None

    # ── Public API ────────────────────────────────────────────────────────

    def resolve_work(self, work_id: str) -> WorkRecord | None:
        """Resolve a ``work_id`` to its :class:`WorkRecord`, or ``None``.

        Both tables are consulted — Task by ``work_id``, JobItem by
        primary key. Dual-backed work units (dispatch flow: the
        JobItem and its linked Task share ``work_id == job_id``)
        resolve to the JobItem record with the Task's execution
        timing AND ``task.result`` (JSON content) fed through: D3 keeps
        ``created_at`` byte-stable from the JobItem TEXT column, D1
        sources ``started_at`` / ``completed_at`` from the Task row
        (the DC-C shadow-row substitution where a task-first branch
        overrode ``created_at`` is gone). The v0.13.9 fix
        (fix/job-completed-result-arm, 2026-09-22) threads the Task
        through ``_job_to_record`` so the consumer side can derive
        ``result_summary`` via ``_parse_task_result_summary(task)``
        from the durable ``Task.result`` JSON column — JobItem's
        mirror columns ``result_summary`` / ``error_message`` were
        dropped in Phase 5 Batch 2 (commit 41633433). Task-only rows
        are the report lane (``process_report`` / ``send_report``);
        Job-only rows are message-driven work (turns are JobItems
        post-collapse).

        Args:
            work_id: The UUID4 work identifier (Task.work_id or
                JobItem.job_id). Normalized defensively first — leading /
                trailing whitespace and matched quote / bracket / backtick
                wrappers from a pasted id are stripped; an empty or
                non-string value resolves to ``None``.

        Returns:
            A populated :class:`WorkRecord`, or ``None`` if neither
            table has a row with this identifier.
        """
        # Normalize the caller-supplied handle once at the resolver
        # boundary so a pasted id (whitespace / quotes / backticks) still
        # hits the indexed column, and both backing tables see the SAME
        # clean key (symmetry between Task-backed and JobItem-backed work).
        normalized_id = _normalize_work_id(work_id)
        if normalized_id is None:
            return None
        # Task branch: indexed unique lookup on Task.work_id.
        task = self._task_repo.get_by_work_id(normalized_id)
        job = self._job_repo.get(normalized_id)
        if task is not None and job is not None:
            # Dual-backed work unit (dispatch flow: the JobItem and
            # its linked Task share work_id == job_id). D3: the
            # JobItem owns created_at (byte-stable TEXT column); D1:
            # the Task row owns execution timing; v0.13.9 fix: the
            # Task row ALSO owns ``result_summary`` (via the
            # ``Task.result`` JSON column — JobItem mirror columns
            # were dropped in Phase 5 Batch 2). Threading the task
            # through ``_job_to_record`` lets the consumer surface
            # the agent's last assistant message via
            # ``_parse_task_result_summary(task)`` (same shape the
            # task-only branch uses at :1500). Building the record
            # from the JobItem (with the Task's timing AND result
            # fed through) keeps BOTH invariants and kills the DC-C
            # shadow-row substitution where the task-first branch
            # overrode created_at with the Task row's naive digits.
            return self._job_to_record(
                job,
                task_timing=(task.started_at, task.completed_at),
                task=task,
            )
        if task is not None:
            # Task-only work unit (report lane). D4: timing sourced
            # from the Task row inside _task_to_record.
            return self._task_to_record(task)

        # Job branch: PK lookup on JobItem.job_id. The JobItem
        # primary key is itself a UUID4 string (``job_id: str =
        # Field(default_factory=..., primary_key=True)``), so the
        # caller-supplied ``work_id`` is compared against the JobItem
        # PK directly — no separate work_id column on the JobItem
        # side, the PK IS the work_id.
        if job is not None:
            return self._job_to_record(job)

        return None

    def per_kind_status_for(
        self,
        work_id: str,
        *,
        default: str,
    ) -> str:
        """Return the per-kind canonical status of ``work_id`` for notify sites.

        N8 (mission-class, 2026-09-03, ``feature/mission-class``) —
        the hot event path's wrong-speaker bug: notify sites were
        hardcoding ``"completed"`` when calling
        :func:`daemon.services.work_notifier.notify_work_watchers`,
        collapsing mirror JobItems (``job_type="message"``) onto the
        task-side ``completed ✓` glyph. The per-kind dispatch in
        :meth:`_job_to_record` already maps a mirror row's
        ``(admission_state='done', terminal_reason='completed',
        job_type='message')`` onto ``"settled"`` — this helper is the
        thin resolver-side accessor notify sites call so the rendered
        token matches the row's kind without duplicating the token
        map.

        Lookup order matches :meth:`resolve_work` (dual-backed
        dispatch rows resolve to the JobItem record; task-only rows
        resolve to the report-lane Task record). For a task-only
        (report-lane) WorkRecord the canonical status is the
        Task's mapped value (``completed`` / ``failed`` / ``cancelled``
        / ``processing`` / ``pending`` / ``paused``); for a mirror
        JobItem the per-kind dispatch flips ``completed`` to
        ``"settled"`` (the M3 rename). ``default`` is returned when the
        work cannot be resolved — preserves prior behaviour at every
        notify call site (Task rows resolve to ``"completed"``, the
        fallback callers used to hardcode) without widening the
        failure mode for missing rows.

        Args:
            work_id: The UUID4 work identifier (Task.work_id or
                JobItem.job_id). Normalized defensively (same rule as
                :meth:`resolve_work`); an empty / non-string value returns
                ``default``.
            default: Status to return when the work cannot be resolved
                (the row was deleted between the terminal commit and
                the notify, or the resolver is partial-wired in a
                test). Caller-supplied; usually ``"completed"``.

        Returns:
            The canonical status from the resolved :class:`WorkRecord`,
            or ``default`` when the lookup returns ``None``.
        """
        normalized_id = _normalize_work_id(work_id)
        if normalized_id is None:
            return default
        record = self.resolve_work(normalized_id)
        if record is None:
            return default
        return record.status

    def list_work(
        self,
        project_id: str | None = None,
        instance_id: str | None = None,
        status: str | None = None,
        kind: str | None = None,
        root_only: bool = True,
        limit: int | None = None,
        ensure_job_ids: set | None = None,
    ) -> list[WorkRecord]:
        """List work records matching the supplied filters, newest first.

        The four filters compose with AND semantics; passing ``None``
        for any of them leaves that dimension unrestricted. The query
        is the UNION of one Task SELECT and one JobItem SELECT, each
        driven by the same parameters:

        * ``project_id`` — applied on each table's ``project_id``
          column. Both tables are indexed on ``project_id`` (see
          ``idx_task_instance_id``'s neighbour indexes in
          ``task.models`` / ``idx_job_queue_items_project_status_deleted``
          in ``job_queue.models``).
        * ``instance_id`` — applied on each table's ``instance_id``
          column. Both indexed.
        * ``status`` — canonical status. The resolver translates the
          canonical value back to the source-status set (e.g.
          ``"processing"`` → ``{"running", "processing"}``) and
          applies an ``IN`` clause per table. ``"dead_letter"``
          matches no Task rows because Task has no dead-letter
          status — the Task SELECT simply returns the empty set
          for that filter (handled automatically by the IN-clause
          containing only ``"dead_letter"`` finding no matches).
          The value may also be a comma-separated list of canonical
          statuses (e.g. ``"pending,processing"``) — matches the
          legacy ``GET /api/jobs`` behaviour. Each token is mapped
          through the reverse canonical map independently and the
          resulting source-status sets are unioned into one ``IN``
          clause. Tokens are stripped of surrounding whitespace and
          lowercased; duplicates are collapsed.
        * ``kind`` — Phase 4 partial collapse (2026-07-06). The
          filter is now **two-valued**:

          * ``"job"`` — query only the JobItem table. This is the
            message-turn path post-collapse: turns are JobItems.
          * ``"report"`` — query only the Task table, restricted to
            ``task_type IN ("process_report", "send_report")``. The
            only remaining Task-side kind. Report Task rows are
            parent-bound and surface on the jober's management view
            per AD-6 (RF2 review).
          * ``"turn"`` / ``"task"`` — **removed** in Phase 4. The
            router rejects these values with HTTP 400. Pass
            ``kind=None`` (or omit) to return the union of JobItems
            and report Tasks.

        * ``root_only`` — P-A (2026-06-27) root-instance scoping.
          When ``True`` (default), drop any work whose backing
          instance has a non-null ``parent_id``. The jober manages
          work it bound to a root instance; child turns/reports are
          internal mechanics of that root's job and have **no link
          back to the originating ``job_id``** — surfacing them as
          first-class work units is noise that breaks the "one
          virtual job per root" mental model. JobItem-side, the filter
          is applied **pre-accumulation** (D-72) — child-bound rows
          never enter the sortable pool. Task-side it is applied
          **post-slice**, during conversion (wi-3f5bea95 Phase 3,
          disclosed): a capped page can shrink below ``limit`` when
          late-ordered task rows are child-bound (the historical
          "applied before any pagination/limit" guarantee — reviewer
          W1 in ``docs/plans/virtual-job-tool-completeness.md`` — now
          holds on the JobItem side only).

          **Note (reviewer S2):** ``process_report`` and
          ``send_report`` Task rows are *parent-bound* — see
          ``daemon/services/child_reports.py:649-656`` which sets
          ``Task.instance_id = instance.parent_id`` when the child
          files its completion report. So reports surface under the
          root instance and are **kept** by ``root_only=True`` — only
          child-instance ``process_message`` turns (the ones that
          actually drove the child) are excluded. This is the
          intended behaviour: a child turn is the child's private
          execution step; a report is the parent's inbound
          notification about that step.

          JobItem-side filtering does a single batched lookup
          (``SELECT instance_id FROM instances WHERE instance_id IN
          (...) AND parent_id IS NOT NULL``) so we don't N+1 the
          per-row ``_lookup_instance`` we use on the Task side.
          JobItems with ``instance_id IS NULL`` (queue-stage rows,
          not yet dispatched to an instance) are kept — they have no
          parent relationship and are part of the jober's
          management view.

        * **P-C(i) — REMOVED in Phase 4 partial collapse.**
          The previous Task-turn deduplication that dropped
          ``process_message`` Tasks whose ``instance_id`` matched a
          JobItem (the ``job_create`` flow emission pair) is
          GONE: turns no longer surface as Tasks at all — they
          are JobItems from the entry point on. Reports
          (``kind="report"``) were never deduped and that
          behaviour is preserved.

          Single-record lookups via :meth:`resolve_work` are
          unaffected by Phase 4 (the Task branch still resolves
          report work_ids).

        Sort order is ``created_at DESC`` across the merged result.
        JobItem ``created_at`` is a string and Task ``created_at``
        is a ``datetime``; we normalise both to ``datetime`` via
        :func:`_parse_iso_datetime` so the sort key is uniform.
        Records with an unparseable ``created_at`` sort to the
        end (treated as ``datetime.min``). With ``limit`` set, the
        merged rows are sorted and sliced BEFORE record conversion
        (pre-conversion accumulation, D-42/D-30), so conversion cost
        is bounded by the slice.

        Args:
            project_id: Optional project ID filter.
            instance_id: Optional instance ID filter.
            status: Optional canonical-status filter
                (``"pending"``, ``"processing"``, ``"paused"``,
                ``"completed"``, ``"failed"``, ``"cancelled"``,
                ``"dead_letter"``). May also be a comma-separated
                list of canonical statuses (e.g.
                ``"pending,processing"``) to match the legacy
                ``GET /api/jobs`` behaviour — each token is
                independently translated to source statuses and
                unioned.
            kind: Optional kind filter (``"job"`` or
                ``"report"``). The legacy ``"turn"`` / ``"task"``
                values are removed in Phase 4 and rejected by the
                router.
            root_only: When ``True`` (default), drop work whose
                backing instance has a non-null ``parent_id``.
                ``False`` returns the union of root + child work
                (the pre-P-A behaviour, useful as a debug escape
                hatch).
            limit: Optional pre-conversion slice (wi-3f5bea95 Phase
                3): the merged union is sorted newest-first and
                sliced BEFORE WorkRecord conversion, so an explicit
                ``limit`` bounds per-row conversion work. ``None``
                (default) converts every matching row. Post-slice
                filters (Task-side ``root_only`` / ``project_id``)
                can shrink the page below ``limit``.
            ensure_job_ids: Optional set of job_ids appended back
                after the slice even when they sorted out of the
                top-N (D-29/D-69 patch-up; reuses the already-fetched
                batch maps — no additional DB statements, and the
                returned page can exceed ``limit``). ``None``
                (default) disables patch-up.

        Returns:
            A list of :class:`WorkRecord` ordered by ``created_at``
            descending (newest first); with ``ensure_job_ids`` set,
            patch-up records are appended AFTER the sort and may sit
            out-of-DESC at the tail of the list. Empty list if nothing
            matches.
        """
        source_statuses: set[str] | None = None
        canonical_statuses: list[str] = []
        # Bug F3 fix (Phase 2 of defer-seam bugfix, 2026-06-30): the
        # JobItem-side query now uses a structured per-token filter
        # (``_canonical_to_job_filters`` → ``JobStatusFilter``) instead
        # of a plain admission_state set. This lets ``completed`` /
        # ``failed`` / ``cancelled`` (which all collapse onto
        # ``admission_state='done'``) be disambiguated by
        # ``terminal_reason`` at SQL level. The pre-F3 lossy behaviour
        # is preserved for raw ``admission_state`` callers via the
        # ``JobStatusFilter(admission_state=<value>)`` backward-compat
        # branch in ``_canonical_to_job_filters``.
        job_status_filters: list[JobStatusFilter] | None = None
        if status is not None:
            # Split comma-separated canonical statuses (matches the
            # legacy ``GET /api/jobs`` behaviour in
            # ``daemon/routers/jobs_crud.py``). Whitespace is
            # stripped, tokens are lowercased, empties are dropped,
            # and order-preserving dedupe collapses duplicates so
            # ``"pending,pending"`` and ``" pending , PENDING "``
            # behave identically.
            canonical_statuses = list(dict.fromkeys(
                token.strip().lower()
                for token in status.split(",")
                if token.strip()
            ))
            # Map each canonical status back to its source-status
            # set (e.g. ``"processing"`` → ``{"running",
            # "processing"}``) and union across all tokens. Unknown
            # canonical values fall back to ``{status}`` per-token
            # — same defensive rule the single-status path used
            # pre-change, just applied per element. The legacy
            # ``/api/jobs`` router validates the list and 400s on
            # unknowns, so in practice every token here is known.
            unioned: set[str] = set()
            for canonical in canonical_statuses:
                unioned.update(_CANONICAL_TO_SOURCES.get(canonical, {canonical}))
            source_statuses = unioned
            # F3: build the parallel per-token JobStatusFilter list.
            # Each token produces one filter row (or more for
            # ``paused`` which spans ``active``). The Task-side query
            # still uses the unioned ``source_statuses`` set above —
            # Task keeps its native ``status`` column so the
            # canonical-vocabulary filter is exact there.
            job_status_filters = _canonical_to_job_filters(canonical_statuses)

        records: list[WorkRecord] = []

        # Pre-conversion accumulation (D-42/D-30, wi-3f5bea95 Phase 3):
        # collect (sort_key, payload) tuples from BOTH branches in CURRENT
        # APPEND ORDER (Task block first, then Job block) so the tie-break
        # is preserved. Conversion (and the post-conversion Task filters)
        # happens ONLY after the sort + slice, so an explicit ``limit``
        # bounds the per-row conversion count. Job-branch ``root_only``
        # child filter stays PRE-accumulation (D-72).
        source_rows: list[tuple] = []

        # Translate kind filter into per-table predicates.
        # Phase 4 partial collapse (2026-07-06): the only valid kind
        # values are ``"job"`` / ``"report"`` (and ``None`` for the
        # union). See the docstring above.
        query_tasks_table = kind is None or kind == "report"
        query_jobs_table = kind is None or kind == "job"

        # Map kind filter to a task_type set for the Task SELECT.
        task_type_filter: set[str] = set(REPORT_TASK_TYPES)

        tasks: list = []
        if query_tasks_table:
            tasks = self._query_tasks(instance_id, source_statuses, task_type_filter)
            task_instance_ids = {
                t.instance_id for t in tasks if t.instance_id is not None
            }
            task_instances_by_id, _task_degraded = self._batch_instances(
                task_instance_ids
            )
            # ``_task_degraded`` is intentionally unread: on a transient
            # batch failure the map degrades to (possibly) empty and task
            # rows simply convert with ``instance=None`` (root_only and
            # project filters still apply on the record).
            # Sort-key note (the ``ca =`` line here + both JobItem loops
            # below): the defensive ``getattr(row, "created_at", None)``
            # floors a missing attribute to datetime.min (sorts last)
            # instead of raising — test doubles / legacy rows may lack
            # the column. The loud hard-AttributeError alternative is
            # left to the lane owner.
            for task in tasks:
                instance = (
                    task_instances_by_id.get(task.instance_id)
                    if task.instance_id is not None
                    else None
                )
                ca = _parse_iso_datetime(getattr(task, "created_at", None))
                source_rows.append(
                    (_normalize_sort_key(ca), "task", task, instance)
                )

        _patch_jobs = None
        _patch_instances_by_id = {}
        _patch_mission_fields_by_id = {}
        _patch_task_timing_by_work_id = {}
        _patch_task_payload_by_work_id = {}
        _patch_absent_ids = set()
        jobs: list = []
        _task_payload_degraded = False
        # root_only child-instance ids for the Job branch: computed once in
        # the accumulation step below and REUSED by the ``ensure_job_ids``
        # patch-up (no extra SELECT). Empty when ``root_only`` is off.
        child_job_instance_ids: set[str] = set()

        if query_jobs_table:
            # SQL pushdown (jbh-m1a): when ``limit`` is explicit (not
            # None), cap the JobItem fetch so the batch lookups and row
            # loop run over a bounded set. D-68 LEADER RULING
            # (wi-3f5bea95): "no server-side default cap" — when
            # ``limit`` is None we issue NO SQL limit and NO default
            # cap; every matching row is returned. The Python stable
            # sort + slice at the bottom of list_work stays
            # AUTHORITATIVE (wire order = created_at desc, append-order
            # tie-break — unchanged).
            if limit is not None and limit >= 0:
                _sql_limit = limit + len(ensure_job_ids or ()) + TIE_PAD
            else:
                _sql_limit = None
            jobs = self._query_jobs(
                project_id,
                instance_id,
                job_status_filters,
                limit=_sql_limit,
            )
            # Page-completeness fallback (D-29/D-69): ensured ids draw
            # from the fetched list. After bounding, any ensure_job_ids
            # id MISSING from the bounded page is recovered by ONE
            # targeted IN re-query so ensured rows ALWAYS appear. Runs
            # before the batch lookups so the recovered rows' instance /
            # mission / timing data is resolved in the same batched
            # passes (no extra per-row SELECTs).
            if ensure_job_ids:
                _present = {j.job_id for j in (jobs or [])}
                _missing = [jid for jid in ensure_job_ids if jid not in _present]
                if _missing:
                    _recovered = self._query_jobs(
                        project_id,
                        instance_id,
                        job_status_filters,
                        job_ids=set(_missing),
                    )
                    jobs = list(jobs or []) + list(_recovered or [])
            if jobs:
                instance_ids = {
                    j.instance_id for j in jobs if j.instance_id is not None
                }
                instances_by_id, _degraded = self._batch_instances(instance_ids)
                if not _degraded:
                    absent_ids = instance_ids - set(instances_by_id.keys())
                else:
                    absent_ids = set()
                mission_fields_by_id = self._batch_mission_fields(
                    instances_by_id
                )
                # W-1 + D1: ONE batched task query per page. The
                # reconciliation payload AND the D1 execution timing
                # come from the SAME ``WHERE work_id IN (...)`` fetch —
                # merging them keeps the task leg at ONE SELECT (the
                # S4 query budget the resolver's budget pins assert:
                # task leg 1, total 5) while the block rides the LIST
                # rows.
                (
                    task_payload_by_work_id,
                    _task_payload_degraded,
                ) = self._batch_task_payloads_by_work_ids(
                    {j.job_id for j in jobs}
                )
                if _task_payload_degraded:
                    # The merged fetch failed — fall back to the frozen
                    # timing batch so the D1 timing behaviour is EXACTLY
                    # as before (it raises on a DB error); only the
                    # ADDITIVE block degrades.
                    task_timing_by_work_id = (
                        self._task_repo.get_timing_by_work_ids(
                            {j.job_id for j in jobs}
                        )
                    )
                else:
                    task_timing_by_work_id = {
                        _wid: (_p.started_at, _p.completed_at)
                        for _wid, _p in task_payload_by_work_id.items()
                    }
            else:
                instances_by_id = {}
                absent_ids = set()
                mission_fields_by_id = {}
                task_timing_by_work_id = {}
                task_payload_by_work_id = {}
                _task_payload_degraded = False
            # Both legs converge here: the trailing assignments cover the
            # empty-jobs case too (patch-up maps stay empty then).
            _patch_jobs = jobs if jobs else None
            _patch_instances_by_id = instances_by_id
            _patch_mission_fields_by_id = mission_fields_by_id
            _patch_task_timing_by_work_id = task_timing_by_work_id
            _patch_task_payload_by_work_id = task_payload_by_work_id
            _patch_absent_ids = absent_ids
            if root_only and jobs:
                child_job_instance_ids = self._batch_child_instance_ids(
                    {j.instance_id for j in jobs if j.instance_id is not None}
                )
                for j in jobs:
                    if j.instance_id is not None and j.instance_id in child_job_instance_ids:
                        continue
                    ca = _parse_iso_datetime(getattr(j, "created_at", None))
                    source_rows.append(
                        (
                            _normalize_sort_key(ca),
                            "job",
                            j,
                            instances_by_id,
                            mission_fields_by_id,
                            task_timing_by_work_id,
                            absent_ids,
                            task_payload_by_work_id,
                        )
                    )
            else:
                for j in jobs:
                    ca = _parse_iso_datetime(getattr(j, "created_at", None))
                    source_rows.append(
                        (
                            _normalize_sort_key(ca),
                            "job",
                            j,
                            instances_by_id,
                            mission_fields_by_id,
                            task_timing_by_work_id,
                            absent_ids,
                            task_payload_by_work_id,
                        )
                    )

        # ── W-1: the PAGE observer ────────────────────────────────────────
        # Serves the reconciliation block's read-time observations from
        # the page's ALREADY-fetched data — NO per-row ``get`` (the N+1
        # shape W-1 forbids). Bounded: at most ONE extra query (the
        # CONDITIONAL owner-existence batch), and only when a block
        # names an owner OUTSIDE the page's own job ids.
        #
        # The live-task observation comes from the page's batched task
        # payload (job-kind rows) and from the Task rows themselves
        # (task-kind rows) — the reconciler writes the block INTO the
        # live task's ``result``, so ``live_task_id`` IS that row's id.
        _page_job_ids = {j.job_id for j in jobs}
        _task_status_by_id: dict[int, str | None] = {}
        for _t in tasks:
            _task_status_by_id[_t.id] = _t.status
        for _p in _patch_task_payload_by_work_id.values():
            _task_status_by_id[_p.id] = _p.status
        _owner_candidates: set[str] = set()
        for _t in tasks:
            _owner_candidates |= _owner_job_ids_in_result(_t.result)
        for _p in _patch_task_payload_by_work_id.values():
            _owner_candidates |= _owner_job_ids_in_result(_p.result)
        _existing_owner_ids, _owner_degraded = self._batch_existing_job_ids(
            _owner_candidates - _page_job_ids
        )
        _page_observer = _list_reconciliation_observer(
            _task_status_by_id,
            _page_job_ids,
            _existing_owner_ids,
            _owner_degraded or _task_payload_degraded,
        )

        # sort (stable) by created_at DESC, append order as tie-break
        source_rows.sort(key=lambda r: r[0], reverse=True)

        # slice pre-conversion
        if limit is not None and limit >= 0:
            sliced = source_rows[:limit]
        else:
            sliced = source_rows

        # convert only the slice
        for row in sliced:
            kind_tag = row[1]
            if kind_tag == "task":
                _task = row[2]
                _instance = row[3]
                # post-conversion root_only guard (disclosed)
                if root_only and _instance is not None and _instance.parent_id:
                    continue
                record = self._task_to_record(
                    _task, instance=_instance, observer=_page_observer
                )
                if project_id is not None and record.project_id != project_id:
                    continue
                records.append(record)
            else:
                j = row[2]
                _instances_by_id = row[3]
                _mission_fields_by_id = row[4]
                _task_timing_by_work_id = row[5]
                _absent_ids = row[6]
                _task_payload_by_work_id = row[7]
                record = self._job_to_record(
                    j,
                    instance=_instances_by_id.get(j.instance_id),
                    mission_fields=_mission_fields_by_id.get(j.instance_id),
                    task_timing=_task_timing_by_work_id.get(j.job_id),
                    instance_absent=(j.instance_id in _absent_ids),
                    task_payload=_task_payload_by_work_id.get(j.job_id),
                    observer=_page_observer,
                )
                records.append(record)

        # Patch-up (D-29/D-69): ensure page-jobs (ensure_job_ids) are
        # present even when sliced out of the top-N. Uses the already
        # computed batch maps — NO additional DB statements.
        if ensure_job_ids:
            present_ids = {r.work_id for r in records}
            jobs_by_id = {j.job_id: j for j in (_patch_jobs or [])}
            for jid in ensure_job_ids:
                if jid in present_ids:
                    continue
                j = jobs_by_id.get(jid)
                if j is None:
                    continue
                # root_only parity (G5): the accumulation path drops
                # child-instance Jobs, but this patch-up draws from the
                # PRE-root_only job list, so without the same guard it
                # re-admits a row the resolver — and BASE — never rendered.
                # Rendering it also flips ``mission_ref.liveness`` from the
                # route's legacy fallback (``job.terminal_reason``) to the
                # resolver value and populates the four ``mission_*`` fields
                # on the wire. Truly-absent instance ids are not children
                # (no row proves parentage), so the orphan-miss closure the
                # patch-up exists for is untouched.
                if (
                    root_only
                    and j.instance_id is not None
                    and j.instance_id in child_job_instance_ids
                ):
                    continue
                record = self._job_to_record(
                    j,
                    instance=_patch_instances_by_id.get(j.instance_id),
                    mission_fields=_patch_mission_fields_by_id.get(j.instance_id),
                    task_timing=_patch_task_timing_by_work_id.get(j.job_id),
                    instance_absent=(j.instance_id in _patch_absent_ids),
                    task_payload=_patch_task_payload_by_work_id.get(j.job_id),
                    observer=_page_observer,
                )
                records.append(record)

        return records

    # ── Private helpers ───────────────────────────────────────────────────

    def _task_to_record(
        self,
        task: Task,
        instance: "Instance | None" = None,
        observer: "_ReconciliationObserver | None" = None,
    ) -> WorkRecord:
        """Build a :class:`WorkRecord` from a Task row.

        Neither ``agent_id`` nor ``project_id`` lives on the Task table —
        both are looked up from the matching ``instances`` row via
        ``instance_id`` (Task only carries the FK). The single
        ``_lookup_instance`` call returns the full Instance so we can
        pull both fields without a second round-trip. If the instance
        has been deleted (rare; only on project purge) the lookup
        returns ``None`` and the WorkRecord's ``agent_id`` and
        ``project_id`` are both ``None`` — callers see the work unit as
        orphaned but the rest of the fields still resolve.

        Args:
            task: The Task row to convert.
            instance: Optional pre-fetched :class:`Instance` for the
                Task's ``instance_id``. When supplied, the resolver
                skips its own ``_lookup_instance`` call — this is the
                P-A optimisation path so ``list_work`` can do the
                lookup once, perform the ``root_only`` parent-id
                guard, and reuse the same row to build the record.
                Defaults to ``None`` (resolver performs the lookup),
                which keeps ``resolve_work`` (single-row call site)
                unaffected.
        """
        if instance is None:
            instance = self._lookup_instance(task.instance_id)
        # D1 timing: Task-backed records source execution timing from
        # the SAME row (started_at = claim stamp, completed_at =
        # terminal stamp) so detail and list surfaces agree (no NULL
        # asymmetry — DC-G).
        task_timing = (task.started_at, task.completed_at)
        # F10 — parsed ONCE per record; the three fields alias the same
        # object (F6) so the read-time task lookup fires at most once.
        # W-1: on the LIST path ``observer`` is the page-scoped observer
        # (per-page batched maps, NO per-row get); on the DETAIL path it
        # is None and the repository-backed default is used.
        _task_recon = _parse_task_reconciliation(
            task, self._task_repo, self._job_repo, observer=observer
        )
        return WorkRecord(
            # Symmetric with the JobItem-backed converter: normalize the
            # Task's work_id so both paths emit a clean canonical handle.
            work_id=_normalize_work_id(task.work_id) or task.work_id,
            kind=_kind_from_task_type(task.task_type),
            status=canonicalize_status(task.status),
            instance_id=task.instance_id,
            project_id=instance.project_id if instance is not None else None,
            agent_id=instance.agent_id if instance is not None else None,
            result_summary=_parse_task_result_summary(task),
            error=task.error,
            created_at=task.created_at,
            started_at=_task_started_at(task_timing),
            completed_at=_task_completed_at(task_timing),
            # Phase 1 F1: surface ``task.message_id`` so the WorkRecord
            # carries the same correlation key as JobItem-backed records.
            # Tasks have a native ``message_id`` column populated at
            # message-send time (``worker_pool`` enqueue flow).
            message_id=task.message_id,
            # Fix C — ``job_type`` / ``mission_liveness`` are
            # explicitly ``None`` for Task-backed records. The Task
            # table has no mission/mirror concept (reports are
            # delivery records, not lifecycle proxies) so surfacing
            # these fields would be misleading — consumers should
            # branch on ``kind == "report"`` instead.
            job_type=None,
            mission_liveness=None,
            # 7d4a3bd9 Fix 1 — postmortem flag off the joined Instance
            # (defensive getattr: old test doubles / partial rows lack
            # the column). Degraded to ``False`` when the instance is
            # missing — same fail-soft contract as the identity fields.
            completion_gate_escalated=(
                bool(getattr(instance, "completion_gate_escalated", False))
                if instance is not None
                else False
            ),
            # F10 drift-reconciler receipt block (additive).
            reconciliation=_task_recon,
            reconciliation_block=_task_recon,
            drift_reconciliation=_task_recon,
        )

    def _job_to_record(
        self,
        job: JobItem,
        instance: "Instance | None" = None,
        mission_fields: "tuple[str | None, int | None, str | None] | None" = None,
        task_timing: "tuple[datetime | None, datetime | None] | None" = None,
        task: "Task | None" = None,
        instance_absent: bool = False,
        task_payload: "_TaskResultView | None" = None,
        observer: "_ReconciliationObserver | None" = None,
    ) -> WorkRecord:
        """Build a :class:`WorkRecord` from a JobItem row.

        Phase 1 (Job as Queue Proxy): execution state (``status``) is
        read from the joined ``Instance`` row when ``job.instance_id``
        is set. The JobItem ``status`` column is a mirror — the
        ``Instance.status`` is the authority. When ``instance_id`` is
        ``None`` (job is still in the queue, not yet dequeued to an
        instance), the canonical status is ``"pending"``.

        **``dead_letter`` exception** — the canonical vocabulary
        carries a ``"dead_letter"`` source value, but ``Instance``
        has no equivalent (Phase 2 introduces ``admission_state='dead'``
        to model the DLQ outcome; Phase 4 will rewrite the canonical
        map entry). For Phase 1 the JobItem ``status`` mirror is the
        only source for this state: when the JobItem row reports
        ``dead_letter`` we surface ``"dead_letter"`` regardless of
        whether the Instance exists or what its status is. This is a
        documented exception to the "Instance-authoritative" rule
        that lands in Phase 4 when ``admission_state`` arrives.

        ``agent_id`` and ``project_id`` come off the JobItem row
        natively (they're queue-payload columns, populated at job
        creation). ``created_at`` also stays from the JobItem — it's a
        queue-creation timestamp, not execution state.

        ``result_summary`` / ``error`` are sourced from the linked
        ``Task`` row's ``Task.result`` JSON column when ``task`` is
        supplied (the dual-backed dispatch path); JobItem mirror
        columns were dropped in Phase 5 Batch 2 (commit 41633433).
        ``Instance`` does not model result/error columns; the durable
        home on this lineage is the Task's JSON ``content`` key, which
        ``_parse_task_result_summary`` flattens to a string for the
        WorkRecord surface. Job-only rows (legacy / JobItem without a
        paired Task — e.g. virtual message-driven JobItems post-D13)
        surface ``None`` — the resolver still accepts that shape
        because the contract test suite covers it.

        **JobItem-only rows** (no paired Task row — direct message jobs,
        or jobs whose Task row was purged / never minted) are a first-class
        shape here. Every field on the returned :class:`WorkRecord` is
        sourced from the JobItem (plus its joined Instance) with NO Task
        dependency: ``status`` maps ``admission_state`` together with
        ``terminal_reason`` through :func:`canonicalize_status` (the same
        per-kind dispatch :meth:`per_kind_status_for` reports), and
        ``kind`` is always ``"job"``. This keeps single-record lookups
        symmetric with the Task-backed path.

        Field-name mapping from JobItem / Task → WorkRecord:

        * ``result_summary`` ← ``Task.result`` (JSON string) when
          ``task`` is supplied; ``None`` otherwise. The JSON parse
          rule lives in :func:`_parse_task_result_summary` (it
          DIVERGES from the legacy rule in
          ``daemon/routers/messages.py:854-866`` — that route still
          dumps the whole envelope; the divergence is intentional
          post-DEFECT-1).
        * ``error`` ← ``Task.error`` for the dual-backed path (same
          thread-through via ``task``). Job-only rows surface
          ``None``.
        * ``created_at`` ← ISO-8601 string, parsed to ``datetime``
          via :func:`_parse_iso_datetime` for sort compatibility.

        Args:
            job: The JobItem row to convert.
            instance: Optional pre-fetched :class:`Instance` for the
                job's ``instance_id``. When supplied, the resolver
                skips its own ``_lookup_instance`` call — this is the
                P-1 batching optimisation path so ``list_work`` and
                any other batched caller can do the lookup once and
                reuse the same row to build each record. Defaults to
                ``None`` (resolver performs the lookup), which keeps
                ``resolve_work`` (single-row call site) unaffected.
            mission_fields: Optional pre-computed
                ``(mission_id, mission_epoch, mission_terminal_reason)``
                tuple for this row's instance — the S4 batching path.
                ``list_work`` computes the whole page's mission fields
                with ONE ``MissionResolver._batch_jobitem_lookup``
                SELECT (engine-bound pinned by
                ``tests/unit/services/test_work_resolver_query_budget.py``)
                and passes each row's tuple here so the per-row
                ``_mission_fields_for_instance`` call — one JobItem
                SELECT per row — never runs on the list path.
                Defaults to ``None`` (per-row path; single-row call
                sites unaffected).
            task_timing: Optional ``(started_at, completed_at)`` tuple
                from the linked Task row (``work_id`` linkage).
                ``None`` means no Task row exists for this work unit.
                Sourced from the Task row regardless of whether
                ``task`` itself is threaded through — kept separate so
                the S4 batched ``list_work`` callers that only need
                timing don't have to construct a partial Task.
            task: Optional Task row for the dual-backed path. When
                supplied, the resolver derives ``result_summary`` and
                ``error`` from this Task's ``result`` / ``error``
                columns (Phase 5 Batch 2 dropped the JobItem mirror
                columns; this is the v0.13.9 fix surface). Defaults
                to ``None`` — preserved for callers that only need
                timing (``_parse_iso_datetime`` callers and the S4
                batched path that reads result/error through their
                own pre-fetch).
        """
        # Phase 4 cleanup: the frozen ``status`` column is no longer
        # written — ``admission_state`` is the sole authority. Dead
        # jobs have ``admission_state='dead'``.
        if job.admission_state == AdmissionState.DEAD.value:
            status = "dead_letter"
        elif job.admission_state == AdmissionState.DONE.value:
            # Phase 7c: terminal_reason discriminator. ``done`` rows
            # cover three legacy terminal states — completed / failed
            # / cancelled — and a fourth instance-cascade value
            # (``"aborted"``). The lossy ``_ADMISSION_TO_LEGACY_STATUS``
            # map collapses all of them onto ``"completed"``. The
            # ``Instance.status`` source (used below for non-DONE
            # states) is unreliable for ``done`` rows because the
            # instance may have completed naturally before a cancel
            # signal arrived (``Instance.status='completed'`` but the
            # job is semantically cancelled) or may have been
            # terminated by the instance-cascade (``Instance.status``
            # reflects the terminate action, not the cause). So for
            # ``done`` rows we source status from ``terminal_reason``
            # directly, with a backward-compat fallback to the lossy
            # legacy map for pre-7c rows where ``terminal_reason IS NULL``.
            terminal_reason = getattr(job, "terminal_reason", None)
            if terminal_reason:
                status = canonicalize_status(terminal_reason)
            else:
                # Pre-7c rows: ``terminal_reason`` is NULL. Fall back
                # to the lossy legacy ``done → completed`` mapping
                # so existing API consumers continue to see a valid
                # status string (the original Phase 5 behaviour).
                status = canonicalize_status(
                    _ADMISSION_TO_LEGACY_STATUS.get(
                        job.admission_state, "pending"
                    )
                )
            # M3 (mission-class, 2026-09-03) — per-kind dispatch
            # (ADR-MISSION-01 §6.6 I3 amendment). For mirror rows
            # (``job_type == "message"``) the receipt terminal is
            # ``settled`` (transport-receipt disjoint from work-outcome
            # vocabulary — task rows keep ``completed``). Applied HERE
            # on the primary path because ``_job_to_record`` does its
            # own derivation via ``canonicalize_status(terminal_reason)``
            # rather than routing through ``_derive_legacy_status`` —
            # both paths must apply the same dispatch so all four
            # read surfaces (WorkRecord / JobResponse / _ResolvedWork /
            # jobs_management delegation) agree (§8.2 canonical
            # enumeration). The work_resolver is the AUTHORITY for
            # WorkRecord + downstream surfaces.
            job_type_disp = getattr(job, "job_type", "task") or "task"
            if status == "completed" and job_type_disp == "message":
                status = "settled"
        else:
            # Non-terminal admission states (``queued`` / ``active``):
            # source execution status from the joined Instance when
            # possible. ``_lookup_instance`` is defensive — returns
            # ``None`` for a missing instance row (e.g. instance was
            # deleted) or a transient DB error, in which case we fall
            # back to the JobItem mirror column so the read still
            # produces a valid status.
            #
            # Two cases funnel through the same fallback:
            #
            # * ``job.instance_id is None`` — job is still in the
            #   queue, not yet dequeued to an instance. The
            #   ``admission_state`` is the only signal we have; we
            #   canonicalize it instead of hardcoding ``"pending"``
            #   (the previous behaviour discarded the real status for
            #   already-terminal jobs that had not yet been dispatched
            #   to an instance — e.g. a JobItem seeded with
            #   ``status="completed"`` and ``instance_id=None`` would
            #   return ``"pending"`` and break the SSE terminal-status
            #   detection loop).
            # * ``job.instance_id is not None`` but the Instance row
            #   is missing (orphan / deleted) — same fallback to the
            #   ``admission_state`` map, canonicalized.
            # Only read the instance status when the job is ACTIVELY running.
            # A queued message job already has instance_id stamped (set at
            # enqueue time), but it is NOT running yet — it must show
            # "pending", not the target instance's status.
            if (
                job.admission_state == AdmissionState.ACTIVE.value
                and job.instance_id is not None
            ):
                if instance is None and not instance_absent:
                    instance = self._lookup_instance(job.instance_id)
                if instance is not None:
                    status = canonicalize_status(instance.status)
                else:
                    status = canonicalize_status(
                        _ADMISSION_TO_LEGACY_STATUS.get(
                            job.admission_state, "pending"
                        )
                    )
            else:
                # When admission_state == "queued", fall through to the
                # admission-state mapping, which correctly returns "pending".
                status = canonicalize_status(
                    _ADMISSION_TO_LEGACY_STATUS.get(
                        job.admission_state, "pending"
                    )
                )

        # Fix C — read-model split (mission vs mirror). The
        # JobItem ``job_type`` column is the discriminator between the
        # two render kinds: ``"task"`` is a mission (the JobItem is the
        # lifecycle proxy of the spawned instance) and ``"message"`` is
        # a mirror (the JobItem is a per-message receipt — the
        # instance's lifecycle is independent of the mirror).
        #
        # Default to ``"task"`` for legacy JobItem rows that predate
        # the ``job_type`` column (defensive — ``getattr(..., "task")``
        # matches the historical SQLModel default in
        # ``daemon/repositories/job_queue/models.py``).
        job_type = getattr(job, "job_type", "task") or "task"

        # Fix C — ``mission_liveness`` consult (Part 1). For mirror
        # (message-type) JobItems the receipt (``status`` above) and
        # the mission (the linked instance) are TWO different answers
        # to "is the work done?" — I3, proxy-per-kind — and the renderer
        # needs both to avoid the 28c6421b false-"everything finished"
        # read where a completed mirror beside a still-running mission
        # collapsed to two ``completed`` rows.
        #
        # Consult the linked Instance's ``status`` regardless of the
        # mirror's own ``admission_state`` — a DONE mirror's mission
        # can still be active (the parent instance keeps living past
        # the receipt). For mission (task-type) JobItems the row's own
        # ``status`` IS the liveness signal (Phase 1, Job as Queue
        # Proxy) so this field stays ``None``.
        #
        # W4 hazard (DLQ-replay × instance-revive): a DEAD mission
        # row's derived ``status`` is hard-coded to ``"dead_letter"``
        # above — instance liveness does NOT override that for
        # mission rows. Mirrors in DEAD (``dead_letter`` status) still
        # get a ``mission_liveness`` because the receipt-vs-mission
        # split still applies (and the rare DEAD-mirror case is
        # orthogonal to the W4 guard).
        mission_liveness: str | None = None
        if job_type == "message" and job.instance_id is not None:
            # The batched list path (``list_work``) pre-fetches
            # ``instance`` via ``_batch_instances`` for every job in
            # the page, so ``instance`` is the authoritative source
            # here — no per-row lookup on the hot path. The single-row
            # ``resolve_work`` path passes ``instance=None``; for
            # mirror rows we fall back to ``_lookup_instance`` so the
            # field is populated consistently across both call sites.
            # ``_lookup_instance`` is degradation-safe (catches
            # ``SQLAlchemyError``, logs a warning, returns ``None``) —
            # the same pattern the existing active-state path already
            # uses (defensive contract; see the message_metadata repo
            # access precedent referenced in the Fix C spec).
            if instance is None and not instance_absent:
                instance = self._lookup_instance(job.instance_id)
            if instance is not None:
                mission_liveness = canonicalize_status(instance.status)
            # else: lookup degraded; ``mission_liveness`` stays
            # ``None`` and the renderer falls back to the
            # receipt-only view (current behaviour stands).

        # M1 (mission-class, 2026-09-02) — additive mission
        # projection. Consult ``MissionResolver`` for the three
        # fields (``mission_id`` / ``mission_epoch`` /
        # ``mission_terminal_reason``). Always-on since WS3 (the
        # kill-switch was removed) — the projection applies to both
        # the per-row and the batched paths.
        if mission_fields is not None:
            # S4 batched path — the caller (``list_work``) computed
            # the whole page's mission fields with ONE JobItem
            # SELECT; reuse the caller's tuple verbatim. This also
            # skips the lazy instance lookup below: a row whose
            # instance is absent from the batch map would only
            # re-discover ``None`` per-row.
            mission_id, mission_epoch, mission_terminal_reason = mission_fields
        else:
            if instance is None and job.instance_id is not None and not instance_absent:
                # Single-row ``resolve_work`` path — no pre-fetched
                # instance yet. Look it up lazily before consulting
                # ``MissionResolver`` so the mission fields (and the
                # mirror-row ``mission_liveness`` consult above) all
                # see the same row (pre-WS3 this lookup was
                # kill-switch-gated; the gate is gone). D1: execution
                # timing does NOT ride on the instance — it arrives
                # via ``task_timing`` from the Task row.
                instance = self._lookup_instance(job.instance_id)
            mission_id, mission_epoch, mission_terminal_reason = (
                self._mission_fields_for_instance(instance)
            )

        # v0.13.9 fix (fix/job-completed-result-arm, 2026-09-22):
        # the JobItem ``result_summary`` / ``error_message`` mirror
        # columns were dropped in Phase 5 Batch 2 (commit 41633433).
        # The durable home is the linked ``Task.result`` JSON column
        # (stamped by ``WorkerPool.on_success`` at
        # task_processor.py:963-967 — see Item 1 of the commission).
        # Surface the parsed ``Task.result`` through the same helper
        # the task-only branch uses at :1500 — mirror shape so the
        # dual-backed and task-only records agree on the field's
        # contract. ``task=None`` (legacy / JobItem-without-Task —
        # e.g. virtual message-driven JobItems post-D13) returns
        # ``None``; pre-fix this branch also returned ``None`` so the
        # backward-compatible default is unchanged.
        if task is not None:
            result_summary = _parse_task_result_summary(task)
            error = task.error
        else:
            result_summary = None
            error = None

        # W-1: on the BATCHED list path the full Task row is not in
        # hand — ``task_payload`` is the per-page shim (one query per
        # page) and carries the SAME columns the block derivation
        # reads. ``task`` (the detail path) wins when both are in
        # hand; they are never both populated for one row.
        #
        # The read-time observations come from the page-scoped
        # ``observer`` (per-page batched maps — NO per-row get). On the
        # DETAIL path ``observer`` is None and the repository-backed
        # default is used.
        _recon_source = task if task is not None else task_payload
        _job_recon = (
            _parse_task_reconciliation(
                _recon_source,
                self._task_repo,
                self._job_repo,
                observer=observer,
            )
            if _recon_source is not None
            else None
        )

        return WorkRecord(
            # Normalize defensively so a pasted / whitespace-padded JobItem
            # PK still produces a clean, canonical work_id on the record —
            # symmetric with the Task-backed converter below.
            work_id=_normalize_work_id(job.job_id) or job.job_id,
            kind="job",
            status=status,
            instance_id=job.instance_id,
            project_id=job.project_id,
            agent_id=job.agent_id,
            result_summary=result_summary,
            error=error,
            created_at=_parse_iso_datetime(job.created_at),
            # Phase 1 F1: surface ``message_id`` from
            # ``job.job_metadata['message_id']`` (stamped by
            # ``JobRepository.stamp_message_id`` at the end of the
            # ``job_create`` enqueue flow). The metadata dict is
            # accessed defensively — pre-Phase-1 rows may have an empty
            # ``metadata`` dict and we surface ``None`` instead of
            # raising ``KeyError``. JobItems created before Phase 1
            # will have ``message_id=None`` on the WorkRecord; the F1
            # dedup rule "Task turns with ``message_id=None`` are never
            # suppressed" means a Task turn on a pre-Phase-1 JobItem
            # instance is never deduped, which matches the
            # "never-orphan" intent of the F1 fix.
            message_id=(
                (job.job_metadata or {}).get("message_id")
                if isinstance(job.job_metadata, dict) else None
            ),
            # D1 timing semantics (tz fix, Phase 3): execution
            # timing comes from the TASK row, not the Instance.
            # ``task.started_at`` is the dispatch/claim stamp (set by
            # claim_pending_task); ``task.completed_at`` is the
            # terminal finalize stamp. PENDING jobs (no Task row, or
            # unclaimed Task) show NO started_at; non-terminal jobs
            # show NO completed_at. ``Instance.last_activity_at`` is
            # deliberately NOT consulted — it is overwritten by
            # unrelated instance activity (revives, cascades, parent
            # bookkeeping) and drifted arbitrarily from true
            # work-start under the previous sourcing.
            started_at=_task_started_at(task_timing),
            completed_at=_task_completed_at(task_timing),
            # Fix C — additive read-model split fields. ``job_type``
            # is the JobItem-side discriminator; ``mission_liveness``
            # is the canonical status of the linked Instance for
            # mirror rows (and ``None`` for mission rows). Both
            # behaviour and degradation contract are documented at
            # the field declaration and at the top of this method.
            job_type=job_type,
            mission_liveness=mission_liveness,
            # M1 — additive mission projection fields (mission-class,
            # 2026-09-02). Always-on since WS3; see
            # ``_mission_fields_for_instance`` and the S4 batched
            # ``mission_fields`` parameter for the resolution paths.
            mission_id=mission_id,
            mission_epoch=mission_epoch,
            mission_terminal_reason=mission_terminal_reason,
            # M2 (mission-class) — anti-trap guardrails.
            # ``outcome`` stays ``None`` on the transport (work)
            # surface (contract draft §3.2: ``outcome: null`` on
            # transport = "NOT done" by construction). ``mission_ref``
            # is the cross-reference payload that ties the work row
            # to its linked mission — derived from the same instance
            # + resolver view that produced the M1 fields above (no
            # new writers, no new queries beyond what already runs
            # for ``mission_liveness``).
            outcome=None,
            mission_ref=_derive_m2_mission_ref_on_work(
                work_record_status=status,
                job_type=job_type,
                mission_liveness=mission_liveness,
                mission_id=mission_id,
                agent_id=job.agent_id,
            ),
            # 7d4a3bd9 Fix 1 — postmortem flag off the (batched or
            # lazily-looked-up) Instance row; defensive getattr for
            # partial rows / test doubles. Degrades to ``False`` when
            # the instance is unknown — same fail-soft contract as
            # ``mission_liveness`` above.
            completion_gate_escalated=(
                bool(getattr(instance, "completion_gate_escalated", False))
                if instance is not None
                else False
            ),
            # F10 drift-reconciler receipt block (additive).
            reconciliation=_job_recon,
            reconciliation_block=_job_recon,
            drift_reconciliation=_job_recon,
        )

    def _lookup_instance(self, instance_id: str | None) -> "Instance | None":
        """Return the :class:`Instance` row for ``instance_id``, or ``None``.

        Task rows have no ``agent_id`` or ``project_id`` columns —
        both columns live on the ``instances`` table and are joined
        transitively through
        ``task.instance_id → instances.instance_id``. This helper
        makes the lookup explicit, returns the full Instance so
        callers can pull both fields without a second round-trip, and
        centralises the ``None``-handling (Task rows always have
        ``instance_id`` set in practice, but the helper defends
        against the ``None`` case for type-safety).
        """
        if instance_id is None:
            return None
        try:
            instance = self._instance_repo.get(instance_id)
        except SQLAlchemyError as exc:
            # Defensive: a transient DB error during the instance
            # lookup should not blow up the whole resolve_work call.
            # Log at warning so it's visible in ops but treat as
            # "instance unknown" for this row (both agent_id and
            # project_id degrade to None). Narrow catch — programmer
            # mistakes (AttributeError, TypeError, etc.) must propagate
            # so they aren't masked as DB outages.
            logger.warning(
                "work_resolver: instance lookup failed for %r: %s",
                instance_id,
                exc,
            )
            return None
        return instance

    # ── M1 mission projection helpers ──────────────────────────────────────

    def _mission_resolver(self) -> "MissionResolver | None":
        """Return the :class:`MissionResolver` to use, or ``None``.

        Lazy construction: the first access builds a fresh
        ``MissionResolver`` from ``self._instance_repo`` /
        ``self._job_repo``; subsequent accesses reuse it. Always-on
        since WS3 — there is no kill-switch gate (the former
        the M1 mission-projection kill-switch OFF⇒``None`` early
        return was removed), so ``None`` is now only possible when
        neither repo is wired.

        Lazy construction is the safe default for older tests that
        wire ``WorkResolverService`` standalone — they don't have to
        know about ``MissionResolver``. The shared lifetime with the
        lifespan wiring (``daemon/api.py``) is achieved by
        constructing the resolver there once and passing it in via
        the constructor.
        """
        if self._mission_resolver_obj is None:
            # Prefer the seed (explicit constructor injection); fall
            # back to lazy construction against ``self._instance_repo``
            # / ``self._job_repo`` so older tests that wire the work
            # resolver standalone still get mission projection when
            # the kill-switch is ON.
            if self._mission_resolver_seed is not None:
                self._mission_resolver_obj = self._mission_resolver_seed
            else:
                from daemon.services.mission_resolver import MissionResolver

                self._mission_resolver_obj = MissionResolver(
                    instance_repo=self._instance_repo,
                    job_repo=self._job_repo,
                )
        return self._mission_resolver_obj

    def _mission_fields_for_instance(
        self,
        instance: "Instance | None",
    ) -> tuple[str | None, int | None, str | None]:
        """Return ``(mission_id, mission_epoch, mission_terminal_reason)``.

        Always-on since WS3 (the kill-switch was removed). When the
        instance is loadable, the helper mirrors
        :meth:`MissionResolver.resolve` (the single-row path): it
        pre-fetches the linked JobItem DEAD-admission flag via
        :meth:`MissionResolver._batch_jobitem_lookup` and then
        delegates to :meth:`MissionResolver._project` with the
        pre-fetched ``dead_linked`` value so the W4-hazard branch
        (``mission_terminal_reason='dead_letter'``) is reachable on
        this binding path.

        M1 fix (2026-09-02) — previously this helper delegated to
        :meth:`MissionResolver.project`, the public passthrough that
        defaults ``dead_linked=False`` and so bypassed the W4 branch
        (``work_resolver.py:1702`` defect, observed on the LIST /
        DETAIL / SSE read surfaces for a DEAD linked JobItem +
        terminal instance). Routing through the same pre-fetch
        pattern as :meth:`MissionResolver.resolve` keeps the
        resolution identical to the single-row contract and confines
        the change to the W4-bound tuple element.

        Batched callers (``list_work``) MUST NOT call this per row —
        one call per row = one JobItem SELECT per row (the S4 N+1).
        Use :meth:`_batch_mission_fields` instead (one SELECT per
        page, engine-bound pinned).

        Args:
            instance: An already-loaded :class:`Instance` row, or
                ``None`` when the batched lookup missed or the
                single-row path degraded.

        Returns:
            A 3-tuple matching the three additive fields on
            :class:`WorkRecord`. All ``None`` when the resolver is
            degraded or when no Instance row was loadable.
        """
        if instance is None:
            return None, None, None
        resolver = self._mission_resolver()
        if resolver is None:
            return None, None, None
        # Mirror MissionResolver.resolve() (single-row shape at
        # ``mission_resolver.py:368-377``): pre-fetch the
        # ``dead_linked`` flag via the combined SELECT helper, then
        # delegate to ``_project`` so the W4-hazard branch
        # (``mission_terminal_reason='dead_letter'``) fires for a
        # DEAD linked JobItem regardless of instance liveness. The
        # batched helper does one SELECT per call (C9 contract
        # holds at N=1 too — see
        # ``tests/unit/services/test_mission_resolver.py::
        # TestBatchQueryCount``).
        jobitems_by_id = resolver._batch_jobitem_lookup(
            [instance.instance_id]
        )
        dead_linked, linked_jobs = jobitems_by_id.get(
            instance.instance_id, (False, [])
        )
        record = resolver._project(instance, dead_linked, linked_jobs)
        if record is None:
            return None, None, None
        return (
            record.mission_id,
            record.epoch,
            record.terminal_reason,
        )

    def _batch_mission_fields(
        self,
        instances_by_id: dict[str, "Instance"],
    ) -> dict[str, tuple[str | None, int | None, str | None]]:
        """Whole-page mission-fields pre-fetch (S4 batching fix).

        ONE ``MissionResolver._batch_jobitem_lookup`` SELECT for the
        entire page replaces the per-row
        ``_mission_fields_for_instance`` call in ``_job_to_record``
        that issued one JobItem SELECT per row (the S4 N+1 on the
        ``GET /api/jobs`` path — ``_query_jobs`` is the no-LIMIT
        fetch, so a large table meant a large per-row tax). Query
        budget for the JobItem branch of ``list_work`` is O(1) per
        page regardless of row count: ``_query_jobs`` (1) +
        ``_batch_instances`` (1) + ``_batch_child_instance_ids``
        (1, root_only) + this helper's JobItem lookup (1) — pinned
        by ``tests/unit/services/test_work_resolver_query_budget.py``.

        Resolution semantics per instance are IDENTICAL to
        :meth:`_mission_fields_for_instance` (same ``dead_linked``
        pre-fetch → ``_project`` → W4-bound tuple extraction);
        only the SELECT is hoisted out of the row loop. ``_project``
        itself is pure Python — the batch helper is the only DB
        access.

        Degradation contract: a transient ``SQLAlchemyError`` inside
        ``_batch_jobitem_lookup`` degrades to ``{}`` (its own
        contract), which maps every instance to the all-``None``
        tuple — the same soft-fail shape as the per-row path.

        Args:
            instances_by_id: The ``{instance_id: Instance}`` map for
                the page (the ``_batch_instances`` output). Empty map
                short-circuits to ``{}`` without hitting the DB.

        Returns:
            A ``{instance_id: (mission_id, mission_epoch,
            mission_terminal_reason)}`` map. Instances whose
            projection degraded are absent — callers treat absence
            as the all-``None`` tuple (same read as the per-row
            path's ``None`` fields).
        """
        resolver = self._mission_resolver()
        if resolver is None or not instances_by_id:
            return {}
        jobitems_by_id = resolver._batch_jobitem_lookup(list(instances_by_id))
        out: dict[str, tuple[str | None, int | None, str | None]] = {}
        for iid, instance in instances_by_id.items():
            dead_linked, linked_jobs = jobitems_by_id.get(iid, (False, []))
            record = resolver._project(instance, dead_linked, linked_jobs)
            if record is None:
                continue
            out[iid] = (
                record.mission_id,
                record.epoch,
                record.terminal_reason,
            )
        return out

    def _query_tasks(
        self,
        instance_id: str | None,
        source_statuses: set[str] | None,
        task_types: set[str] | None = None,
    ) -> list[Task]:
        """Run the Task SELECT for ``list_work`` and return the rows.

        The Task table carries no ``project_id`` column (project
        identity lives transitively on the matching ``instances`` row,
        looked up per-row by ``_task_to_record``). The
        ``project_id`` filter is therefore applied post-fetch inside
        :meth:`list_work`, not at SQL level — see the comment there
        for why.

        The optional ``task_types`` parameter carries the Phase 4
        ``kind`` filter translated into Task-side values (e.g.
        ``"turn"`` → ``{"process_message"}``). ``None`` (or empty
        set) means no task_type filter — the SELECT returns all task
        rows. Phase 4 split ``kind="task"`` into ``turn`` /
        ``report`` so the SQL-level IN-clause is now the primary
        mechanism for separating message turns from child-completion
        reports at the WorkRecord boundary.

        Uses a single ``SQLModelSession`` so the read is consistent
        within the request (no torn reads across the task / job union
        — see the cross-table consistency note below).

        Cross-table consistency: the two SELECTs (Task and JobItem) run
        in **separate** sessions because each repository owns its own
        ``SQLModelSession(self.engine)``. SQLite WAL gives read
        snapshot isolation per transaction so the two SELECTs see
        consistent-but-not-simultaneous views. This is acceptable for
        the virtual job surface (the API is a UI feed, not a
        consistency-critical ledger) and matches the existing
        ``task_repo.get_by_message`` + ``job_repo.get`` patterns used
        in ``tools/job_queue.py`` and ``routers/messages.py``.
        """
        from sqlmodel import Session as SQLModelSession

        with SQLModelSession(self._task_repo.engine) as session:
            stmt = select(Task)
            if instance_id is not None:
                stmt = stmt.where(Task.instance_id == instance_id)
            if source_statuses is not None:
                stmt = stmt.where(Task.status.in_(source_statuses))
            if task_types is not None:
                stmt = stmt.where(Task.task_type.in_(task_types))
            stmt = stmt.order_by(col(Task.created_at).desc())
            return list(session.exec(stmt))

    def _query_jobs(
        self,
        project_id: str | None,
        instance_id: str | None,
        status_filters: list[JobStatusFilter] | None,
        limit: int | None = None,
        job_ids: set[str] | None = None,
    ) -> list[JobItem]:
        """Run the JobItem SELECT for ``list_work`` and return the rows.

        ``JobItem.deleted_at IS NULL`` is enforced unconditionally —
        soft-deleted jobs are invisible to the virtual job surface
        (matches the default behaviour of ``JobRepository.list``).

        Phase 4 cleanup (Job as Queue Proxy): the SQL filter targets
        the canonical ``admission_state`` column instead of the
        legacy ``status`` column. The legacy ``status`` column is no
        longer written (Phase 5 drops it outright), so reads against
        it would only ever see the INSERT default — i.e. the column
        is effectively frozen. The resolver pre-translates each
        canonical status filter (``"processing"`` / ``"dead_letter"``
        / ...) into the corresponding ``AdmissionState`` value(s) via
        ``_JOB_CANONICAL_TO_ADMISSION`` and feeds the result here as
        ``status_filters``.

        Bug F3 fix (Phase 2 of defer-seam bugfix, 2026-06-30): the
        ``status_filters`` parameter is now a list of
        :class:`JobStatusFilter` rows instead of a plain
        ``admission_state`` set. Each filter row can carry an
        OPTIONAL ``terminal_reason`` discriminator so the lossy
        ``done → completed`` map can be disambiguated at SQL level
        for the ``completed`` / ``failed`` / ``cancelled`` canonical
        statuses. The Task-side query path is unchanged (Task keeps
        its ``status`` column).

        Each filter row is AND-combined (admission_state + optional
        terminal_reason) and the rows themselves are OR-combined —
        matching the ``list_work`` "match any of the requested
        statuses" semantics. ``None`` (or empty list) means no status
        filter — the SELECT returns all non-deleted rows.
        """
        from sqlalchemy import and_ as sql_and
        from sqlmodel import Session as SQLModelSession

        with SQLModelSession(self._job_repo.engine) as session:
            stmt = select(JobItem).where(JobItem.deleted_at.is_(None))
            if project_id is not None:
                stmt = stmt.where(JobItem.project_id == project_id)
            if instance_id is not None:
                stmt = stmt.where(JobItem.instance_id == instance_id)
            if job_ids:
                stmt = stmt.where(JobItem.job_id.in_(job_ids))
            if status_filters:
                # Build the OR-of-ANDs predicate. Each filter row is
                # one branch of the outer OR; the row's clauses are
                # ANDed internally. The ``terminal_reason_null_allowed``
                # flag on a filter row expands the AND with an
                # ``OR terminal_reason IS NULL`` clause so
                # pre-7c rows (NULL ``terminal_reason``) still match
                # the ``completed`` semantic.
                branches = []
                for f in status_filters:
                    if f.terminal_reason is not None:
                        if f.terminal_reason_null_allowed:
                            clauses = [
                                JobItem.admission_state == f.admission_state,
                                or_(
                                    JobItem.terminal_reason == f.terminal_reason,
                                    JobItem.terminal_reason.is_(None),
                                ),
                            ]
                        else:
                            clauses = [
                                JobItem.admission_state == f.admission_state,
                                JobItem.terminal_reason == f.terminal_reason,
                            ]
                    else:
                        # No terminal_reason filter — just the
                        # admission_state predicate.
                        clauses = [JobItem.admission_state == f.admission_state]
                    # M3 (mission-class, 2026-09-03) — per-kind
                    # dispatch (ADR-MISSION-01 §6.6 I3 amendment).
                    # When a filter carries ``job_type`` (set by the
                    # ``completed`` and ``settled`` canonical-token
                    # mappings in ``_canonical_to_job_filters``), the
                    # SQL adds ``AND job_type = ?`` to the AND-branch.
                    # Tasks carry ``completed``; mirrors carry
                    # ``settled``. Pre-7c NULL-hedge is on ``completed``
                    # only — pre-7c rows never carry
                    # ``job_type='message'``.
                    if f.job_type is not None:
                        clauses.append(JobItem.job_type == f.job_type)
                    branches.append(sql_and(*clauses))
                if branches:
                    stmt = stmt.where(or_(*branches))
            stmt = stmt.order_by(col(JobItem.created_at).desc())
            if limit is not None:
                stmt = stmt.limit(limit)
            return list(session.exec(stmt))

    def _batch_child_instance_ids(self, instance_ids: set[str]) -> set[str]:
        """Return the subset of ``instance_ids`` whose instances are children.

        P-A: ``list_work(root_only=True)`` needs to drop JobItem rows
        whose backing instance has a non-null ``parent_id``. JobItem
        carries ``instance_id`` directly so there is no per-row
        instance lookup in the JobItem branch of ``list_work`` — we
        resolve parentage in one batched SELECT against the
        ``instances`` table:

            SELECT instance_id FROM instances
             WHERE instance_id IN (...)
               AND parent_id IS NOT NULL

        The returned set is the child-instance ids, which the caller
        uses to filter out the corresponding JobItems. An empty input
        set short-circuits to an empty result without hitting the DB.

        Args:
            instance_ids: The distinct ``JobItem.instance_id`` values
                in the current page (already filtered to non-None).

        Returns:
            The subset of ``instance_ids`` whose ``Instance.parent_id``
            is non-null. An empty set means "no children in this set".
        """
        if not instance_ids:
            return set()
        from sqlmodel import Session as SQLModelSession

        with SQLModelSession(self._instance_repo.engine) as session:
            stmt = select(Instance.instance_id).where(
                Instance.instance_id.in_(instance_ids),
                Instance.parent_id.isnot(None),
            )
            return {row for row in session.exec(stmt)}

    def _batch_task_payloads_by_work_ids(
        self, work_ids: "set[str] | list[str]"
    ) -> "tuple[dict[str, _TaskResultView], bool]":
        """Batch-fetch the Task columns the reconciliation block needs.

        W-1: the LIST surfaces (``/api/work`` via :meth:`list_work`,
        ``/api/jobs`` via ``jobs_crud.list_jobs`` which delegates here)
        must carry the reconciliation block too — a patrol scanning the
        LIST for the orphan needs the structured discriminator, not
        only the detail path. The detail path derives the block from
        the full Task row; the list path previously passed ``task=None``
        so the block was absent from every list row.

        ONE ``SELECT … WHERE work_id IN (…)`` per page — the S4
        query-budget pattern (same shape as
        ``TaskRepository.get_timing_by_work_ids``, whose columns this
        fetch ALSO carries so the two stay ONE query). Issued through
        the engine handle the resolver ALREADY holds; the task
        repository is frozen, so no method is added there.

        ``Task.work_id`` is UNIQUE, so the ``IN`` fetch yields at most
        one row per work id — the batched row is the SAME row the
        detail path's ``get_by_work_id`` would return (both surfaces
        therefore agree on which task backs a work id).

        Returns:
            ``(payloads_by_work_id, degraded)``. On a transient DB
            failure the map degrades to empty and ``degraded`` is True
            — the block is additive, so a degraded lookup loses ONLY
            the block, never the rest of the record. The exception CLASS
            is logged (never the raw text).
        """
        ids = [w for w in work_ids if w]
        if not ids:
            return {}, False
        try:
            with SQLModelSession(self._task_repo.engine) as db_session:
                stmt = select(
                    Task.work_id,
                    Task.id,
                    Task.status,
                    Task.instance_id,
                    Task.result,
                    Task.started_at,
                    Task.completed_at,
                ).where(col(Task.work_id).in_(ids))
                rows = db_session.exec(stmt).all()
                return {
                    row[0]: _TaskResultView(
                        id=row[1],
                        work_id=row[0],
                        status=row[2],
                        instance_id=row[3],
                        result=row[4],
                        started_at=row[5],
                        completed_at=row[6],
                    )
                    for row in rows
                }, False
        except SQLAlchemyError as exc:
            logger.warning(
                "work_resolver: batched task-payload fetch degraded "
                "(%s) — reconciliation blocks absent from this page",
                type(exc).__name__,
            )
            return {}, True

    def _batch_existing_job_ids(
        self, job_ids: "set[str] | list[str]"
    ) -> "tuple[set[str], bool]":
        """Batch-fetch WHICH of the supplied job ids exist.

        W-1 companion to :meth:`_batch_task_payloads_by_work_ids`: the
        LIST path must resolve the reconciliation block's owner id
        WITHOUT a per-row ``get``. The page's OWN job ids are already
        proven to exist (they are the rows the page holds), so only the
        ids that point OUTSIDE the page need this batch — ONE
        ``SELECT … WHERE job_id IN (…)``, issued only when that set is
        non-empty.

        Returns:
            ``(existing_job_ids, degraded)``.
        """
        ids = [j for j in job_ids if j]
        if not ids:
            return set(), False
        try:
            with SQLModelSession(self._job_repo.engine) as db_session:
                stmt = select(JobItem.job_id).where(
                    col(JobItem.job_id).in_(ids)
                )
                rows = db_session.exec(stmt).all()
                return {row[0] for row in rows}, False
        except SQLAlchemyError as exc:
            logger.warning(
                "work_resolver: batched owner-existence fetch degraded "
                "(%s) — owner resolvability is unknown for this page",
                type(exc).__name__,
            )
            return set(), True

    def _batch_instances(
        self,
        instance_ids: set[str | None],
    ) -> tuple[dict[str, "Instance"], bool]:
        """Return a ``{instance_id: Instance}`` map for the requested ids.

        Phase 1 (Job as Queue Proxy): one batched SELECT replaces the
        per-row ``_lookup_instance`` call that ``_job_to_record`` would
        otherwise make. Used by ``list_work`` so the JobItem branch of
        a 50-row page resolves all backing instances in a single
        round-trip instead of 50.

        ``None`` and empty inputs short-circuit to an empty dict
        without hitting the DB. The map only contains ids that
        actually exist in the database — missing ids are silently
        dropped (the caller treats them as "instance unknown" and
        falls back to the JobItem mirror status inside
        ``_job_to_record``).

        Degradation contract (W-1 fix): a transient ``SQLAlchemyError``
        during the batched fetch degrades to a single warning + empty
        result (not per-row), so the entire page fails soft — every
        mirror row's ``mission_liveness`` stays ``None`` and every
        mission row's ``status`` falls back to the JobItem mirror.
        Same shape as the single-row ``_lookup_instance`` guard; the
        batch path was previously unprotected and a transient outage
        on the instance engine would 500 the whole ``list_jobs`` /
        ``list_work`` call. Narrow catch (programmer mistakes must
        propagate, not be masked as DB outages).

        Args:
            instance_ids: The distinct ``JobItem.instance_id`` values
                to fetch. ``None`` entries are filtered out before the
                query (the Instance PK is never null).

        Returns:
            A tuple ``(map, degraded)`` where ``map`` maps
            ``instance_id`` → ``Instance`` (missing ids absent) and
            ``degraded`` is True only on a transient ``SQLAlchemyError``.
        """
        valid_ids = {iid for iid in instance_ids if iid is not None}
        if not valid_ids:
            return ({}, False)
        from sqlmodel import Session as SQLModelSession

        try:
            with SQLModelSession(self._instance_repo.engine) as session:
                stmt = select(Instance).where(Instance.instance_id.in_(valid_ids))
                return ({row.instance_id: row for row in session.exec(stmt)}, False)
        except SQLAlchemyError as exc:
            # W-1 degradation contract: a transient DB error during the
            # batched instance fetch must not blow up the whole page.
            # Log ONCE per batch (not per row) and return an empty map
            # so the caller treats every requested instance as "unknown"
            # — the existing fallback paths in ``_job_to_record`` then
            # degrade ``mission_liveness`` to ``None`` (mirrors) and
            # ``status`` to the JobItem mirror (missions). Same shape
            # as the single-row ``_lookup_instance`` guard above.
            logger.warning(
                "work_resolver: batched instance lookup failed for "
                "%d ids: %s — degrading page to receipt-only view",
                len(valid_ids),
                exc,
            )
            return ({}, True)


__all__ = ["WorkRecord", "WorkResolverService", "JobStatusFilter"]