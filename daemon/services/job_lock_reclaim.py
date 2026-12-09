"""Holder-derived job-lock reclaim criterion — seam ``job-lock-reaper-act``.

WHY THIS MODULE EXISTS
-----------------------
The shipped ``job_locks`` reclaim criterion is TERMINALITY-ONLY.
``LockRepository.clear_stale_job_locks``
(``daemon/repositories/job_queue/lock_repository.py`` — the
``DELETE FROM job_locks WHERE job_id NOT IN (… active/queued …)``
statement) runs from the ALWAYS-ON legacy sweep
(``daemon/services/job_lock_sweep.py``, every
``job_lock_sweep_interval_seconds`` = 90 s). It joins ``job_queue_items``
ONLY: it never reads ``instances``, so a lock whose HOLDER is dead while
its JobItem still reads ``active`` is invisible to it and the queue's
slot stays occupied forever (``uq_job_locks_slot`` on
``(project_id, queue_id, lock_slot)``).

THE TIER (RULING K-1)
---------------------
This lane has NO registration in ``daemon/manager.py`` and NO
registration in ``daemon/services/maintenance.py``. It rides the
existing always-on legacy tick:
``job_lock_sweep.py::sweep_once`` →
``JobLockManager.cleanup_terminal_job_locks`` →
``LockRepository.clear_stale_job_locks``. Neither collision file is
touched by this lane, and no ``SERVICES_*_USE_ENGINE`` flag and no
boot-scoped ownership conjunct are introduced (critical note
``91cd80d3``).

THE ENABLEMENT SURFACE (RULING K-2) — CONFIG ONLY
-------------------------------------------------
The new leg's destructive mode is gated by ONE plain config knob:

* name: ``services.job_lock_sweep_holder_derived_reclaim_enabled``
* class/attribute: ``daemon/config.py::ServicesConfig.
  job_lock_sweep_holder_derived_reclaim_enabled`` (``bool``)
* default: ``False`` (⇒ REPORT-ONLY: enumerate + LOG, free NOTHING)
* where read: ``daemon/api.py`` (the job-lock sweep wiring), once, at
  BOOT
* env: ``SERVICES_JOB_LOCK_SWEEP_HOLDER_DERIVED_RECLAIM_ENABLED``
  (the ``SERVICES_JOB_LOCK_SWEEP_*`` convention)
* restart semantics: RESTART-SCOPED — the value is resolved ONCE at
  boot (exactly like ``services.job_lock_sweep_interval_seconds``), so a
  change applies at the next daemon restart, never mid-tick.

**THERE IS NO MANAGED-KEY SURFACE, AND THAT IS DELIBERATE.** A
``ManagedKeySpec`` for this lane would be a DEAD OVERRIDE: the engine
resolver never consults the settings service, so a registry entry alone
would look writable and be inert. A managed-key surface for this lane is
a SEPARATE lane that requires BOTH (a) the registry entry AND (b)
re-pointing the resolver at ``daemon/api.py:4271`` (the
``EngineSwitchResolver`` import) / ``daemon/api.py:4283`` (the
``EngineSwitchResolver(resolver=os.environ.get)`` construction — the engine's
kill-switch read point).

THE PRE-EXISTING TERMINALITY SWEEP IS UNTOUCHED (RULING K-3)
------------------------------------------------------------
``job_lock_sweep.py`` is ALWAYS-ON by PROJECT-OWNER HARD POLICY
(``daemon/services/job_lock_sweep.py:42-47`` and
``daemon/config.py:2801-2803``: "ALWAYS ON (no env flag) … a
kill-switch defaulting OFF that gates a fix is an unacceptable
deliverable"). This lane adds NO kill switch to it and changes NOTHING
about its DELETE. The eight existing pins
(``tests/job_queue/test_lock_repository.py::TestClearStaleJobLocks``)
must not regress.

This DISSOLVES the apparent conflict with the commission's report-only
requirement: the PRE-EXISTING terminality sweep stays always-on (the
project-owner policy is honoured) and ONLY the NEW holder-derived leg
ships report-only (the commission is honoured).

THE CRITERION — the (h) ZOMBIE-CLOSE LEG, PORTED
-----------------------------------------------
v1 of this lane carried a bespoke discriminator (instance-status
terminality + task-claim + descendants + a two-sample checkpoint
fingerprint). That discriminator is SUPERSEDED. This module PORTS the
Pattern-(h) zombie-close leg
(``daemon/services/job_recovery_service.py:5030`` — the
``_pattern_h_zombie_active_close`` method; decision chain
``:5056-5073``) — the house's
already-fail-closed liveness chokepoint.

The (h) leg's decision chain, mapped onto a LOCK:

  1. **Zombie predicate (SQL-side)** — (h) joins the JobItem to a
     backing ``task`` row (``task.work_id == job_id``) that carries an
     ORGANIC terminal verdict. For LEG 2 the port requires the same
     thing: the JobItem's backing task must be TERMINAL
     (completed/failed/cancelled). Without it the job's work is still
     IN FLIGHT and its lock must be kept.
  2. **Age bound** — NOT PORTED, and the divergence is deliberate: the
     (h) age bound protects a TERMINAL WRITE (finalizing a job whose
     task finished 2 seconds ago kills the mission). A LOCK reclaim
     releases a slot whose backing task is already TERMINAL — the work
     is done, the worker has exited; only the DB finalize is pending.
     The slot is genuinely free, so the (h) age bound would only delay
     a reclaim that is already safe. NAMED DIVERGENCE, not an
     oversight.
  3. **Bus gate** — PORTED VERBATIM: ``bus_pending == 0``; a bus that
     is UNAVAILABLE is a FAIL-SAFE SKIP ("never guess"), never a
     release.
  4. **Discounted E1 (mission-live)** — PORTED VERBATIM:
     ``evaluate_mission_live(discount_instance_id=<holder>,
     bus_pending_count=0)``. The discount is NOT OPTIONAL: without it
     the holder's OWN non-terminal status holds the tree forever (the
     zombie's own status is circular bookkeeping, not liveness) and the
     port frees NOTHING.
  5. **Write** — the transactional reclaim (below). (h) finalizes the
     JobItem and releases the lock in ONE transaction; this lane
     DELETEs the lock row ONLY (the crux — see below) and never writes
     ``job_queue_items.admission_state``.

Plus the (h) leg's INSTANCE-INFLIGHT probe (its candidate SQL's
``NOT EXISTS`` over the instance's non-terminal ``task`` rows): the
holder must own NO live task row. That probe is the "the holder has no
work in flight" proof and it is re-run INSIDE the reclaim transaction.

THE TRI-STATE (fail-closed, one verdict per holder)
---------------------------------------------------
``evaluate_mission_live`` returns a ``MissionLiveVerdict``. This module
maps it to a THREE-valued holder verdict, adopting the (h) leg's
polarity verbatim:

* ``live=True`` (including ``live=True, error=True`` — the guard's
  UNKNOWN HOLD) ⇒ **ALIVE** ⇒ the lock is HELD.
* ``live=False`` with ``error=True`` (the guard failed OPEN — it could
  not evaluate) or ``timed_out=True`` (the zombie backstop fired) ⇒
  **INDETERMINATE** ⇒ the lock is KEPT (never guess).
* ``live=False`` clean ⇒ **PROVEN DEAD** ⇒ the lock is a reclaim
  candidate.

``None`` MUST mean KEEP. Every indeterminate path carries a NAMED
refusal token.

**``Instance.status`` IS NEVER THE LIVENESS AUTHORITY.** The zombie's
own non-terminal status is circular bookkeeping, not liveness
(``daemon/services/mission_live_guard.py`` — the discount's rationale).
The holder's status is read ONLY as a CHANGE DETECTOR in the reclaim
transaction (a row that moved under us ⇒ INDETERMINATE ⇒ KEEP), never
as a verdict.

JOB LEGS
--------
LEG 1 (``terminal_job``) — the holder's JobItem is terminal
(``admission_state`` in ``{done, dead}``), or the JobItem row is GONE,
or it is soft-deleted — AND the holder is PROVEN DEAD.

LEG 2 (``dead_holder``) — the JobItem still reads ``queued``/``active``
(the WEDGE: the terminality sweep can never see it) — AND the holder is
PROVEN DEAD — AND the JobItem is not owned by a DIFFERENT instance.

THE INVARIANT: never free a lock whose holder is ALIVE — on EITHER leg.

THE CRUX — WHY THE RECLAIM IS DELETE-ONLY
-----------------------------------------
The PROD-shape PostgreSQL constraint triggers
(``daemon/manager.py:10354-10357``) are:

    DROP TRIGGER IF EXISTS trg_job_queue_items_active_lock_guard ON job_queue_items,
    DROP TRIGGER IF EXISTS trg_job_locks_active_guard ON job_locks,
    CREATE CONSTRAINT TRIGGER trg_job_queue_items_active_lock_guard AFTER INSERT OR UPDATE OF admission_state ON job_queue_items DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION job_queue_items_active_lock_guard(),
    CREATE CONSTRAINT TRIGGER trg_job_locks_active_guard AFTER INSERT OR UPDATE ON job_locks DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION job_locks_active_guard()

CASE 1 HOLDS: ``trg_job_queue_items_active_lock_guard`` is on
``job_queue_items`` and fires only on INSERT or UPDATE OF
``admission_state``; ``trg_job_locks_active_guard`` fires only on
INSERT OR UPDATE of ``job_locks`` — NEVER on DELETE. Deferral does not
help them: a deferred constraint trigger evaluates at COMMIT for the
events QUEUED during the transaction, and a DELETE on ``job_locks``
queues NEITHER. ⇒ **LEG 2 IS UNBLOCKED WITHOUT FINALIZING THE
JOBITEM.**

THE ONE CONDITION: the reclaim transaction must be DELETE-ONLY on
``job_locks`` and must NOT write ``job_queue_items.admission_state`` in
the same transaction. Mixing a JobItem finalize into the reclaim
transaction would queue the sibling trigger and require a lock row at
COMMIT. ⇒ **The reclaim DELETEs; it never UPDATEs.**

(Downstream note, NOT a reclaim property: a LATER re-arm
(``rearm_with_lock``) that UPDATEs ``admission_state`` to ``'active'``
must INSERT its ``job_locks`` row in the same transaction, or the
deferred trigger rejects it at COMMIT.)

THE §10 STATUS-FREE FRESHNESS GUARD
-----------------------------------
A holder that was REVIVED **BEFORE** the enumeration — its row already
reads a NON-TERMINAL status, its ``updated_at`` is already
POST-revival, it owns NO live task row and has NO live descendant — is
judged **PROVEN DEAD** by this criterion: the (h) discount removes the
holder's OWN status from the liveness walk (the zombie's own status is
circular bookkeeping, not liveness) and the in-transaction
``updated_at`` CHANGE DETECTOR is blind to a revival that happened
BEFORE the snapshot (the two values AGREE).

**THE GUARD CLOSES IT — STRUCTURALLY, NOT PROCEDURALLY.** A revival
bumps ``updated_at``, so a holder row touched INSIDE the guard's
EFFECTIVE BOUND is FRESH, and a fresh row's liveness CANNOT be
established ⇒ the candidate is REFUSED BY NAME
(``REFUSAL_HOLDER_ROW_FRESH``) instead of being reclaimed.

**THE EFFECTIVE BOUND IS DERIVED, NOT FIXED.** It is
``max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)`` —
the 120 s FLOOR plus the CONFIGURED sweep interval, resolved ONCE at
the evaluator's construction. The soundness claim ("a holder revived
between two ticks is ALWAYS caught by the next tick") therefore holds
for ANY configured interval: a larger interval moves the bound with it
instead of silently re-opening the hazard.

* IT IS **STATUS-FREE**: it reads a TIMESTAMP, never
  ``Instance.status``. That is the whole point — reading the status as
  a liveness authority would re-introduce the (h) circularity and
  would free NOTHING.
* IT IS **MONOTONE-SAFE**: it can only UNDER-reclaim (refuse a
  candidate the criterion would have freed), never over-reclaim.
* IT IS **ARMED-ONLY**: while the lane is report-only the guard is
  INERT and the candidate is still ENUMERATED — the report-only soak
  measures the false-positive rate through ``holder_status``. When the
  lane is armed the guard is ON and there is **no knob that disables
  or narrows it** (no config field, no env var, and no constructor
  parameter that can disable or narrow the guard; the one
  bound-affecting constructor parameter, ``sweep_interval_seconds``,
  can only WIDEN the bound — effective bound
  ``max(120, interval) >= 120``, so the 120 s floor always holds).
* IT IS A **RACE-WINDOW BOUND, NOT A RETENTION POLICY**: a holder
  revived OUTSIDE the bound and idle since is still PROVEN DEAD (that
  is the irreducible status-free limit — see the design doc §10).

FAIL-CLOSED CENSUS GATE
------------------------
``docs/guidelines/guideline-fail-closed-census-gate.md`` binds this
lane: a census that guards a destructive action may CLEAR only when it
actually read the population it clears against. Therefore:

* UNREADABLE / ABSENT / UNKNOWN holder state NEVER evaluates to
  "reclaim" — it REFUSES toward HOLD with a NAMED token, one per
  distinct failure mode;
* an unreadable POPULATION read degrades the whole run
  (``measurement == "degraded"``) and frees NOTHING;
* an EMPTY population is an ENUMERATION ERROR with its own token —
  never "nothing to do", never a silent pass;
* assertions are POSITIVE (the reclaim happened; the exact token),
  never exclusion-only.

FILE SIZE / STRUCTURE (why this module is this large)
----------------------------------------------------
The seam stays in ONE module on purpose — single criterion, one
vocabulary, one transaction boundary — so the three internal blocks
below are kept together rather than split across files:

* vocabulary constants — lines 273-461 (approx. 189 lines): the
  refusal vocabulary (REFUSAL_* / ENUMERATION_* / LEG_* / MODE_* /
  MEASUREMENT_* / HOLDER_ROW_* tokens) that the repository and the
  tests re-export and assert against by name;
* report / verdict dataclasses — lines 462-598 (approx. 137 lines):
  the frozen shapes (HolderSnapshot, _HolderRowFreshness, HolderLiveness,
  ReclaimCandidate, ReclaimRefusal, ReclaimHold, ReclaimReport,
  ReclaimOutcome) the criterion returns;
* JobLockReclaimEvaluator — lines 599-1655 (approx. 1057 lines):
  enumerate -> classify -> reclaim, including the in-transaction
  re-checks and the §10 status-free freshness guard.

Spans were measured at tip bf532b3d0; they drift as the file evolves.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Mapping, Sequence

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from daemon.repositories.job_queue.lock_repository import (
    REFUSAL_RECHECK_HOLDER_CHANGED,
    REFUSAL_RECHECK_HOLDER_LIVE_WORK,
    REFUSAL_RECHECK_HOLDER_MISSING,
    REFUSAL_RECHECK_TREE_ALIVE,
    LockRepository,
)
from daemon.repositories.job_queue.models import (
    AdmissionState,
    LockReclaimTarget,
)
from daemon.services.dependency_bus import get_dependency_bus
from daemon.services.job_lock_sweep import (
    DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS,
)
from daemon.services.mission_live_guard import evaluate_mission_live

logger = logging.getLogger(__name__)


# ── The criterion's vocabulary ─────────────────────────────────────────

#: The terminal admission states (the job is finished — LEG 1).
TERMINAL_ADMISSION_STATES: frozenset[str] = frozenset(
    {AdmissionState.DONE.value, AdmissionState.DEAD.value}
)

#: The live admission states (the job may still be executed — LEG 2).
LIVE_ADMISSION_STATES: frozenset[str] = frozenset(
    {AdmissionState.QUEUED.value, AdmissionState.ACTIVE.value}
)

#: LEG 1 — the holder's JobItem is terminal / gone / soft-deleted.
LEG_TERMINAL_JOB: str = "terminal_job"

#: LEG 2 — the job still reads live but its HOLDER is provably dead.
LEG_DEAD_HOLDER: str = "dead_holder"

#: The holder-liveness verdicts (a THREE-valued tri-state).
VERDICT_PROVEN_DEAD: str = "proven_dead"
VERDICT_ALIVE: str = "alive"
VERDICT_INDETERMINATE: str = "indeterminate"

#: The measurement tokens (the fail-closed census vocabulary — the
#: consumer reads the token FIRST).
MEASUREMENT_OK: str = "ok"
MEASUREMENT_DEGRADED: str = "degraded"

#: The run modes.
MODE_REPORT_ONLY: str = "report_only"
MODE_RECLAIM: str = "reclaim"

#: The HOLDER-ROW FRESHNESS GUARD's bound FLOOR (the §10 status-free
#: race guard — the structural closure of the "revived BEFORE the
#: enumeration" residual).
#:
#: THIS IS THE FLOOR, NOT THE EFFECTIVE BOUND. The effective bound is
#: ``max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)``,
#: resolved ONCE at the evaluator's construction (see
#: ``JobLockReclaimEvaluator.freshness_bound_seconds``). The floor is
#: 120 s because it MUST exceed the sweep's DEFAULT 90 s interval, so a
#: holder revived BETWEEN two sweep ticks is ALWAYS caught by the next
#: tick (the revival bumps ``updated_at``; the guard reads the stamp, so
#: the revived row is FRESH and is refused by name).
#:
#: THE FLOOR IS NEVER LOWERED: a FAST interval (< 120 s) leaves the
#: effective bound at 120 s, so the constructor parameter cannot
#: DISABLE the guard — it can only WIDEN it. A SLOW interval (> 120 s)
#: raises the bound to the interval, so the soundness claim keeps
#: holding instead of silently re-opening the §10 hazard.
#:
#: IT IS A RACE-WINDOW BOUND, NOT A RETENTION POLICY: it never reads
#: ``Instance.status`` (the zombie's own status is circular bookkeeping,
#: not liveness — see the module docstring), it can only UNDER-reclaim
#: (never over-reclaim), and it says nothing about a lock's age.
HOLDER_ROW_FRESHNESS_GUARD_SECONDS: int = 120

# ── The HOLD tokens (evaluated, legitimate "keep") ────────────────────

#: The mission-live guard held the tree (another member is live, or the
#: guard's UNKNOWN HOLD fired).
HOLDER_MISSION_LIVE: str = "holder_mission_live"

#: The holder owns a LIVE task row (the (h) instance-inflight probe
#: found one) — a turn is in flight on it.
HOLDER_HAS_LIVE_WORK: str = "holder_has_live_work"

# ── The refusal tokens (one per distinct failure mode) ────────────────
#
# Every token refuses toward HOLD. A token is a PROMISE about WHY the
# sweep could not clear the row — never a generic "skipped".

#: The lock row carries no ``instance_id`` — there is no holder to
#: probe. NULL is INDETERMINATE (the truthiness trap:
#: ``if not lock.instance_id`` would read a NULL holder as "reclaim").
REFUSAL_HOLDER_NOT_RECORDED: str = "holder_not_recorded"

#: The holder's row was touched INSIDE the freshness guard's bound (the
#: §10 status-free race guard). A REVIVAL bumps ``updated_at``, so a
#: FRESH holder row may be an ALIVE holder whose own non-terminal status
#: the (h) discount removed from the liveness walk — its liveness CANNOT
#: be established ⇒ REFUSE. STATUS-FREE: the guard reads a TIMESTAMP,
#: never ``Instance.status``.
REFUSAL_HOLDER_ROW_FRESH: str = "holder_row_fresh"

#: The holder's ``updated_at`` could not be read as a timestamp (NULL or
#: unparseable) — freshness CANNOT be established, so the row is NEVER
#: reclaimed (fail-closed: an unread stamp is not a stale stamp).
REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE: str = (
    "holder_row_timestamp_unreadable"
)

#: The holder's instance row does not exist. ABSENT is not DEAD.
REFUSAL_HOLDER_STATE_MISSING: str = "holder_state_missing"

#: The holder row read RAISED.
REFUSAL_HOLDER_STATE_UNREADABLE: str = "holder_state_unreadable"

#: The holder's in-flight-work probe RAISED — "no live task row" cannot
#: be asserted over blind data.
REFUSAL_INFLIGHT_PROBE_UNREADABLE: str = "inflight_probe_unreadable"

#: The mission-live guard could not evaluate the holder's tree (its
#: fail-open path: ``live=False, error=True``).
REFUSAL_HOLDER_LIVENESS_ERROR: str = "holder_liveness_error"

#: The mission-live guard's zombie backstop fired (``timed_out=True``)
#: — the mission LOOKED live, so the guard deferred to the at-least-once
#: guarantee. INDETERMINATE for us.
REFUSAL_HOLDER_LIVENESS_TIMED_OUT: str = "holder_liveness_timed_out"

#: The mission-live guard was not wired (no instance repository) — the
#: liveness could not be evaluated at all.
REFUSAL_HOLDER_LIVENESS_UNWIRED: str = "holder_liveness_unwired"

#: The JobItem population read RAISED.
REFUSAL_JOB_STATE_UNREADABLE: str = "job_state_unreadable"

#: The JobItem's ``admission_state`` is not one of the four known
#: values.
REFUSAL_JOB_STATE_UNKNOWN: str = "job_state_unknown"

#: The lock's ``(project_id, queue_id)`` does not match its JobItem's.
REFUSAL_LOCK_QUEUE_MISMATCH: str = "lock_queue_mismatch"

#: The JobItem is owned by a DIFFERENT instance than the lock's holder.
REFUSAL_JOB_OWNER_MISMATCH: str = "job_owner_mismatch"

#: The JobItem carries NO owner (``job_queue_items.instance_id`` is
#: NULL). ABSENT is not proof that the lock's holder owns the work, so
#: the owner gate refuses BY NAME instead of letting a NULL slip past
#: the mismatch comparison (a NULL owner can never equal a holder id,
#: so the mismatch branch never fires for it).
REFUSAL_JOB_OWNER_MISSING: str = "job_owner_missing"

#: The JobItem has no backing ``task`` row — the (h) zombie predicate's
#: JOIN found nothing, so the job's work state is ABSENT (not proof).
REFUSAL_BACKING_TASK_MISSING: str = "backing_task_missing"

#: The backing-task read RAISED — the (h) zombie predicate's JOIN could
#: not be evaluated at all. An unread predicate is not a satisfied one:
#: the candidate is REFUSED BY NAME instead of aborting the whole pass.
REFUSAL_BACKING_TASK_UNREADABLE: str = "backing_task_unreadable"

#: The JobItem's backing task is NOT terminal — the job's work is still
#: in flight, so its lock must be kept.
REFUSAL_BACKING_TASK_NOT_TERMINAL: str = "backing_task_not_terminal"

#: The dependency bus is UNAVAILABLE (the (h) bus gate's FAIL-SAFE).
REFUSAL_BUS_UNAVAILABLE: str = "bus_unavailable"

#: The dependency bus reports pending watchers for the backing task.
REFUSAL_BUS_PENDING: str = "bus_pending"

# ── The in-transaction reclaim's refusal tokens ───────────────────────
#
# EMITTED by the reclaim transaction itself
# (``daemon/repositories/job_queue/lock_repository.py`` — the transaction
# owns the guards) and re-exported here so the report vocabulary lives
# in ONE place. The repository → service direction is the correct
# layering (the service imports the repository, never the reverse):
#
#   REFUSAL_RECHECK_HOLDER_MISSING
#   REFUSAL_RECHECK_HOLDER_CHANGED
#   REFUSAL_RECHECK_HOLDER_LIVE_WORK
#   REFUSAL_RECHECK_TREE_ALIVE

# ── The enumeration-error tokens ──────────────────────────────────────

#: The lock POPULATION read failed — the whole run degrades.
ENUMERATION_ERROR_POPULATION_UNREADABLE: str = (
    "enumeration_error:lock_population_unreadable"
)

#: The lock population read SUCCEEDED and returned ZERO rows. An empty
#: candidate set is an ENUMERATION ERROR (guideline rule 4), never
#: "nothing to do" and never a silent pass.
ENUMERATION_ERROR_EMPTY_POPULATION: str = (
    "enumeration_error:empty_lock_population"
)

#: The JobItem population read failed — every candidate is unevaluable.
ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE: str = (
    "enumeration_error:job_population_unreadable"
)


# ── The report shapes ──────────────────────────────────────────────────


@dataclass(frozen=True)
class HolderSnapshot:
    """The holder's instance row as of the liveness evaluation.

    Used ONLY as a CHANGE DETECTOR by the reclaim transaction: a row
    that moved between the evaluation and the DELETE means the state we
    judged is not the state that holds the lock. The status is never
    read as the liveness authority.
    """

    instance_id: str
    status: str | None
    updated_at: str | None


@dataclass(frozen=True)
class _HolderRowFreshness:
    """The freshness guard's verdict — a NAMED refusal, or nothing.

    ``token`` is one of ``REFUSAL_HOLDER_ROW_FRESH`` /
    ``REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE``; ``detail`` explains
    why the holder row could not be proven stale.
    """

    token: str
    detail: str


@dataclass(frozen=True)
class HolderLiveness:
    """One holder's liveness verdict (the tri-state)."""

    verdict: str  # VERDICT_PROVEN_DEAD | VERDICT_ALIVE | VERDICT_INDETERMINATE
    token: str
    detail: str
    snapshot: HolderSnapshot | None = None


@dataclass(frozen=True)
class ReclaimCandidate:
    """One lock the criterion would reclaim."""

    lock_id: str
    project_id: str
    queue_id: str
    job_id: str
    instance_id: str | None
    lock_slot: int
    leg: str
    job_admission_state: str | None
    holder_status: str | None
    death_reason: str
    detail: str
    holder_updated_at: str | None = None

    def to_target(self) -> LockReclaimTarget:
        """The repository-facing reclaim target (holder id included)."""
        return LockReclaimTarget(
            lock_id=self.lock_id,
            project_id=self.project_id,
            queue_id=self.queue_id,
            job_id=self.job_id,
            lock_slot=self.lock_slot,
            holder_instance_id=self.instance_id,
            holder_updated_at_snapshot=self.holder_updated_at,
        )


@dataclass(frozen=True)
class ReclaimRefusal:
    """One lock the sweep could NOT evaluate — it HOLDS the lock."""

    lock_id: str
    project_id: str
    queue_id: str
    job_id: str
    instance_id: str | None
    token: str
    detail: str


@dataclass(frozen=True)
class ReclaimHold:
    """One lock the criterion evaluated and KEPT."""

    lock_id: str
    project_id: str
    queue_id: str
    job_id: str
    instance_id: str | None
    token: str
    detail: str


@dataclass
class ReclaimReport:
    """The enumeration result — the census receipt.

    ``measurement`` is the token a consumer reads FIRST: ``"ok"`` means
    the population was really read; ``"degraded"`` means it was not (or
    was EMPTY) and nothing may be cleared on the strength of it.
    """

    measurement: str = MEASUREMENT_OK
    mode: str = MODE_REPORT_ONLY
    population: int = 0
    set_a: list[ReclaimCandidate] = field(default_factory=list)
    set_b: list[ReclaimCandidate] = field(default_factory=list)
    refusals: list[ReclaimRefusal] = field(default_factory=list)
    holds: list[ReclaimHold] = field(default_factory=list)
    enumeration_errors: list[str] = field(default_factory=list)
    reclaimed: int = 0
    reclaimed_lock_ids: list[str] = field(default_factory=list)
    slots_verified: int = 0

    @property
    def candidates(self) -> list[ReclaimCandidate]:
        """SET A + SET B — the union the reclaim acts on."""
        return [*self.set_a, *self.set_b]

    @property
    def reclaimable(self) -> int:
        """How many locks the criterion would reclaim."""
        return len(self.set_a) + len(self.set_b)


@dataclass(frozen=True)
class ReclaimOutcome:
    """The transactional reclaim's result."""

    reclaimed: int
    reclaimed_lock_ids: tuple[str, ...]
    slots_verified: int


# ── The evaluator ──────────────────────────────────────────────────────


class JobLockReclaimEvaluator:
    """The holder-derived criterion: enumerate, then (gated) reclaim.

    Args:
        engine: The DB engine — the same one the lock repository uses.
        reclaim_enabled: The ARMING GATE. ``False`` (the default, and
            the shipped default) means REPORT-ONLY: the enumeration
            runs and NOTHING is freed.
        project_id: Optional scope — only locks of this project are
            evaluated.
        queue_id: Optional scope — only locks of this queue are
            evaluated. The scope is applied to the POPULATION READ, so
            the sweep can never touch another queue's population.
        instance_repository: Optional instance repository for the
            mission-live guard. ``None`` ⇒ one is built from the engine
            on first use.
        sweep_interval_seconds: The CONFIGURED job-lock sweep interval
            (seconds) — the same value the sweep service ticks on. It is
            the SECOND term of the freshness guard's EFFECTIVE BOUND
            (``max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, interval)``). It
            is resolved ONCE, here at construction, so the bound is
            STABLE within a run. ``None`` ⇒ the shipped default
            interval (``DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS``).
    """

    def __init__(
        self,
        engine: Engine,
        *,
        reclaim_enabled: bool = False,
        project_id: str | None = None,
        queue_id: str | None = None,
        instance_repository: Any | None = None,
        sweep_interval_seconds: int | None = None,
    ) -> None:
        self._engine = engine
        self._reclaim_enabled = bool(reclaim_enabled)
        self._project_id = project_id
        self._queue_id = queue_id
        self._instance_repository = instance_repository
        # The sweep interval is resolved ONCE, at construction — the
        # guard's bound must be STABLE within a run (a per-candidate
        # re-read would make the guard's behaviour depend on when the
        # candidate happened to be evaluated).
        self._sweep_interval_seconds = (
            DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS
            if sweep_interval_seconds is None
            else max(1, int(sweep_interval_seconds))
        )
        # The EFFECTIVE bound: the 120 s FLOOR, widened to the configured
        # sweep interval when the interval is larger. The floor is NEVER
        # lowered, so this parameter can only WIDEN the guard's window —
        # it can never disable it.
        self._freshness_bound_seconds = max(
            HOLDER_ROW_FRESHNESS_GUARD_SECONDS,
            self._sweep_interval_seconds,
        )

    @property
    def reclaim_enabled(self) -> bool:
        """The arming gate as resolved at construction (BOOT-scoped)."""
        return self._reclaim_enabled

    @property
    def sweep_interval_seconds(self) -> int:
        """The sweep interval the freshness bound was derived from."""
        return self._sweep_interval_seconds

    @property
    def freshness_bound_seconds(self) -> int:
        """The EFFECTIVE holder-row freshness bound (seconds).

        ``max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)``
        — the 120 s FLOOR, widened to the configured sweep interval when
        the interval is larger. The bound never drops below the floor,
        so the guard's protection cannot be configured away.
        """
        return self._freshness_bound_seconds

    @property
    def instance_repository(self) -> Any:
        """The instance repository the mission-live guard walks."""
        if self._instance_repository is None:
            from daemon.repositories.instance.repository import (
                SQLModelInstanceRepository,
            )

            self._instance_repository = SQLModelInstanceRepository(
                self._engine
            )
        return self._instance_repository

    # ── the population reads ──────────────────────────────────────────

    def _read_lock_population(self) -> list[dict[str, Any]]:
        """Read the lock population this lane is scoped to."""
        clauses: list[str] = []
        params: dict[str, Any] = {}
        if self._project_id is not None:
            clauses.append("project_id = :project_id")
            params["project_id"] = self._project_id
        if self._queue_id is not None:
            clauses.append("queue_id = :queue_id")
            params["queue_id"] = self._queue_id
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        stmt = text(
            "SELECT lock_id, project_id, queue_id, job_id, instance_id, "
            "lock_slot FROM job_locks"
            f"{where} ORDER BY lock_id"
        )
        with self._engine.begin() as conn:
            rows = conn.execute(stmt, params).mappings().all()
        return [dict(row) for row in rows]

    def _read_job_population(
        self, job_ids: Sequence[str]
    ) -> dict[str, dict[str, Any]]:
        """Read the JobItem rows for the lock population."""
        if not job_ids:
            return {}
        stmt = text(
            "SELECT job_id, admission_state, instance_id, project_id, "
            "queue_id, deleted_at FROM job_queue_items "
            "WHERE job_id IN :job_ids"
        ).bindparams(bindparam("job_ids", expanding=True))
        with self._engine.begin() as conn:
            rows = conn.execute(
                stmt, {"job_ids": list(job_ids)}
            ).mappings().all()
        return {str(row["job_id"]): dict(row) for row in rows}

    def _read_holder_snapshot(
        self, instance_id: str
    ) -> HolderSnapshot | None:
        """Read the holder's instance row (status + updated_at).

        Returns ``None`` when the row does not exist (ABSENT — which is
        NOT proof of death). RAISES when the read fails (the caller
        refuses toward HOLD).
        """
        stmt = text(
            "SELECT status, updated_at FROM instances "
            "WHERE instance_id = :instance_id"
        )
        with self._engine.begin() as conn:
            row = conn.execute(
                stmt, {"instance_id": instance_id}
            ).first()
        if row is None:
            return None
        return HolderSnapshot(
            instance_id=instance_id,
            status=None if row[0] is None else str(row[0]),
            updated_at=None if row[1] is None else str(row[1]),
        )

    def _read_backing_task(self, job_id: str) -> tuple[int, str] | None:
        """Read the JobItem's backing task row (the (h) zombie JOIN).

        Returns ``(task_id, status)`` or ``None`` when the JobItem has
        no backing task row (ABSENT — not proof).
        """
        stmt = text(
            "SELECT id, status FROM task WHERE work_id = :work_id"
        )
        with self._engine.begin() as conn:
            row = conn.execute(stmt, {"work_id": job_id}).first()
        if row is None:
            return None
        return (int(row[0]), str(row[1]))

    def _holder_has_live_work(self, instance_id: str) -> bool:
        """The (h) instance-inflight probe — does the holder own a LIVE
        task row?

        PORTED from the (h) candidate SQL's ``NOT EXISTS`` arm and from
        ``force_finalize_orphan``'s A2 in-transaction recheck: no
        PENDING/RUNNING/PAUSED/legacy-processing task on the holder.
        """
        from daemon.repositories.job_queue.repository import (
            _non_terminal_task_status_binds,
        )

        stmt = text(
            "SELECT 1 FROM task "
            "WHERE instance_id = :instance_id "
            "  AND status IN "
            "(:nt_pending, :nt_running, :nt_paused, :nt_processing) "
            "LIMIT 1"
        )
        with self._engine.begin() as conn:
            row = conn.execute(
                stmt,
                {
                    "instance_id": instance_id,
                    **_non_terminal_task_status_binds("nt"),
                },
            ).first()
        return row is not None

    # ── the liveness verdict ──────────────────────────────────────────

    async def _evaluate_holder(self, instance_id: str) -> HolderLiveness:
        """The ONE holder-liveness verdict both job legs consume.

        The tri-state, adopted from the (h) leg verbatim:

        * ALIVE ⇒ HOLD,
        * INDETERMINATE (error / timed_out / unreadable / absent) ⇒
          KEEP,
        * PROVEN DEAD ⇒ reclaim candidate.

        The holder's ``Instance.status`` is NOT consulted as the
        liveness authority — only the mission-live verdict and the
        (h) instance-inflight probe decide.
        """
        # ── the holder row (the change-detector snapshot) ──
        try:
            snapshot = await asyncio.to_thread(
                self._read_holder_snapshot, instance_id
            )
        except Exception as exc:  # noqa: BLE001 — fail-closed
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_HOLDER_STATE_UNREADABLE,
                detail=(
                    f"the holder row could not be read "
                    f"({type(exc).__name__}: {exc}) — INDETERMINATE, HOLD"
                ),
            )
        if snapshot is None:
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_HOLDER_STATE_MISSING,
                detail=(
                    f"holder instance {instance_id} has no row — ABSENT is "
                    "not DEAD (the row may live in another database)"
                ),
            )

        # ── the (h) instance-inflight probe ──
        try:
            has_live_work = await asyncio.to_thread(
                self._holder_has_live_work, instance_id
            )
        except Exception as exc:  # noqa: BLE001 — fail-closed
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_INFLIGHT_PROBE_UNREADABLE,
                detail=(
                    "the in-flight-work probe could not be read "
                    f"({type(exc).__name__}: {exc}) — 'no live task row' "
                    "cannot be asserted over blind data — HOLD"
                ),
            )
        if has_live_work:
            return HolderLiveness(
                verdict=VERDICT_ALIVE,
                token=HOLDER_HAS_LIVE_WORK,
                detail=(
                    "the holder owns a LIVE task row — a turn is in flight "
                    "on it"
                ),
                snapshot=snapshot,
            )

        # ── the (h) discounted E1 — the mission-live verdict ──
        try:
            instance_repository = self.instance_repository
        except Exception as exc:  # noqa: BLE001 — fail-closed
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_HOLDER_LIVENESS_UNWIRED,
                detail=(
                    "no instance repository is available for the "
                    "mission-live guard "
                    f"({type(exc).__name__}: {exc}) — INDETERMINATE, HOLD"
                ),
                snapshot=snapshot,
            )
        try:
            verdict = await evaluate_mission_live(
                instance_repository=instance_repository,
                instance_id=instance_id,
                discount_instance_id=instance_id,
                bus_pending_count=0,
            )
        except Exception as exc:  # noqa: BLE001 — fail-closed
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_HOLDER_LIVENESS_ERROR,
                detail=(
                    "the mission-live guard raised "
                    f"({type(exc).__name__}: {exc}) — INDETERMINATE, HOLD"
                ),
                snapshot=snapshot,
            )

        if verdict.live:
            # ``live=True`` covers the guard's UNKNOWN HOLD
            # (``live=True, error=True``): "liveness unknown" must
            # never mean "the tree is stale".
            return HolderLiveness(
                verdict=VERDICT_ALIVE,
                token=HOLDER_MISSION_LIVE,
                detail=(
                    "the discounted mission-live guard holds the tree — "
                    f"{verdict.reason}"
                ),
                snapshot=snapshot,
            )
        if verdict.error:
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_HOLDER_LIVENESS_ERROR,
                detail=(
                    "the discounted mission-live guard could not evaluate "
                    f"the holder's tree (error=True — {verdict.reason}) — "
                    "INDETERMINATE, HOLD"
                ),
                snapshot=snapshot,
            )
        if verdict.timed_out:
            return HolderLiveness(
                verdict=VERDICT_INDETERMINATE,
                token=REFUSAL_HOLDER_LIVENESS_TIMED_OUT,
                detail=(
                    "the mission-live guard's zombie backstop fired "
                    f"(timed_out=True — {verdict.reason}) — INDETERMINATE, "
                    "HOLD"
                ),
                snapshot=snapshot,
            )

        return HolderLiveness(
            verdict=VERDICT_PROVEN_DEAD,
            token=VERDICT_PROVEN_DEAD,
            detail=(
                "the discounted mission-live guard found no live leg "
                f"({verdict.reason}) and the holder owns no live task row "
                "— PROVEN DEAD"
            ),
            snapshot=snapshot,
        )

    async def _bus_pending_for_task(
        self, task_id: int | None
    ) -> tuple[int, bool]:
        """The (h) bus gate, ported VERBATIM.

        Returns ``(count, unavailable)``. The bus is keyed by
        ``source_task_id`` (a STRING on the wire — the (h) helper's
        coercion note: the column is VARCHAR, so an int would raise on
        PostgreSQL).

        UNAVAILABLE is a FAIL-SAFE SKIP ("never guess") — the caller
        refuses toward HOLD.
        """
        if task_id is None:
            return (0, True)
        try:
            bus = get_dependency_bus()
        except Exception:  # noqa: BLE001 — fail-safe
            return (0, True)
        if bus is None:
            return (0, True)
        try:
            pending = await bus.pending_watchers(str(task_id))
            return (len(pending), False)
        except Exception:  # noqa: BLE001 — fail-safe
            return (0, True)

    # ── the criterion ─────────────────────────────────────────────────

    async def evaluate(self) -> ReclaimReport:
        """Enumerate the population and classify every lock.

        Read-only: this NEVER writes.
        """
        report = ReclaimReport(
            mode=MODE_RECLAIM if self._reclaim_enabled else MODE_REPORT_ONLY
        )

        try:
            locks = await asyncio.to_thread(self._read_lock_population)
        except Exception as exc:  # noqa: BLE001 — the census failed
            return self._degrade(
                report,
                ENUMERATION_ERROR_POPULATION_UNREADABLE,
                exc,
                "lock population",
            )

        report.population = len(locks)
        if not locks:
            # An EMPTY candidate set is an ENUMERATION ERROR (guideline
            # rule 4): "nothing was checked" must never read as
            # "everything is clear".
            report.measurement = MEASUREMENT_DEGRADED
            report.enumeration_errors.append(
                ENUMERATION_ERROR_EMPTY_POPULATION
            )
            logger.info(
                "JobLockReclaim: lock population is EMPTY (0 rows read) — "
                "%s; an empty candidate set is never a clear census "
                "(measurement=degraded, nothing reclaimed)",
                ENUMERATION_ERROR_EMPTY_POPULATION,
            )
            return report

        job_ids = sorted({str(lock["job_id"]) for lock in locks})
        try:
            jobs = await asyncio.to_thread(
                self._read_job_population, job_ids
            )
        except Exception as exc:  # noqa: BLE001
            report = self._degrade(
                report,
                ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE,
                exc,
                "job population",
            )
            for lock in locks:
                report.refusals.append(
                    self._refusal(
                        lock,
                        REFUSAL_JOB_STATE_UNREADABLE,
                        f"job population unreadable: {type(exc).__name__}",
                    )
                )
            return report

        # ONE verdict per HOLDER per pass (the verdict is expensive —
        # a tree walk — and one holder may hold several locks).
        verdict_cache: dict[str, HolderLiveness] = {}

        for lock in locks:
            await self._classify_one(
                lock, jobs, verdict_cache, report
            )

        return report

    async def _classify_one(
        self,
        lock: Mapping[str, Any],
        jobs: Mapping[str, Mapping[str, Any]],
        verdict_cache: dict[str, HolderLiveness],
        report: ReclaimReport,
    ) -> None:
        """Classify ONE lock into SET A / SET B / refusal / hold."""
        job_id = str(lock["job_id"])
        instance_id = lock.get("instance_id")
        instance_id = None if instance_id is None else str(instance_id)

        if instance_id is None:
            # NULL holder ⇒ INDETERMINATE ⇒ KEEP. Never a truthiness
            # test (``if not lock.instance_id``).
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_HOLDER_NOT_RECORDED,
                    "the lock carries no instance_id — there is no holder "
                    "whose death could be proven",
                )
            )
            return

        job = jobs.get(job_id)
        admission_state: str | None = None
        job_is_terminal: bool
        job_detail: str

        if job is None:
            job_is_terminal = True
            job_detail = "JobItem row is GONE — the lock is an orphan"
        else:
            raw_state = job.get("admission_state")
            raw_state = getattr(raw_state, "value", raw_state)
            admission_state = (
                None if raw_state is None else str(raw_state).strip().lower()
            )
            job_queue_id = job.get("queue_id")
            job_project_id = job.get("project_id")
            if (
                job_queue_id is None
                or job_project_id is None
                or str(job_queue_id) != str(lock["queue_id"])
                or str(job_project_id) != str(lock["project_id"])
            ):
                report.refusals.append(
                    self._refusal(
                        lock,
                        REFUSAL_LOCK_QUEUE_MISMATCH,
                        f"lock is ({lock['project_id']}/{lock['queue_id']}) "
                        f"but its JobItem is ({job_project_id}/"
                        f"{job_queue_id}) — a misaligned row is not ours "
                        "to free",
                    )
                )
                return
            if job.get("deleted_at") is not None:
                job_is_terminal = True
                job_detail = "JobItem is soft-deleted (deleted_at set)"
            elif admission_state in TERMINAL_ADMISSION_STATES:
                job_is_terminal = True
                job_detail = f"JobItem admission_state={admission_state}"
            elif admission_state in LIVE_ADMISSION_STATES:
                job_is_terminal = False
                job_detail = f"JobItem admission_state={admission_state}"
            else:
                report.refusals.append(
                    self._refusal(
                        lock,
                        REFUSAL_JOB_STATE_UNKNOWN,
                        f"admission_state={admission_state!r} is not one of "
                        "the four known values — INDETERMINATE, HOLD",
                    )
                )
                return

        # ── the holder-liveness verdict (cached per holder) ──
        liveness = verdict_cache.get(instance_id)
        if liveness is None:
            liveness = await self._evaluate_holder(instance_id)
            verdict_cache[instance_id] = liveness

        if liveness.verdict == VERDICT_INDETERMINATE:
            report.refusals.append(
                self._refusal(
                    lock,
                    liveness.token,
                    liveness.detail,
                )
            )
            return
        if liveness.verdict == VERDICT_ALIVE:
            report.holds.append(
                ReclaimHold(
                    lock_id=str(lock["lock_id"]),
                    project_id=str(lock["project_id"]),
                    queue_id=str(lock["queue_id"]),
                    job_id=job_id,
                    instance_id=instance_id,
                    token=liveness.token,
                    detail=liveness.detail + " — HELD",
                )
            )
            return

        # ── the §10 STATUS-FREE FRESHNESS GUARD ──
        #
        # The structural closure of the "revived BEFORE the enumeration"
        # residual: a holder revived BEFORE the enumeration reads PROVEN
        # DEAD (the (h) discount removed its OWN non-terminal status from
        # the liveness walk) and the in-transaction CHANGE DETECTOR is
        # blind to it (the row moved BEFORE the snapshot, not inside the
        # window). The revival bumped ``updated_at``, so the holder row
        # is FRESH — and a FRESH row's liveness CANNOT be established.
        #
        # It is placed AFTER the ALIVE / INDETERMINATE early-returns
        # (those keep their own tokens) and BEFORE the LEG 1 / LEG 2
        # split, so it covers BOTH legs — the seam's invariant ("never
        # free a lock whose holder is ALIVE") is stated for both.
        #
        # ACTIVE ONLY WHEN THE LANE IS ARMED: while report-only the
        # candidate is still ENUMERATED (the soak measures the
        # false-positive rate through ``holder_status``), so the guard is
        # INERT there. There is NO knob that disables it.
        if self._reclaim_enabled:
            freshness = self._holder_row_freshness_refusal(
                liveness.snapshot
            )
            if freshness is not None:
                report.refusals.append(
                    self._refusal(
                        lock,
                        freshness.token,
                        freshness.detail,
                    )
                )
                return

        # ── the holder is PROVEN DEAD: which job leg? ──
        if job_is_terminal:
            report.set_a.append(
                ReclaimCandidate(
                    lock_id=str(lock["lock_id"]),
                    project_id=str(lock["project_id"]),
                    queue_id=str(lock["queue_id"]),
                    job_id=job_id,
                    instance_id=instance_id,
                    lock_slot=int(lock["lock_slot"] or 0),
                    leg=LEG_TERMINAL_JOB,
                    job_admission_state=admission_state,
                    holder_status=(
                        None
                        if liveness.snapshot is None
                        else liveness.snapshot.status
                    ),
                    holder_updated_at=(
                        None
                        if liveness.snapshot is None
                        else liveness.snapshot.updated_at
                    ),
                    death_reason=liveness.token,
                    detail=f"{job_detail}; {liveness.detail}",
                )
            )
            return

        # ── LEG 2 — the (h) zombie predicate's remaining legs ──
        try:
            backing = await asyncio.to_thread(self._read_backing_task, job_id)
        except Exception as exc:  # noqa: BLE001 — fail-closed
            # The (h) zombie predicate's JOIN could not be evaluated. An
            # UNREAD predicate is not a satisfied one: the candidate is
            # refused BY NAME instead of aborting the whole pass (the
            # named-refusal vocabulary this seam is built on).
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_BACKING_TASK_UNREADABLE,
                    f"the backing-task read raised "
                    f"({type(exc).__name__}: {exc}) — the (h) zombie "
                    "predicate's JOIN could not be evaluated — the lock "
                    "is KEPT",
                )
            )
            return
        if backing is None:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_BACKING_TASK_MISSING,
                    "the JobItem has no backing task row — the job's work "
                    "state is ABSENT, not proof that it is finished",
                )
            )
            return
        task_id, task_status = backing
        if task_status not in _TERMINAL_TASK_STATUSES:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_BACKING_TASK_NOT_TERMINAL,
                    f"the JobItem's backing task is {task_status!r} — the "
                    "job's work is still in flight, so its lock is kept",
                )
            )
            return

        bus_count, bus_unavailable = await self._bus_pending_for_task(task_id)
        if bus_unavailable:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_BUS_UNAVAILABLE,
                    "the dependency bus is unavailable for the backing "
                    "task — FAIL-SAFE, the lock is kept (never guess)",
                )
            )
            return
        if bus_count > 0:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_BUS_PENDING,
                    f"the dependency bus reports {bus_count} pending "
                    "watcher(s) for the backing task — the job is still in "
                    "play, so its lock is kept",
                )
            )
            return

        # The JobItem must not be owned by a DIFFERENT instance (that
        # instance may be live and running it).
        job_owner = job.get("instance_id") if job is not None else None
        if job_owner is None:
            # NULL owner ⇒ the work's owner is UNKNOWN. ABSENT is not
            # proof that the lock's holder owns it, and a NULL can never
            # equal the holder id — so the mismatch branch below never
            # fires for it. It is refused BY NAME.
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_JOB_OWNER_MISSING,
                    "the JobItem carries no owner instance_id — the work's "
                    "owner is UNKNOWN, and ABSENT is not proof that the "
                    "lock's holder owns it — the lock is KEPT",
                )
            )
            return
        if str(job_owner) != instance_id:
            report.refusals.append(
                self._refusal(
                    lock,
                    REFUSAL_JOB_OWNER_MISMATCH,
                    f"the JobItem is owned by instance {job_owner} while "
                    f"the lock's holder is {instance_id} — another "
                    "instance owns the work",
                )
            )
            return

        report.set_b.append(
            ReclaimCandidate(
                lock_id=str(lock["lock_id"]),
                project_id=str(lock["project_id"]),
                queue_id=str(lock["queue_id"]),
                job_id=job_id,
                instance_id=instance_id,
                lock_slot=int(lock["lock_slot"] or 0),
                leg=LEG_DEAD_HOLDER,
                job_admission_state=admission_state,
                holder_status=(
                    None
                    if liveness.snapshot is None
                    else liveness.snapshot.status
                ),
                holder_updated_at=(
                    None
                    if liveness.snapshot is None
                    else liveness.snapshot.updated_at
                ),
                death_reason=liveness.token,
                detail=(
                    f"{job_detail} (NOT terminal); {liveness.detail}; "
                    f"backing task {task_id} is {task_status}"
                ),
            )
        )

    @staticmethod
    def _refusal(
        lock: Mapping[str, Any], token: str, detail: str
    ) -> ReclaimRefusal:
        """Build one refusal row (the lock HOLDS)."""
        return ReclaimRefusal(
            lock_id=str(lock["lock_id"]),
            project_id=str(lock["project_id"]),
            queue_id=str(lock["queue_id"]),
            job_id=str(lock["job_id"]),
            instance_id=(
                None
                if lock.get("instance_id") is None
                else str(lock["instance_id"])
            ),
            token=token,
            detail=detail,
        )

    # ── the §10 status-free freshness guard ──────────────────────────

    @staticmethod
    def _parse_holder_stamp(raw: str | None) -> datetime | None:
        """Parse the holder row's ``updated_at`` stamp.

        The column is a STRING ISO-8601 stamp (``models.py``'s
        ``updated_at: str`` — every writer stamps
        ``datetime.now(timezone.utc).isoformat()``). ``Z`` is accepted;
        a NAIVE stamp is read as UTC (the house writers are tz-aware, so
        a naive stamp is a legacy row, not a different convention).

        Returns ``None`` when the stamp is ABSENT or UNPARSEABLE — the
        caller then refuses (an unread stamp is not a stale stamp).
        """
        if raw is None:
            return None
        text_value = str(raw).strip()
        if not text_value:
            return None
        if text_value.endswith(("Z", "z")):
            text_value = text_value[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text_value)
        except Exception:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)

    def _holder_row_freshness_refusal(
        self, snapshot: HolderSnapshot | None
    ) -> _HolderRowFreshness | None:
        """The §10 STATUS-FREE freshness guard — the named refusal, or
        ``None`` when the holder row is provably STALE.

        THE GUARD: a holder row whose ``updated_at`` is INSIDE the
        EFFECTIVE bound (``self._freshness_bound_seconds`` =
        ``max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)``)
        of now may be a holder that was REVIVED (a revival bumps
        ``updated_at``) — and the zombie's own non-terminal status is
        circular bookkeeping, not liveness, so the liveness walk cannot
        see it. Freshness that cannot be established ⇒ REFUSE.

        * a stamp OLDER than the bound ⇒ the row was not touched inside
          the race window ⇒ the candidate proceeds;
        * a stamp NEWER than now (clock skew / a future stamp) ⇒ the
          age is NEGATIVE ⇒ counted as FRESH ⇒ refuse (fail-closed);
        * a NULL or UNPARSEABLE stamp ⇒ freshness cannot be
          established ⇒ refuse.

        IT NEVER READS ``Instance.status`` — the status-free property
        is the whole point (the (h) discount exists because the
        zombie's own status is not liveness). And it can only
        UNDER-reclaim: it never frees a lock the criterion would have
        kept.
        """
        stamp = self._parse_holder_stamp(snapshot.updated_at)
        if stamp is None:
            return _HolderRowFreshness(
                token=REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE,
                detail=(
                    f"the holder row's updated_at "
                    f"({snapshot.updated_at!r}) is not a readable "
                    "timestamp — freshness cannot be established, and an "
                    "unread stamp is not a stale stamp — the lock is KEPT"
                ),
            )
        age_seconds = (datetime.now(UTC) - stamp).total_seconds()
        if age_seconds < self._freshness_bound_seconds:
            return _HolderRowFreshness(
                token=REFUSAL_HOLDER_ROW_FRESH,
                detail=(
                    f"the holder row was touched {age_seconds:.1f}s ago "
                    f"(updated_at={snapshot.updated_at!r}) — inside the "
                    f"{self._freshness_bound_seconds}s freshness "
                    "guard, so it may have been REVIVED (a revival bumps "
                    "updated_at) and its liveness cannot be established — "
                    "the lock is KEPT"
                ),
            )
        return None

    def _degrade(
        self,
        report: ReclaimReport,
        token: str,
        exc: BaseException,
        what: str,
    ) -> ReclaimReport:
        """Mark the whole run degraded and free nothing."""
        report.measurement = MEASUREMENT_DEGRADED
        report.enumeration_errors.append(f"{token}: {type(exc).__name__}")
        logger.error(
            "JobLockReclaim: %s UNREADABLE (%s: %s) — DEGRADED, nothing is "
            "reclaimed (an unread census is never a clear census)",
            what,
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        return report

    # ── the transactional reclaim ─────────────────────────────────────

    async def reclaim(self, report: ReclaimReport) -> ReclaimOutcome:
        """Reclaim the report's candidates — ONE transaction, idempotent.

        TWO PHASES:

        * **PHASE A (re-verify, immediately before the write)** — the
          holder's liveness is RE-EVALUATED per candidate (the
          mission-live verdict + the (h) instance-inflight probe). A
          candidate that is not PROVEN DEAD any more is DROPPED with a
          named token. This is the (h) leg's write-seam recheck,
          hoisted out of the transaction (the mission-live guard walks
          the tree over its OWN connections — running it inside the
          write transaction would open a second connection against a
          write-locked SQLite database).
        * **PHASE B (ONE transaction)** — ``LockRepository.reclaim_locks``
          owns the transaction. It re-runs the CHEAP same-connection
          guards (the (h) instance-inflight probe, the live-descendant
          probe and the holder-row CHANGE DETECTOR) and DELETEs the
          lock rows. The transaction is DELETE-ONLY on ``job_locks`` and
          NEVER writes ``job_queue_items.admission_state`` (the crux).

        Idempotent: a second pass reports ``reclaimed == 0``.
        """
        if not self._reclaim_enabled:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )
        if report.measurement != MEASUREMENT_OK:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )
        candidates = report.candidates
        if not candidates:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )

        # ── PHASE A — re-verify the holder's liveness ──
        verified: list[ReclaimCandidate] = []
        for candidate in candidates:
            if candidate.instance_id is None:
                continue
            liveness = await self._evaluate_holder(candidate.instance_id)
            if liveness.verdict != VERDICT_PROVEN_DEAD:
                report.refusals.append(
                    ReclaimRefusal(
                        lock_id=candidate.lock_id,
                        project_id=candidate.project_id,
                        queue_id=candidate.queue_id,
                        job_id=candidate.job_id,
                        instance_id=candidate.instance_id,
                        token=(
                            REFUSAL_RECHECK_HOLDER_LIVE_WORK
                            if liveness.verdict == VERDICT_ALIVE
                            else liveness.token
                        ),
                        detail=(
                            "the holder is no longer PROVEN DEAD at the "
                            f"write seam ({liveness.token}: "
                            f"{liveness.detail}) — the lock is KEPT"
                        ),
                    )
                )
                continue
            # NOTE: the candidate's ``holder_updated_at`` snapshot is
            # NOT refreshed here — it stays the ENUMERATION-time value,
            # so the reclaim transaction's change detector can see a
            # holder that moved between the enumeration and the DELETE
            # (e.g. a REVIVAL, which bumps ``updated_at``).
            verified.append(candidate)

        if not verified:
            return ReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )

        outcome = await asyncio.to_thread(
            LockRepository(self._engine).reclaim_locks,
            [candidate.to_target() for candidate in verified],
        )
        report.reclaimed = outcome.reclaimed
        report.reclaimed_lock_ids = list(outcome.reclaimed_lock_ids)
        report.slots_verified = outcome.slots_verified
        for skip in outcome.skipped:
            report.refusals.append(
                ReclaimRefusal(
                    lock_id=skip.lock_id,
                    project_id=skip.project_id,
                    queue_id=skip.queue_id,
                    job_id=skip.job_id,
                    instance_id=skip.holder_instance_id,
                    token=skip.token,
                    detail=(
                        f"[in-transaction re-check] {skip.detail}"
                    ),
                )
            )
        return ReclaimOutcome(
            reclaimed=outcome.reclaimed,
            reclaimed_lock_ids=outcome.reclaimed_lock_ids,
            slots_verified=outcome.slots_verified,
        )

    async def run_once(self) -> ReclaimReport:
        """Enumerate, then reclaim if (and only if) the gate is armed."""
        report = await self.evaluate()
        if not self._reclaim_enabled:
            logger.info(
                "JobLockReclaim: REPORT-ONLY — population=%d set_a=%d "
                "set_b=%d held=%d refused=%d (nothing reclaimed)",
                report.population,
                len(report.set_a),
                len(report.set_b),
                len(report.holds),
                len(report.refusals),
            )
            return report
        if report.measurement != MEASUREMENT_OK:
            logger.error(
                "JobLockReclaim: measurement=%s — NOTHING is reclaimed on a "
                "degraded census",
                report.measurement,
            )
            return report
        outcome = await self.reclaim(report)
        logger.info(
            "JobLockReclaim: reclaimed %d lock(s) in ONE transaction "
            "(slots verified inside the transaction: %d)",
            outcome.reclaimed,
            outcome.slots_verified,
        )
        return report


#: The ORGANIC terminal task verdicts (the (h) zombie predicate's
#: terminal IN-filter). Spelled once, here.
_TERMINAL_TASK_STATUSES: frozenset[str] = frozenset(
    {"completed", "failed", "cancelled"}
)


__all__ = [
    "ENUMERATION_ERROR_EMPTY_POPULATION",
    "ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE",
    "ENUMERATION_ERROR_POPULATION_UNREADABLE",
    "HOLDER_HAS_LIVE_WORK",
    "HOLDER_MISSION_LIVE",
    "HOLDER_ROW_FRESHNESS_GUARD_SECONDS",
    "LEG_DEAD_HOLDER",
    "LEG_TERMINAL_JOB",
    "LIVE_ADMISSION_STATES",
    "MEASUREMENT_DEGRADED",
    "MEASUREMENT_OK",
    "MODE_RECLAIM",
    "MODE_REPORT_ONLY",
    "REFUSAL_BACKING_TASK_MISSING",
    "REFUSAL_BACKING_TASK_NOT_TERMINAL",
    "REFUSAL_BACKING_TASK_UNREADABLE",
    "REFUSAL_BUS_PENDING",
    "REFUSAL_BUS_UNAVAILABLE",
    "REFUSAL_HOLDER_LIVENESS_ERROR",
    "REFUSAL_HOLDER_LIVENESS_TIMED_OUT",
    "REFUSAL_HOLDER_LIVENESS_UNWIRED",
    "REFUSAL_HOLDER_NOT_RECORDED",
    "REFUSAL_HOLDER_ROW_FRESH",
    "REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE",
    "REFUSAL_HOLDER_STATE_MISSING",
    "REFUSAL_HOLDER_STATE_UNREADABLE",
    "REFUSAL_INFLIGHT_PROBE_UNREADABLE",
    "REFUSAL_JOB_OWNER_MISMATCH",
    "REFUSAL_JOB_OWNER_MISSING",
    "REFUSAL_JOB_STATE_UNREADABLE",
    "REFUSAL_JOB_STATE_UNKNOWN",
    "REFUSAL_LOCK_QUEUE_MISMATCH",
    "REFUSAL_RECHECK_HOLDER_CHANGED",
    "REFUSAL_RECHECK_HOLDER_MISSING",
    "REFUSAL_RECHECK_HOLDER_LIVE_WORK",
    "REFUSAL_RECHECK_TREE_ALIVE",
    "TERMINAL_ADMISSION_STATES",
    "VERDICT_ALIVE",
    "VERDICT_INDETERMINATE",
    "VERDICT_PROVEN_DEAD",
    "HolderLiveness",
    "HolderSnapshot",
    "JobLockReclaimEvaluator",
    "ReclaimCandidate",
    "ReclaimHold",
    "ReclaimOutcome",
    "ReclaimRefusal",
    "ReclaimReport",
]
