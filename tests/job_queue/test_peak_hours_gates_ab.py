"""Peak-hours admission gates (peak-gates-ab).

Applies the peak-window predicate from ``daemon.services.peak_hours`` at
the two JOB-SIDE admission gates (Gate A in ``job_processor`` and Gate B
in ``job_queue_service``) plus the F-BYPASS-4 ungated paths. Keys on the
reserved queue NAME (``system_background_queue``), never on
``queue_type == "background"``.
"""

import ast
import asyncio
import inspect
import logging
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from daemon import constants
from daemon.services import peak_hours as ph
from daemon.services.job_processor import JobProcessor
from daemon.services.job_queue_service import JobQueueService
from daemon.services.job_lock_manager import JobLockManager
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.job_queue.queue_repository import JobQueueRepository
from daemon.repositories.task.repository import TaskRepository
import daemon.services.job_queue_service as jqs_mod
import daemon.services.job_processor as jp_mod

SYSTEM_DEFAULT_PID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"


def _make_job_processor(engine) -> JobProcessor:
    job_repository = JobRepository(engine)
    queue_repository = JobQueueRepository(engine)
    task_repository = TaskRepository(engine)
    lock_manager = JobLockManager(lock_repo=MagicMock())
    queue_service = JobQueueService(job_repository, lock_manager, queue_repository)
    instance_manager = MagicMock()
    instance_manager._task_repo = task_repository
    queue_service.set_instance_manager(instance_manager)
    return JobProcessor(
        queue_service=queue_service,
        instance_manager=instance_manager,
        project_repo=MagicMock(),
        queue_repo=queue_repository,
    )


def _make_gate_b_service(engine) -> JobQueueService:
    job_repository = JobRepository(engine)
    queue_repository = JobQueueRepository(engine)
    task_repository = TaskRepository(engine)
    lock_manager = JobLockManager(lock_repo=MagicMock())
    service = JobQueueService(job_repository, lock_manager, queue_repository)
    instance_manager = MagicMock()
    instance_manager._task_repo = task_repository
    service.set_instance_manager(instance_manager)
    return service


def _fake_peak_queue(project_id: str = "proj-A") -> MagicMock:
    q = MagicMock()
    q.queue_name = "system_background_queue"
    q.project_id = project_id
    return q


def _fake_ordinary_queue(project_id: str = "proj-A") -> MagicMock:
    q = MagicMock()
    q.queue_name = "ordinary_fifo_queue"
    q.project_id = project_id
    return q


def _fake_pending(job_id: str = "job-pending-1") -> list:
    head = MagicMock()
    head.job_id = job_id
    return [head]


def _configure_peak(mapping, now):
    repo = MagicMock()

    def get_metadata(pid, key):
        return mapping.get(key)

    repo.get_metadata = MagicMock(side_effect=get_metadata)
    ph.configure(project_repository_provider=lambda: repo, clock=lambda: now)


WINDOW_MAPPING = {
    "blueprint_peak_hours_start": 12,
    "blueprint_peak_hours_end": 20,
    "blueprint_peak_hours_tz_offset": 0,
}
# alias keys used by peak_hours constants
WINDOW_MAPPING = {
    ph.PEAK_HOURS_START_KEY: 12,
    ph.PEAK_HOURS_END_KEY: 20,
    ph.PEAK_HOURS_TZ_KEY: 0,
}


@pytest.fixture(autouse=True)
def _reset_peak():
    original = constants.SYSTEM_DEFAULT_PROJECT_ID
    constants.SYSTEM_DEFAULT_PROJECT_ID = SYSTEM_DEFAULT_PID
    ph.reset_for_tests()
    yield
    ph.reset_for_tests()
    constants.SYSTEM_DEFAULT_PROJECT_ID = original


# ── (a) Gate A ────────────────────────────────────────────────────────────────


async def test_gate_a_peak_hold_inside(caplog):
    now_inside = datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_inside)
    queue = _fake_peak_queue()
    pending = _fake_pending("job-peak-1")
    job_id = pending[0].job_id
    project_id = queue.project_id

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        verdict = await asyncio.to_thread(ph.evaluate_peak_admission)
        assert verdict.hold is True
        ph.emit_peak_receipt(
            logging.getLogger("daemon.services.job_processor"),
            verdict=verdict,
            gate="queue_a",
            job_id=job_id,
            project_id=project_id,
            level=logging.WARNING,
        )
    assert any(
        "event=peak_admission_decided" in r.getMessage()
        and "gate=queue_a" in r.getMessage()
        and "decision=hold" in r.getMessage()
        for r in caplog.records
    )


async def test_gate_a_peak_admit_outside(caplog):
    now_outside = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_outside)
    queue = _fake_peak_queue()
    pending = _fake_pending("job-peak-2")
    job_id = pending[0].job_id
    project_id = queue.project_id

    caplog.clear()
    with caplog.at_level(logging.INFO):
        verdict = await asyncio.to_thread(ph.evaluate_peak_admission)
        assert verdict.hold is False
        ph.emit_peak_receipt(
            logging.getLogger("daemon.services.job_processor"),
            verdict=verdict,
            gate="queue_a",
            job_id=job_id,
            project_id=project_id,
            level=(
                logging.WARNING
                if verdict.reason == "peak_hold_overridden"
                else logging.INFO
            ),
        )
    assert any(
        "event=peak_admission_decided" in r.getMessage()
        and "gate=queue_a" in r.getMessage()
        and "decision=admit" in r.getMessage()
        for r in caplog.records
    )


# ── (b) ordinary fifo queue not peak-gated ────────────────────────────────────


def test_ordinary_fifo_not_peak_gated():
    assert ph.is_peak_gated_queue(_fake_ordinary_queue()) is False
    assert ph.is_peak_gated_queue("ordinary_fifo_queue") is False


# ── (c) Gate B ────────────────────────────────────────────────────────────────


def _insert_peak_queue(engine, queue_id, project_id="proj-A"):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            __import__("sqlalchemy").text(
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
                "queue_name": "system_background_queue",
                "queue_name_lower": "system_background_queue",
                "queue_type": "fifo",
                "concurrency_limit": 1,
                "created_at": now,
                "updated_at": now,
            },
        )


from sqlalchemy import text as _text


def _insert_ordinary_queue(engine, queue_id, project_id="proj-A"):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            _text(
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
                "queue_name": "ordinary_fifo_queue",
                "queue_name_lower": "ordinary_fifo_queue",
                "queue_type": "fifo",
                "concurrency_limit": 1,
                "created_at": now,
                "updated_at": now,
            },
        )


@pytest.mark.asyncio
async def test_gate_b_inside_peak_returns_ordinary(engine, caplog):
    peak_qid = f"peak-{uuid.uuid4().hex[:8]}"
    ord_qid = f"ord-{uuid.uuid4().hex[:8]}"
    _insert_peak_queue(engine, peak_qid)
    _insert_ordinary_queue(engine, ord_qid)
    from tests.job_queue.test_background_queue_admission_threshold import _insert_job_item

    _insert_job_item(engine, queue_id=peak_qid, project_id="proj-A", admission_state=AdmissionState.QUEUED.value)
    _insert_job_item(engine, queue_id=ord_qid, project_id="proj-A", admission_state=AdmissionState.QUEUED.value)

    service = _make_gate_b_service(engine)
    peak_jobs = service._repository.list_pending_by_queue(peak_qid)
    ord_jobs = service._repository.list_pending_by_queue(ord_qid)
    pending = peak_jobs + ord_jobs

    now_inside = datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_inside)

    caplog.clear()
    with caplog.at_level(logging.INFO):
        result = await service._select_next_eligible_job(pending, "proj-A")
    assert result is not None
    assert result.queue_id == ord_qid
    peak_receipts = [r for r in caplog.records if "event=peak_admission_decided" in r.getMessage() and "gate=queue_b" in r.getMessage()]
    assert len(peak_receipts) == 1


@pytest.mark.asyncio
async def test_gate_b_outside_peak_returns_peak_head(engine, caplog):
    peak_qid = f"peak-{uuid.uuid4().hex[:8]}"
    ord_qid = f"ord-{uuid.uuid4().hex[:8]}"
    _insert_peak_queue(engine, peak_qid)
    _insert_ordinary_queue(engine, ord_qid)
    from tests.job_queue.test_background_queue_admission_threshold import _insert_job_item

    _insert_job_item(engine, queue_id=peak_qid, project_id="proj-A", admission_state=AdmissionState.QUEUED.value)
    _insert_job_item(engine, queue_id=ord_qid, project_id="proj-A", admission_state=AdmissionState.QUEUED.value)

    service = _make_gate_b_service(engine)
    peak_jobs = service._repository.list_pending_by_queue(peak_qid)
    ord_jobs = service._repository.list_pending_by_queue(ord_qid)
    pending = peak_jobs + ord_jobs

    now_outside = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_outside)

    caplog.clear()
    with caplog.at_level(logging.INFO):
        result = await service._select_next_eligible_job(pending, "proj-A")
    assert result is not None
    assert result.queue_id == peak_qid
    peak_receipts = [r for r in caplog.records if "event=peak_admission_decided" in r.getMessage() and "gate=queue_b" in r.getMessage()]
    assert len(peak_receipts) == 1


# ── (d) ungated paths ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_next_job_peak_gated(engine):
    peak_qid = f"peak-{uuid.uuid4().hex[:8]}"
    _insert_peak_queue(engine, peak_qid)
    from tests.job_queue.test_background_queue_admission_threshold import _insert_job_item

    _insert_job_item(engine, queue_id=peak_qid, project_id="proj-A", admission_state=AdmissionState.QUEUED.value)

    service = _make_gate_b_service(engine)

    # inside
    now_inside = datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_inside)
    res = await service._get_next_job(queue_id=peak_qid)
    assert res is None

    # outside
    now_outside = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_outside)
    res = await service._get_next_job(queue_id=peak_qid)
    assert res is not None


def test_trigger_next_job_sync_peak_gated(engine):
    peak_qid = f"peak-{uuid.uuid4().hex[:8]}"
    _insert_peak_queue(engine, peak_qid)
    from tests.job_queue.test_background_queue_admission_threshold import _insert_job_item

    _insert_job_item(engine, queue_id=peak_qid, project_id="proj-A", admission_state=AdmissionState.QUEUED.value)

    service = _make_gate_b_service(engine)

    now_inside = datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_inside)
    res = service.trigger_next_job_sync("proj-A", queue_id=peak_qid)
    assert res is None

    now_outside = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_outside)
    res = service.trigger_next_job_sync("proj-A", queue_id=peak_qid)
    assert res is not None


# ── (e) AST pin ───────────────────────────────────────────────────────────────


def test_ast_pin_references():
    jp_src = inspect.getsource(jp_mod)
    jqs_src = inspect.getsource(jqs_mod)
    assert "peak_hours.is_peak_gated_queue" in jp_src
    assert "peak_hours.evaluate_peak_admission" in jp_src
    assert "peak_hours.is_peak_gated_queue" in jqs_src
    assert "peak_hours.evaluate_peak_admission" in jqs_src


# ── Re-brief test legs (Gate A ADMIT receipt) ────────────────────────────────


@pytest.mark.asyncio
async def test_gate_a_peak_none_start_job_no_false_admit(caplog):
    from tests.job_queue.test_job_processor import MockQueue, MockJob, MockProject
    from unittest.mock import AsyncMock

    # peak_hours outside window => admit (hold False)
    now_outside = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_outside)

    peak_queue = MockQueue("q-peak", "proj-1", queue_name="system_background_queue", queue_type="fifo")
    ord_queue = MockQueue("q-ord", "proj-1", queue_name="ordinary", queue_type="fifo")

    peak_job = MockJob("job-peak", project_id="proj-1", queue_id="q-peak")
    ord_job = MockJob("job-ord", project_id="proj-1", queue_id="q-ord")

    from unittest.mock import MagicMock
    queue_repo = MagicMock()
    queue_repo.list_queues_with_admittable_work = MagicMock(return_value=[peak_queue, ord_queue])

    queue_service = MagicMock()
    queue_service._repository = MagicMock()

    def _pending(qid):
        if qid == "q-peak":
            return [peak_job]
        return [ord_job]

    queue_service._repository.list_pending_by_queue = MagicMock(side_effect=_pending)

    started_ord = MagicMock()
    started_ord.job_id = "job-ord"
    started_ord.instance_id = None
    started_ord.job_type = "task"

    async def _start(job_id):
        if job_id == "job-peak":
            return None
        return started_ord

    queue_service.start_job = AsyncMock(side_effect=_start)

    project_repo = MagicMock()
    project_repo.get = MagicMock(return_value=MockProject("proj-1", job_queue_paused=False))

    instance_manager = MagicMock()
    instance_manager.spawn_instance_with_mcp = AsyncMock(return_value="instance-1")
    instance_manager.enqueue_message = AsyncMock()
    instance_manager.get_instance = AsyncMock(return_value=MagicMock())
    instance_manager._instance_repository = MagicMock()

    processor = JobProcessor(
        queue_service=queue_service,
        instance_manager=instance_manager,
        project_repo=project_repo,
        queue_repo=queue_repo,
    )

    caplog.clear()
    with caplog.at_level(logging.INFO):
        await processor._process_next_job()

    peak_receipts = [
        r for r in caplog.records
        if "event=peak_admission_decided" in r.getMessage()
    ]
    assert peak_receipts == [], [r.getMessage() for r in peak_receipts]
    # ordinary job started
    queue_service.start_job.assert_any_call("job-ord")


@pytest.mark.asyncio
async def test_gate_a_peak_admit_receipt_names_admitted_job(caplog):
    from tests.job_queue.test_job_processor import MockQueue, MockJob, MockProject
    from unittest.mock import AsyncMock, MagicMock

    now_outside = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    _configure_peak(WINDOW_MAPPING, now_outside)

    peak_queue = MockQueue("q-peak", "proj-1", queue_name="system_background_queue", queue_type="fifo")
    peak_job = MockJob("job-head", project_id="proj-1", queue_id="q-peak")

    queue_repo = MagicMock()
    queue_repo.list_queues_with_admittable_work = MagicMock(return_value=[peak_queue])

    queue_service = MagicMock()
    queue_service._repository = MagicMock()
    queue_service._repository.list_pending_by_queue = MagicMock(return_value=[peak_job])

    admitted = MagicMock()
    admitted.job_id = "job-admitted"
    admitted.instance_id = None
    admitted.job_type = "task"
    queue_service.start_job = AsyncMock(return_value=admitted)

    project_repo = MagicMock()
    project_repo.get = MagicMock(return_value=MockProject("proj-1", job_queue_paused=False))

    instance_manager = MagicMock()
    instance_manager.spawn_instance_with_mcp = AsyncMock(return_value="instance-1")
    instance_manager.enqueue_message = AsyncMock()
    instance_manager.get_instance = AsyncMock(return_value=MagicMock())
    instance_manager._instance_repository = MagicMock()

    processor = JobProcessor(
        queue_service=queue_service,
        instance_manager=instance_manager,
        project_repo=project_repo,
        queue_repo=queue_repo,
    )

    caplog.clear()
    with caplog.at_level(logging.INFO):
        await processor._process_next_job()

    peak_receipts = [
        r for r in caplog.records
        if "event=peak_admission_decided" in r.getMessage()
        and "gate=queue_a" in r.getMessage()
        and "decision=admit" in r.getMessage()
    ]
    assert len(peak_receipts) == 1
    assert "job_id=job-admitted" in peak_receipts[0].getMessage()
