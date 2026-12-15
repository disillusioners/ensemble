"""The supersession release set at T (chat-bound instance lifecycle Phase 5).

Plan §4.1 (the normative handle list), §4.2 (the corrected order R5 →
R13 → R2/R14), §4.4 (the two wake-shaped releases SUPPRESSED + the park
tombstone CLEAR-ONLY) and §4.5 (the receipt — one entry per handle, one
per decided non-release). This module owns the RELEASER FUNCTIONS the
Phase-1 ``seam(phase5)`` registry entries named; :mod:`.supersession`
calls them through :func:`release_handle` in :data:`RELEASE_ORDER`.

Design rules (all normative in the plan):

* **Idempotent** (D11 / §9.10): every releaser is a keyed delete, a
  guarded one-way UPDATE, or an exactly-once CAS — a second run releases
  nothing and reports ``already_absent``.
* **Receipt-returning, failure-visible**: a releaser RETURNS a receipt
  rather than raising — a genuine failure becomes a ``failed`` receipt
  (never silently swallowed) and the tombstone stays ``pending`` for the
  reconcile (§4.5 / §9.3). Two things are DELIBERATELY best-effort: the
  schedule cancel's already-terminal ``ValueError`` (R5's idempotency
  contract) and the rebound/metric EMIT (:func:`_emit_rebound`, which
  never breaks the act).
* **Never the creator key** (B1): R5/R6/R15 enumerate arms through the
  C1 binding carrier (``instance_mappings`` rows with
  ``mapping_metadata['bound_to_caller']`` and
  ``caller_instance_id == P``), and each cancel is preceded by a
  **TOCTOU re-resolve**: an arm now bound to another live instance is
  SKIPPED and recorded ``not_released_rebound_to_other`` (§4.5: a
  DECIDED non-release — counter, does NOT leave the tombstone pending).
* **The UP side is SUPPRESSED** (§4.4(a)): ``fire_for_terminated_target``
  is NEVER called here; the handle is recorded ``not_released_suppressed``
  (an additive, honest status token — the §4.5 vocabulary has no
  suppressed member; recorded as a deviation in IMPLEMENTATION-PROGRESS).
* **The park tombstone is CLEAR-ONLY** (§4.4(b)/(c), §9.4):
  ``clear_question_pause_marker`` (wake-free) — NEVER
  ``release_question_paused_set`` / ``unpause_instance_after_question_pause``
  (they ENQUEUE a wake — the very turn the fence forbids).
* **The band is CALLED, never edited**: R2/R14's message_queue/task/
  job_queue_items/job_locks/instance_hierarchy effects render from
  :func:`daemon.services.supersession_teardown.band_statement_specs`
  (the SAME statements the P-scoped teardown runs); the
  ``instance_lifecycle.py`` terminate band is never touched.

All imports are LAZY (inside the functions): importing this module pulls
no repository, no service bus and no manager module.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Engine

logger = logging.getLogger(__name__)

__all__ = [
    "RECEIPT_ALREADY_ABSENT",
    "RECEIPT_CLASSIFICATION_UNKNOWN",
    "RECEIPT_FAILED",
    "RECEIPT_REBOUND",
    "RECEIPT_RELEASED",
    "RECEIPT_SKIPPED_PROTECTED",
    "RECEIPT_SUPPRESSED",
    "ReleaseOutcome",
    "list_bound_arms",
    "release_handle",
    "release_room_presence",
]


# ─────────────────────────────────────────────────────────────────────
# The receipt vocabulary (§4.5 + the one additive suppressed token)
# ─────────────────────────────────────────────────────────────────────

#: The §4.5 status set.
RECEIPT_RELEASED = "released"
RECEIPT_ALREADY_ABSENT = "already_absent"
RECEIPT_CLASSIFICATION_UNKNOWN = "not_released_classification_unknown"
RECEIPT_REBOUND = "not_released_rebound_to_other"
RECEIPT_FAILED = "failed"
#: ADDITIVE (documented deviation): a DELIBERATE non-release of rows that
#: still exist but MUST NOT be touched — the dependency-bus UP side
#: (§4.4(a)). ``not_released_classification_unknown`` would falsely claim
#: we could not classify; ``already_absent`` would falsely claim there was
#: nothing.
RECEIPT_SUPPRESSED = "not_released_suppressed"
#: ADDITIVE (documented deviation — the disk-watchdog merge composition,
#: 2026-12-15): a DELIBERATE non-release of rows that still exist and
#: MUST NOT be touched because they are SYSTEM-OWNED. The Emperor's
#: ruling: a system-owned schedule is NEVER supersede-releasable — the
#: disk-watchdog hourly backstop is the motivating protected row. The
#: legacy-path release wrapper
#: (``daemon/services/scheduling_service.py::release_schedules_for_supersede``)
#: carries the same decision as a ``skipped_protected`` receipt entry;
#: here the closed-vocabulary shape carries it as a ``not_released_*``
#: DECIDED non-release (a skip is a decision, not a failure). Before
#: this composition the row fell through to ``cancel_schedule``, whose
#: C2 guard raised ``SystemOwnedScheduleError`` — an UNCLASSIFIED failure
#: that recorded ``failed`` and wedged the tombstone ``pending`` forever
#: (the reconcile re-hit the same refusal on every pass).
RECEIPT_SKIPPED_PROTECTED = "not_released_skipped_protected"

#: The record-token name of the rebound counter (§4.5): the §6.2 M4
#: naming layer. Phase 7 registers the family; until then the emit is a
#: lazy no-op.
SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN = "supersede_not_released_rebound_to_other"

#: The M5 label VALUE the record uses for a system-owned skip (the
#: ``skipped_protected`` decision; the same §6.2 name-layering pattern as
#: the rebound token above).
SUPERSEDE_SKIPPED_PROTECTED_TOKEN = "supersede_not_released_skipped_protected"

#: The working-tags key on the INSTANCE row's metadata (R16 — the tags
#: are instance-global, not room-scoped; ``daemon/repositories/room/service.py``
#: writes it via ``set_metadata(instance_id, "working_tags", tags)``).
WORKING_TAGS_METADATA_KEY = "working_tags"

#: The scheduler cancel's exact already-terminal message prefix (R5's
#: idempotency contract, ``daemon/services/scheduling_service.py``).
_ALREADY_CANCELLED_PREFIX = "Schedule already cancelled"
_NOT_FOUND_PREFIX = "Schedule not found"


@dataclass
class ReleaseOutcome:
    """One receipt entry's payload (§4.5 shape; the resolver renders it)."""

    count: int = 0
    status: str = RECEIPT_RELEASED
    note: str = ""
    list_fn: str = ""
    release_fn: str = ""
    storage: str = ""


@dataclass
class _ArmScan:
    """The C1-bound arm scan shared by R5 (disarm) and R13 (carrier)."""

    bound: list[Any] = field(default_factory=list)
    rebound: list[str] = field(default_factory=list)
    unbound: list[str] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────
# The C1 binding carrier (B1 — NEVER the creator key)
# ─────────────────────────────────────────────────────────────────────


def list_bound_arms(source_repo: Any, instance_id: str) -> list[Any]:
    """ALL ``instance_mappings`` rows that bind a schedule arm to ``I``.

    The C1 carrier (§5.2): a self-alarm binding row is
    ``(source_id=A, external_user_id=A)`` with
    ``mapping_metadata['bound_to_caller']`` truthy and
    ``mapping_metadata['caller_instance_id'] == I``. The existing
    single-row reverse lookup returns ``.first()``; this returns ALL
    rows (R6/R15's NEEDS-NEW list).
    """
    rows = source_repo.list_instance_mappings_for_instance(instance_id)
    out: list[Any] = []
    for mapping in rows or []:
        metadata = getattr(mapping, "mapping_metadata", None) or {}
        if not metadata.get("bound_to_caller"):
            continue
        if metadata.get("caller_instance_id") != instance_id:
            # A re-bound arm (``_reuse_alarm``) belongs to another LIVE
            # caller — never claim it (B1 over-reach).
            continue
        source_id = getattr(mapping, "source_id", None)
        if not source_id or getattr(mapping, "external_user_id", None) != source_id:
            continue  # the C1 self-alarm key shape (sid, sid)
        out.append(mapping)
    return out


def _rescan_arms(source_repo: Any, instance_id: str) -> _ArmScan:
    """Re-resolve each arm's CURRENT bound instance (the TOCTOU guard).

    Reads the mapping row FRESH immediately before each release action:
    ``== I`` → still ours; ``!= I`` → rebound to another instance
    (decided non-release); absent → the binding cannot be established
    (``not_released_classification_unknown`` — never act on doubt,
    §4.3's B1 residual).
    """
    scan = _ArmScan()
    for mapping in list_bound_arms(source_repo, instance_id):
        source_id = mapping.source_id
        current = source_repo.get_instance_mapping(
            source_id, mapping.external_user_id
        )
        if current is None:
            scan.unbound.append(source_id)
            continue
        if getattr(current, "agent_instance_id", None) != instance_id:
            scan.rebound.append(source_id)
            continue
        scan.bound.append(mapping)
    return scan


def _emit_rebound(handle: str, source_id: str) -> None:
    """Counter hook for a decided non-release (§4.5; Phase 7 registers)."""
    try:
        from daemon.services.supersession import emit_not_released

        emit_not_released(handle, SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN)
    except Exception:  # noqa: BLE001 — metrics NEVER break the act
        logger.debug(
            "supersession_release: rebound counter emit skipped for %s", source_id
        )


def _rebound_receipt(
    source_id: str,
    *,
    noun: str = "arm",
    action: str = "not cancelled",
    contract: str = "B1 TOCTOU re-resolve, §4.1 R5/P-18",
    release_fn: str = "daemon/services/scheduling_service.py::cancel_schedule",
    storage: str = "instance_mappings",
) -> ReleaseOutcome:
    """The §4.5 receipt entry for a ``not_released_rebound_to_other`` row.

    ONE parameterized shape for both decided non-releases — the R5
    schedule CANCEL and the R13 carrier RESET (P-18 / A2). Each caller
    keeps its own note verb and storage coordinates, so the audited shape
    (and the closed-vocabulary status token) renders exactly as before.
    """
    return ReleaseOutcome(
        count=0,
        status=RECEIPT_REBOUND,
        note=(
            f"{noun} {source_id} re-bound to another instance — "
            f"{action} ({contract})"
        ),
        list_fn="daemon/repositories/source/repository.py::"
        "list_instance_mappings_for_instance",
        release_fn=release_fn,
        storage=storage,
    )


def _not_reset_rebound_receipt(source_id: str) -> ReleaseOutcome:
    """The §4.5 receipt entry for a re-bound arm under R13 (the carrier).

    Thin specialization of :func:`_rebound_receipt` — the action it
    declined is the CARRIER RESET, not a schedule cancel; the token stays
    ``not_released_rebound_to_other``.
    """
    return _rebound_receipt(
        source_id,
        noun="carrier",
        action="NOT reset",
        contract="R13 TOCTOU re-resolve, §4.1 R13",
        release_fn="daemon/repositories/source/repository.py::"
        "apply_scheduler_defer_state",
        storage="source_configs.config",
    )


def _emit_skipped_protected(handle: str, source_id: str) -> None:
    """Counter hook for the system-owned DECIDED non-release (§4.5).

    Same lazy + never-raising shape as :func:`_emit_rebound` — metrics
    NEVER break the act.
    """
    try:
        from daemon.services.supersession import emit_not_released

        emit_not_released(handle, SUPERSEDE_SKIPPED_PROTECTED_TOKEN)
    except Exception:  # noqa: BLE001 — metrics NEVER break the act
        logger.debug(
            "supersession_release: skipped-protected counter emit skipped "
            "for %s",
            source_id,
        )


def _skipped_protected_receipt(
    source_id: str,
    *,
    noun: str,
    action: str,
    contract: str,
    release_fn: str,
    storage: str,
) -> ReleaseOutcome:
    """The §4.5 receipt entry for a SYSTEM-OWNED DECIDED non-release.

    ONE parameterized shape for both decided skips — the R5 schedule
    CANCEL (the arm is left ARMED) and the R13 carrier RESET (the
    deferral markers are left as the system wrote them). The note names
    the ruling so the audited receipt explains WHY the row was not
    released (the Emperor's system-owned protection), mirroring the
    ``skipped_protected`` receipt entry of the legacy-path wrapper.
    """
    return ReleaseOutcome(
        count=0,
        status=RECEIPT_SKIPPED_PROTECTED,
        note=(
            f"{noun} {source_id} is SYSTEM-OWNED — {action} "
            f"({contract})"
        ),
        list_fn="daemon/repositories/source/repository.py::"
        "list_instance_mappings_for_instance",
        release_fn=release_fn,
        storage=storage,
    )


# ─────────────────────────────────────────────────────────────────────
# R5 / R6 / R15 — armed schedules BOUND to I (the C1 carrier)
# ─────────────────────────────────────────────────────────────────────


async def _release_schedule_configs(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R5 — DISARM the arms bound to ``I`` via the C1 carrier.

    FIRST in the release order (§4.2): no new fire can create a new
    deferral after this step. The TOCTOU re-resolve runs IMMEDIATELY
    BEFORE each cancel; a re-bound arm is SKIPPED + counted + recorded
    (R5/P-18). The already-cancelled ``ValueError`` is the idempotent
    success shape (§4.1 R5's "treat that exact ValueError as success").

    THE PROTECTION GATE (composed 2026-12-15 — the disk-watchdog merge):
    a ``system_owned`` row is NEVER cancelled here — it is skipped
    LOUDLY (warning + receipt entry ``not_released_skipped_protected``)
    and left armed (the Emperor's ruling). This is the same decision the
    legacy-path wrapper
    (``scheduling_service.release_schedules_for_supersede``) records as
    ``skipped_protected``; composing it HERE means every caller of the
    R5 handle — the chat ``/new`` act, the reconcile's re-run — inherits
    the protection, and a protected row can no longer wedge the tombstone
    with an unclassified ``SystemOwnedScheduleError``.
    """
    from daemon.repositories.source.repository import SQLModelSourceRepository
    from daemon.services.schedule_row_class import is_system_row

    source_repo = SQLModelSourceRepository(engine)
    scan = _rescan_arms(source_repo, instance_id)

    cancelled = 0
    already = 0
    protected = 0
    late_rebound: list[str] = []
    late_unbound: list[str] = []
    outcomes: list[ReleaseOutcome] = []

    for mapping in scan.bound:
        source_id = mapping.source_id
        row = await asyncio.to_thread(source_repo.get_source_config, source_id)
        if row is None:
            already += 1
            continue
        status_value = getattr(getattr(row, "status", None), "value", row.status)
        if status_value == "cancelled":
            already += 1
            continue
        # ── THE PROTECTION GATE (composed 2026-12-15 — the disk-watchdog
        # merge): a SYSTEM-OWNED row is NEVER supersede-releasable
        # (the Emperor's ruling; the disk-watchdog hourly backstop is the
        # motivating protected row). Skip it LOUDLY as a DECIDED
        # non-release and leave it ARMED — BEFORE the TOCTOU re-resolve,
        # matching the legacy wrapper's gate order. Without this gate the
        # row reached ``cancel_schedule``, whose C2 guard raised
        # ``SystemOwnedScheduleError`` — an unclassified failure that
        # recorded ``failed`` and wedged the tombstone ``pending``
        # forever (the reconcile re-hit the same refusal on every pass).
        #
        # CANONICAL CLASSIFIER (component 1.3(b), 2026-12-15): the gate is
        # ``is_system_row`` — flag OR non-empty ``config["system_key"]``,
        # the ONE row-class rule (same decision the legacy wrapper at
        # ``scheduling_service.py::release_schedules_for_supersede``
        # already enforces). A KEY-ONLY system row (a planted
        # ``config.system_key`` without the flag) was previously passed
        # straight to ``cancel_schedule`` — whose C2 guard then refused it
        # as an UNCLASSIFIED ``failed`` receipt that wedged the tombstone.
        # Now it is a decided non-release, like every other surface.
        if is_system_row(row):
            logger.warning(
                "supersede release SKIPPED system-owned schedule: "
                "source_id=%s, label=%r, predecessor_instance=%s "
                "(system-owned/protected schedule — not "
                "supersede-releasable; disk-watchdog merge composition)",
                source_id,
                getattr(row, "name", None),
                instance_id,
            )
            _emit_skipped_protected("schedule_configs", source_id)
            outcomes.append(
                _skipped_protected_receipt(
                    source_id,
                    noun="arm",
                    action="NOT cancelled",
                    contract="system-owned protection (Emperor's ruling)",
                    release_fn="daemon/services/scheduling_service.py::"
                    "cancel_schedule",
                    storage="source_configs",
                )
            )
            protected += 1
            continue
        # ── R5 TOCTOU re-resolve, PER-CANCEL (B1, §4.1 R5/P-18) ──────
        # ``_rescan_arms`` above is a SNAPSHOT. A ``_reuse_alarm`` re-bind
        # that lands between the scan and THIS cancel moves the arm to
        # another LIVE caller — cancelling it would silently kill that
        # caller's standing duty (the B1 over-reach). Re-read the arm's
        # CURRENT bound instance from its C1 mapping row IMMEDIATELY
        # before each cancel; a foreign binding is a DECIDED non-release
        # (receipt entry + counter), never a cancel.
        current = await asyncio.to_thread(
            source_repo.get_instance_mapping, source_id, mapping.external_user_id
        )
        if current is None:
            late_unbound.append(source_id)
            continue
        if getattr(current, "agent_instance_id", None) != instance_id:
            late_rebound.append(source_id)
            _emit_rebound("schedule_configs", source_id)
            outcomes.append(_rebound_receipt(source_id))
            continue
        try:
            from daemon.services.scheduling_service import cancel_schedule

            await cancel_schedule(source_id)
            cancelled += 1
        except ValueError as exc:
            message = str(exc)
            if message.startswith(_ALREADY_CANCELLED_PREFIX) or message.startswith(
                _NOT_FOUND_PREFIX
            ):
                # Idempotent success: already terminal / concurrently gone.
                already += 1
                continue
            raise

    for source_id in scan.rebound:
        _emit_rebound("schedule_configs", source_id)
        outcomes.append(_rebound_receipt(source_id))

    for source_id in scan.unbound + late_unbound:
        outcomes.append(
            ReleaseOutcome(
                count=0,
                status=RECEIPT_CLASSIFICATION_UNKNOWN,
                note=(
                    f"arm {source_id}: the binding row disappeared between "
                    "the list and the cancel — NOT cancelled on doubt (§4.3)"
                ),
                list_fn="daemon/repositories/source/repository.py::"
                "list_instance_mappings_for_instance",
                release_fn="daemon/services/scheduling_service.py::cancel_schedule",
                storage="instance_mappings",
            )
        )

    all_unbound = len(scan.unbound) + len(late_unbound)
    if cancelled:
        status = RECEIPT_RELEASED
    elif all_unbound:
        status = RECEIPT_CLASSIFICATION_UNKNOWN
    else:
        status = RECEIPT_ALREADY_ABSENT
    note = (
        f"cancelled={cancelled} already_terminal={already} "
        f"rebound={len(scan.rebound) + len(late_rebound)} "
        f"unbound={all_unbound} skipped_protected={protected}"
    )
    outcomes.insert(
        0,
        ReleaseOutcome(
            count=cancelled,
            status=status,
            note=note,
            list_fn="daemon/repositories/source/repository.py::"
            "list_instance_mappings_for_instance",
            release_fn="daemon/services/scheduling_service.py::cancel_schedule",
            storage="source_configs",
        ),
    )
    return outcomes


# ─────────────────────────────────────────────────────────────────────
# R13 — deferred schedule deliveries + the schedule row's bookkeeping
# ─────────────────────────────────────────────────────────────────────


async def _release_schedule_executions(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R13 — clear the deferral carrier + terminalize DEFERRED execution rows.

    The bookkeeping is on the SCHEDULE row's ``source_configs.config``
    JSON (``_defer_gen``/``_defer_message_id``/``_defer_count``/
    ``_defer_since``) — NOT on the execution row (P-7's fixture). The
    ``_defer_message_id``/``_defer_since`` pending-delivery markers are
    cleared and ``_defer_count`` reset through the repository's ONE
    atomic ``apply_scheduler_defer_state`` write; ``_defer_gen`` is left
    as-is (after R5's disarm nothing reads it — R13 is bookkeeping
    hygiene, R5 is the stopper, §4.6; recorded deviation).

    SECOND in the release order (§4.2): the carrier is clean before the
    durable delivery rows are deleted. The carrier clear is BINDING-
    CHECKED: ``_rescan_arms`` classifies each arm, then — per item — the
    arm's current C1 mapping row is re-read IMMEDIATELY before its reset.
    An arm re-bound to another instance (Q) is SKIPPED (recorded
    ``not_released_rebound_to_other``; Q keeps its deferral state) and
    excluded from ``carriers_cleared``; a vanished binding is recorded
    ``not_released_classification_unknown`` (never act on doubt, §4.3);
    a SYSTEM-OWNED row is SKIPPED too (recorded
    ``not_released_skipped_protected`` — the Emperor's protection: the
    row's deferral CARRIER is left as the system wrote it. The gate
    covers the CARRIER only — the UNGATED bulk UPDATE above still
    terminalizes the terminated predecessor's DEFERRED execution rows).
    """
    from daemon.repositories.source.models import (
        ExecutionStatus,
        ScheduleExecution,
    )
    from daemon.repositories.source.repository import SQLModelSourceRepository
    from daemon.services.schedule_row_class import is_system_row
    from sqlmodel import Session, update

    exec_rows = 0
    with Session(engine) as session:
        result = session.execute(
            update(ScheduleExecution)
            .where(ScheduleExecution.instance_id == instance_id)
            .where(
                ScheduleExecution.status == ExecutionStatus.DEFERRED.value
            )
            .values(
                status=ExecutionStatus.SKIPPED.value,
                completed_at=_utc_now_iso(),
            )
        )
        exec_rows = int(result.rowcount or 0)
        session.commit()

    source_repo = SQLModelSourceRepository(engine)
    scan = _rescan_arms(source_repo, instance_id)
    carriers_cleared = 0
    protected = 0
    late_rebound: list[str] = []
    late_unbound: list[str] = []
    skip_outcomes: list[ReleaseOutcome] = []
    for mapping in scan.bound:
        source_id = mapping.source_id
        row = await asyncio.to_thread(source_repo.get_source_config, source_id)
        if row is None:
            continue
        # ── THE PROTECTION GATE (composed 2026-12-15 — the disk-watchdog
        # merge): a SYSTEM-OWNED row's deferral CARRIER is NOT reset —
        # the CARRIER is left as written (the Emperor's ruling; R5 leaves
        # the row armed, so resetting its pending-delivery markers here
        # would corrupt a STILL-LIVE protected schedule). Recorded as the
        # same DECIDED non-release receipt as R5's skip.
        #
        # NARROW SCOPE (reviewer 2.4 — the earlier wording OVERSTATED
        # what this gate protects): the gate covers the CARRIER ONLY —
        # the deferral bookkeeping on the schedule row
        # (``source_configs.config``). It does NOT protect the
        # predecessor's DEFERRED EXECUTION rows: the UNGATED bulk
        # UPDATE above terminalizes every DEFERRED ``schedule_executions``
        # row of the terminated predecessor P, system-owned or not. That
        # is correct by construction — P is TERMINATED, so its deferred
        # deliveries must not fire; the protected schedule row itself
        # stays armed and keeps its own (future) deliveries.
        #
        # CANONICAL CLASSIFIER (component 1.3(b), 2026-12-15): the gate is
        # ``is_system_row`` — flag OR non-empty ``config["system_key"]``.
        # A KEY-ONLY system row was previously passed straight through
        # this gate (the carrier reset WOULD have landed on a
        # system-classified row) — now it is a decided non-release,
        # matching the R5 gate and the legacy wrapper.
        if is_system_row(row):
            logger.warning(
                "supersede release SKIPPED system-owned schedule carrier: "
                "source_id=%s, label=%r, predecessor_instance=%s "
                "(system-owned/protected — carrier NOT reset; "
                "disk-watchdog merge composition)",
                source_id,
                getattr(row, "name", None),
                instance_id,
            )
            _emit_skipped_protected("schedule_executions", source_id)
            skip_outcomes.append(
                _skipped_protected_receipt(
                    source_id,
                    noun="carrier",
                    action="NOT reset",
                    contract="system-owned protection (Emperor's ruling)",
                    release_fn="daemon/repositories/source/repository.py::"
                    "apply_scheduler_defer_state",
                    storage="source_configs.config",
                )
            )
            protected += 1
            continue
        # ── R13 TOCTOU re-resolve, PER-RESET (mirrors R5/P-18, A2) ─────
        # ``_rescan_arms`` above is a SNAPSHOT. A ``_reuse_alarm`` re-bind
        # that lands between the scan and THIS carrier reset moves the arm
        # to another LIVE caller — resetting the carrier would silently
        # wipe that caller's deferral state. Re-read the arm's CURRENT
        # bound instance from its C1 mapping row IMMEDIATELY before each
        # reset; a foreign binding is a DECIDED non-release (receipt entry
        # + counter), never a reset.
        current = await asyncio.to_thread(
            source_repo.get_instance_mapping, source_id, mapping.external_user_id
        )
        if current is None:
            late_unbound.append(source_id)
            continue
        if getattr(current, "agent_instance_id", None) != instance_id:
            late_rebound.append(source_id)
            _emit_rebound("schedule_executions", source_id)
            skip_outcomes.append(_not_reset_rebound_receipt(source_id))
            continue
        config = dict(getattr(row, "config", None) or {})
        had_episode = bool(
            config.get("_defer_message_id") or config.get("_defer_since")
        )
        await asyncio.to_thread(
            source_repo.apply_scheduler_defer_state,
            source_id,
            count_delta=0,
            reset_count=True,
            clear_since=True,
            clear_message_id=True,
        )
        if had_episode:
            carriers_cleared += 1

    for source_id in scan.rebound:
        _emit_rebound("schedule_executions", source_id)
        skip_outcomes.append(_not_reset_rebound_receipt(source_id))

    for source_id in scan.unbound + late_unbound:
        skip_outcomes.append(
            ReleaseOutcome(
                count=0,
                status=RECEIPT_CLASSIFICATION_UNKNOWN,
                note=(
                    f"carrier {source_id}: the binding row disappeared between "
                    "the list and the reset — NOT reset on doubt (§4.3)"
                ),
                list_fn="daemon/repositories/source/repository.py::"
                "list_instance_mappings_for_instance",
                release_fn="daemon/repositories/source/repository.py::"
                "apply_scheduler_defer_state",
                storage="source_configs.config",
            )
        )

    count = exec_rows + carriers_cleared
    summary = ReleaseOutcome(
        count=count,
        status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
        note=(
            f"deferred_execution_rows={exec_rows} "
            f"carriers_cleared={carriers_cleared} "
            f"rebound={len(scan.rebound) + len(late_rebound)} "
            f"unbound={len(scan.unbound) + len(late_unbound)} "
            f"skipped_protected={protected}"
        ),
        list_fn="daemon/repositories/source/repository.py::get_source_config"
        " + schedule_executions.instance_id",
        release_fn="daemon/repositories/source/repository.py::"
        "apply_scheduler_defer_state",
        storage="schedule_executions + source_configs.config",
    )
    return [summary] + skip_outcomes


# ─────────────────────────────────────────────────────────────────────
# R2 — message_queue (source-classed; the forward lives in 4a's teardown)
# ─────────────────────────────────────────────────────────────────────


async def _release_message_queue(
    instance_id: str, engine: Engine, successor_instance_id: str | None
) -> list[ReleaseOutcome]:
    """R2 — forward surviving CHAT rows to S, delete MACHINE rows.

    On the ``/new`` path this is effectively a no-op: 4a's S5b-pre
    forward already re-targeted the chat rows and the P-scoped teardown
    already deleted the machine rows (§4.2 step 3). This releaser is the
    release for the OTHER entry surfaces (the explicit retire act, the
    reconcile's re-run): a chat row that landed on P before/after the
    teardown is FORWARDED to S when the successor is known (P-17(B) —
    never dropped) and machine/unclassified rows are DELETED (drop, no
    compensation, §4.4(d)).
    """
    from daemon.services.supersession_teardown import (
        BAND_MESSAGE_QUEUE,
        forward_pre_t_chat_rows,
        release_band_effect,
    )

    forwarded = 0
    if successor_instance_id:
        forwarded = int(
            await asyncio.to_thread(
                forward_pre_t_chat_rows,
                engine,
                predecessor_instance_id=instance_id,
                successor_instance_id=successor_instance_id,
            )
        )
    deleted = int(
        await asyncio.to_thread(
            release_band_effect, engine, instance_id, BAND_MESSAGE_QUEUE
        )
    )
    count = forwarded + deleted
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            note=f"forwarded_chat={forwarded} deleted_machine={deleted}",
            list_fn="message_queue.instance_id",
            release_fn="daemon/services/supersession_teardown.py::"
            "release_band_effect(message_queue)",
            storage="message_queue",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R14 — the instance's own queue rows (the band effects, per handle)
# ─────────────────────────────────────────────────────────────────────


async def _release_band_handle(
    instance_id: str, engine: Engine, key: str, storage: str
) -> list[ReleaseOutcome]:
    """R14 — ONE P-scoped band statement, own transaction (never the band)."""
    from daemon.services.supersession_teardown import release_band_effect

    count = int(
        await asyncio.to_thread(release_band_effect, engine, instance_id, key)
    )
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            note="P-scoped band statement (same SQL as the teardown band)",
            list_fn=f"{storage}.instance_id",
            release_fn="daemon/services/supersession_teardown.py::"
            f"release_band_effect({key})",
            storage=storage,
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R3 / R4 — the dependency bus
# ─────────────────────────────────────────────────────────────────────


async def _release_dependency_watchers_down(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R3 — cancel I's own PENDING watchers on its children (DOWN side).

    NON-best-effort (the terminate path's helper swallows; the
    supersession path must not). Prefers the module-level bus singleton
    (so its in-memory cache is purged too); a missing singleton falls
    back to a DB-authoritative local bus (the write is the same guarded
    CAS either way).
    """
    from daemon.repositories.dependency_bus.repository import (
        DependencyWatcherRepository,
    )
    from daemon.services.dependency_bus import DependencyBus, get_dependency_bus

    note = ""
    bus = get_dependency_bus()
    if bus is None:
        bus = DependencyBus(DependencyWatcherRepository(engine))
        note = "module bus singleton absent; DB-authoritative local bus used"
    count = int(await bus.cancel_for_target(instance_id))
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            note=note or "guarded PENDING -> CANCELLED",
            list_fn="daemon/repositories/dependency_bus/repository.py::"
            "fetch_pending_for_target",
            release_fn="daemon/services/dependency_bus.py::cancel_for_target",
            storage="dependency_watchers",
        )
    ]


async def _release_dependency_watchers_up(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R4 — SUPPRESSED. The UP side must NEVER fire under supersession.

    ``fire_for_terminated_target`` would (a) enqueue a FollowUp onto the
    waiting parent and (b) claim a mission-terminal event that did not
    happen (P's children keep running, D8) — §4.4(a). This releaser
    deliberately does nothing and records the decided non-release.
    """
    return [
        ReleaseOutcome(
            count=0,
            status=RECEIPT_SUPPRESSED,
            note=(
                "SUPPRESSED by design: the dependency-bus UP side must not "
                "fire under supersession (§4.4(a)) — no FollowUp, no lie"
            ),
            list_fn="daemon/services/dependency_bus.py::"
            "fire_for_terminated_target scan",
            release_fn="(suppressed — never called)",
            storage="dependency_watchers",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R1 / R12 / R9 — the things that would wake I from outside
# ─────────────────────────────────────────────────────────────────────


async def _release_job_watchers(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R1 — remove ALL job/mission watches (NON-best-effort).

    The terminate path swallows this call's exception (a DB failure
    leaves the watch LIVE); the supersession path propagates it — a
    failure is a ``failed`` receipt and the tombstone stays pending.
    """
    from daemon.repositories.job_queue.watcher_repository import (
        JobWatcherRepository,
    )

    count = int(
        await asyncio.to_thread(
            JobWatcherRepository(engine).remove_all_watches_for_instance,
            instance_id,
        )
    )
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            list_fn="daemon/repositories/job_queue/watcher_repository.py::"
            "get_watches_for_instance",
            release_fn="daemon/repositories/job_queue/watcher_repository.py::"
            "remove_all_watches_for_instance",
            storage="job_watchers",
        )
    ]


async def _release_stored_watches(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R12 — CAS every ARMED quarantine row for I to ``released``.

    Plus (outside this releaser) the GC re-arm guard in
    ``JobQueueService.reconcile_stored_watches``: a superseded watcher
    is never rehydrated into a fresh ``job_watchers`` row (Phase 5's
    R12 guard).
    """
    from daemon.repositories.job_queue.stored_watch_models import (
        STORED_WATCH_STATUS_RELEASED,
    )
    from daemon.repositories.job_queue.stored_watch_repository import (
        StoredWatchRepository,
    )

    repo = StoredWatchRepository(engine)
    rows = await asyncio.to_thread(repo.list_armed_for_watcher_instance, instance_id)
    released = 0
    for row in rows or []:
        won = await asyncio.to_thread(
            repo.transition_status,
            row.stored_watch_id,
            STORED_WATCH_STATUS_RELEASED,
        )
        if won:
            released += 1
    return [
        ReleaseOutcome(
            count=released,
            status=RECEIPT_RELEASED if released else RECEIPT_ALREADY_ABSENT,
            note=f"armed_rows={len(rows or [])}",
            list_fn="daemon/repositories/job_queue/stored_watch_repository.py::"
            "list_armed_for_watcher_instance",
            release_fn="daemon/repositories/job_queue/stored_watch_repository.py::"
            "transition_status(armed->released)",
            storage="stored_watches",
        )
    ]


async def _release_report_injections(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R9 — move OPEN (PENDING/DEFERRED) obligations to the FAILED terminal.

    A claim is NOT a release (the claim paths re-expose the row after a
    failed turn); this guarded one-way UPDATE stops the recovery sweep
    re-delivering into a fenced parent. The records stay recorded (D8).
    """
    from daemon.repositories.report_injection.repository import (
        ReportInjectionRepository,
    )

    count = int(
        await asyncio.to_thread(
            ReportInjectionRepository(engine).release_open_obligations_for_parent,
            instance_id,
        )
    )
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            list_fn="daemon/repositories/report_injection/repository.py::"
            "has_open_obligation_for_parent",
            release_fn="daemon/repositories/report_injection/repository.py::"
            "release_open_obligations_for_parent",
            storage="report_injections",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R7 / R16 — Ari-room presence (memberships + working tags)
# ─────────────────────────────────────────────────────────────────────


async def release_room_presence(instance_id: str, engine: Engine) -> dict[str, Any]:
    """R7/R16 — leave every ACTIVE room membership + clear working_tags.

    (i) The membership half uses the SERVICE-level leave
    (``RoomChatService.leave_room`` — the repo CAS + the content-free
    ``room_left`` broadcast) per ACTIVE membership; the OWNER row raises
    ``RoomLeaveOwnerError`` and is LEFT IN PLACE (D2: the owner retires
    only with the room) — recorded, not fatalled.
    (ii) The working-tags half clears the INSTANCE-global ``working_tags``
    metadata key (the tags live on the instance row, not in a room) —
    the element R16 names as OPEN until this lands.

    Idempotent: a second run lists no ACTIVE memberships and finds no
    tags key.
    """
    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )
    from daemon.repositories.room.membership import RoomLeaveOwnerError
    from daemon.repositories.room.repository import (
        MemberNotFoundError,
        RoomNotFoundError,
    )
    from daemon.repositories.room.service import RoomChatService

    service = RoomChatService(engine)
    memberships = await service.list_member_rooms(instance_id, active_only=True)
    left = 0
    owner_kept = 0
    gone = 0
    for payload in memberships or []:
        room_id = payload.get("room_id")
        if not room_id:
            continue
        try:
            await service.leave_room(room_id=room_id, instance_id=instance_id)
            left += 1
        except RoomLeaveOwnerError:
            # D2: the OWNER membership retires only WITH the room.
            owner_kept += 1
            logger.info(
                "supersession: room %s: instance %s is the OWNER — "
                "membership left in place (retires with the room, D2)",
                room_id[:8],
                instance_id[:8],
            )
        except (RoomNotFoundError, MemberNotFoundError):
            # The room/membership vanished between the list and the
            # leave — nothing left to release.
            gone += 1

    tags_cleared = False
    try:
        instance_repo = SQLModelInstanceRepository(engine)
        tags_cleared = bool(
            await asyncio.to_thread(
                instance_repo.delete_metadata_if_present,
                instance_id,
                WORKING_TAGS_METADATA_KEY,
            )
        )
    except Exception as exc:  # noqa: BLE001 — the receipt records it
        logger.warning(
            "supersession: working_tags clear failed for %s... (%s)",
            instance_id[:8],
            type(exc).__name__,
        )
        raise

    return {
        "left": left,
        "owner_kept": owner_kept,
        "gone": gone,
        "tags_cleared": tags_cleared,
    }


async def _release_chatroom_members(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    result = await release_room_presence(instance_id, engine)
    count = int(result["left"]) + (1 if result["tags_cleared"] else 0)
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            note=(
                f"left={result['left']} owner_kept={result['owner_kept']} "
                f"gone={result['gone']} tags_cleared={result['tags_cleared']}"
            ),
            list_fn="daemon/repositories/room/repository.py::list_member_rooms"
            " (active_only=True)",
            release_fn="daemon/repositories/room/service.py::"
            "RoomChatService.leave_room + instances.metadata[working_tags] clear",
            storage="chatroom_members + instances.metadata[working_tags]",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R11 — mission epochs + commissions (record-side neutralisation)
# ─────────────────────────────────────────────────────────────────────


async def _release_mission_records(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R11 — open → superseded epochs anchored on I (the existing fn)."""
    from daemon.repositories.mission_record.repository import (
        MissionRecordRepository,
    )

    count = int(
        await asyncio.to_thread(
            MissionRecordRepository(engine).supersede_open_epochs_for_anchor,
            instance_id,
        )
    )
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            list_fn="mission_records.anchor_instance_id",
            release_fn="daemon/repositories/mission_record/repository.py::"
            "supersede_open_epochs_for_anchor",
            storage="mission_records",
        )
    ]


async def _release_mission_commissions(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R11 sibling — outstanding commissions routed back to I → superseded.

    The WORKER side is untouched (D8): the commissioned work finishes
    and its record stays; only the open report routing into the fenced
    commissioner is neutralised (R9 is the injection-side sibling).
    """
    from daemon.repositories.mission_record.repository import (
        MissionRecordRepository,
    )

    count = int(
        await asyncio.to_thread(
            MissionRecordRepository(
                engine
            ).supersede_outstanding_commissions_for_commissioner,
            instance_id,
        )
    )
    return [
        ReleaseOutcome(
            count=count,
            status=RECEIPT_RELEASED if count else RECEIPT_ALREADY_ABSENT,
            list_fn="mission_commissions.commissioner_instance_id",
            release_fn="daemon/repositories/mission_record/repository.py::"
            "supersede_outstanding_commissions_for_commissioner",
            storage="mission_commissions",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R8 — the park tombstone: CLEAR-ONLY (never RELEASE)
# ─────────────────────────────────────────────────────────────────────


async def _release_park_tombstone(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R8 — CLEAR the question-pause tombstone; NEVER release it.

    A release (``release_question_paused_set`` →
    ``unpause_instance_after_question_pause``) ENQUEUES A WAKE — the
    very turn the fence forbids (§4.4(b), §9.4). This handle calls the
    wake-free ``clear_question_pause_marker`` only. Idempotent: an
    absent marker is a no-op (``already_absent``).
    """
    from types import SimpleNamespace

    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )
    from daemon.services.question_pause_set import (
        QUESTION_PAUSED_MARKER_METADATA_KEY,
        clear_question_pause_marker,
    )

    repo = SQLModelInstanceRepository(engine)
    marker = await asyncio.to_thread(
        repo.get_metadata_value,
        instance_id,
        QUESTION_PAUSED_MARKER_METADATA_KEY,
    )
    if marker is None:
        return [
            ReleaseOutcome(
                count=0,
                status=RECEIPT_ALREADY_ABSENT,
                list_fn="instances.metadata[question_paused]",
                release_fn="daemon/services/question_pause_set.py::"
                "clear_question_pause_marker",
                storage="instances.metadata[question_paused]",
            )
        ]

    # The service function reads ``manager._instance_repository``; a
    # minimal shim supplies it so the ONE wake-free clear path is reused
    # verbatim (no second implementation of the delete).
    shim = SimpleNamespace(_instance_repository=repo)
    cleared = bool(await clear_question_pause_marker(shim, instance_id))
    if cleared:
        return [
            ReleaseOutcome(
                count=1,
                status=RECEIPT_RELEASED,
                note="tombstone CLEARED (never released — a release enqueues a wake)",
                list_fn="instances.metadata[question_paused]",
                release_fn="daemon/services/question_pause_set.py::"
                "clear_question_pause_marker",
                storage="instances.metadata[question_paused]",
            )
        ]
    # The clear failed — non-best-effort: a ``failed`` receipt leaves the
    # tombstone pending for the reconcile (§4.5).
    return [
        ReleaseOutcome(
            count=0,
            status=RECEIPT_FAILED,
            note="clear_question_pause_marker returned False",
            list_fn="instances.metadata[question_paused]",
            release_fn="daemon/services/question_pause_set.py::"
            "clear_question_pause_marker",
            storage="instances.metadata[question_paused]",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# R10 — the binding (re-pointed at S5c; listed for receipt completeness)
# ─────────────────────────────────────────────────────────────────────


async def _release_instance_mappings(
    instance_id: str, engine: Engine
) -> list[ReleaseOutcome]:
    """R10 — NOT a release-phase step (§4.2 step 7).

    The routing row is RE-POINTED (CAS) in the act's S5c step, never
    deleted; on the reconcile path it is step 2b. Recorded
    ``already_absent`` (nothing left for the release phase) so the
    receipt is complete and the reason is visible.
    """
    return [
        ReleaseOutcome(
            count=0,
            status=RECEIPT_ALREADY_ABSENT,
            note=(
                "binding re-point is the S5c CAS step (reconcile: step 2b) "
                "— not a release-phase delete (§4.2 step 7); the row survives"
            ),
            list_fn="daemon/repositories/source/repository.py::get_instance_mapping",
            release_fn="daemon/repositories/source/repository.py::"
            "repoint_instance_mapping (S5c)",
            storage="instance_mappings",
        )
    ]


# ─────────────────────────────────────────────────────────────────────
# The dispatch — ONE handle at a time, in RELEASE_ORDER
# ─────────────────────────────────────────────────────────────────────


async def release_handle(
    handle: str,
    instance_id: str,
    engine: Engine,
    *,
    successor_instance_id: str | None = None,
) -> list[ReleaseOutcome]:
    """Run the releaser for ONE handle; return its receipt entries.

    A releasing exception PROPAGATES (the resolver records ``failed``
    and the tombstone stays pending, §4.5/§9.3). An unknown handle is a
    ``KeyError`` — a registry/dispatch drift must fail loudly.
    """
    if handle == "schedule_configs":
        return await _release_schedule_configs(instance_id, engine)
    if handle == "schedule_executions":
        return await _release_schedule_executions(instance_id, engine)
    if handle == "message_queue":
        return await _release_message_queue(
            instance_id, engine, successor_instance_id
        )
    if handle == "task":
        return await _release_band_handle(instance_id, engine, "task", "task")
    if handle == "job_queue_items":
        return await _release_band_handle(
            instance_id, engine, "job_queue_items", "job_queue_items"
        )
    if handle == "job_locks":
        return await _release_band_handle(
            instance_id, engine, "job_locks", "job_locks"
        )
    if handle == "instance_hierarchy":
        return await _release_band_handle(
            instance_id, engine, "instance_hierarchy", "instance_hierarchy"
        )
    if handle == "dependency_watchers_down":
        return await _release_dependency_watchers_down(instance_id, engine)
    if handle == "dependency_watchers_up":
        return await _release_dependency_watchers_up(instance_id, engine)
    if handle == "job_watchers":
        return await _release_job_watchers(instance_id, engine)
    if handle == "stored_watches":
        return await _release_stored_watches(instance_id, engine)
    if handle == "report_injections":
        return await _release_report_injections(instance_id, engine)
    if handle == "chatroom_members":
        return await _release_chatroom_members(instance_id, engine)
    if handle == "mission_records":
        return await _release_mission_records(instance_id, engine)
    if handle == "mission_commissions":
        return await _release_mission_commissions(instance_id, engine)
    if handle == "instance_metadata":
        return await _release_park_tombstone(instance_id, engine)
    if handle == "instance_mappings":
        return await _release_instance_mappings(instance_id, engine)
    raise KeyError(f"supersession_release: no releaser for handle {handle!r}")


def _utc_now_iso() -> str:
    """TEXT ISO-8601 UTC stamp (the house ``now_utc_iso`` shape)."""
    from daemon.services.timestamps import now_utc_iso

    return now_utc_iso()
