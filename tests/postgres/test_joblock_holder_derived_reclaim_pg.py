"""PostgreSQL coverage for the holder-derived job-lock reclaim criterion.

Seam ``job-lock-reaper-act`` (``daemon/services/job_lock_reclaim.py`` +
``LockRepository.reclaim_locks``). The SQLite acceptance suite
(``tests/unit/job_queue/test_joblock_holder_derived_reclaim.py``) pins
the criterion; this module pins the two things only REAL PostgreSQL
can prove:

1. The reclaim transaction COMMITS under the PROD-shape deferred
   constraint triggers (verbatim DDL — see ``PROD_TRIGGER_DDL``). The
   reclaim only DELETEs ``job_locks`` rows (``trg_job_locks_active_guard``
   fires on INSERT OR UPDATE only, so a DELETE is inert), and its
   in-transaction slot-visibility check is a READ — never a probe
   INSERT, which would queue a deferred trigger event for a LEG-1
   (terminal-job) candidate and abort the transaction at COMMIT.

2. The SLOT RELEASE is visible to the queue's admission check after
   commit (``LockRepository.try_acquire_slot`` takes the freed slot).

3. THE HAZARD PIN (for the arming ceremony, NOT a bug in this lane):
   once a LEG-2 reclaim frees the lock of a still-``active`` JobItem,
   the JobItem has no ``job_locks`` row. A later re-arm of that job to
   ``admission_state='active'`` is then REJECTED by
   ``trg_job_queue_items_active_lock_guard`` ("admission_state=active
   requires a job_locks row"). The lane is REPORT-ONLY by default, so
   nothing can hit this today — the pin exists so the arming ceremony
   owns the decision with the failure mode in view.

Run::

    uv run python -m pytest tests/postgres/test_joblock_holder_derived_reclaim_pg.py \\
        -m postgres --override-ini="addopts="

The ``pg_engine`` fixture in ``tests/postgres/conftest.py`` skips the
entire module cleanly when PostgreSQL is not reachable.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlmodel import Session

# Register every model on ``SQLModel.metadata`` BEFORE ``create_all``
# (mirrors ``test_joblock_release_scope_w1_pg.py``).
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.models import (
    AdmissionState,
    JobItem,
    JobLock,
    JobQueue,
    QueueType,
)
from daemon.repositories.project.models import Project
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services import job_lock_reclaim
from daemon.services.job_lock_reclaim import (
    HOLDER_HAS_LIVE_WORK,
    LEG_DEAD_HOLDER,
    LEG_TERMINAL_JOB,
    JobLockReclaimEvaluator,
)

pytestmark = pytest.mark.postgres

_PROJ = "jlr-proj"
_QUEUE = "jlr-queue"


# =============================================================================
# PROD-shape trigger DDL — verbatim from daemon/manager.py:5536-5541
# (copied from tests/postgres/test_joblock_release_scope_w1_pg.py, NOT
# imported: test modules here intentionally duplicate the DDL so each
# pins the exact PROD shape it validates under).
# =============================================================================
PROD_TRIGGER_DDL: tuple[str, ...] = (
    (
        "CREATE OR REPLACE FUNCTION job_queue_items_active_lock_guard() "
        "RETURNS TRIGGER AS $$ BEGIN "
        "  IF NEW.admission_state = 'active' AND NEW.job_type != 'message' THEN "
        "    IF NOT EXISTS (SELECT 1 FROM job_locks WHERE instance_id = NEW.instance_id) THEN "
        "      RAISE EXCEPTION 'admission_state=active requires a job_locks row "
        "        (instance_id=%)', NEW.instance_id "
        "        USING ERRCODE = 'integrity_constraint_violation'; "
        "    END IF; "
        "  END IF; RETURN NEW; END; $$ LANGUAGE plpgsql"
    ),
    (
        "CREATE OR REPLACE FUNCTION job_locks_active_guard() "
        "RETURNS TRIGGER AS $$ BEGIN "
        "  IF NOT EXISTS ("
        "    SELECT 1 FROM job_queue_items "
        "    WHERE instance_id = NEW.instance_id "
        "      AND admission_state = 'active' "
        "      AND deleted_at IS NULL"
        "  ) THEN "
        "    RAISE EXCEPTION 'job_locks row requires admission_state=active "
        "      (instance_id=%)', NEW.instance_id "
        "      USING ERRCODE = 'integrity_constraint_violation'; "
        "  END IF; RETURN NEW; END; $$ LANGUAGE plpgsql"
    ),
    "DROP TRIGGER IF EXISTS trg_job_queue_items_active_lock_guard ON job_queue_items",
    "DROP TRIGGER IF EXISTS trg_job_locks_active_guard ON job_locks",
    (
        "CREATE CONSTRAINT TRIGGER trg_job_queue_items_active_lock_guard "
        "AFTER INSERT OR UPDATE OF admission_state ON job_queue_items "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION "
        "job_queue_items_active_lock_guard()"
    ),
    (
        "CREATE CONSTRAINT TRIGGER trg_job_locks_active_guard "
        "AFTER INSERT OR UPDATE ON job_locks "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION "
        "job_locks_active_guard()"
    ),
)


@pytest.fixture
def quiet_bus(monkeypatch):
    """The (h) bus gate — a QUIET bus (0 pending watchers)."""

    class _QuietBus:
        async def pending_watchers(self, source_task_id: str):
            return []

    monkeypatch.setattr(
        job_lock_reclaim, "get_dependency_bus", lambda: _QuietBus()
    )
    return _QuietBus()


@pytest.fixture
def trigger_engine(pg_engine):
    """The PG engine with the PROD-shape trigger suite installed."""
    with pg_engine.begin() as conn:
        for ddl in PROD_TRIGGER_DDL:
            conn.execute(text(ddl))
    yield pg_engine


# =============================================================================
# Seeding
# =============================================================================


def _ensure_project_and_queue(engine) -> None:
    with Session(engine) as session:
        if session.get(Project, _PROJ) is None:
            session.add(
                Project(
                    project_id=_PROJ,
                    name=_PROJ,
                    project_type="system",
                    status="active",
                    job_queue_paused=False,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    updated_at=datetime.now(timezone.utc).isoformat(),
                )
            )
        if session.get(JobQueue, _QUEUE) is None:
            session.add(
                JobQueue(
                    queue_id=_QUEUE,
                    project_id=_PROJ,
                    queue_name=_QUEUE,
                    queue_name_lower=_QUEUE,
                    queue_type=QueueType.FIFO.value,
                    concurrency_limit=2,
                    is_system=True,
                    is_paused=False,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    updated_at=datetime.now(timezone.utc).isoformat(),
                )
            )
        session.commit()


def _seed_instance(engine, *, status: str) -> str:
    instance_id = f"jlr-inst-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="jlr-agent",
                agent_dir="/tmp/jlr-agent",
                status=status,
                version=1,
                instance_metadata={},
            )
        )
        session.commit()
    return instance_id


def _seed_active_message_job(engine, *, instance_id: str) -> str:
    """An ``admission_state='active'``, ``job_type='message'`` JobItem.

    ``job_type='message'`` keeps ``trg_job_queue_items_active_lock_guard``
    out of the seeding path (the trigger excludes message jobs).
    """
    job_id = f"jlr-job-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="jlr-agent",
                agent_dir="/tmp/jlr-agent",
                message="holder-derived reclaim PG test",
                source="api",
                project_id=_PROJ,
                queue_id=_QUEUE,
                priority=5,
                admission_state=AdmissionState.ACTIVE.value,
                created_at=datetime.now(timezone.utc).isoformat(),
                instance_id=instance_id,
                job_type="message",
                retry_count=0,
                version=1,
            )
        )
        session.commit()
    return job_id


def _acquire_lock(engine, *, instance_id: str, job_id: str, slot: int = 0) -> str:
    """Insert a lock row while the JobItem is still ACTIVE (the trigger's
    requirement at COMMIT)."""
    lock_id = f"jlr-lock-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            JobLock(
                lock_id=lock_id,
                project_id=_PROJ,
                queue_id=_QUEUE,
                job_id=job_id,
                instance_id=instance_id,
                lock_slot=slot,
                acquired_at=datetime.now(timezone.utc).isoformat(),
            )
        )
        session.commit()
    return lock_id


def _terminalize_job(engine, job_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE job_queue_items SET admission_state = 'done' "
                "WHERE job_id = :job_id"
            ),
            {"job_id": job_id},
        )


def _terminalize_instance(engine, instance_id: str, status: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE instances SET status = :status WHERE instance_id = :iid"),
            {"status": status, "iid": instance_id},
        )


def _lock_ids(engine) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT lock_id FROM job_locks "
                "WHERE project_id = :project_id AND queue_id = :queue_id"
            ),
            {"project_id": _PROJ, "queue_id": _QUEUE},
        ).fetchall()
    return {r[0] for r in rows}


# =============================================================================
# 1 + 2 — the reclaim commits under the PROD triggers, then the slot is free
# =============================================================================


async def test_leg2_dead_holder_reclaim_commits_under_prod_triggers_pg(
    trigger_engine,
    quiet_bus,
) -> None:
    """LEG 2 on REAL PG: the lock of a live job with a dead holder is
    reclaimed, the transaction COMMITS under the deferred triggers, and
    the queue's admission check can take the released slot."""
    _ensure_project_and_queue(trigger_engine)
    dead = _seed_instance(trigger_engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_active_message_job(trigger_engine, instance_id=dead)
    lock_id = _acquire_lock(trigger_engine, instance_id=dead, job_id=job_id, slot=0)
    # The job's work is DONE (the (h) zombie predicate's JOIN arm).
    _seed_terminal_task(trigger_engine, job_id=job_id, instance_id=dead)
    # The holder dies AFTER the lock was acquired (the wedge shape).
    _terminalize_instance(trigger_engine, dead, InstanceStatus.TERMINATED.value)

    repo = LockRepository(trigger_engine)
    assert repo.try_acquire_slot(
        "probe-before", _PROJ, _QUEUE, "other-job", "other-inst", 0
    ) is False, "PRECONDITION: slot 0 is occupied"

    evaluator = JobLockReclaimEvaluator(trigger_engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    assert [c.lock_id for c in report.set_b] == [lock_id]
    assert report.set_b[0].leg == LEG_DEAD_HOLDER
    assert report.reclaimed == 1
    assert report.slots_verified == 1
    assert lock_id not in _lock_ids(trigger_engine), (
        "the reclaim must COMMIT under the PROD triggers (a DELETE queues no "
        "trigger event; the in-transaction check is a READ, never a probe "
        "INSERT)"
    )
    assert repo.try_acquire_slot(
        "probe-after", _PROJ, _QUEUE, "other-job", "other-inst", 0
    ) is True, "the released slot must be visible to the admission check"


async def test_leg1_terminal_job_reclaim_pg(trigger_engine, quiet_bus) -> None:
    """LEG 1 on REAL PG: a terminal JobItem's lock with a dead holder is
    reclaimed — and the transaction still commits (the lock DELETE queues
    no ``trg_job_locks_active_guard`` event)."""
    _ensure_project_and_queue(trigger_engine)
    holder = _seed_instance(trigger_engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_active_message_job(trigger_engine, instance_id=holder)
    lock_id = _acquire_lock(trigger_engine, instance_id=holder, job_id=job_id, slot=1)
    _terminalize_job(trigger_engine, job_id)
    _terminalize_instance(trigger_engine, holder, InstanceStatus.COMPLETED.value)

    evaluator = JobLockReclaimEvaluator(trigger_engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    assert [c.lock_id for c in report.set_a] == [lock_id]
    assert report.set_a[0].leg == LEG_TERMINAL_JOB
    assert report.reclaimed == 1
    assert lock_id not in _lock_ids(trigger_engine)


def _seed_claimed_task(engine, *, job_id: str, instance_id: str) -> None:
    """A claimed backing task — the live-worker witness."""
    with Session(engine) as session:
        session.add(
            Task(
                work_id=job_id,
                task_type="process_message",
                instance_id=instance_id,
                status=TaskStatus.RUNNING.value,
                worker_id="pg-worker-1",
                is_deferred=False,
                is_background=False,
            )
        )
        session.commit()


def _seed_terminal_task(engine, *, job_id: str, instance_id: str) -> None:
    """A TERMINAL backing task — the (h) zombie predicate's JOIN arm.

    LEG 2 requires the JobItem's backing task to carry an ORGANIC
    terminal verdict (the job's work is DONE). A terminal task row is
    NOT a live task row, so the (h) instance-inflight probe stays
    empty and the holder can be proved dead.
    """
    with Session(engine) as session:
        session.add(
            Task(
                work_id=job_id,
                task_type="process_message",
                instance_id=instance_id,
                status=TaskStatus.COMPLETED.value,
                worker_id=None,
                is_deferred=False,
                is_background=False,
                completed_at=datetime.now(timezone.utc),
            )
        )
        session.commit()


async def test_alive_holder_is_never_reclaimed_pg(
    trigger_engine, quiet_bus
) -> None:
    """The holder-alive invariant holds on PG as well (claim witness)."""
    _ensure_project_and_queue(trigger_engine)
    alive = _seed_instance(trigger_engine, status=InstanceStatus.RUNNING.value)
    job_id = _seed_active_message_job(trigger_engine, instance_id=alive)
    lock_id = _acquire_lock(trigger_engine, instance_id=alive, job_id=job_id, slot=0)
    _seed_claimed_task(trigger_engine, job_id=job_id, instance_id=alive)

    evaluator = JobLockReclaimEvaluator(trigger_engine, reclaim_enabled=True)
    report = await evaluator.run_once()

    assert report.reclaimed == 0
    assert lock_id in _lock_ids(trigger_engine)
    assert [hold.token for hold in report.holds] == [HOLDER_HAS_LIVE_WORK]


# =============================================================================
# 3 — THE HAZARD PIN (for the arming ceremony, not a defect in this lane)
# =============================================================================


async def test_rearm_after_leg2_reclaim_is_rejected_by_the_active_lock_guard_pg(
    trigger_engine,
    quiet_bus,
) -> None:
    """HAZARD PIN — the PG trigger interaction the arming ceremony must own.

    After a LEG-2 reclaim the JobItem is still ``active`` but has NO
    ``job_locks`` row. Re-arming that job to ``active`` (a retry path
    UPDATE of ``admission_state``) is then REJECTED by
    ``trg_job_queue_items_active_lock_guard``. This is EXPECTED PG
    behaviour, pinned so the ceremony sees it: arming the reclaim for
    the wedge class requires a job-side story (finalize the stranded
    JobItem, or re-acquire a lock) — the reclaim deliberately does not
    invent one.

    NOTE: ``job_type='message'`` jobs are EXEMPT from that trigger (the
    PROD body carries ``NEW.job_type != 'message'``), so this pin seeds
    a TASK-kind job.
    """
    from sqlalchemy.exc import DBAPIError

    _ensure_project_and_queue(trigger_engine)
    holder = _seed_instance(trigger_engine, status=InstanceStatus.RUNNING.value)
    # Task-kind job (the trigger's target population).
    job_id = f"jlr-task-job-{uuid.uuid4().hex[:8]}"
    with Session(trigger_engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="jlr-agent",
                agent_dir="/tmp/jlr-agent",
                message="hazard pin",
                source="api",
                project_id=_PROJ,
                queue_id=_QUEUE,
                priority=5,
                admission_state=AdmissionState.ACTIVE.value,
                created_at=datetime.now(timezone.utc).isoformat(),
                instance_id=holder,
                job_type="task",
                retry_count=0,
                version=1,
            )
        )
        session.commit()
    lock_id = _acquire_lock(trigger_engine, instance_id=holder, job_id=job_id, slot=1)
    _seed_terminal_task(trigger_engine, job_id=job_id, instance_id=holder)
    _terminalize_instance(trigger_engine, holder, InstanceStatus.FAILED.value)

    evaluator = JobLockReclaimEvaluator(trigger_engine, reclaim_enabled=True)
    report = await evaluator.run_once()
    assert report.reclaimed == 1, "the LEG-2 reclaim itself succeeds"
    assert lock_id not in _lock_ids(trigger_engine)

    # The re-arm of the stranded job to 'active' now has no lock row.
    with pytest.raises(DBAPIError) as excinfo:
        with trigger_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE job_queue_items SET admission_state = 'queued' "
                    "WHERE job_id = :job_id"
                ),
                {"job_id": job_id},
            )
            conn.execute(
                text(
                    "UPDATE job_queue_items SET admission_state = 'active' "
                    "WHERE job_id = :job_id"
                ),
                {"job_id": job_id},
            )
    assert "requires a job_locks row" in str(excinfo.value), (
        "the PROD trigger's message must be visible in the rejection — the "
        "hazard pin documents the exact failure mode the arming ceremony "
        "must resolve"
    )
