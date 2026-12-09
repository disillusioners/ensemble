"""The holder-derived reclaim criterion — the FAIL-CLOSED REFUSAL
VOCABULARY. Seam ``job-lock-reaper-act``.

SPLIT (2026-12-09, F6a): this suite is the second half of
``tests/unit/job_queue/test_joblock_holder_derived_reclaim.py``. That
file grew to 37 nodes / 108.48 s standalone against the house's 120 s
per-file cap — a 10 % margin that becomes a flake the moment the file
gains a node. The split follows the seam's own vocabulary: the CORE
file keeps the criterion's LEGS, its transaction, its idempotency, its
report-only mode and the in-transaction re-checks; THIS file owns the
ONE-NAMED-TOKEN-PER-FAILURE-MODE vocabulary — every way the criterion
can REFUSE toward HOLD, plus the census-error tokens.

**THE SHARED HELPERS STAY IN THE CORE FILE** (``_seed_instance``,
``_seed_job``, ``_seed_task``, ``_seed_lock``, ``_evaluator``,
``_lock_ids``, ``_refusal_tokens``, …). They are imported here by bare
module name — the same shape the sibling
``tests/unit/job_queue/test_joblock_reaper_gate_behaviours.py`` uses
(one source of truth for the fixtures; the project pytest config uses
the default prepend import mode and the owning pack invokes plain
``pytest``).

THE VOCABULARY THIS FILE PINS (one named token per failure mode —
the guideline's rule: assert the refusal POSITIVELY, by its exact
token, never as a bare "nothing happened"):

* the holder-side refusals — ``holder_state_missing``,
  ``holder_not_recorded``, ``holder_state_unreadable``,
  ``inflight_probe_unreadable``, ``holder_liveness_error``,
  ``holder_liveness_timed_out``, ``holder_liveness_unwired``;
* the job-side refusals — ``backing_task_missing``,
  ``backing_task_not_terminal``, ``backing_task_unreadable``,
  ``job_owner_missing``, ``job_owner_mismatch``, ``job_state_unknown``,
  ``lock_queue_mismatch``;
* the bus refusals — ``bus_pending``, ``bus_unavailable``;
* the census-error tokens — ``enumeration_error:empty_lock_population``,
  ``enumeration_error:lock_population_unreadable``,
  ``enumeration_error:job_population_unreadable``.

Harness: file-backed SQLite under ``tmp_path`` (the same engine factory
shape the sibling suites use) — the liveness verdict is NEVER
monkeypatched except where a node pins the guard's own failure arm.
No production file is written; no live DB is touched.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool
from sqlmodel import SQLModel

# Register every model on ``SQLModel.metadata`` BEFORE ``create_all``.
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.instance.models import InstanceStatus
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.task.models import TaskStatus
from daemon.services import job_lock_reclaim
from daemon.services.job_lock_reclaim import (
    ENUMERATION_ERROR_EMPTY_POPULATION,
    ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE,
    ENUMERATION_ERROR_POPULATION_UNREADABLE,
    MEASUREMENT_DEGRADED,
    REFUSAL_BACKING_TASK_MISSING,
    REFUSAL_BACKING_TASK_NOT_TERMINAL,
    REFUSAL_BACKING_TASK_UNREADABLE,
    REFUSAL_BUS_PENDING,
    REFUSAL_BUS_UNAVAILABLE,
    REFUSAL_HOLDER_LIVENESS_ERROR,
    REFUSAL_HOLDER_LIVENESS_TIMED_OUT,
    REFUSAL_HOLDER_LIVENESS_UNWIRED,
    REFUSAL_HOLDER_NOT_RECORDED,
    REFUSAL_HOLDER_STATE_MISSING,
    REFUSAL_HOLDER_STATE_UNREADABLE,
    REFUSAL_INFLIGHT_PROBE_UNREADABLE,
    REFUSAL_JOB_OWNER_MISMATCH,
    REFUSAL_JOB_OWNER_MISSING,
    REFUSAL_JOB_STATE_UNKNOWN,
    REFUSAL_JOB_STATE_UNREADABLE,
    REFUSAL_LOCK_QUEUE_MISMATCH,
    JobLockReclaimEvaluator,
)
from daemon.services.mission_live_guard import MissionLiveVerdict

# The core file's fixtures/helpers — ONE source of truth (the same
# import shape the sibling ``test_joblock_reaper_gate_behaviours.py``
# uses).
from test_joblock_holder_derived_reclaim import (  # noqa: E402
    _dead_holder_leg1,
    _dead_holder_leg2,
    _evaluator,
    _lock_ids,
    _refusal_tokens,
    _seed_instance,
    _seed_job,
    _seed_lock,
    _seed_task,
)


# ─────────────────────────────────────────────────────────────────────
# Fixtures (the SAME factory shape the core file uses)
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path: Path) -> Iterator:
    """File-backed SQLite engine (mirrors the sibling job-lock suites)."""
    db_path = tmp_path / f"db_{uuid.uuid4().hex[:8]}.sqlite"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=QueuePool,
        pool_size=4,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()
        if db_path.exists():
            db_path.unlink()


@pytest.fixture
def bus(monkeypatch):
    """The (h) bus gate — a QUIET bus (0 pending watchers)."""

    class _QuietBus:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def pending_watchers(self, source_task_id: str):
            self.calls.append(source_task_id)
            return []

    quiet = _QuietBus()
    monkeypatch.setattr(
        job_lock_reclaim, "get_dependency_bus", lambda: quiet
    )
    return quiet
# ─────────────────────────────────────────────────────────────────────
# 1 — the HOLDER-side refusals (an absent / unrecorded holder)
# ─────────────────────────────────────────────────────────────────────


async def test_missing_holder_row_is_refused_not_reclaimed(engine, bus):
    """A holder whose row is ABSENT is INDETERMINATE — the lock is KEPT.

    ABSENT is not DEAD: the row may live in another database. The
    refusal is asserted POSITIVELY with the named token.
    """
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.DONE.value,
        instance_id=holder,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM instances WHERE instance_id = :iid"),
            {"iid": holder},
        )

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_HOLDER_STATE_MISSING in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_null_holder_id_is_refused_not_reclaimed(engine, bus):
    """A lock with NO holder id is INDETERMINATE — never a reclaim.

    The truthiness trap: ``if not lock.instance_id`` would read a NULL
    holder as "reclaim". The lane reads ``is None`` and refuses.
    """
    job_id = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=None
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=None)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_HOLDER_NOT_RECORDED in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 2 — the BACKING-TASK refusals (the (h) zombie predicate's JOIN)
# ─────────────────────────────────────────────────────────────────────


async def test_leg2_wedge_with_a_live_backing_task_is_kept(engine, bus):
    """LEG 2's negative: the backing task is NOT terminal ⇒ the lock is KEPT.

    The job's work is still in flight, so its lock must not be freed.
    The refusal is asserted POSITIVELY with the named token.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
    )
    _seed_task(
        engine,
        job_id=job_id,
        instance_id=holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_b == []
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_leg2_wedge_without_a_backing_task_is_kept(engine, bus):
    """LEG 2's negative: no backing task ⇒ ABSENT is not proof ⇒ KEPT."""
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_b == []
    assert REFUSAL_BACKING_TASK_MISSING in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 3 — the BUS refusals (the (h) bus gate's fail-safe skip)
# ─────────────────────────────────────────────────────────────────────


async def test_leg2_wedge_with_a_pending_bus_watcher_is_kept(engine, monkeypatch):
    """LEG 2's negative: a pending dependency-bus watcher ⇒ KEPT.

    The (h) bus gate, ported verbatim: ``bus_pending > 0`` ⇒ the job is
    still in play. The refusal is asserted POSITIVELY.
    """

    class _BusyBus:
        async def pending_watchers(self, source_task_id: str):
            return [object()]

    monkeypatch.setattr(
        job_lock_reclaim, "get_dependency_bus", lambda: _BusyBus()
    )

    holder, job_id, lock_id = _dead_holder_leg2(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_b == []
    assert REFUSAL_BUS_PENDING in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_leg2_wedge_with_an_unavailable_bus_is_kept(engine, monkeypatch):
    """LEG 2's negative: an UNAVAILABLE bus ⇒ FAIL-SAFE SKIP ⇒ KEPT."""

    def _no_bus():
        return None

    monkeypatch.setattr(job_lock_reclaim, "get_dependency_bus", _no_bus)

    holder, job_id, lock_id = _dead_holder_leg2(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_b == []
    assert REFUSAL_BUS_UNAVAILABLE in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 4 — the OWNER refusals (a NULL owner and a DIFFERENT owner)
# ─────────────────────────────────────────────────────────────────────


async def test_leg2_wedge_owned_by_another_instance_is_kept(engine, bus):
    """LEG 2's negative: the JobItem is owned by ANOTHER instance ⇒ KEPT."""
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    other = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=other,
    )
    _seed_task(
        engine,
        job_id=job_id,
        instance_id=holder,
        status=TaskStatus.COMPLETED.value,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_b == []
    assert REFUSAL_JOB_OWNER_MISMATCH in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 9 — the fail-closed census gate
# ─────────────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────────────
# 5 — the CENSUS-ERROR tokens (an unread or empty census)
# ─────────────────────────────────────────────────────────────────────


async def test_empty_population_is_an_enumeration_error(engine, bus):
    """An EMPTY lock population is an ENUMERATION ERROR, not a pass."""
    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.population == 0
    assert report.measurement == MEASUREMENT_DEGRADED
    assert ENUMERATION_ERROR_EMPTY_POPULATION in report.enumeration_errors
    assert report.reclaimed == 0


async def test_unreadable_population_degrades_the_run(engine, bus, monkeypatch):
    """An unreadable population degrades the run and frees NOTHING."""
    _holder, _job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)

    def _boom():
        raise RuntimeError("population read failed")

    monkeypatch.setattr(evaluator, "_read_lock_population", _boom)

    report = await evaluator.run_once()

    assert report.measurement == MEASUREMENT_DEGRADED
    assert any(
        ENUMERATION_ERROR_POPULATION_UNREADABLE in err
        for err in report.enumeration_errors
    )
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 10 — the LEG-2 backing-task gate (POSITIVE token)
# ─────────────────────────────────────────────────────────────────────
#
# The live-backing-task case previously had NO positive assertion: the
# existing test owned the live task by the HOLDER, so the (h) instance-
# inflight probe fired FIRST and the row was routed to the holder-ALIVE
# short-circuit (a HOLD, not the LEG-2 refusal). The token
# ``REFUSAL_BACKING_TASK_NOT_TERMINAL`` was therefore reachable but never
# asserted — an exclusion-only assertion, which the fail-closed guideline
# §4 rule 3 forbids.
#
# The fixtures below put the LIVE backing task OUT of the holder's reach,
# so the holder is PROVEN DEAD and the LEG-2 gate is genuinely reached.


def _dead_holder_leg2_foreign_live_backing_task(engine):
    """LEG 2 shape: the LIVE backing task is owned by ANOTHER instance.

    The holder is PROVEN DEAD (its own status is discounted by the (h)
    rule and it owns NO live task row), and the LIVE backing task — the
    one whose ``work_id`` is the JobItem's id — belongs to a DIFFERENT
    instance, so it is invisible to the holder's inflight probe. The
    LEG-2 backing-task gate is therefore genuinely reached.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    other = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
    )
    _seed_task(
        engine,
        job_id=job_id,
        instance_id=other,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    return holder, other, job_id, lock_id


# ─────────────────────────────────────────────────────────────────────
# 6 — the LEG-2 backing-task gate (POSITIVE token)
# ─────────────────────────────────────────────────────────────────────


async def test_leg2_backing_task_not_terminal_is_refused_with_the_named_token(
    engine, bus
):
    """LEG 2's negative: the backing task is NOT terminal ⇒ the exact token.

    The holder is PROVEN DEAD and the live backing task belongs to
    ANOTHER instance, so the LEG-2 gate (not the holder-ALIVE
    short-circuit) decides the row. The refusal is asserted POSITIVELY
    with the exact named token — never as a bare "nothing happened".
    """
    holder, other, job_id, lock_id = _dead_holder_leg2_foreign_live_backing_task(
        engine
    )

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert report.set_b == []
    assert REFUSAL_BACKING_TASK_NOT_TERMINAL in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_leg2_unowned_live_backing_task_is_refused_with_the_named_token(
    engine, bus
):
    """LEG 2's negative, UNOWNED variant: the same exact named token.

    ``task.instance_id`` is NOT NULL in this schema, so a literally-NULL
    owner cannot be seeded; an EMPTY owner id is the equivalent shape — the
    task is attributable to no instance, hence invisible to the holder's
    inflight probe. The holder is PROVEN DEAD and the LEG-2 gate decides
    the row; the refusal carries the exact named token.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
    )
    _seed_task(
        engine,
        job_id=job_id,
        instance_id="",
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert report.set_b == []
    assert REFUSAL_BACKING_TASK_NOT_TERMINAL in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 12 — the reachable refusal tokens (POSITIVE assertions)
# ─────────────────────────────────────────────────────────────────────
#
# Every token below is REACHABLE but had NO positive assertion anywhere
# in the suite. Per the fail-closed guideline §4 rule 3 the assertion is
# the EXACT token — never merely ``reclaimed == 0``.


# ─────────────────────────────────────────────────────────────────────
# 7 — the reachable refusal tokens (POSITIVE assertions)
# ─────────────────────────────────────────────────────────────────────


async def test_unreadable_holder_row_is_refused_with_the_named_token(
    engine, bus, monkeypatch
):
    """A holder row that CANNOT be read ⇒ the exact named token.

    The read RAISED, so the holder's state is UNKNOWN. "Unknown" must
    never read as "dead" (guideline rule 1) — the row is KEPT.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)

    def _boom(instance_id: str):
        raise RuntimeError("holder row read failed")

    monkeypatch.setattr(evaluator, "_read_holder_snapshot", _boom)

    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_HOLDER_STATE_UNREADABLE in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_unreadable_inflight_probe_is_refused_with_the_named_token(
    engine, bus, monkeypatch
):
    """An in-flight-work probe that CANNOT be read ⇒ the exact named token.

    "no live task row" cannot be asserted over blind data — the probe
    raised, so the holder's liveness is INDETERMINATE and the row is KEPT.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)

    def _boom(instance_id: str):
        raise RuntimeError("inflight probe read failed")

    monkeypatch.setattr(evaluator, "_holder_has_live_work", _boom)

    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_INFLIGHT_PROBE_UNREADABLE in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_liveness_guard_error_is_refused_with_the_named_token(
    engine, bus, monkeypatch
):
    """The mission-live guard's fail-open (error=True) ⇒ the exact token.

    The guard could not evaluate the holder's tree (``live=False,
    error=True``) — liveness is UNKNOWN, so the lock is KEPT.
    """

    async def _failed(**kwargs):
        return MissionLiveVerdict(
            live=False,
            reason="the tree walk failed (simulated)",
            error=True,
        )

    monkeypatch.setattr(job_lock_reclaim, "evaluate_mission_live", _failed)

    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_HOLDER_LIVENESS_ERROR in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_liveness_guard_timeout_is_refused_with_the_named_token(
    engine, bus, monkeypatch
):
    """The mission-live guard's zombie backstop ⇒ the exact named token.

    ``timed_out=True`` means the mission LOOKED live, so the guard deferred
    to the at-least-once guarantee. For this criterion that is
    INDETERMINATE — the lock is KEPT, not reclaimed.
    """

    async def _timed_out(**kwargs):
        return MissionLiveVerdict(
            live=False,
            reason="the zombie backstop fired (simulated)",
            timed_out=True,
        )

    monkeypatch.setattr(job_lock_reclaim, "evaluate_mission_live", _timed_out)

    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_HOLDER_LIVENESS_TIMED_OUT in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_unwired_liveness_guard_is_refused_with_the_named_token(
    engine, bus, monkeypatch
):
    """No instance repository ⇒ the exact named token.

    The evaluator could not build an instance repository for the
    mission-live guard, so the holder's liveness was never evaluated at
    all — INDETERMINATE, the lock is KEPT.
    """
    import daemon.repositories.instance.repository as instance_repo_module

    def _boom(*args, **kwargs):
        raise RuntimeError("no instance repository available")

    monkeypatch.setattr(
        instance_repo_module, "SQLModelInstanceRepository", _boom
    )

    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    # NOTE: no ``instance_repository`` — the evaluator must BUILD one.
    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_HOLDER_LIVENESS_UNWIRED in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_unknown_job_admission_state_is_refused_with_the_named_token(
    engine, bus
):
    """A JobItem whose ``admission_state`` is not one of the four ⇒ exact token.

    An unknown admission state is INDETERMINATE — it is neither terminal
    nor live — so the row is KEPT rather than guessed either way.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state="bogus_state",
        instance_id=holder,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert report.set_b == []
    assert REFUSAL_JOB_STATE_UNKNOWN in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_lock_queue_mismatch_is_refused_with_the_named_token(engine, bus):
    """A lock whose queue differs from its JobItem's ⇒ the exact token.

    A misaligned row is not ours to free — the criterion refuses toward
    HOLD rather than freeing a slot it cannot attribute.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.DONE.value,
        instance_id=holder,
        project_id="p1",
        queue_id="q1",
    )
    # The lock claims a DIFFERENT queue than its JobItem does.
    lock_id = _seed_lock(
        engine, job_id=job_id, instance_id=holder, queue_id="q2"
    )

    # UNSCOPED — the evaluator reads both queues' population.
    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert REFUSAL_LOCK_QUEUE_MISMATCH in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine, queue_id="q2")


async def test_unreadable_job_population_degrades_and_refuses_every_lock(
    engine, bus, monkeypatch
):
    """An unreadable JobItem population ⇒ the exact enumeration + refusal tokens.

    The population read RAISED, so every candidate is unevaluable: the run
    DEGRADES (the census was not really read) and each lock carries the
    per-row refusal token. NOTHING is freed.
    """
    _holder, _job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)

    def _boom(job_ids):
        raise RuntimeError("job population read failed")

    monkeypatch.setattr(evaluator, "_read_job_population", _boom)

    report = await evaluator.run_once()

    assert report.measurement == MEASUREMENT_DEGRADED
    assert any(
        ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE in err
        for err in report.enumeration_errors
    )
    assert REFUSAL_JOB_STATE_UNREADABLE in _refusal_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)




# ─────────────────────────────────────────────────────────────────────
# 8 — F2: an UNREADABLE backing-task read is refused BY NAME
# ─────────────────────────────────────────────────────────────────────


async def test_unreadable_backing_task_is_refused_with_the_named_token(
    engine, bus, monkeypatch
):
    """F2 — a backing-task read that RAISES is refused with the EXACT
    named token ``REFUSAL_BACKING_TASK_UNREADABLE``.

    THE (h) ZOMBIE PREDICATE'S JOIN could not be evaluated. An
    UNREAD predicate is not a satisfied one: the candidate must be
    refused BY NAME — never evaluated to "reclaim", and never allowed
    to abort the whole pass (the seam's named-refusal vocabulary is
    built on "the pass always completes").

    THE PASS-DID-NOT-ABORT HALF: a SECOND lock (a LEG-1 terminal-job
    candidate, whose evaluation never reads the backing task) is still
    classified AND reclaimed in the SAME pass — so the unreadable read
    did not take the enumeration down with it.
    """
    holder, _job_id, wedge_lock_id = _dead_holder_leg2(engine)
    # A SECOND, INDEPENDENT candidate — the LEG-1 shape (a terminal
    # JobItem). Its evaluation never touches the backing-task read.
    # NOTE: a DIFFERENT lock slot — ``uq_job_locks_slot`` is unique on
    # ``(project_id, queue_id, lock_slot)``, so the second lock must not
    # collide with the first one's slot.
    leg1_holder = _seed_instance(
        engine, status=InstanceStatus.COMPLETED.value
    )
    leg1_job_id = _seed_job(
        engine,
        admission_state=AdmissionState.DONE.value,
        instance_id=leg1_holder,
    )
    leg1_lock_id = _seed_lock(
        engine,
        job_id=leg1_job_id,
        instance_id=leg1_holder,
        lock_slot=1,
    )

    evaluator = _evaluator(engine)

    def _boom(job_id: str):
        raise RuntimeError("the backing-task read is broken")

    monkeypatch.setattr(evaluator, "_read_backing_task", _boom)

    report = await evaluator.run_once()

    # THE EXACT NAMED TOKEN (a POSITIVE assertion).
    refusal_tokens = _refusal_tokens(report)
    assert REFUSAL_BACKING_TASK_UNREADABLE in refusal_tokens, (
        f"F2: expected {REFUSAL_BACKING_TASK_UNREADABLE!r}, got "
        f"{refusal_tokens}"
    )
    assert any(
        refusal.lock_id == wedge_lock_id for refusal in report.refusals
    ), "F2: the refusal must name the unreadable candidate's lock"
    # The unreadable candidate is NOT a candidate.
    assert report.set_b == [], (
        f"F2: the unreadable backing task must not become a candidate; "
        f"set_b={report.set_b}"
    )
    # ... AND ITS LOCK SURVIVES.
    assert wedge_lock_id in _lock_ids(engine)

    # THE PASS DID NOT ABORT: the independent LEG-1 candidate was
    # classified AND reclaimed in the same pass.
    assert any(
        candidate.lock_id == leg1_lock_id for candidate in report.set_a
    ), (
        "F2: the unreadable backing-task read must not abort the pass — "
        "the independent LEG-1 candidate must still be classified"
    )
    assert report.reclaimed == 1
    assert report.reclaimed_lock_ids == [leg1_lock_id]
    assert leg1_lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 9 — F3: a NULL job owner is refused BY NAME
# ─────────────────────────────────────────────────────────────────────


async def test_null_job_owner_is_refused_with_the_named_token(engine, bus):
    """F3 — a JobItem with NO owner (``job_queue_items.instance_id`` is
    NULL) is refused with the EXACT named token
    ``REFUSAL_JOB_OWNER_MISSING``.

    THE NULL OWNER SLIPPED THE OWNER-MISMATCH GATE: the mismatch branch
    compares the owner with the lock's holder, and a NULL can never
    equal a holder id — so the branch never fired for it and the
    candidate passed as if it were owned. Safe today (the holder must
    still be PROVEN DEAD), but it must be refused BY NAME — the same
    shape as the lock's own NULL-holder token.

    A DIFFERENT owner keeps its own token
    (``REFUSAL_JOB_OWNER_MISMATCH``) — the two are DISTINCT named
    refusals.
    """
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    # The JobItem carries NO owner.
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=None,
    )
    _seed_task(
        engine,
        job_id=job_id,
        instance_id=holder,
        status=TaskStatus.COMPLETED.value,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    # THE EXACT NAMED TOKEN (a POSITIVE assertion).
    refusal_tokens = _refusal_tokens(report)
    assert REFUSAL_JOB_OWNER_MISSING in refusal_tokens, (
        f"F3: expected {REFUSAL_JOB_OWNER_MISSING!r}, got {refusal_tokens}"
    )
    # The NULL owner is NOT a mismatch — it has its own token.
    assert REFUSAL_JOB_OWNER_MISMATCH not in refusal_tokens, (
        f"F3: a NULL owner must carry its OWN token, not the mismatch "
        f"one; got {refusal_tokens}"
    )
    assert any(
        refusal.lock_id == lock_id for refusal in report.refusals
    ), "F3: the refusal must name the unowned job's lock"
    # NOT a candidate, and the lock SURVIVES.
    assert report.set_b == []
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)
