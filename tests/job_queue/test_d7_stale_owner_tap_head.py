"""D7 seeded scenario: stale owner-tap head job on a PAUSED instance must not
starve a fresh message queued behind it.

Operator incident reconstruction (2026-12-25). A queue's head job is a STALE
owner-tap notice (``source="system:disk_watchdog_owner_tap"``) whose target
instance is PAUSED; a FRESH message job sits BEHIND it on the same shared
queue. The D7 fix in ``daemon/services/job_processor.py`` advances the
candidate scan past a job whose target instance status is PAUSED
(``InstanceStatus.PAUSED.value``): the head stays PENDING and is never
terminal-written, and the paused instance's job still runs first when it
resumes (FIFO preserved). The fix is SOURCE-AGNOSTIC — the blocked head's
source is an owner-tap notice, not ``"api"``.

This test reuses the house fixture style from
``tests/job_queue/test_d7_head_of_line.py``.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.models.instance import InstanceStatus
from daemon.repositories.job_queue.models import AdmissionState
from daemon.services.job_processor import JobProcessor


def _make_processor(mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo):
    return JobProcessor(
        queue_service=mock_queue_service,
        instance_manager=mock_instance_manager,
        project_repo=mock_project_repo,
        queue_repo=mock_queue_repo,
        poll_interval=0.1,
    )


@pytest.fixture
def mock_queue_service():
    service = MagicMock()
    service.start_job = AsyncMock()
    service.complete_job = AsyncMock()
    service._repository = MagicMock()
    service._repository.list_pending_by_queue = MagicMock(return_value=[])
    return service


@pytest.fixture
def mock_instance_manager():
    manager = MagicMock()
    manager.spawn_instance_with_mcp = AsyncMock(return_value="instance-123")
    manager.enqueue_message = AsyncMock()
    manager.get_instance = AsyncMock(return_value=MagicMock())
    manager._instance_repository = MagicMock()
    return manager


@pytest.fixture
def mock_project_repo():
    repo = MagicMock()
    proj = MagicMock()
    proj.job_queue_paused = False
    repo.get = MagicMock(return_value=proj)
    return repo


@pytest.fixture
def mock_queue_repo():
    repo = MagicMock()
    repo.list_queues_with_admittable_work = MagicMock(return_value=[])
    return repo


def _job(job_id, instance_id, job_type="message", source="api"):
    job = MagicMock()
    job.job_id = job_id
    job.agent_id = "developer"
    job.project_id = "project-1"
    job.queue_id = "queue-1"
    job.admission_state = AdmissionState.QUEUED.value
    job.instance_id = instance_id
    job.job_type = job_type
    job.message = "test message"
    job.source = source
    job.job_metadata = {}
    return job


@pytest.mark.asyncio
async def test_d7_stale_owner_tap_head_does_not_starve_fresh_message(
    mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
):
    processor = _make_processor(mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo)

    project = MagicMock()
    project.job_queue_paused = False
    queue = MagicMock()
    queue.queue_id = "queue-1"
    queue.project_id = "project-1"
    queue.queue_name = "default"
    queue.is_paused = False
    queue.queue_type = "fifo"

    paused_inst = "paused-inst"
    running_inst = "running-inst"
    # Stale owner-tap head (NOT "api" — proves source-agnostic).
    job_stale = _job("job-stale", paused_inst, source="system:disk_watchdog_owner_tap")
    job_fresh = _job("job-fresh", running_inst, source="api")

    assert job_stale.source == "system:disk_watchdog_owner_tap"
    assert job_stale.source != "api"

    mock_project_repo.get.return_value = project
    mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
    mock_queue_service._repository.list_pending_by_queue.return_value = [job_stale, job_fresh]

    def get_instance(iid):
        m = MagicMock()
        m.status = (InstanceStatus.PAUSED.value if iid == paused_inst
                    else InstanceStatus.RUNNING.value)
        return m
    mock_instance_manager._instance_repository.get.side_effect = get_instance

    started_fresh = MagicMock()
    started_fresh.job_id = "job-fresh"
    started_fresh.agent_id = "developer"
    started_fresh.project_id = "project-1"
    started_fresh.queue_id = "queue-1"
    started_fresh.status = AdmissionState.ACTIVE.value
    started_fresh.instance_id = running_inst
    started_fresh.job_type = "message"
    mock_queue_service.start_job = AsyncMock(return_value=started_fresh)

    # Tick 1: fresh message behind the blocked head IS dispatched.
    await processor._process_next_job()

    started_ids = [c.args[0] for c in mock_queue_service.start_job.call_args_list]
    assert "job-fresh" in started_ids, f"fresh job not dispatched: {started_ids}"
    assert "job-stale" not in started_ids, f"stale head dispatched: {started_ids}"
    # Stale head is NOT terminal-written.
    completed_ids = [c.args[0] for c in mock_queue_service.complete_job.call_args_list]
    assert "job-stale" not in completed_ids, f"stale head terminal-written: {completed_ids}"

    # Tick 2: keep making progress — advance past the blocked head rather
    # than re-picking it and stalling. The stale head stays skipped.
    await processor._process_next_job()

    started_ids2 = [c.args[0] for c in mock_queue_service.start_job.call_args_list]
    assert "job-stale" not in started_ids2, f"stale head re-picked on tick 2: {started_ids2}"
    completed_ids2 = [c.args[0] for c in mock_queue_service.complete_job.call_args_list]
    assert "job-stale" not in completed_ids2, f"stale head terminal-written on tick 2: {completed_ids2}"
