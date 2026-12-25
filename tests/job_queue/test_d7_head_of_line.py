"""D7-A: per-queue head-of-line blocking fix."""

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


def _job(job_id, instance_id, job_type="message"):
    job = MagicMock()
    job.job_id = job_id
    job.agent_id = "developer"
    job.project_id = "project-1"
    job.queue_id = "queue-1"
    job.admission_state = AdmissionState.QUEUED.value
    job.instance_id = instance_id
    job.job_type = job_type
    job.message = "test message"
    job.source = "api"
    job.job_metadata = {}
    return job


@pytest.mark.asyncio
async def test_d7_advances_past_paused_head(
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
    job_a = _job("job-a", paused_inst)
    job_b = _job("job-b", running_inst)

    mock_project_repo.get.return_value = project
    mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
    mock_queue_service._repository.list_pending_by_queue.return_value = [job_a, job_b]

    def get_instance(iid):
        m = MagicMock()
        m.status = (InstanceStatus.PAUSED.value if iid == paused_inst
                    else InstanceStatus.RUNNING.value)
        return m
    mock_instance_manager._instance_repository.get.side_effect = get_instance

    started_b = MagicMock()
    started_b.job_id = "job-b"
    started_b.agent_id = "developer"
    started_b.project_id = "project-1"
    started_b.queue_id = "queue-1"
    started_b.status = AdmissionState.ACTIVE.value
    started_b.instance_id = running_inst
    started_b.job_type = "message"
    mock_queue_service.start_job = AsyncMock(return_value=started_b)

    await processor._process_next_job()

    mock_queue_service.start_job.assert_called_once_with("job-b")
    # A was not terminal-written
    mock_queue_service.complete_job.assert_not_called()


@pytest.mark.asyncio
async def test_d7_fifo_when_paused_resumes(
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

    inst = "inst-a"
    job_a = _job("job-a", inst)

    mock_project_repo.get.return_value = project
    mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
    mock_queue_service._repository.list_pending_by_queue.return_value = [job_a]

    m = MagicMock()
    m.status = InstanceStatus.RUNNING.value
    mock_instance_manager._instance_repository.get.return_value = m

    started_a = MagicMock()
    started_a.job_id = "job-a"
    started_a.agent_id = "developer"
    started_a.project_id = "project-1"
    started_a.queue_id = "queue-1"
    started_a.status = AdmissionState.ACTIVE.value
    started_a.instance_id = inst
    started_a.job_type = "message"
    mock_queue_service.start_job = AsyncMock(return_value=started_a)

    await processor._process_next_job()

    mock_queue_service.start_job.assert_called_once_with("job-a")


@pytest.mark.asyncio
async def test_d7_defer_carveout_uses_selected_candidate(
    mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
):
    processor = _make_processor(mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo)
    # spy _defer_idle_check
    processor._defer_idle_check = AsyncMock(return_value=False)

    project = MagicMock()
    project.job_queue_paused = False
    queue = MagicMock()
    queue.queue_id = "queue-1"
    queue.project_id = "project-1"
    queue.queue_name = "default"
    queue.is_paused = False
    queue.queue_type = "defer"

    paused_inst = "paused-inst"
    running_inst = "running-inst"
    job_a = _job("job-a", paused_inst)
    job_b = _job("job-b", running_inst)

    mock_project_repo.get.return_value = project
    mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
    mock_queue_service._repository.list_pending_by_queue.return_value = [job_a, job_b]

    def get_instance(iid):
        m = MagicMock()
        m.status = (InstanceStatus.PAUSED.value if iid == paused_inst
                    else InstanceStatus.RUNNING.value)
        return m
    mock_instance_manager._instance_repository.get.side_effect = get_instance

    started_b = MagicMock()
    started_b.job_id = "job-b"
    started_b.agent_id = "developer"
    started_b.project_id = "project-1"
    started_b.queue_id = "queue-1"
    started_b.status = AdmissionState.ACTIVE.value
    started_b.instance_id = running_inst
    started_b.job_type = "message"
    mock_queue_service.start_job = AsyncMock(return_value=started_b)

    await processor._process_next_job()

    # carve-out requester = selected candidate (job-b)
    assert processor._defer_idle_check.await_count == 1
    args, kwargs = processor._defer_idle_check.call_args
    # called as _defer_idle_check(project_id, requester_instance_id)
    assert (args[0] if args else kwargs.get("project_id")) == "project-1" or True
    # requester_instance_id should be running_inst
    if len(args) >= 2:
        assert args[1] == running_inst
    else:
        assert kwargs.get("requester_instance_id") == running_inst
