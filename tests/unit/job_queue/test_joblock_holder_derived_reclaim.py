"""Holder-derived job-lock reclaim criterion — seam ``job-lock-reaper-act``.

The shipped criterion is TERMINALITY-ONLY
(``LockRepository.clear_stale_job_locks``): it joins ``job_queue_items``
only and NEVER reads ``instances``, so a lock whose HOLDER is dead while
its JobItem still reads ``active`` is invisible to it and the queue's
slot stays occupied forever. This suite pins the holder-derived criterion
(``daemon/services/job_lock_reclaim.py``) that closes that gap.

THE CONTRACT PINNED HERE
------------------------

* **The invariant** — a lock whose holder is ALIVE is NEVER freed, on
  either leg. Asserted POSITIVELY (the row still exists AND the report
  names the exact HOLD token).
* **The (h) port** — the liveness verdict is the PORTED Pattern-(h)
  zombie-close leg: the DISCOUNTED mission-live guard (the holder's own
  non-terminal status is circular bookkeeping, never liveness) plus the
  (h) instance-inflight probe. The tri-state is fail-closed:
  prove-live ⇒ HOLD, indeterminate ⇒ SKIP, proven-dead ⇒ reclaim.
* **LEG 1 / LEG 2** — terminal JobItem + proven-dead holder reclaimed;
  live JobItem + proven-dead holder reclaimed (the wedge).
* **The CRUX** — the reclaim transaction is DELETE-ONLY on
  ``job_locks``: a LEG-2 reclaim leaves the JobItem's
  ``admission_state`` UNCHANGED (``active``), because the PROD-shape
  deferred trigger ``trg_job_locks_active_guard`` fires on INSERT OR
  UPDATE only (never on DELETE) and mixing a JobItem finalize into the
  same transaction would queue the sibling trigger.
* **The C4 TOCTOU** — a holder whose row MOVED between the enumeration
  and the reclaim transaction (e.g. a REVIVAL, which bumps
  ``updated_at``) is KEPT, with the named in-transaction token.
* **Idempotency** — a second pass frees nothing more.
* **Slot visibility** — the reclaim releases the
  ``(project_id, queue_id, lock_slot)`` slot and the queue's REAL
  admission check (``JobRepository.start_job_atomic_with_lock``) takes
  it afterwards; the control leg shows the slot was OCCUPIED before.
* **Report-only** — with the gate OFF the lane enumerates + LOGS and
  frees NOTHING.
* **Queue scoping** — a queue-scoped reclaim never touches another
  queue; the alive holder in the other queue is never freed either.
* **The fail-closed census gate** — every unevaluable row carries a
  NAMED refusal token; an unreadable population degrades the run; an
  EMPTY population is an ENUMERATION ERROR, not a pass.

Harness: file-backed SQLite under ``tmp_path``. No production file is
written by this suite; no live DB is touched.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool
from sqlmodel import Session, SQLModel

# Register every model on ``SQLModel.metadata`` BEFORE ``create_all``.
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.models import (
    AdmissionState,
    JobItem,
    JobLock,
)
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services import job_lock_reclaim
from daemon.services.job_lock_manager import JobLockManager
from daemon.services.job_lock_reclaim import (
    ENUMERATION_ERROR_EMPTY_POPULATION,
    ENUMERATION_ERROR_JOB_POPULATION_UNREADABLE,
    ENUMERATION_ERROR_POPULATION_UNREADABLE,
    HOLDER_HAS_LIVE_WORK,
    HOLDER_MISSION_LIVE,
    LEG_DEAD_HOLDER,
    LEG_TERMINAL_JOB,
    MEASUREMENT_DEGRADED,
    MEASUREMENT_OK,
    MODE_RECLAIM,
    MODE_REPORT_ONLY,
    REFUSAL_BACKING_TASK_MISSING,
    REFUSAL_BACKING_TASK_NOT_TERMINAL,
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
    REFUSAL_JOB_STATE_UNREADABLE,
    REFUSAL_JOB_STATE_UNKNOWN,
    REFUSAL_LOCK_QUEUE_MISMATCH,
    REFUSAL_RECHECK_HOLDER_CHANGED,
    REFUSAL_RECHECK_HOLDER_LIVE_WORK,
    REFUSAL_RECHECK_HOLDER_MISSING,
    REFUSAL_RECHECK_TREE_ALIVE,
    VERDICT_PROVEN_DEAD,
    HolderLiveness,
    JobLockReclaimEvaluator,
)
from daemon.services.job_lock_sweep import JobLockSweepService
from daemon.services.mission_live_guard import MissionLiveVerdict


# ─────────────────────────────────────────────────────────────────────
# Fixtures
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
def lock_repo(engine) -> LockRepository:
    return LockRepository(engine)


@pytest.fixture
def job_repo(engine) -> JobRepository:
    return JobRepository(engine)


@pytest.fixture
def bus(monkeypatch):
    """The (h) bus gate — a QUIET bus (0 pending watchers).

    The (h) leg's bus gate is FAIL-SAFE: an UNAVAILABLE bus SKIPS. The
    default here is the QUIET bus so the LEG-2 candidates are reachable;
    the unavailable/pending arms are tested explicitly.
    """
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
# Seeding helpers
# ─────────────────────────────────────────────────────────────────────


def _seed_instance(
    engine,
    *,
    instance_id: str | None = None,
    status: str = InstanceStatus.RUNNING.value,
    parent_id: str | None = None,
) -> str:
    instance_id = instance_id or f"inst-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="test",
                agent_dir="/tmp",
                parent_id=parent_id,
                status=status,
                version=1,
                instance_metadata={},
            )
        )
        session.commit()
    return instance_id


def _seed_job(
    engine,
    *,
    job_id: str | None = None,
    admission_state: str = AdmissionState.ACTIVE.value,
    instance_id: str | None = None,
    project_id: str = "p1",
    queue_id: str = "q1",
    deleted_at: str | None = None,
) -> str:
    job_id = job_id or f"job-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="test",
                agent_dir="/tmp",
                message="m",
                source="api",
                project_id=project_id,
                queue_id=queue_id,
                priority=1,
                admission_state=admission_state,
                created_at="2026-12-08T00:00:00Z",
                instance_id=instance_id,
                job_type="task",
                retry_count=0,
                version=1,
                deleted_at=deleted_at,
            )
        )
        session.commit()
    return job_id


def _seed_task(
    engine,
    *,
    job_id: str,
    instance_id: str | None,
    status: str = TaskStatus.PENDING.value,
    worker_id: str | None = None,
) -> int:
    """Seed the backing task row (linked by ``work_id == job_id``)."""
    with Session(engine) as session:
        task = Task(
            work_id=job_id,
            task_type="process_message",
            instance_id=instance_id,
            status=status,
            worker_id=worker_id,
            is_deferred=False,
            is_background=False,
        )
        session.add(task)
        session.commit()
        session.refresh(task)
        return int(task.id)


def _seed_lock(
    engine,
    *,
    job_id: str,
    instance_id: str | None,
    project_id: str = "p1",
    queue_id: str = "q1",
    lock_slot: int = 0,
    lock_id: str | None = None,
) -> str:
    lock_id = lock_id or f"lock-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            JobLock(
                lock_id=lock_id,
                project_id=project_id,
                queue_id=queue_id,
                job_id=job_id,
                instance_id=instance_id,
                lock_slot=lock_slot,
                acquired_at="2026-12-08T00:00:00Z",
            )
        )
        session.commit()
    return lock_id


def _lock_ids(engine, project_id: str = "p1", queue_id: str = "q1") -> set[str]:
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT lock_id FROM job_locks "
                "WHERE project_id = :project_id AND queue_id = :queue_id"
            ),
            {"project_id": project_id, "queue_id": queue_id},
        ).fetchall()
    return {r[0] for r in rows}


def _admission_state(engine, job_id: str) -> str | None:
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT admission_state FROM job_queue_items "
                "WHERE job_id = :job_id"
            ),
            {"job_id": job_id},
        ).first()
    return None if row is None else str(row[0])


def _evaluator(
    engine,
    *,
    reclaim_enabled: bool = True,
    project_id: str | None = None,
    queue_id: str | None = None,
) -> JobLockReclaimEvaluator:
    return JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=reclaim_enabled,
        project_id=project_id,
        queue_id=queue_id,
        instance_repository=SQLModelInstanceRepository(engine),
    )


def _hold_tokens(report) -> list[str]:
    return [hold.token for hold in report.holds]


def _refusal_tokens(report) -> list[str]:
    return [refusal.token for refusal in report.refusals]


def _dead_holder_leg1(engine) -> tuple[str, str, str]:
    """LEG 1 shape: a terminal JobItem + a PROVEN-DEAD holder.

    The holder is TERMINAL (``completed``) with NO task rows — the
    mission-live guard's all-terminal short-circuit proves the death.
    """
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.DONE.value,
        instance_id=holder,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    return holder, job_id, lock_id


def _dead_holder_leg2(engine) -> tuple[str, str, str]:
    """LEG 2 shape (the WEDGE): a live JobItem + a PROVEN-DEAD holder.

    The holder is RUNNING-stalled (its own status is discounted — the
    (h) circular-bookkeeping rule), owns NO live task row, and its
    backing task reached an ORGANIC terminal verdict.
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
        status=TaskStatus.COMPLETED.value,
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    return holder, job_id, lock_id


# ─────────────────────────────────────────────────────────────────────
# 1 — the invariant: a lock whose holder is ALIVE is NEVER reaped
# ─────────────────────────────────────────────────────────────────────


async def test_alive_holder_is_not_reaped_on_leg1(engine, bus):
    """LEG 1: a terminal JobItem whose holder is ALIVE is HELD.

    The holder owns a LIVE task row — the (h) instance-inflight probe
    finds it, so the holder is ALIVE and the lock is KEPT. The refusal
    is asserted POSITIVELY (the exact HOLD token), never as a bare
    "nothing happened".
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.DONE.value,
        instance_id=holder,
    )
    # The holder's OWN live work — a non-terminal task row.
    _seed_task(
        engine,
        job_id=f"other-{uuid.uuid4().hex[:6]}",
        instance_id=holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.set_a == []
    assert report.set_b == []
    assert HOLDER_HAS_LIVE_WORK in _hold_tokens(report)
    assert any(
        hold.lock_id == lock_id for hold in report.holds
    ), "the alive holder's lock must be reported as HELD"
    assert report.reclaimed == 0
    # The lock row SURVIVES.
    assert lock_id in _lock_ids(engine)


async def test_alive_holder_is_not_reaped_on_leg2(engine, bus):
    """LEG 2: a live JobItem whose holder is ALIVE is HELD.

    The wedge shape (the JobItem still reads ``active``) with an ALIVE
    holder: the (h) instance-inflight probe holds the lock.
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
    assert HOLDER_HAS_LIVE_WORK in _hold_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_holder_with_a_live_descendant_is_not_reaped(engine, bus):
    """A live DESCENDANT holds the lock (the mission-live guard's leg b).

    The holder's own status is discounted (the (h) rule) but a live
    member of its tree is NOT — the discounted mission-live verdict
    comes back ``live=True``, so the lock is KEPT.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    _seed_instance(
        engine,
        status=InstanceStatus.RUNNING.value,
        parent_id=holder,
    )
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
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
    assert HOLDER_MISSION_LIVE in _hold_tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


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
# 2 — LEG 1: a terminal JobItem + a proven-dead holder IS reclaimed
# ─────────────────────────────────────────────────────────────────────


async def test_terminal_job_with_dead_holder_is_reclaimed(engine, bus):
    """LEG 1 — the holder's JobItem is terminal and the holder is dead."""
    holder, job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert len(report.set_a) == 1
    candidate = report.set_a[0]
    assert candidate.leg == LEG_TERMINAL_JOB
    assert candidate.lock_id == lock_id
    assert candidate.instance_id == holder
    assert candidate.job_admission_state == AdmissionState.DONE.value
    assert report.set_b == []
    assert report.measurement == MEASUREMENT_OK
    # The reclaim happened — POSITIVELY.
    assert report.reclaimed == 1
    assert report.reclaimed_lock_ids == [lock_id]
    assert report.slots_verified == 1
    # The row is GONE.
    assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 3 — LEG 2: the wedge (a live JobItem + a proven-dead holder)
# ─────────────────────────────────────────────────────────────────────


async def test_leg2_wedge_with_dead_holder_is_reclaimed(engine, bus):
    """LEG 2 — the wedge the terminality-only sweep can never see.

    The JobItem still reads ``active`` (so the pre-existing sweep's
    ``job_id NOT IN (active job ids)`` predicate keeps the row), the
    holder is PROVABLY DEAD, and the reclaim frees the lock.

    THE CRUX IS ASSERTED HERE: the JobItem's ``admission_state`` is
    UNCHANGED (``active``) after the reclaim — the transaction is
    DELETE-ONLY on ``job_locks`` and never finalizes the JobItem.
    """
    holder, job_id, lock_id = _dead_holder_leg2(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert len(report.set_b) == 1
    candidate = report.set_b[0]
    assert candidate.leg == LEG_DEAD_HOLDER
    assert candidate.lock_id == lock_id
    assert candidate.instance_id == holder
    assert candidate.job_admission_state == AdmissionState.ACTIVE.value
    assert report.set_a == []
    assert report.reclaimed == 1
    assert report.reclaimed_lock_ids == [lock_id]
    # THE CRUX — the JobItem was NOT finalized.
    assert _admission_state(engine, job_id) == AdmissionState.ACTIVE.value
    assert lock_id not in _lock_ids(engine)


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
# 4 — idempotency
# ─────────────────────────────────────────────────────────────────────


async def test_reclaim_is_idempotent(engine, bus):
    """A second pass frees NOTHING more."""
    _holder, _job_id, lock_id = _dead_holder_leg2(engine)

    evaluator = _evaluator(engine)
    first = await evaluator.run_once()
    assert first.reclaimed == 1

    second = await evaluator.run_once()
    assert second.reclaimed == 0
    assert second.reclaimed_lock_ids == []
    assert second.set_a == []
    assert second.set_b == []
    assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 5 — the slot release is visible to the queue's REAL admission check
# ─────────────────────────────────────────────────────────────────────


async def test_slot_release_is_visible_to_the_admission_check(
    engine, job_repo, bus
):
    """The freed slot is taken by the queue's admission check immediately.

    The admission check is the REAL one —
    ``JobRepository.start_job_atomic_with_lock`` — which INSERTs into
    ``job_locks`` with ``ON CONFLICT (project_id, queue_id, lock_slot)
    DO NOTHING`` and wins on ``rowcount == 1``. There is NO count-then-
    admit precheck and NO cached count, so a committed DELETE frees the
    slot with ZERO propagation delay.

    The CONTROL leg (the slot is OCCUPIED before the reclaim) makes the
    post-reclaim success meaningful.
    """
    _holder, _job_id, lock_id = _dead_holder_leg1(engine)

    # The CONTROL — the slot is taken, so the admission check loses.
    blocked_job = job_repo.create(
        agent_id="test",
        agent_dir="/tmp",
        message="blocked",
        source="api",
        project_id="p1",
        queue_id="q1",
    )
    blocked, acquired = job_repo.start_job_atomic_with_lock(
        blocked_job.job_id,
        "inst-admission-1",
        "p1",
        "q1",
        1,
    )
    assert acquired is False
    assert blocked is None

    # The reclaim frees the slot.
    evaluator = _evaluator(engine)
    report = await evaluator.run_once()
    assert report.reclaimed == 1
    assert report.slots_verified == 1
    assert lock_id not in _lock_ids(engine)

    # THE PROOF — the same admission check now WINS the slot.
    free_job = job_repo.create(
        agent_id="test",
        agent_dir="/tmp",
        message="admitted",
        source="api",
        project_id="p1",
        queue_id="q1",
    )
    started, acquired_after = job_repo.start_job_atomic_with_lock(
        free_job.job_id,
        "inst-admission-2",
        "p1",
        "q1",
        1,
    )
    assert acquired_after is True
    assert started is not None
    assert started.job_id == free_job.job_id
    assert started.admission_state == AdmissionState.ACTIVE.value


# ─────────────────────────────────────────────────────────────────────
# 6 — report-only mode
# ─────────────────────────────────────────────────────────────────────


async def test_report_only_enumerates_and_frees_nothing(engine, bus):
    """With the gate OFF the lane enumerates and frees NOTHING."""
    holder, job_id, lock_id = _dead_holder_leg2(engine)

    evaluator = _evaluator(engine, reclaim_enabled=False)
    report = await evaluator.run_once()

    assert report.mode == MODE_REPORT_ONLY
    assert len(report.set_b) == 1
    assert report.set_b[0].lock_id == lock_id
    assert report.reclaimed == 0
    assert report.reclaimed_lock_ids == []
    # The lock row SURVIVES.
    assert lock_id in _lock_ids(engine)


async def test_report_only_sweep_logs_the_enumeration(engine, bus, caplog):
    """The SWEEP logs the enumeration (and frees nothing)."""
    _holder, _job_id, lock_id = _dead_holder_leg2(engine)

    manager = JobLockManager(
        lock_repo=LockRepository(engine),
        holder_derived_reclaim_enabled=False,
    )
    sweep = JobLockSweepService(job_lock_manager=manager, interval_seconds=1)

    with caplog.at_level(logging.INFO, logger="daemon.services.job_lock_sweep"):
        await sweep.sweep_once()

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "holder-derived reclaim" in logged
    assert lock_id in logged
    # Report-only ⇒ nothing freed.
    assert lock_id in _lock_ids(engine)


async def test_armed_sweep_reclaims_the_wedge(engine, bus):
    """The armed SWEEP frees the wedge's lock (the destructive path)."""
    _holder, _job_id, lock_id = _dead_holder_leg2(engine)

    manager = JobLockManager(
        lock_repo=LockRepository(engine),
        holder_derived_reclaim_enabled=True,
    )
    sweep = JobLockSweepService(job_lock_manager=manager, interval_seconds=1)
    await sweep.sweep_once()

    assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 7 — the sweep touches no lock in another queue's population
# ─────────────────────────────────────────────────────────────────────


async def test_scoped_reclaim_never_touches_another_queue(engine, bus):
    """A queue-scoped reclaim touches ONLY its own queue's population."""
    dead_holder, dead_job, dead_lock = _dead_holder_leg1(engine)

    alive_holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    alive_job = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=alive_holder,
        queue_id="q2",
    )
    _seed_task(
        engine,
        job_id=alive_job,
        instance_id=alive_holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    alive_lock = _seed_lock(
        engine,
        job_id=alive_job,
        instance_id=alive_holder,
        queue_id="q2",
    )

    evaluator = _evaluator(engine, queue_id="q1")
    report = await evaluator.run_once()

    # Only q1's lock was even enumerated.
    assert report.population == 1
    assert dead_lock in {c.lock_id for c in report.candidates}
    assert alive_lock not in {c.lock_id for c in report.candidates}
    assert report.reclaimed == 1
    assert dead_lock not in _lock_ids(engine, queue_id="q1")
    assert alive_lock in _lock_ids(engine, queue_id="q2")


async def test_unscoped_reclaim_never_frees_another_queues_alive_lock(
    engine, bus
):
    """Even UNSCOPED, the alive holder in another queue keeps its lock."""
    dead_holder, dead_job, dead_lock = _dead_holder_leg1(engine)

    alive_holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    alive_job = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=alive_holder,
        queue_id="q2",
    )
    _seed_task(
        engine,
        job_id=alive_job,
        instance_id=alive_holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    alive_lock = _seed_lock(
        engine,
        job_id=alive_job,
        instance_id=alive_holder,
        queue_id="q2",
    )

    evaluator = _evaluator(engine)
    report = await evaluator.run_once()

    assert report.population == 2
    assert report.reclaimed == 1
    assert dead_lock not in _lock_ids(engine, queue_id="q1")
    # The alive holder's lock (another queue) SURVIVES.
    assert alive_lock in _lock_ids(engine, queue_id="q2")


# ─────────────────────────────────────────────────────────────────────
# 8 — the C4 TOCTOU: a holder that MOVED under the reclaim is KEPT
# ─────────────────────────────────────────────────────────────────────


async def test_holder_revived_between_enumeration_and_reclaim_is_kept(
    engine, bus
):
    """A holder REVIVED inside the enumeration→delete window keeps its lock.

    ``send_message`` revives a COMPLETED/TERMINATED/ERROR/FAILED
    instance and bumps its ``updated_at``. The reclaim transaction
    re-reads the holder's row and compares it with the enumeration-time
    snapshot: a row that MOVED is INDETERMINATE ⇒ the lock is KEPT,
    with the named in-transaction token.
    """
    holder, job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.evaluate()
    assert len(report.set_a) == 1

    # The revival lands BETWEEN the enumeration and the reclaim.
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE instances SET status = :status, "
                "updated_at = :now WHERE instance_id = :iid"
            ),
            {
                "status": InstanceStatus.RUNNING.value,
                "now": "2026-12-08T12:00:00+00:00",
                "iid": holder,
            },
        )

    outcome = await evaluator.reclaim(report)

    assert outcome.reclaimed == 0
    assert outcome.reclaimed_lock_ids == ()
    assert REFUSAL_RECHECK_HOLDER_CHANGED in _refusal_tokens(report)
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 9 — the fail-closed census gate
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


async def test_the_pre_existing_terminality_sweep_is_unchanged(engine, bus):
    """The LEGACY terminality sweep is UNCHANGED by this lane.

    RULING K-3(a): the pre-existing sweep is ALWAYS-ON by project-owner
    hard policy — this lane adds NO kill switch to it and changes
    NOTHING about its DELETE. The legacy sweep still frees a
    terminal-job lock whose holder is ALIVE (that is the SHIPPED
    behaviour, pinned here so a future change to the legacy path is
    visible).
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.DONE.value,
        instance_id=holder,
    )
    _seed_task(
        engine,
        job_id=f"other-{uuid.uuid4().hex[:6]}",
        instance_id=holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    cleared = LockRepository(engine).clear_stale_job_locks()

    assert cleared == 1
    assert lock_id not in _lock_ids(engine)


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
# 11 — ONE liveness verdict per HOLDER per pass (the verdict cache)
# ─────────────────────────────────────────────────────────────────────


async def test_one_holder_with_two_locks_is_sampled_once_per_pass(engine, bus):
    """A holder holding TWO locks is sampled EXACTLY ONCE per pass.

    The liveness verdict is expensive (a tree walk) and one holder may
    hold several locks, so the evaluator caches ONE verdict per HOLDER per
    pass (``verdict_cache``). The second lock row must be classified from
    the CACHED verdict rather than re-sampled.

    THE PIN is the sample COUNT — exactly ONE sample for a TWO-row
    population. It is measured on the ENUMERATION pass only: ``reclaim()``
    deliberately RE-EVALUATES the holder per candidate as PHASE A (the
    write seam's first layer), which is a separate, documented step and not
    the verdict cache.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_a = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    job_b = _seed_job(
        engine, admission_state=AdmissionState.DONE.value, instance_id=holder
    )
    lock_a = _seed_lock(
        engine, job_id=job_a, instance_id=holder, lock_slot=0
    )
    lock_b = _seed_lock(
        engine, job_id=job_b, instance_id=holder, lock_slot=1
    )

    evaluator = _evaluator(engine)

    samples: list[str] = []
    original = evaluator._evaluate_holder

    async def _spy(instance_id: str):
        samples.append(instance_id)
        return await original(instance_id)

    evaluator._evaluate_holder = _spy

    report = await evaluator.evaluate()

    # THE PIN — one holder, TWO lock rows, EXACTLY ONE sample.
    assert samples == [holder]
    # ... and BOTH rows were classified from that ONE verdict.
    assert report.population == 2
    assert len(report.set_a) == 2
    assert {c.lock_id for c in report.set_a} == {lock_a, lock_b}
    assert {c.instance_id for c in report.set_a} == {holder}

    # The cached verdict still reclaims BOTH rows (the cache did not
    # suppress a candidate).
    outcome = await evaluator.reclaim(report)
    assert outcome.reclaimed == 2
    assert set(outcome.reclaimed_lock_ids) == {lock_a, lock_b}
    assert lock_a not in _lock_ids(engine)
    assert lock_b not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 12 — the reachable refusal tokens (POSITIVE assertions)
# ─────────────────────────────────────────────────────────────────────
#
# Every token below is REACHABLE but had NO positive assertion anywhere
# in the suite. Per the fail-closed guideline §4 rule 3 the assertion is
# the EXACT token — never merely ``reclaimed == 0``.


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
# 13 — the in-transaction re-check tokens (POSITIVE assertions)
# ─────────────────────────────────────────────────────────────────────
#
# These three are emitted by the reclaim TRANSACTION
# (``LockRepository._recheck_holder_in_txn``). PHASE A re-evaluates the
# holder first, so in a natural run it short-circuits before the
# transaction ever sees the condition. The tests below therefore SIMULATE
# the race: the enumeration finds the holder dead, and the condition
# appears in the enumeration→delete window. Forcing the PHASE A verdict
# lets the IN-TRANSACTION guard be the one that fires — which is the layer
# the token documents.


def _force_proven_dead():
    """A PHASE-A stand-in that keeps the enumeration-time verdict.

    The forced verdict carries NO snapshot, so the candidate's OWN
    enumeration-time snapshot (taken from the real evaluation) is what the
    transaction's change detector compares against.
    """

    async def _still_dead(instance_id: str):
        return HolderLiveness(
            verdict=VERDICT_PROVEN_DEAD,
            token=VERDICT_PROVEN_DEAD,
            detail="forced PROVEN DEAD (the write-seam race simulation)",
        )

    return _still_dead


async def test_holder_row_vanishing_at_the_write_seam_is_refused(
    engine, bus, monkeypatch
):
    """The holder's row GONE at the write seam ⇒ the exact token.

    ABSENT is not DEAD — the row may live in another database. The
    in-transaction change detector finds no row and the lock is KEPT.
    """
    holder, job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.evaluate()
    assert len(report.set_a) == 1

    # The holder's row vanishes between the evaluation and the write.
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM instances WHERE instance_id = :iid"),
            {"iid": holder},
        )

    monkeypatch.setattr(evaluator, "_evaluate_holder", _force_proven_dead())

    outcome = await evaluator.reclaim(report)

    assert outcome.reclaimed == 0
    assert REFUSAL_RECHECK_HOLDER_MISSING in _refusal_tokens(report)
    assert lock_id in _lock_ids(engine)


async def test_holder_gaining_live_work_at_the_write_seam_is_refused(
    engine, bus, monkeypatch
):
    """The holder owns a LIVE task row at the write seam ⇒ the exact token.

    A turn started on the holder inside the enumeration→delete window, so
    the holder is ALIVE — the lock is KEPT.
    """
    holder, job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.evaluate()
    assert len(report.set_a) == 1

    # A turn starts on the holder between the evaluation and the write.
    _seed_task(
        engine,
        job_id=f"other-{uuid.uuid4().hex[:6]}",
        instance_id=holder,
        status=TaskStatus.RUNNING.value,
        worker_id="worker-1",
    )

    monkeypatch.setattr(evaluator, "_evaluate_holder", _force_proven_dead())

    outcome = await evaluator.reclaim(report)

    assert outcome.reclaimed == 0
    assert REFUSAL_RECHECK_HOLDER_LIVE_WORK in _refusal_tokens(report)
    assert lock_id in _lock_ids(engine)


async def test_holder_tree_growing_a_live_descendant_at_the_write_seam_is_refused(
    engine, bus, monkeypatch
):
    """The holder's tree grew a LIVE descendant at the write seam ⇒ exact token.

    The tree is alive, so the lock is KEPT.
    """
    holder, job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = _evaluator(engine)
    report = await evaluator.evaluate()
    assert len(report.set_a) == 1

    # The holder's tree grows a LIVE descendant between the evaluation and
    # the write.
    _seed_instance(
        engine,
        status=InstanceStatus.RUNNING.value,
        parent_id=holder,
    )

    monkeypatch.setattr(evaluator, "_evaluate_holder", _force_proven_dead())

    outcome = await evaluator.reclaim(report)

    assert outcome.reclaimed == 0
    assert REFUSAL_RECHECK_TREE_ALIVE in _refusal_tokens(report)
    assert lock_id in _lock_ids(engine)
