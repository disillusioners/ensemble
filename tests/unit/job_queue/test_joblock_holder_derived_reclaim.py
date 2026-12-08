"""Holder-derived job-lock reclaim criterion — seam ``job-lock-reaper-act``.

The shipped criterion is TERMINALITY-ONLY
(``LockRepository.clear_stale_job_locks``): it joins ``job_queue_items``
only and NEVER reads ``instances``, so a lock whose HOLDER is dead while
its JobItem still reads ``active`` is invisible to it and the queue's
slot stays occupied forever. This suite pins the holder-derived criterion
(``daemon/services/job_lock_reclaim.py``) that closes that gap.

THE CONTRACT PINNED HERE

* **The invariant** — a lock whose holder is ALIVE is NEVER freed, on
  either leg. Asserted POSITIVELY (the row still exists AND the report
  names the HOLD token).
* **DEAD-1** — a terminal instance status (completed/terminated/error/
  failed) proves death on one sample.
* **DEAD-2** — ``running`` / ``idle`` / ``queued`` holders are proved
  dead ONLY by TWO-SAMPLE evidence: zero checkpoint writes between
  samples AND zero live descendants AND no worker claim. NEVER by age.
  Every evidence leg has its own negative case (progress, descendant,
  claim, first-sample-pending).
* **LEG 1 / LEG 2** — terminal JobItem reclaimed; live JobItem +
  provably-dead holder reclaimed (the wedge).
* **Idempotency** — a second pass frees nothing more.
* **Slot visibility** — the reclaim releases the
  ``(project_id, queue_id, lock_slot)`` slot and the admission check
  (``try_acquire_slot``) can take it afterwards; the control leg shows
  the slot was OCCUPIED before.
* **Report-only** — with the gate OFF the lane enumerates + LOGS and
  frees NOTHING.
* **Queue scoping** — a queue-scoped reclaim never touches another
  queue; a misaligned row is REFUSED with its exact token.
* **The fail-closed census gate** — every unevaluable row carries a
  NAMED refusal token; an unreadable population degrades the run; an
  EMPTY population is an ENUMERATION ERROR, not a pass.

Harness: file-backed SQLite under ``tmp_path`` (mirrors
``tests/unit/job_queue/test_joblock_sweep_lifecycle.py``) plus the raw
LangGraph ``checkpoints`` table DDL (the progress witness). No
production file is written by this suite; no live DB is touched.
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
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.models import (
    AdmissionState,
    JobItem,
    JobLock,
)
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.job_lock_manager import JobLockManager
from daemon.services.job_lock_reclaim import (
    DEATH_TERMINAL_STATUS,
    DEATH_FROZEN_NO_PROGRESS,
    ENUMERATION_ERROR_EMPTY_POPULATION,
    ENUMERATION_ERROR_POPULATION_UNREADABLE,
    HOLDER_ALIVE,
    HOLDER_CLAIMED,
    HOLDER_HAS_LIVE_DESCENDANTS,
    HOLDER_PAUSED,
    HOLDER_PROGRESSING,
    HOLDER_PROGRESS_WITNESS_PENDING,
    LEG_DEAD_HOLDER,
    LEG_TERMINAL_JOB,
    MEASUREMENT_DEGRADED,
    MEASUREMENT_OK,
    MODE_RECLAIM,
    MODE_REPORT_ONLY,
    REFUSAL_CLAIM_WITNESS_MISSING,
    REFUSAL_HOLDER_NOT_RECORDED,
    REFUSAL_HOLDER_STATE_MISSING,
    REFUSAL_HOLDER_STATE_UNREADABLE,
    REFUSAL_JOB_OWNER_MISMATCH,
    REFUSAL_JOB_STATE_UNKNOWN,
    REFUSAL_LOCK_QUEUE_MISMATCH,
    REFUSAL_PROGRESS_STATE_UNREADABLE,
    JobLockReclaimEvaluator,
)
from daemon.services.job_lock_sweep import JobLockSweepService


# The raw LangGraph SQLite checkpoint schema (the progress witness).
# LangGraph owns this table; it is NOT a SQLModel table in this repo.
_CHECKPOINTS_DDL = """
CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    type TEXT,
    checkpoint BLOB,
    metadata BLOB,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
)
"""


# ─────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path: Path) -> Iterator:
    """File-backed SQLite engine + the LangGraph ``checkpoints`` table."""
    db_path = tmp_path / f"db_{uuid.uuid4().hex[:8]}.sqlite"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=QueuePool,
        pool_size=4,
    )
    SQLModel.metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(text(_CHECKPOINTS_DDL))
    try:
        yield eng
    finally:
        eng.dispose()
        if db_path.exists():
            db_path.unlink()


@pytest.fixture
def lock_repo(engine) -> LockRepository:
    return LockRepository(engine)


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
                job_type="message",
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
    instance_id: str,
    status: str = TaskStatus.PENDING.value,
    worker_id: str | None = None,
) -> str:
    """Seed the backing task row (linked by ``work_id == job_id``)."""
    with Session(engine) as session:
        session.add(
            Task(
                work_id=job_id,
                task_type="process_message",
                instance_id=instance_id,
                status=status,
                worker_id=worker_id,
                is_deferred=False,
                is_background=False,
            )
        )
        session.commit()
    return job_id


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


def _seed_checkpoint(engine, *, instance_id: str, checkpoint_id: str | None = None) -> str:
    """Write ONE root-namespace checkpoint row for the holder's thread."""
    checkpoint_id = checkpoint_id or f"{uuid.uuid4().int:032x}"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO checkpoints (thread_id, checkpoint_ns, "
                "checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata) "
                "VALUES (:tid, '', :cid, NULL, 'msgpack', x'00', x'00')"
            ),
            {"tid": instance_id, "cid": checkpoint_id},
        )
    return checkpoint_id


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


def _tokens(report) -> list[str]:
    return [refusal.token for refusal in report.refusals]


def _hold_tokens(report) -> list[str]:
    return [hold.token for hold in report.holds]


def _frozen_wedge(engine) -> tuple[str, str, str]:
    """Seed the measured wedge shape: ``active`` JobItem, ``running``
    holder, unclaimed PENDING task, no descendants, no checkpoint writes.

    Returns ``(instance_id, job_id, lock_id)``.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    _seed_task(engine, job_id=job_id, instance_id=holder, status=TaskStatus.PENDING.value, worker_id=None)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    return holder, job_id, lock_id


# ─────────────────────────────────────────────────────────────────────
# 1 — the invariant: a lock whose holder is ALIVE is NEVER reaped
# ─────────────────────────────────────────────────────────────────────


def test_alive_holder_with_claim_is_never_reaped_on_either_leg(engine, lock_repo):
    """BOTH legs hold when the holder is alive.

    LEG 2 shape: an ``active`` JobItem whose holder is ``running`` WITH a
    claimed task — HELD (``holder_claimed``).
    LEG 1 shape: a ``done`` JobItem on the same live holder — also HELD
    (the terminal job does not override the holder-alive invariant).
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)

    live_job = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    _seed_task(
        engine, job_id=live_job, instance_id=holder,
        status=TaskStatus.RUNNING.value, worker_id="worker-1",
    )
    live_lock = _seed_lock(engine, job_id=live_job, instance_id=holder, lock_slot=0)

    done_job = _seed_job(engine, admission_state=AdmissionState.DONE.value, instance_id=holder)
    _seed_task(
        engine, job_id=done_job, instance_id=holder,
        status=TaskStatus.RUNNING.value, worker_id="worker-1",
    )
    done_lock = _seed_lock(engine, job_id=done_job, instance_id=holder, lock_slot=1)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert report.measurement == MEASUREMENT_OK
    assert report.reclaimed == 0, "a live holder's locks must never be reclaimed"
    surviving = _lock_ids(engine)
    assert live_lock in surviving
    assert done_lock in surviving, (
        "the holder-alive invariant binds BOTH legs — a terminal job on a "
        "live holder is HELD by this lane"
    )
    assert HOLDER_CLAIMED in _hold_tokens(report)
    assert report.set_a == [] and report.set_b == []


def test_paused_holder_is_alive_and_holds_its_lock(engine, lock_repo):
    """A PAUSED holder is alive by definition (suspended-but-occupying)."""
    holder = _seed_instance(engine, status=InstanceStatus.PAUSED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    _seed_task(engine, job_id=job_id, instance_id=holder, worker_id="w")
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)
    assert _hold_tokens(report) == [HOLDER_PAUSED]


def test_waiting_children_holder_is_alive(engine, lock_repo):
    """``waiting_children`` is alive — waiting on a live-by-construction child."""
    holder = _seed_instance(engine, status=InstanceStatus.WAITING_CHILDREN.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 2 — DEAD-1: terminal status proves death on ONE sample (leg 1)
# ─────────────────────────────────────────────────────────────────────


def test_leg1_terminal_job_with_terminal_holder_is_reclaimed(engine, lock_repo):
    """LEG 1: terminal JobItem + provably-dead holder (DEAD-1)."""
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.DONE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert report.measurement == MEASUREMENT_OK
    assert report.mode == MODE_RECLAIM
    assert [c.lock_id for c in report.set_a] == [lock_id]
    assert report.set_a[0].leg == LEG_TERMINAL_JOB
    assert report.set_a[0].death_reason == DEATH_TERMINAL_STATUS
    assert report.reclaimed == 1
    assert report.reclaimed_lock_ids == [lock_id]
    assert report.slots_verified == 1
    assert lock_id not in _lock_ids(engine)


def test_leg1_soft_deleted_job_is_terminal(engine, lock_repo):
    """A soft-deleted JobItem is a CONFIRMED terminal fact."""
    holder = _seed_instance(engine, status=InstanceStatus.ERROR.value)
    job_id = _seed_job(
        engine,
        admission_state=AdmissionState.ACTIVE.value,
        instance_id=holder,
        deleted_at="2026-12-08T04:00:00Z",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert [c.lock_id for c in report.set_a] == [lock_id]
    assert report.reclaimed == 1
    assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 3 — LEG 2: live job + provably-dead holder → reclaimed (the wedge)
# ─────────────────────────────────────────────────────────────────────


def test_leg2_live_job_with_terminal_holder_is_reclaimed(engine, lock_repo):
    """LEG 2, DEAD-1 arm: the JobItem reads ``active`` but the holder is
    terminal — the class the shipped criterion can never see."""
    holder = _seed_instance(engine, status=InstanceStatus.TERMINATED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert [c.lock_id for c in report.set_b] == [lock_id]
    assert report.set_b[0].leg == LEG_DEAD_HOLDER
    assert report.set_b[0].job_admission_state == AdmissionState.ACTIVE.value
    assert report.set_b[0].death_reason == DEATH_TERMINAL_STATUS
    assert report.set_a == []
    assert report.reclaimed == 1
    assert lock_id not in _lock_ids(engine)


def test_leg2_frozen_running_holder_is_reclaimed_on_the_second_sample(engine, lock_repo):
    """LEG 2, DEAD-2 arm (THE WEDGE): a FROZEN ``running`` holder with
    zero checkpoint writes, zero live descendants and no worker claim is
    proved dead by TWO samples — never by age."""
    holder, job_id, lock_id = _frozen_wedge(engine)

    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)

    first = evaluator.run_once()
    assert first.reclaimed == 0, "a single sample never proves death"
    assert _hold_tokens(first) == [HOLDER_PROGRESS_WITNESS_PENDING]
    assert lock_id in _lock_ids(engine)

    second = evaluator.run_once()
    assert [c.lock_id for c in second.set_b] == [lock_id], (
        "the frozen wedge must be enumerated in SET B on the second sample"
    )
    assert second.set_b[0].death_reason == DEATH_FROZEN_NO_PROGRESS
    assert second.reclaimed == 1
    assert lock_id not in _lock_ids(engine)


def test_idle_and_queued_holders_are_not_free_while_frozen_without_evidence(engine, lock_repo):
    """The ``_LIVE_INSTANCE_NOT_EXISTS_GUARD`` blind spot: ``idle`` /
    ``queued`` holders are NOT dead by status. They need the SAME
    two-sample evidence, and a first sample HOLDS them."""
    for status in ("idle", "queued"):
        holder = _seed_instance(engine, status=status)
        job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
        _seed_task(engine, job_id=job_id, instance_id=holder, worker_id=None)
        lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

        evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)
        first = evaluator.run_once()
        assert first.reclaimed == 0, f"{status} holder must HOLD on one sample"
        assert lock_id in _lock_ids(engine)

        second = evaluator.run_once()
        assert second.reclaimed == 1, (
            f"{status} holder with no progress/descendants/claim is FROZEN "
            "and must be reclaimed on the second sample"
        )
        assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# DEAD-2 negative legs — one per evidence leg
# ─────────────────────────────────────────────────────────────────────


def test_progress_between_samples_keeps_the_holder_alive(engine, lock_repo):
    """One checkpoint write between the samples = PROGRESS = alive."""
    holder, job_id, lock_id = _frozen_wedge(engine)
    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)

    evaluator.run_once()  # sample 1
    _seed_checkpoint(engine, instance_id=holder)  # the holder works
    second = evaluator.run_once()  # sample 2 — fingerprint moved

    assert second.reclaimed == 0
    assert _hold_tokens(second) == [HOLDER_PROGRESSING]
    assert lock_id in _lock_ids(engine)


def test_live_descendant_keeps_the_holder_alive(engine, lock_repo):
    """A non-terminal descendant is a live mission member."""
    holder, job_id, lock_id = _frozen_wedge(engine)
    _seed_instance(engine, status=InstanceStatus.RUNNING.value, parent_id=holder)

    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)
    evaluator.run_once()
    second = evaluator.run_once()

    assert second.reclaimed == 0
    assert _hold_tokens(second) == [HOLDER_HAS_LIVE_DESCENDANTS]
    assert lock_id in _lock_ids(engine)


def test_claimed_task_keeps_the_holder_alive(engine, lock_repo):
    """A worker claim on the backing task is a live worker."""
    holder, job_id, lock_id = _frozen_wedge(engine)
    # The claim arrives after the wedge seeded (an unclaimed PENDING task
    # becomes a RUNNING claimed one).
    with Session(engine) as session:
        task = session.exec(
            __import__("sqlmodel").select(Task).where(Task.work_id == job_id)
        ).one()
        task.worker_id = "worker-9"
        task.status = TaskStatus.RUNNING.value
        session.add(task)
        session.commit()

    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)
    evaluator.run_once()
    second = evaluator.run_once()

    assert second.reclaimed == 0
    assert _hold_tokens(second) == [HOLDER_CLAIMED]


def test_missing_claim_witness_is_refused_with_its_exact_token(engine, lock_repo):
    """No backing task row ⇒ the claim witness is ABSENT ⇒ REFUSE."""
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)
    # NOTE: no task row seeded — the witness is missing.

    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)
    report = evaluator.run_once()

    assert _tokens(report) == [REFUSAL_CLAIM_WITNESS_MISSING]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_unreadable_progress_is_refused_with_its_exact_token(engine, lock_repo, monkeypatch):
    """A failed checkpoint read refuses toward HOLD — 'zero writes' can
    never be asserted over blind data."""
    holder, job_id, lock_id = _frozen_wedge(engine)

    def _boom(_self, instance_ids):
        raise RuntimeError("checkpoint read exploded")

    monkeypatch.setattr(
        JobLockReclaimEvaluator, "_read_checkpoint_fingerprints", _boom
    )
    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert REFUSAL_PROGRESS_STATE_UNREADABLE in _tokens(report)
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 4 — idempotency
# ─────────────────────────────────────────────────────────────────────


def test_reclaim_is_idempotent(engine, lock_repo):
    """A second pass frees nothing more."""
    holder = _seed_instance(engine, status=InstanceStatus.ERROR.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)
    first = evaluator.run_once()
    assert first.reclaimed == 1
    assert lock_id not in _lock_ids(engine)

    second = evaluator.run_once()
    assert second.reclaimed == 0
    assert second.reclaimed_lock_ids == []
    assert second.set_b == []
    assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# 5 — the slot release is visible to the admission check
# ─────────────────────────────────────────────────────────────────────


def test_slot_release_is_visible_to_the_admission_check(engine, lock_repo):
    """Control leg: the slot is OCCUPIED before; after the reclaim the
    admission check takes it."""
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    _seed_lock(engine, job_id=job_id, instance_id=holder, lock_slot=0)

    assert (
        lock_repo.try_acquire_slot(
            "probe-before", "p1", "q1", "other-job", "other-inst", 0
        )
        is False
    ), "PRECONDITION: slot 0 must be occupied while the lock row exists"

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()
    assert report.reclaimed == 1
    assert report.slots_verified == 1, (
        "the slot release must be proven INSIDE the reclaim transaction"
    )

    assert (
        lock_repo.try_acquire_slot(
            "probe-after", "p1", "q1", "other-job", "other-inst", 0
        )
        is True
    ), "the admission check must be able to take the released slot"


# ─────────────────────────────────────────────────────────────────────
# 6 — report-only mode
# ─────────────────────────────────────────────────────────────────────


def test_report_only_mode_reclaims_nothing(engine, lock_repo):
    """The gate OFF ⇒ enumerate + free NOTHING."""
    holder = _seed_instance(engine, status=InstanceStatus.TERMINATED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=False).run_once()

    assert report.mode == MODE_REPORT_ONLY
    assert [c.lock_id for c in report.set_b] == [lock_id]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


async def test_sweep_logs_the_enumeration_and_frees_nothing(engine, lock_repo, caplog):
    """The sweep tick logs the enumeration (ids included) and leaves the
    wedge lock in place (report-only)."""
    holder = _seed_instance(engine, status=InstanceStatus.TERMINATED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    manager = JobLockManager(lock_repo=lock_repo, reclaim_enabled=False)
    sweep = JobLockSweepService(job_lock_manager=manager, interval_seconds=1)

    with caplog.at_level(logging.INFO, logger="daemon.services.job_lock_sweep"):
        cleared = await sweep.sweep_once()

    assert cleared == 0, "the shipped lane must not free a live-job lock"
    assert lock_id in _lock_ids(engine)
    assert "holder-derived reclaim" in caplog.text
    assert "mode=report_only" in caplog.text
    assert lock_id in caplog.text


# ─────────────────────────────────────────────────────────────────────
# 7 — queue scoping + the misaligned row
# ─────────────────────────────────────────────────────────────────────


def test_queue_scoped_reclaim_touches_no_other_queue(engine, lock_repo):
    dead = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    q1_job = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=dead, queue_id="q1")
    q1_lock = _seed_lock(engine, job_id=q1_job, instance_id=dead, queue_id="q1")

    alive = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    q2_job = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=alive, queue_id="q2")
    q2_lock = _seed_lock(engine, job_id=q2_job, instance_id=alive, queue_id="q2")

    report = JobLockReclaimEvaluator(
        engine, reclaim_enabled=True, project_id="p1", queue_id="q1"
    ).run_once()

    assert report.population == 1
    assert report.reclaimed == 1
    assert q1_lock not in _lock_ids(engine, queue_id="q1")
    assert q2_lock in _lock_ids(engine, queue_id="q2")


def test_misaligned_lock_row_is_refused_with_its_exact_token(engine, lock_repo):
    dead = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(
        engine, admission_state=AdmissionState.ACTIVE.value,
        instance_id=dead, queue_id="q2",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=dead, queue_id="q1")

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert _tokens(report) == [REFUSAL_LOCK_QUEUE_MISMATCH]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine, queue_id="q1")


# ─────────────────────────────────────────────────────────────────────
# The remaining named refusal tokens
# ─────────────────────────────────────────────────────────────────────


def test_missing_holder_row_is_refused_with_its_exact_token(engine, lock_repo):
    job_id = _seed_job(
        engine, admission_state=AdmissionState.ACTIVE.value,
        instance_id="inst-that-does-not-exist",
    )
    lock_id = _seed_lock(engine, job_id=job_id, instance_id="inst-that-does-not-exist")

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert _tokens(report) == [REFUSAL_HOLDER_STATE_MISSING]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_unreadable_holder_population_is_refused(engine, lock_repo, monkeypatch):
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    def _boom(_self, instance_ids):
        raise RuntimeError("holder read exploded")

    monkeypatch.setattr(JobLockReclaimEvaluator, "_read_holder_population", _boom)
    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert _tokens(report) == [REFUSAL_HOLDER_STATE_UNREADABLE]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_unknown_job_state_is_refused_with_its_exact_token(engine, lock_repo):
    dead = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(engine, admission_state="bogus-state", instance_id=dead)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=dead)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert _tokens(report) == [REFUSAL_JOB_STATE_UNKNOWN]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_lock_without_a_holder_is_refused_with_its_exact_token(engine, lock_repo):
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=None)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert _tokens(report) == [REFUSAL_HOLDER_NOT_RECORDED]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_job_owned_by_another_instance_is_refused(engine, lock_repo):
    dead = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    other = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=other)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=dead)

    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert _tokens(report) == [REFUSAL_JOB_OWNER_MISMATCH]
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_unreadable_population_degrades_the_run_and_frees_nothing(
    engine, lock_repo, monkeypatch
):
    holder = _seed_instance(engine, status=InstanceStatus.COMPLETED.value)
    job_id = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    lock_id = _seed_lock(engine, job_id=job_id, instance_id=holder)

    def _boom(_self):
        raise RuntimeError("population read exploded")

    monkeypatch.setattr(JobLockReclaimEvaluator, "_read_lock_population", _boom)
    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert report.measurement == MEASUREMENT_DEGRADED
    assert report.enumeration_errors[0].startswith(
        ENUMERATION_ERROR_POPULATION_UNREADABLE
    )
    assert report.reclaimed == 0
    assert lock_id in _lock_ids(engine)


def test_empty_population_is_an_enumeration_error_never_a_pass(engine, lock_repo):
    """Zero locks ⇒ ENUMERATION ERROR + degraded, never 'nothing to do'."""
    report = JobLockReclaimEvaluator(engine, reclaim_enabled=True).run_once()

    assert report.measurement == MEASUREMENT_DEGRADED
    assert report.enumeration_errors == [ENUMERATION_ERROR_EMPTY_POPULATION]
    assert report.population == 0
    assert report.reclaimed == 0


# ─────────────────────────────────────────────────────────────────────
# The arming lever
# ─────────────────────────────────────────────────────────────────────


def test_arming_gate_is_registered_and_defaults_off():
    from daemon.services.job_lock_reclaim import (
        JOB_LOCK_RECLAIM_ENV_VAR,
        JOB_LOCK_RECLAIM_MANAGED_KEY,
    )
    from daemon.services.settings_service import MANAGED_KEYS

    spec = MANAGED_KEYS[JOB_LOCK_RECLAIM_MANAGED_KEY]
    assert spec.default is False, "the first release is REPORT-ONLY"
    assert spec.value_type == "bool"
    assert spec.env_var == JOB_LOCK_RECLAIM_ENV_VAR
    assert spec.config_path is None, "the gate is DB/ENV-only"
    assert spec.requires_restart is True, "resolved at BOOT"


def test_resolve_reclaim_enabled_defaults_to_off(monkeypatch):
    from daemon.services.job_lock_reclaim import resolve_reclaim_enabled

    monkeypatch.delenv("JOB_LOCK_RECLAIM_ENABLED", raising=False)
    assert resolve_reclaim_enabled(None) is False


def test_resolve_reclaim_enabled_reads_the_env_tier(monkeypatch):
    """Accepted spelling is the managed-key bool contract: ``true``."""
    from daemon.services.job_lock_reclaim import resolve_reclaim_enabled

    monkeypatch.setenv("JOB_LOCK_RECLAIM_ENABLED", "true")
    assert resolve_reclaim_enabled(None) is True


def test_resolve_reclaim_enabled_refuses_a_non_bool_spelling(monkeypatch):
    """``1`` is NOT a bool spelling for a managed key — stays OFF."""
    from daemon.services.job_lock_reclaim import resolve_reclaim_enabled

    monkeypatch.setenv("JOB_LOCK_RECLAIM_ENABLED", "1")
    assert resolve_reclaim_enabled(None) is False


def test_manager_defaults_to_report_only(engine, lock_repo, monkeypatch):
    monkeypatch.delenv("JOB_LOCK_RECLAIM_ENABLED", raising=False)
    manager = JobLockManager(lock_repo=lock_repo)
    assert manager.reclaim_enabled is False
    assert manager.reclaim_evaluator.reclaim_enabled is False


def test_one_holder_with_two_locks_is_sampled_once_per_pass(engine, lock_repo):
    """A holder holding TWO slots must be sampled ONCE per pass.

    Regression pin: the two-sample store advances inside the verdict, so a
    per-lock verdict call would compare the fingerprint against the sample
    the same pass just wrote — a FALSE "no progress" verdict on the first
    tick (a live holder's locks freed early). Both locks must survive the
    first sample and be reclaimed together on the second.
    """
    holder = _seed_instance(engine, status=InstanceStatus.RUNNING.value)
    job_a = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    _seed_task(engine, job_id=job_a, instance_id=holder, worker_id=None)
    lock_a = _seed_lock(engine, job_id=job_a, instance_id=holder, lock_slot=0)

    job_b = _seed_job(engine, admission_state=AdmissionState.ACTIVE.value, instance_id=holder)
    _seed_task(engine, job_id=job_b, instance_id=holder, worker_id=None)
    lock_b = _seed_lock(engine, job_id=job_b, instance_id=holder, lock_slot=1)

    evaluator = JobLockReclaimEvaluator(engine, reclaim_enabled=True)

    first = evaluator.run_once()
    assert first.reclaimed == 0, (
        "the FIRST sample must never free either lock (a per-lock verdict "
        "call would false-fire here)"
    )
    assert {lock_a, lock_b} <= _lock_ids(engine)

    second = evaluator.run_once()
    assert second.reclaimed == 2, "both locks of the frozen holder free together"
    assert lock_a not in _lock_ids(engine)
    assert lock_b not in _lock_ids(engine)
