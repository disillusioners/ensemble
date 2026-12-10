"""PEAK-HOURS claim gate (peak-claim-gate, 2026-12-10).

The peak-hours admission gate for the ``system_background_queue`` lane is
folded into the atomic claim's inner SELECT, keyed on the reserved queue
NAME (``system_background_queue``) via ``job_queue_items.job_id =
task.work_id -> job_queues.queue_id``. Key on the NAME, never on
queue_type. The background threshold conjunct stays byte-untouched.
"""

import contextlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import text

from daemon.repositories.task.models import TaskStatus, TaskType
from daemon.repositories.task.repository import TaskRepository
from daemon.services import peak_hours
from daemon.services.background_admission import BackgroundBound
from daemon.services.peak_hours import PeakVerdict, PeakWindow


# ── helpers ────────────────────────────────────────────────────────────────


def _now_str(offset_seconds: int = 0) -> str:
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f") + moment.strftime("%z")


def _insert_instance(engine, instance_id, project_id="proj-A", status="running"):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, version)
                VALUES
                    (:instance_id, :agent_id, :agent_dir, :status, :project_id,
                     :created_at, :updated_at, 1)
                """
            ),
            {
                "instance_id": instance_id,
                "agent_id": "developer",
                "agent_dir": "agents/developer",
                "status": status,
                "project_id": project_id,
                "created_at": now,
                "updated_at": now,
            },
        )


def _insert_task(engine, *, work_id=None, instance_id="test-instance",
                 status=TaskStatus.PENDING.value, is_background=False,
                 is_deferred=False, next_retry_at=None,
                 task_type=TaskType.PROCESS_MESSAGE.value,
                 created_at=None):
    work_id = work_id or str(uuid.uuid4())
    if created_at is None:
        created_at = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as conn:
        result = conn.execute(
            text(
                """
                INSERT INTO task (task_type, instance_id, message_id, status,
                                  retry_count, created_at, cancel_requested,
                                  retry_scheduled, work_id, is_deferred, is_background,
                                  next_retry_at)
                VALUES (:task_type, :instance_id, :message_id, :status,
                        :retry_count, :created_at, :cancel_requested,
                        :retry_scheduled, :work_id, :is_deferred, :is_background,
                        :next_retry_at)
                """
            ),
            {
                "task_type": task_type,
                "instance_id": instance_id,
                "message_id": str(uuid.uuid4()),
                "status": status,
                "retry_count": 0,
                "created_at": created_at,
                "cancel_requested": False,
                "retry_scheduled": False,
                "work_id": work_id,
                "is_deferred": is_deferred,
                "is_background": is_background,
                "next_retry_at": next_retry_at,
            },
        )
    return int(result.lastrowid), work_id


def _insert_queue(engine, *, queue_id, project_id="proj-A",
                  queue_name="system_background_queue", queue_type="parallel"):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queues
                    (queue_id, project_id, queue_name, queue_name_lower,
                     queue_type, concurrency_limit, is_system, is_paused,
                     description, created_at, updated_at)
                VALUES
                    (:queue_id, :project_id, :queue_name, :queue_name_lower,
                     :queue_type, :concurrency_limit, 0, 0,
                     NULL, :created_at, :updated_at)
                """
            ),
            {
                "queue_id": queue_id,
                "project_id": project_id,
                "queue_name": queue_name,
                "queue_name_lower": queue_name.lower(),
                "queue_type": queue_type,
                "concurrency_limit": 1,
                "created_at": now,
                "updated_at": now,
            },
        )


def _insert_job_item_peak(engine, *, job_id, instance_id, project_id="proj-A",
                          queue_id, admission_state="active", deleted_at=None):
    now = datetime.now(timezone.utc).isoformat()
    import json
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queue_items
                    (job_id, agent_id, agent_dir, message, source,
                     project_id, queue_id, priority, admission_state,
                     created_at, instance_id, job_type, retry_count,
                     metadata, deleted_at)
                VALUES
                    (:job_id, :agent_id, :agent_dir, :message, :source,
                     :project_id, :queue_id, :priority, :admission_state,
                     :created_at, :instance_id, :job_type, :retry_count,
                     :metadata, :deleted_at)
                """
            ),
            {
                "job_id": job_id,
                "agent_id": "developer",
                "agent_dir": "agents/developer",
                "message": "test",
                "source": "api",
                "project_id": project_id,
                "queue_id": queue_id,
                "priority": 0,
                "admission_state": admission_state,
                "created_at": now,
                "instance_id": instance_id,
                "job_type": "task",
                "retry_count": 0,
                "metadata": json.dumps({}),
                "deleted_at": deleted_at,
            },
        )


def _peak_verdict(hold):
    return PeakVerdict(
        hold=hold,
        decision="hold" if hold else "admit",
        reason="peak_hours" if hold else "none",
        window=None,
        local_hour=12 if hold else 10,
        hold_streak_seconds=0,
    )


@pytest.fixture(autouse=True)
def _reset_peak():
    peak_hours.reset_for_tests()
    yield
    peak_hours.reset_for_tests()


@pytest.fixture
def task_repository_factory(engine):
    def factory(hold):
        return TaskRepository(
            engine,
            background_bound_provider=lambda: BackgroundBound(
                value=10, source="db", pool=7
            ),
            peak_verdict_provider=lambda: _peak_verdict(hold),
        )
    return factory


# ── (a) inside peak: ordinary claimed, peak-gated stays pending ────────────


def test_inside_peak_claims_ordinary_not_peak_gated(engine, task_repository_factory):
    repo = task_repository_factory(True)
    # peak-gated task (oldest)
    inst_peak = f"inst-p-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst_peak)
    earlier = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=10)
    tid_peak, work_peak = _insert_task(engine, instance_id=inst_peak, is_background=False, created_at=earlier)
    qid = f"q-{uuid.uuid4().hex[:6]}"
    _insert_queue(engine, queue_id=qid, queue_name="system_background_queue")
    _insert_job_item_peak(engine, job_id=work_peak, instance_id=inst_peak, queue_id=qid)

    # ordinary task
    inst_ord = f"inst-o-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst_ord)
    tid_ord, work_ord = _insert_task(engine, instance_id=inst_ord, is_background=False)

    # oldest-first: peak inserted first; ensure created_at ordering by inserting peak first (done)
    claimed = repo.claim_pending_task("worker-1")
    assert claimed is not None
    assert claimed.id == tid_ord
    # peak stays pending
    with engine.begin() as conn:
        st = conn.execute(text("SELECT status FROM task WHERE id=:id"), {"id": tid_peak}).scalar()
    assert st == TaskStatus.PENDING.value


# ── (b) outside peak: peak-gated claimed (oldest-first) ────────────────────


def test_outside_peak_claims_peak_gated(engine, task_repository_factory):
    repo = task_repository_factory(False)
    inst_peak = f"inst-p-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst_peak)
    earlier = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=10)
    tid_peak, work_peak = _insert_task(engine, instance_id=inst_peak, is_background=False, created_at=earlier)
    qid = f"q-{uuid.uuid4().hex[:6]}"
    _insert_queue(engine, queue_id=qid, queue_name="system_background_queue")
    _insert_job_item_peak(engine, job_id=work_peak, instance_id=inst_peak, queue_id=qid)

    inst_ord = f"inst-o-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst_ord)
    tid_ord, work_ord = _insert_task(engine, instance_id=inst_ord, is_background=False)

    claimed = repo.claim_pending_task("worker-1")
    assert claimed is not None
    assert claimed.id == tid_peak


# ── (c) non-negotiable #7: other queues byte-identical ─────────────────────


def test_other_queues_byte_identical(engine):
    # Seed ONE set of non-peak-gated candidates.
    inst = f"inst-o-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst)
    tid_o, _ = _insert_task(engine, instance_id=inst, is_background=False,
                            created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=30))
    inst2 = f"inst-d-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst2)
    tid_d, _ = _insert_task(engine, instance_id=inst2, is_background=False, is_deferred=True,
                            created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=20))
    inst3 = f"inst-b-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst3)
    tid_b, _ = _insert_task(engine, instance_id=inst3, is_background=True,
                            created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=10))

    ids = [tid_o, tid_d, tid_b]

    def run(hold):
        repo = TaskRepository(
            engine,
            background_bound_provider=lambda: BackgroundBound(value=10, source="db", pool=7),
            peak_verdict_provider=lambda: _peak_verdict(hold),
        )
        return repo.claim_pending_task("worker-1")

    claimed_true = run(True)
    id_true = claimed_true.id if claimed_true is not None else None
    # reset tasks to pending for the second run
    with engine.begin() as conn:
        for tid in ids:
            conn.execute(text("UPDATE task SET status='pending', worker_id=NULL, started_at=NULL WHERE id=:id"), {"id": tid})
    claimed_false = run(False)
    id_false = claimed_false.id if claimed_false is not None else None

    idx_true = ids.index(id_true) if id_true in ids else None
    idx_false = ids.index(id_false) if id_false in ids else None
    assert idx_true == idx_false, (idx_true, idx_false)


# ── (d) receipts ───────────────────────────────────────────────────────────


def test_hold_receipt_at_warning(engine, caplog):
    caplog.set_level(logging.WARNING)
    repo = TaskRepository(
        engine,
        background_bound_provider=lambda: BackgroundBound(value=10, source="db", pool=7),
        peak_verdict_provider=lambda: _peak_verdict(True),
    )
    inst = f"inst-p-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst)
    tid, work = _insert_task(engine, instance_id=inst, is_background=False)
    qid = f"q-{uuid.uuid4().hex[:6]}"
    _insert_queue(engine, queue_id=qid, queue_name="system_background_queue")
    _insert_job_item_peak(engine, job_id=work, instance_id=inst, queue_id=qid)

    with caplog.at_level(logging.WARNING):
        claimed = repo.claim_pending_task("worker-1")
    assert claimed is None
    lines = [r.getMessage() for r in caplog.records if "event=peak_admission_decided" in r.getMessage()]
    assert lines, "expected a peak receipt"
    assert any("job_id=%s" % work in ln or work in ln for ln in lines)
    # level warning
    recs = [r for r in caplog.records if "event=peak_admission_decided" in r.getMessage()]
    assert any(r.levelno >= logging.WARNING for r in recs)


def test_admit_receipt_at_info(engine, caplog):
    repo = TaskRepository(
        engine,
        background_bound_provider=lambda: BackgroundBound(value=10, source="db", pool=7),
        peak_verdict_provider=lambda: _peak_verdict(False),
    )
    inst = f"inst-p-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst)
    tid, work = _insert_task(engine, instance_id=inst, is_background=False)
    qid = f"q-{uuid.uuid4().hex[:6]}"
    _insert_queue(engine, queue_id=qid, queue_name="system_background_queue")
    _insert_job_item_peak(engine, job_id=work, instance_id=inst, queue_id=qid)

    with caplog.at_level(logging.INFO):
        claimed = repo.claim_pending_task("worker-1")
    assert claimed is not None
    assert claimed.id == tid
    lines = [r.getMessage() for r in caplog.records if "event=peak_admission_decided" in r.getMessage()]
    assert lines
    assert any(work in ln for ln in lines)
    recs = [r for r in caplog.records if "event=peak_admission_decided" in r.getMessage()]
    assert all(r.levelno < logging.WARNING for r in recs)


def test_no_peak_receipt_when_no_peak_gated_candidate(engine, caplog):
    repo = TaskRepository(
        engine,
        background_bound_provider=lambda: BackgroundBound(value=10, source="db", pool=7),
        peak_verdict_provider=lambda: _peak_verdict(True),
    )
    inst = f"inst-o-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst)
    tid, work = _insert_task(engine, instance_id=inst, is_background=False)
    # no queue linkage

    with caplog.at_level(logging.DEBUG):
        claimed = repo.claim_pending_task("worker-1")
    assert claimed is not None
    lines = [r.getMessage() for r in caplog.records if "event=peak_admission_decided" in r.getMessage()]
    assert lines == []


# ── (e) provider raises -> claim proceeds ──────────────────────────────────


def test_provider_raises_claim_proceeds(engine, caplog):
    def raiser():
        raise RuntimeError("boom")

    repo = TaskRepository(
        engine,
        background_bound_provider=lambda: BackgroundBound(value=10, source="db", pool=7),
        peak_verdict_provider=raiser,
    )
    inst = f"inst-o-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst)
    tid, work = _insert_task(engine, instance_id=inst, is_background=False)

    with caplog.at_level(logging.WARNING):
        claimed = repo.claim_pending_task("worker-1")
    assert claimed is not None
    assert claimed.id == tid
    # a warning emitted
    assert any("peak_admission_verdict_unavailable" in r.getMessage() or "unavailable" in r.getMessage() for r in caplog.records)


# ── (f) static pin ─────────────────────────────────────────────────────────


def test_static_pin_conjunct_present():
    src = Path("daemon/repositories/task/repository.py").read_text(encoding="utf-8")
    assert ":peak_holds" in src
    assert ":peak_gated_queue_name" in src
    assert "job_queue_items _pk" in src
    assert "job_queues _pkq" in src
    # background disjunct unchanged
    assert "task.is_background = :is_background_false" in src
    assert "OR ({background_witness_sql}) <= :background_bound" in src


# ── (g) regression handled by invocation ────────────────────────────────────


# ── HOLD receipt gated on peak_holds (re-brief fix) ────────────────────────


def test_no_peak_receipt_when_blocked_by_queue_guard_outside_peak(engine, caplog):
    repo = TaskRepository(
        engine,
        background_bound_provider=lambda: BackgroundBound(value=10, source="db", pool=7),
        peak_verdict_provider=lambda: _peak_verdict(False),
    )
    inst = f"inst-p-{uuid.uuid4().hex[:6]}"
    _insert_instance(engine, inst)
    tid, work = _insert_task(engine, instance_id=inst, is_background=False)
    qid = f"q-{uuid.uuid4().hex[:6]}"
    _insert_queue(engine, queue_id=qid, queue_name="system_background_queue")
    _insert_job_item_peak(
        engine, job_id=work, instance_id=inst, queue_id=qid,
        admission_state="queued",
    )

    with caplog.at_level(logging.DEBUG):
        claimed = repo.claim_pending_task("worker-1")
    assert claimed is None
    lines = [r.getMessage() for r in caplog.records if "event=peak_admission_decided" in r.getMessage()]
    assert lines == []
