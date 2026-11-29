"""Work-status canonicalization helpers.

Phase 1 of the Virtual Job Management Surface feature
(``feature/virtual-job-management-surface``): a single source of truth
for translating between the per-table status strings used by the Task
table and the JobItem table and the unified vocabulary the virtual job
resolver speaks.

Two tables, two vocabularies
----------------------------

The worker pool's ``task`` table (``daemon.repositories.task.models``)
and the dependency bus's ``job_queue_items`` table
(``daemon.repositories.job_queue.models``) each track their own
lifecycle, and the strings they store are not identical:

* ``task.status`` is a :class:`daemon.repositories.task.models.TaskStatus`
  enum value: ``pending``, ``running``, ``paused``, ``completed``,
  ``failed``, ``cancelled``.
* ``job_queue_items.status`` (legacy, dropped in Phase 5) used to be a
  JobStatus enum value: ``pending``, ``processing``, ``paused``,
  ``completed``, ``failed``, ``cancelled``, ``dead_letter``. The
  legacy enum was removed in Phase 7b — the JobItem table now
  carries only ``admission_state``, and execution lifecycle is read
  from the joined ``Instance``.

Notably ``task`` uses ``running`` while ``job_queue_items`` uses
``processing`` for the in-flight state, and only ``job_queue_items``
models the dead-letter terminal state. The virtual job surface is a
single read API — callers should not have to know which table backs a
particular work_id — so it speaks a canonical vocabulary that maps
both source vocabularies onto a single set of strings.

Canonical vocabulary
--------------------

Defined by :data:`_STATUS_CANONICAL_MAP`:

* ``pending`` — work accepted but not yet started
* ``processing`` — work currently in flight (Task ``running`` → ``processing``)
* ``paused`` — work explicitly suspended and resumable (non-terminal)
* ``completed`` — terminal: finished successfully
* ``failed`` — terminal: finished with an error (may be retried by the
  job system, but from the resolver's POV a failure has occurred)
* ``cancelled`` — terminal: explicitly cancelled before completion
* ``dead_letter`` — terminal: failed after exhausting retries; only
  ever produced by ``JobItem``

``paused`` is intentionally **not** terminal — see :func:`is_terminal`.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Final

from daemon.repositories.job_queue.models import _ADMISSION_TO_LEGACY_STATUS


# ── Canonical status mapping ──────────────────────────────────────────────
# Single dict merging Task-side and JobItem-side source values onto the
# canonical vocabulary. Order is not significant; the dict is the
# authoritative table. Adding a new source status is a one-line change
# here — every caller (resolvers, UI surfaces, tests) picks it up
# automatically.

_STATUS_CANONICAL_MAP: Final[dict[str, str]] = {
    # Task-side source values
    "pending": "pending",
    "running": "processing",
    "paused": "paused",
    "completed": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
    # Instance-side source values (Phase 1, Job as Queue Proxy).
    # ``Instance.status`` is the execution authority for JobItem rows
    # once ``job.instance_id`` is set. The mappings below are the
    # canonical-vocabulary translation of the 10 ``InstanceStatus``
    # enum values. The "active" cluster (``waiting`` /
    # ``waiting_children`` / ``idle`` / ``queued`` / ``running``) all
    # collapse onto ``processing`` because from the resolver's POV
    # these are non-terminal "work is happening" states; finer-grained
    # detail is available to consumers via the Instance detail view.
    # Terminal-cluster mappings (completed → completed, error/failed →
    # failed, terminated → cancelled) preserve the Plan §2.1 terminal
    # classification invariant.
    "idle": "processing",
    "waiting": "processing",
    "waiting_children": "processing",
    "queued": "processing",
    "error": "failed",
    "terminated": "cancelled",
    "task_terminal_mismatch_failed": "failed",
    "task_terminal_mismatch_cancelled": "cancelled",
    # Phase 4 (Job as Queue Proxy) admission-state source value — the
    # JobItem ``admission_state`` spelling of the dead admission state.
    # This is the canonical mapping used by ``_job_to_record`` (when a
    # JobItem row has ``admission_state='dead'``) and by the
    # JobItem-side reverse map ``_JOB_CANONICAL_TO_ADMISSION`` in
    # ``work_resolver``. The legacy JobItem ``status='dead_letter'``
    # source key was removed in Phase 4 cleanup — the ``status``
    # column is no longer written, so a reverse lookup on the legacy
    # spelling is no longer needed.
    "dead": "dead_letter",
    # Phase 7c: ``terminal_reason`` discriminator source values. The
    # discriminator records HOW a job terminated when
    # ``admission_state='done'``. ``"aborted"`` collapses onto
    # ``"cancelled"`` because the work-surface vocabulary has no
    # distinct "aborted" state — an aborted job (killed by its
    # parent's instance-terminate cascade) is semantically a
    # cancellation from the work-record consumer's POV. ``completed``
    # / ``failed`` / ``cancelled`` map to themselves (they're already
    # in the canonical vocabulary). See
    # ``work_resolver._job_to_record`` — these are the canonical
    # targets for ``canonicalize_status(terminal_reason)``.
    "aborted": "cancelled",
    # Fix B legacy zombies were system-retired because their live
    # execution path no longer exists. That is a system-initiated
    # cancellation, not an organic failure, so the public canonical
    # surface deliberately collapses ``orphan_retired`` to cancelled.
    "orphan_retired": "cancelled",
    # Phase 2 / T2.7 (TD-3/TD-4). A watchover 3-strike termination
    # writes ``"watchover_terminated"`` onto the JobItem
    # ``terminal_reason`` column. From the work-record consumer's POV
    # this is still a cancellation — the work unit was forcibly stopped
    # by the watcher, not because it completed or failed on its own.
    # Without this mapping ``canonicalize_status()`` would leak the
    # raw ``"watchover_terminated"`` string through to API responses.
    "watchover_terminated": "cancelled",
    # Pattern (h) zombie-ACTIVE close (wi-78967dba, 2026-10-31): a
    # task-kind JobItem whose backing Task reached an ORGANIC
    # terminal verdict but whose admission finalize was missed (the
    # driving instance is RUNNING-stalled). The provenance token
    # records HOW the row was closed (the drift reconciler's
    # pattern-(h) leg); the canonical target preserves the organic
    # outcome — the work unit DID complete / fail / cancel; only the
    # bookkeeping finalize was missed. Collapses onto the EXISTING
    # canonical vocabulary (NOT self-mapped — pass-through is
    # provably harmful: ``_derive_legacy_status`` fall-through would
    # misreport failed/cancelled as completed, and
    # ``work_resolver._job_to_record`` would leak the raw token as
    # ``record.status``). ``is_terminal`` and the status-filter
    # surfaces are UNCHANGED (targets already terminal);
    # ``terminal_reason_variants_for`` picks these up via the
    # auto-derived reverse index. A4: healed rows carry NO
    # ``failed_at`` — JobRetryEngine reads ``failed_at`` (not
    # terminal_reason), so ``zombie_active_failed`` rows FORECLOSE
    # atomic_retry BY DESIGN (re-arming 2h+-stale work is the harm
    # the omission prevents). A5: attribution queries use the
    # explicit IN-list ('zombie_active_completed',
    # 'zombie_active_failed', 'zombie_active_cancelled'), never a
    # prefix-LIKE (PG btree is prefix-blind without text_pattern_ops).
    "zombie_active_completed": "completed",
    "zombie_active_failed": "failed",
    "zombie_active_cancelled": "cancelled",
    # FP3 (2026-10-03, report-delivery-bug-family) — the
    # ``reconcile_turn_mirror`` orphan arm stamps
    # ``terminal_reason='orphaned_no_task'`` on a JobItem whose
    # driving Task row is GONE and whose mission is no longer live
    # (occurrence #5, job ``fb0cf25c``). This is a SYSTEM-LEVEL
    # terminal state distinct from any worker outcome (not a
    # completion, not a failure, not a cancellation): the work
    # was never delivered to a worker, the Task row vanished, and
    # the JobItem is finalized to clean up the queue slot. Mapped
    # to itself (a new canonical token) so the API surface can
    # distinguish the orphan case from the worker-side failure
    # case (``failed``) and the cancel case (``cancelled``).
    # ``is_terminal()`` below returns True for this token (added
    # to ``_TERMINAL_STATUSES``).
    "orphaned_no_task": "orphaned_no_task",
}


# ── Terminal status set ──────────────────────────────────────────────────
# Terminal = the work unit will not transition again under normal
# resolver operation. ``paused`` is intentionally excluded — it is a
# non-terminal suspended state that may transition back to ``processing``
# on resume. ``dead_letter`` is terminal even though it originated on
# the JobItem side; from the resolver's POV nothing else happens.
#
# M3 (mission-class, 2026-09-03, ``feature/mission-class``) — the
# mirror-receipt terminal ``settled`` is added here so
# ``is_terminal(record.status)`` returns ``True`` for a settled
# WorkRecord (used by watcher notifications, replay/cancel gates,
# and the SSE terminal-state detection). Task rows still carry
# ``completed``; mirror rows carry ``settled``. Both are terminal;
# the set is the union of all wire-level terminal values.
#
# FP3 (2026-10-03, report-delivery-bug-family) — ``orphaned_no_task``
# joins the terminal set. The system-level orphan stamp is final: the
# driving Task row is gone, the mission is no longer live, and the
# JobItem is finalized to release the queue slot. Consumers that
# filter on ``is_terminal`` (e.g. the watcher-notify path's terminal
# branch) must recognize the new token or the orphan stamp will be
# silently dropped on the read side.
_TERMINAL_STATUSES: Final[frozenset[str]] = frozenset(
    {
        "completed",
        "settled",
        "failed",
        "cancelled",
        "dead_letter",
        "orphaned_no_task",
    }
)


# ── Derived reverse index: canonical target → accepted source values ─────
# Built FROM :data:`_STATUS_CANONICAL_MAP` at import time — every key
# here is a derived view of the map. Consumers (the jobs status filter
# in ``daemon.repositories.job_queue.repository``) consult
# :func:`terminal_reason_variants_for` so adding a new alias onto the
# map is a one-line change that flows through to BOTH the read layer
# (via ``canonicalize_status``) and the SQL filter layer automatically.
#
# Defect provenance (2026-09-10, ``fix/jobs-status-combo-filter``):
# the SQL filter's ``cancelled`` branch was strict
# ``terminal_reason == 'cancelled'`` while the read layer
# canonicalized ``aborted`` / ``orphan_retired`` /
# ``watchover_terminated`` onto ``cancelled`` — the filter and the
# read vocabulary disagreed (same class as the settled/failed drop
# the prior commit closed). The hand-copied value list at the SQL
# site is the drift mechanism this index eliminates: the SQL IN-list
# is now derived from the map at query time. A new alias mapped onto
# any canonical target in the map is picked up by both layers.
def _build_canonical_to_sources() -> dict[str, tuple[str, ...]]:
    index: dict[str, list[str]] = defaultdict(list)
    for _src, _tgt in _STATUS_CANONICAL_MAP.items():
        index[_tgt].append(_src)
    return {tgt: tuple(srcs) for tgt, srcs in index.items()}


_CANONICAL_TO_SOURCES: Final[dict[str, tuple[str, ...]]] = _build_canonical_to_sources()


def terminal_reason_variants_for(canonical_token: str) -> tuple[str, ...]:
    """Return every source value that canonicalizes to ``canonical_token``.

    Derived from :data:`_STATUS_CANONICAL_MAP` (single source of truth):
    the returned tuple contains the union of map-keys whose value is
    ``canonical_token``. A canonical token with no map entry maps to
    itself — callers that pre-validate against
    :data:`_TERMINAL_STATUSES` always get a non-empty tuple for any
    canonical token present in the map's image set; tokens absent
    from the map's image return ``()``.

    Used by the jobs status filter to build the per-kind SQL IN-list
    so filter and read vocabulary cannot drift apart. The SQL filter
    mirrors :func:`_derive_legacy_status` semantics: for a JobItem row
    with ``admission_state='done'`` and ``terminal_reason`` set, the
    canonical status is ``canonicalize_status(terminal_reason)`` and
    the row surfaces under any canonical token whose variant-set
    contains ``terminal_reason``.

    Note: ``settled`` is intentionally NOT a canonical target in the
    map — it's a per-kind dispatch artefact of :func:`_derive_legacy_status`
    (``completed`` + ``job_type == 'message'`` ⇒ ``settled``). The
    filter's ``settled`` branch therefore uses
    ``terminal_reason_variants_for('completed')`` (kind-gated by
    ``job_type='message'``) — same source set as the ``completed``
    branch, kind-discriminated by the WHERE clause, NOT a separate
    ``settled`` variant-set.

    Args:
        canonical_token: A canonical status string (one of
            ``pending`` / ``processing`` / ``paused`` / ``completed``
            / ``failed`` / ``cancelled`` / ``dead_letter`` /
            ``orphaned_no_task``).

    Returns:
        Tuple of accepted ``terminal_reason`` source values for the
        SQL IN-list. Empty tuple if the token has no map entry (no
        aliases collapse onto it).
    """
    return _CANONICAL_TO_SOURCES.get(canonical_token, ())


def canonicalize_status(status: str) -> str:
    """Map a Task or JobItem status string onto the canonical virtual-job vocabulary.

    The canonical vocabulary is:

    * ``pending`` — accepted, not yet started
    * ``processing`` — in flight (maps both Task ``running`` and JobItem
      ``processing`` onto this single label)
    * ``paused`` — suspended, resumable
    * ``completed`` — terminal: succeeded (TASK-row semantic; mirror
      rows use ``settled``)
    * ``settled`` — terminal: mirror-row receipt closed
      (M3 mission-class — disjoint from ``completed``;
      ADR-MISSION-01 §6.6 I3 amendment)
    * ``failed`` — terminal: errored
    * ``cancelled`` — terminal: cancelled
    * ``dead_letter`` — terminal: failed past max retries (JobItem only)

    Unknown values are returned unchanged. This is defensive: the
    resolver is read-only and should not crash on a future status the
    map has not been taught about — logging/metrics on the caller side
    can flag it, but the read path must keep working.

    Args:
        status: A status string from ``task.status`` or
            ``job_queue_items.status``.

    Returns:
        The canonical status string. If ``status`` is not in the map,
        returns it verbatim.
    """
    return _STATUS_CANONICAL_MAP.get(status, status)


def is_terminal(status: str) -> bool:
    """Return True if ``status`` is a terminal virtual-job state.

    Terminal statuses are: ``completed`` (work-outcome terminal —
    task rows), ``settled`` (transport-receipt terminal — mirror
    rows per ADR-MISSION-01 §6.6 I3 amendment), ``failed``,
    ``cancelled``, ``dead_letter``, and ``orphaned_no_task``
    (FP3 — system-level orphan stamp: driving Task row is gone
    and the mission is no longer live). ``paused`` is **not**
    terminal — a paused work unit can be resumed back to
    ``processing``. ``pending`` and ``processing`` are also
    non-terminal.

    The check operates on the canonical vocabulary. Callers that
    receive raw Task/JobItem status strings should first run them
    through :func:`canonicalize_status`.

    Args:
        status: A status string (typically already canonicalized).

    Returns:
        True if ``status`` is in :data:`_TERMINAL_STATUSES`, False
        otherwise. Unknown statuses are treated as non-terminal so the
        conservative answer ("it might still move") is returned for
        any future status the canonical vocabulary has not been
        taught about.
    """
    return status in _TERMINAL_STATUSES


# ── Legacy-status derivation (F16 fix) ────────────────────────────────────
# The JobItem ``admission_state`` column collapses three terminal
# outcomes (completed / failed / cancelled) plus the instance-cascade
# ``aborted`` onto a single ``done`` value. The legacy API vocabulary
# still distinguishes those outcomes, so read paths must consult
# ``terminal_reason`` to recover the fine-grained status.
#
# The primary read path (``WorkResolverService._job_to_record``) already
# does this via the F3 fix — but four production fallback paths (used
# when the resolver is unwired / unreachable) historically derived
# ``status`` straight from ``_ADMISSION_TO_LEGACY_STATUS`` without
# consulting ``terminal_reason``, so a ``done`` job with
# ``terminal_reason='failed'`` incorrectly surfaced as ``"completed"``.
#
# This helper centralises the derivation so all four sites use the
# same priority chain:

def _derive_legacy_status(
    admission_state: str,
    terminal_reason: str | None,
    job_type: str | None = None,
) -> str:
    """Resolve the legacy API status string for a JobItem row.

    F16 fix: the lossy :data:`_ADMISSION_TO_LEGACY_STATUS` map
    collapses ``done → completed`` regardless of ``terminal_reason``.
    Four legacy fallback paths (used when ``WorkResolverService`` is
    unwired / unreachable — see the F16 deferral note in the defer-seam
    bugfix plan) historically called the map directly and so
    mis-reported ``failed`` / ``cancelled`` jobs as ``"completed"``.

    M3 (mission-class, 2026-09-03, ``feature/mission-class``) — per-kind
    dispatch (ADR-MISSION-01 §6.6 I3 amendment): for mirror rows
    (``job_type == "message"``), the receipt terminal is renamed from
    ``completed`` to ``settled``. The transport-receipt terminal is
    disjoint from the work-outcome vocabulary; mirror rows no longer
    collide with the mission-side ``completed``. Task rows
    (``job_type == "task"``) keep ``completed`` unchanged — a task
    job IS its own mission and ``completed`` is the outcome, not a
    transport signal.

    This helper implements the same priority chain as the F3 fix in
    :meth:`WorkResolverService._job_to_record`, applied directly to
    the JobItem row:

    1. ``admission_state='done'`` AND ``terminal_reason`` set →
       canonicalise the discriminator (``"failed"`` / ``"cancelled"``
       pass through; ``"aborted"`` collapses onto ``"cancelled"``
       because the work-record vocabulary has no distinct aborted
       state).
    2. ``admission_state='done'`` AND ``terminal_reason`` is ``None``
       → the lossy ``done → completed`` map value. This preserves
       backward compatibility for pre-Phase-7c rows where the
       ``terminal_reason`` column did not exist.
    3. Any other ``admission_state`` (``"queued"`` / ``"active"`` /
       ``"dead"``) → the lossy map value. ``terminal_reason`` is not
       consulted for non-terminal admission states because the
       terminal-write boundary (``JobQueueService._finalize_terminal``)
       always pairs an ``active → done`` transition with a
       ``terminal_reason`` write, and ``dead`` rows have no
       ``terminal_reason`` discriminator (they're a separate queue
       endpoint).
    4. Per-kind dispatch (M3): when the resolved value would be
       ``"completed"`` AND ``job_type == "message"`` → return
       ``"settled"`` instead. Applied to BOTH branches 1 and 2 above
       (terminal_reason="completed" AND pre-7c NULL terminal_reason
       fall-through). All other values pass through unchanged.

    Args:
        admission_state: The JobItem ``admission_state`` column value
            (``"queued"`` / ``"active"`` / ``"done"`` / ``"dead"``).
        terminal_reason: The JobItem ``terminal_reason`` column value,
            or ``None`` for pre-7c rows and non-terminal states.
        job_type: The JobItem ``job_type`` discriminator
            (``"task"`` / ``"message"`` / ``None``). ``None`` (default)
            keeps the legacy behaviour — used by pre-M3 callers and by
            sites that have not been migrated to pass the
            discriminator. New code SHOULD pass ``job_type`` so the
            per-kind dispatch applies.

    Returns:
        A valid legacy status string suitable for ``JobResponse.status``
        — one of ``"pending"``, ``"processing"``, ``"completed"``,
        ``"settled"``, ``"failed"``, ``"cancelled"``, ``"dead_letter"``.
        Falls back to ``"pending"`` for unknown ``admission_state``
        values (matches the pre-F16 behaviour).
    """
    if admission_state == "done" and terminal_reason in _STATUS_CANONICAL_MAP:
        # Phase 7c: terminal_reason is the discriminator for done rows.
        # Gate on ``_STATUS_CANONICAL_MAP`` membership (not just truthy)
        # so non-string truthy values — e.g. a ``MagicMock`` attribute
        # on a test double, or a future discriminator the canonical map
        # has not been taught about — fall through to the lossy
        # ``done → completed`` map value rather than surfacing a
        # non-string (which breaks downstream ``status in watch_events``
        # checks in the watcher-notify path).
        # ``canonicalize_status`` handles the ``"aborted"`` →
        # ``"cancelled"`` mapping and is a no-op for
        # ``"completed"`` / ``"failed"`` / ``"cancelled"``.
        resolved = canonicalize_status(terminal_reason)
    else:
        # Backward-compat: pre-7c rows (NULL ``terminal_reason``) and all
        # non-done states fall through the lossy map. ``"pending"`` is the
        # default for unknown ``admission_state`` values.
        resolved = _ADMISSION_TO_LEGACY_STATUS.get(admission_state, "pending")
    # M3 per-kind dispatch — mirror rows' receipt terminal is
    # ``settled`` (transport-receipt disjoint from work-outcome).
    # Task rows keep ``completed`` (a task job IS its own mission;
    # the work word stays). Applied to BOTH branches above — when
    # ``terminal_reason == "completed"`` is canonicalised AND when
    # the pre-7c NULL fall-through yields ``completed``.
    if resolved == "completed" and job_type == "message":
        return "settled"
    return resolved
