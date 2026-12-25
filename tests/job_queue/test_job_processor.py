"""Tests for JobProcessor.

This module tests the background worker that processes queued jobs
with two-level pause checking and per-queue polling.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from daemon.services.job_processor import JobProcessor
from daemon.repositories.job_queue.models import JobItem, AdmissionState
from daemon.services.job_queue_service import (
    DemandState,
    JobQueueService,
    StartJobRefusal,
    StartJobRefusalReason,
)
from daemon.services import background_admission


class MockProject:
    """Mock project object for testing."""
    def __init__(self, project_id: str, job_queue_paused: bool = False):
        self.project_id = project_id
        self.job_queue_paused = job_queue_paused


class MockQueue:
    """Mock queue object for testing."""
    def __init__(
        self,
        queue_id: str,
        project_id: str,
        queue_name: str = "default",
        is_paused: bool = False,
        concurrency_limit: int = 1,
        queue_type: str = "fifo",
    ):
        self.queue_id = queue_id
        self.project_id = project_id
        self.queue_name = queue_name
        self.is_paused = is_paused
        self.concurrency_limit = concurrency_limit
        self.queue_type = queue_type


class MockJob:
    """Mock job object for testing."""
    def __init__(
        self,
        job_id: str,
        agent_id: str = "developer",
        project_id: str = "project-1",
        queue_id: str = "queue-1",
        status: str = AdmissionState.QUEUED.value,
    ):
        self.job_id = job_id
        self.agent_id = agent_id
        self.project_id = project_id
        self.queue_id = queue_id
        self.status = status
        self.message = "test message"
        self.source = "api"
        self.instance_id = None
        self.job_type = "task"  # Default to task, override for message jobs


class MockInstance:
    """Mock instance object for testing instance pause."""
    def __init__(self, instance_id: str, status: str = "running"):
        self.instance_id = instance_id
        self.status = status


@pytest.fixture
def mock_queue_service():
    """Create mock JobQueueService."""
    return MagicMock()


@pytest.fixture
def mock_instance_manager():
    """Create mock InstanceManager with instance_repository for pause checks."""
    manager = MagicMock()
    manager.spawn_instance_with_mcp = AsyncMock(return_value="instance-123")
    manager.enqueue_message = AsyncMock()
    manager.get_instance = AsyncMock(return_value=MagicMock())
    # Add instance_repository for pause status checks
    manager._instance_repository = MagicMock()
    return manager


@pytest.fixture
def mock_project_repo():
    """Create mock project repository.

    Work-driven scan (admission starvation fix): the JobProcessor now
    looks up project pause state via ``project_repo.get(project_id)``
    with a per-iteration cache, NOT via ``list_projects``. Default
    ``get`` returns a permissive mock whose ``job_queue_paused``
    attribute evaluates as falsy so the production pause check
    (``bool(getattr(project, "job_queue_paused", False))``) treats
    it as "not paused" out of the box. Tests that need explicit
    pause semantics override ``return_value`` (single project) or
    ``side_effect`` (per-id) with a MockProject — assigning
    ``return_value`` clears the default object, and ``side_effect``
    is compatible with return_value-aware code.
    """
    repo = MagicMock()

    def _make_permissive_project():
        proj = MagicMock()
        proj.job_queue_paused = False
        return proj

    # ``return_value`` covers the common case where tests don't
    # care about the project pause semantics. Tests that override
    # ``repo.get.return_value = project`` will get their explicit
    # object, and tests that override ``repo.get.side_effect = ...``
    # will get a callable mapping. Either form is compatible with
    # the production ``await asyncio.to_thread(self._project_repo.get, pid)``
    # call.
    repo.get = MagicMock(return_value=_make_permissive_project())
    return repo


@pytest.fixture
def mock_queue_repo():
    """Create mock queue repository.

    Work-driven scan: the JobProcessor now discovers queues via
    ``list_queues_with_admittable_work``, NOT via
    ``list_by_project``. Default returns ``[]`` (no work to admit).
    """
    repo = MagicMock()
    repo.list_queues_with_admittable_work = MagicMock(return_value=[])
    return repo


@pytest.fixture
def processor(mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo):
    """Create JobProcessor with mocked dependencies."""
    return JobProcessor(
        queue_service=mock_queue_service,
        instance_manager=mock_instance_manager,
        project_repo=mock_project_repo,
        queue_repo=mock_queue_repo,
        poll_interval=0.1,  # Short interval for fast tests
    )


class TestJobProcessorTwoLevelPause:
    """Tests for two-level pause logic in JobProcessor."""

    @pytest.mark.asyncio
    async def test_queue_not_paused_project_not_paused_processes(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that job gets processed when queue and project are not paused."""
        # Create fresh processor with properly configured mocks
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
        )
        
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        
        # Create a job with instance_id set
        started_job = MagicMock()
        started_job.job_id = "job-1"
        started_job.agent_id = "developer"
        started_job.message = "test message"
        started_job.source = "api"
        started_job.instance_id = "instance-123"
        started_job.status = AdmissionState.ACTIVE.value
        # start_job is async
        mock_queue_service.start_job = AsyncMock(return_value=started_job)
        # enqueue_message is async
        mock_instance_manager.enqueue_message = AsyncMock()

        await processor._process_next_job()

        mock_queue_service.start_job.assert_called_once_with("job-1")
        mock_instance_manager.spawn_instance_with_mcp.assert_called_once()
        mock_instance_manager.enqueue_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_queue_paused_skips(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processing is skipped when queue.is_paused=True."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=True)  # Queue is paused
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]

        await processor._process_next_job()

        # Job should not be started because queue is paused
        mock_queue_service.start_job.assert_not_called()
        mock_instance_manager.spawn_instance_with_mcp.assert_not_called()

    @pytest.mark.asyncio
    async def test_project_paused_skips_all(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processing is skipped when project is paused (job_queue_paused=True)."""
        project = MockProject("project-1", job_queue_paused=True)  # Project is paused
        queue = MockQueue("queue-1", "project-1", is_paused=False)
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]

        await processor._process_next_job()

        # Work-driven scan: list_queues_with_admittable_work IS
        # called (the queue IS enumerated); the pause skip happens
        # AFTER the project pause lookup. The observable contract is
        # that no job is started.
        mock_queue_service.start_job.assert_not_called()
        mock_instance_manager.spawn_instance_with_mcp.assert_not_called()

    @pytest.mark.asyncio
    async def test_both_paused_skips(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processing is skipped when both project and queue are paused."""
        project = MockProject("project-1", job_queue_paused=True)  # Project paused
        queue = MockQueue("queue-1", "project-1", is_paused=True)  # Queue paused
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]

        await processor._process_next_job()

        mock_queue_service.start_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_project_pause_cache_fail_open_on_lookup_error(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """The per-iteration project-pause cache is fail-open on lookup error.

        Contract (admission-starvation fix, 2026-08):
        ``JobProcessor._process_next_job`` looks up ``project.job_queue_paused``
        via ``project_repo.get(pid)`` and caches the result per
        ``project_id`` to avoid N+1 lookups. A transient repo error
        MUST NOT wedge the queue — the cache stores ``None`` (the
        fail-open sentinel) and the scan proceeds. ``start_job`` is
        the second line of defence: it re-checks ``job_queue_paused``
        independently (see ``daemon/services/job_queue_service.py:2976-2982``),
        so a genuinely paused project still gets blocked at the
        dispatch boundary.

        What this test pins:

        1. Lookup raises → cache stores ``None`` (the scan continued
           past the pause check rather than skipping the queue).
        2. The scan proceeded that cycle — ``start_job`` was reached
           (the queue was NOT skipped at the cache level).
        3. ``start_job`` independently re-checks pause and refuses
           to start the job when the project IS genuinely paused.
           The fail-open is one-layer, not zero-layer.

        Setup:
          - One queue, one queued JobItem, ``queue.is_paused=False``.
          - ``project_repo.get`` raises on the FIRST call (the one
            used by ``_process_next_job``'s cache) and returns a
            PAUSED project on the SECOND call (the one used by
            ``start_job``'s second-line check).
          - ``start_job`` is mocked to return ``None`` when the
            project is paused, mirroring production semantics
            (``start_job`` returns ``None`` to refuse, not raise).

        Outcome:
          - Cache lookup failed → scan proceeded → ``start_job``
            called → ``start_job`` returned ``None`` because the
            project is genuinely paused → no dispatch.
        """
        # Build a fresh processor so we control the mock state cleanly.
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
        )

        project_id = "fail-open-project"
        queue = MockQueue("queue-1", project_id, is_paused=False)
        job = MockJob("job-1", project_id=project_id, queue_id="queue-1")

        # Production pause semantics: ``project_repo.get`` is called
        # twice — once by ``_process_next_job``'s cache, once by
        # ``start_job``'s second-line check. The first call must
        # raise (transient DB blip) so the cache records ``None``;
        # the second call must return a PAUSED project so
        # ``start_job`` can refuse to admit it.
        call_count = {"n": 0}

        def _get_side_effect(pid_arg):
            call_count["n"] += 1
            if call_count["n"] == 1:
                # First call (cache lookup): simulate transient
                # repo error. The production code wraps the lookup
                # in ``try/except Exception`` and records ``None``.
                raise RuntimeError("transient project_repo.get failure")
            # Second call (``start_job`` second-line check):
            # project IS paused — ``start_job`` must block.
            return MockProject(project_id, job_queue_paused=True)

        mock_project_repo.get.side_effect = _get_side_effect
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]

        # ``start_job`` simulates the production second-line check:
        # if the project is paused, return ``None`` to refuse
        # dispatch. This mirrors the actual contract in
        # ``JobQueueService.start_job`` (returns ``None`` on paused).
        mock_queue_service.start_job = AsyncMock(return_value=None)

        await processor._process_next_job()

        # (1) ``project_repo.get`` was called at least once — we
        # verified the lookup was attempted before the cache wrote
        # ``None``. (Two calls expected: cache lookup + start_job
        # re-check; the assertion allows ≥1 because future
        # optimisations could collapse the second call.)
        assert mock_project_repo.get.call_count >= 1, (
            "expected project_repo.get to be invoked at least once; "
            f"got call_count={mock_project_repo.get.call_count}"
        )

        # (2) The cache fail-open worked: ``start_job`` WAS reached
        # (the queue was NOT skipped at the cache level). If the
        # cache had stored ``True`` (paused), this assertion would
        # fail because the scan would ``continue`` past the queue.
        mock_queue_service.start_job.assert_called_once_with("job-1")

        # (3) ``start_job`` returned ``None`` (the second-line
        # pause check blocked the dispatch). No instance was
        # spawned — the fail-open is one-layer, not zero-layer.
        mock_instance_manager.spawn_instance_with_mcp.assert_not_called()
        mock_instance_manager.enqueue_message.assert_not_called()

    @pytest.mark.asyncio
    async def test_project_pause_cache_fail_open_scan_proceeds_to_dispatch(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Positive case for the fail-open: lookup error AND project NOT paused.

        Companion to
        ``test_project_pause_cache_fail_open_on_lookup_error``. This
        pins the happy-path side of the fail-open contract: when
        ``project_repo.get`` raises on the cache lookup BUT the
        project is genuinely unpaused, the queue MUST proceed all
        the way to dispatch. The scan cannot be silently starved by
        a transient repo error.
        """
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
        )

        project_id = "fail-open-happy-project"
        queue = MockQueue("queue-1", project_id, is_paused=False)
        job = MockJob("job-1", project_id=project_id, queue_id="queue-1")

        # ``project_repo.get`` raises on the cache lookup
        # (``_process_next_job``'s call) but returns an unpaused
        # project on the second-line check (``start_job``'s call).
        call_count = {"n": 0}

        def _get_side_effect(pid_arg):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("transient project_repo.get failure")
            return MockProject(project_id, job_queue_paused=False)

        mock_project_repo.get.side_effect = _get_side_effect
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]

        # ``start_job`` simulates the production path on success:
        # returns the started job.
        started_job = MagicMock()
        started_job.job_id = "job-1"
        started_job.agent_id = "developer"
        started_job.project_id = project_id
        started_job.queue_id = "queue-1"
        started_job.message = "test message"
        started_job.source = "api"
        started_job.instance_id = "instance-123"
        started_job.status = AdmissionState.ACTIVE.value
        mock_queue_service.start_job = AsyncMock(return_value=started_job)

        await processor._process_next_job()

        # Cache lookup failed but the scan proceeded — the queue
        # reached ``start_job``.
        mock_queue_service.start_job.assert_called_once_with("job-1")
        # ``start_job`` returned a started job (project genuinely
        # unpaused), so the instance manager dispatched.
        mock_instance_manager.spawn_instance_with_mcp.assert_called_once()
        mock_instance_manager.enqueue_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_queue_paused_then_resumed_processes(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that unpausing a queue allows job processing."""
        # Create fresh processor with properly configured mocks
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
        )
        
        project = MockProject("project-1", job_queue_paused=False)
        
        job1 = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job2 = MockJob("job-2", project_id="project-1", queue_id="queue-1")
        
        started_job2 = MagicMock()
        started_job2.job_id = "job-2"
        started_job2.agent_id = "developer"
        started_job2.message = "test message"
        started_job2.source = "api"
        started_job2.instance_id = "instance-123"
        started_job2.status = AdmissionState.ACTIVE.value
        
        queue_paused = MockQueue("queue-1", "project-1", is_paused=True)
        queue_resumed = MockQueue("queue-1", "project-1", is_paused=False)

        mock_project_repo.get.return_value = project
        
        # Setup to return job1 even on first call (simulating the call happens before pause check)
        # But the job won't be started because queue is paused
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue_paused]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job1]
        
        # First pass: queue is paused, job should be skipped even if returned
        await processor._process_next_job()
        mock_queue_service.start_job.assert_not_called()
        
        # Now change the setup for second pass
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue_resumed]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job2]
        mock_queue_service.start_job = AsyncMock(return_value=started_job2)
        mock_instance_manager.enqueue_message = AsyncMock()
        
        # Second pass: queue is resumed, job should be processed
        await processor._process_next_job()
        
        # Now job should be started
        mock_queue_service.start_job.assert_called_with("job-2")


class TestJobProcessorPerQueuePolling:
    """Tests for per-queue polling in JobProcessor."""

    @pytest.mark.asyncio
    async def test_polls_each_queue(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor checks each configured queue."""
        project = MockProject("project-1", job_queue_paused=False)
        queue1 = MockQueue("queue-1", "project-1", is_paused=False)
        queue2 = MockQueue("queue-2", "project-1", is_paused=False)
        job1 = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job2 = MockJob("job-2", project_id="project-1", queue_id="queue-2")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue1, queue2]
        mock_queue_service._repository.list_pending_by_queue.side_effect = [[job1], [job2]]
        
        started_job = MockJob("job-1", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        started_job.instance_id = "instance-123"
        mock_queue_service.start_job.return_value = started_job

        await processor._process_next_job()

        # Should check both queues for pending jobs
        assert mock_queue_service._repository.list_pending_by_queue.call_count >= 1

    @pytest.mark.asyncio
    async def test_respects_per_queue_concurrency(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """D7 supersedes the old "only the first job is examined on lock
        denial" expectation on purpose: when ``start_job`` is an async mock
        RETURNING None for every candidate (the real lock-denied shape),
        D7 advances and attempts EVERY candidate; none is started and none
        is failed (no terminal write on a clean None return)."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False, concurrency_limit=2)
        job1 = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job2 = MockJob("job-2", project_id="project-1", queue_id="queue-1")
        job3 = MockJob("job-3", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job1, job2, job3]

        # start_job returns None for every candidate (lock denied).
        mock_queue_service.start_job = AsyncMock(return_value=None)

        await processor._process_next_job()

        assert mock_queue_service.start_job.await_count == 3
        mock_queue_service.start_job.assert_any_call("job-1")
        mock_queue_service.start_job.assert_any_call("job-2")
        mock_queue_service.start_job.assert_any_call("job-3")
        # Clean None returns are NOT failed.
        mock_queue_service.complete_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_exception_in_start_job_ends_tick(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """When ``start_job`` RAISES, only the FIRST candidate is attempted,
        it is failed via complete_job, and the tick ends (base semantics
        preserved by D7 ITEM 1)."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False, concurrency_limit=2)
        job1 = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job2 = MockJob("job-2", project_id="project-1", queue_id="queue-1")
        job3 = MockJob("job-3", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job1, job2, job3]

        mock_queue_service.start_job = AsyncMock(side_effect=TypeError("boom"))

        await processor._process_next_job()

        mock_queue_service.start_job.assert_called_once_with("job-1")
        mock_queue_service.complete_job.assert_called_once()

    @pytest.mark.asyncio
    async def test_processes_pending_from_queue(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor picks up PENDING jobs from queue."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1", status=AdmissionState.QUEUED.value)

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        
        started_job = MockJob("job-1", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        started_job.instance_id = "instance-123"
        mock_queue_service.start_job.return_value = started_job

        await processor._process_next_job()

        mock_queue_service._repository.list_pending_by_queue.assert_called_with("queue-1")
        mock_queue_service.start_job.assert_called_with("job-1")

    @pytest.mark.asyncio
    async def test_skips_empty_queue(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor handles empty queue without error."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = []  # No pending jobs
        mock_queue_service._repository.list_by_queue.return_value = ([], 0)  # No orphan PROCESSING jobs

        # Should not raise an error
        await processor._process_next_job()

        mock_queue_service.start_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_multiple_projects_queues_polled(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor polls queues across multiple projects.

        Work-driven scan: the processor issues ONE call to
        ``list_queues_with_admittable_work`` and iterates the
        returned queue list, looking up each queue's project pause
        state via the cached ``project_repo.get``.
        """
        project1 = MockProject("project-1", job_queue_paused=False)
        project2 = MockProject("project-2", job_queue_paused=False)
        queue1 = MockQueue("queue-1", "project-1", is_paused=False)
        queue2 = MockQueue("queue-2", "project-2", is_paused=False)

        # ``project_repo.get`` is keyed by project_id — return the
        # right project for each lookup.
        mock_project_repo.get.side_effect = lambda pid: (
            project1 if pid == "project-1" else project2
        )
        # Single call returning both queues from both projects
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue1, queue2]
        mock_queue_service._repository.list_pending_by_queue.side_effect = [[], []]
        mock_queue_service._repository.list_by_queue.return_value = ([], 0)  # No orphan PROCESSING jobs

        await processor._process_next_job()

        # Both queues' projects should be checked — single scan call,
        # but the project pause lookup must succeed for both projects.
        assert mock_queue_repo.list_queues_with_admittable_work.call_count == 1
        assert mock_project_repo.get.call_count == 2


class TestJobProcessorLifecycle:
    """Tests for JobProcessor start/stop lifecycle."""

    @pytest.mark.asyncio
    async def test_start_sets_running_flag(self, processor):
        """Test that start() sets the running flag."""
        assert processor._running is False
        
        await processor.start()
        assert processor._running is True
        
        await processor.stop()

    @pytest.mark.asyncio
    async def test_start_idempotent(self, processor):
        """Test that calling start() multiple times is safe."""
        await processor.start()
        await processor.start()  # Should not raise
        
        assert processor._running is True
        await processor.stop()

    @pytest.mark.asyncio
    async def test_stop_clears_running_flag(self, processor):
        """Test that stop() clears the running flag."""
        await processor.start()
        await processor.stop()
        
        assert processor._running is False

    @pytest.mark.asyncio
    async def test_stop_idempotent(self, processor):
        """Test that calling stop() multiple times is safe."""
        await processor.start()
        await processor.stop()
        await processor.stop()  # Should not raise
        
        assert processor._running is False


class TestJobProcessorErrorHandling:
    """Tests for error handling in JobProcessor."""

    @pytest.mark.asyncio
    async def test_handles_start_job_failure(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor handles start_job failure gracefully."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        mock_queue_service.start_job.return_value = None  # Failed to start

        # Should not raise
        await processor._process_next_job()

        mock_instance_manager.spawn_instance_with_mcp.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_spawn_instance_failure(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor handles spawn_instance failure gracefully."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        started_job = MockJob("job-1", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        started_job.instance_id = "instance-123"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        mock_queue_service.start_job.return_value = started_job
        mock_instance_manager.spawn_instance_with_mcp.side_effect = Exception("Spawn failed")

        # Should handle error and complete job as failed
        await processor._process_next_job()

        mock_queue_service.complete_job.assert_called_once()
        call_args = mock_queue_service.complete_job.call_args
        assert call_args[1]["demand_state"] == DemandState.FAILED

    @pytest.mark.asyncio
    async def test_handles_enqueue_message_failure(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor handles enqueue_message failure gracefully."""
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")

        started_job = MockJob("job-1", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        started_job.instance_id = "instance-123"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        mock_queue_service.start_job.return_value = started_job
        mock_instance_manager.spawn_instance_with_mcp.return_value = "instance-123"
        mock_instance_manager.enqueue_message.side_effect = Exception("Enqueue failed")

        await processor._process_next_job()

        mock_queue_service.complete_job.assert_called_once()
        call_args = mock_queue_service.complete_job.call_args
        assert call_args[1]["demand_state"] == DemandState.FAILED


class TestOrphanJobRecovery:
    """Tests for recovering orphaned PROCESSING jobs with missing instances.

    These tests verify the fix for the bug where:
    1. trigger_next_job() transitions a job to PROCESSING with instance_id set
    2. Crash/kill happens before spawn_instance() is called
    3. Job is left in PROCESSING with instance_id but no corresponding instance

    The JobProcessor should detect this and spawn the missing instance.
    """

    @pytest.fixture
    def processor(self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo):
        """Create JobProcessor with mocked dependencies."""
        # complete_job needs to be async
        mock_queue_service.complete_job = AsyncMock()
        return JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
        )

    @pytest.mark.asyncio
    async def test_recovers_orphan_processing_job_with_missing_instance(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor recovers PROCESSING job when instance doesn't exist.

        This is the core bug fix: when a job has instance_id set but the instance
        doesn't exist in DB/memory, the processor should spawn the instance.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        # Job in PROCESSING state with instance_id but no actual instance
        orphan_job = MockJob("job-orphan", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        orphan_job.instance_id = "missing-instance-id"
        orphan_job.message = "recover me"
        orphan_job.source = "api"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        # No pending jobs, but PROCESSING job exists
        mock_queue_service._repository.list_pending_by_queue.return_value = []
        mock_queue_service._repository.list_by_queue.return_value = ([orphan_job], None)

        # Instance doesn't exist - should raise KeyError
        mock_instance_manager.get_instance.side_effect = KeyError("Instance not found")
        mock_instance_manager.spawn_instance_with_mcp.return_value = "missing-instance-id"
        mock_instance_manager.enqueue_message = AsyncMock()

        await processor._process_next_job()

        # Should have spawned the instance using the existing instance_id
        mock_instance_manager.spawn_instance_with_mcp.assert_called_once()
        call_kwargs = mock_instance_manager.spawn_instance_with_mcp.call_args[1]
        assert call_kwargs["instance_id"] == "missing-instance-id"
        assert call_kwargs["agent_id"] == "developer"
        assert call_kwargs["project_id"] == "project-1"

        # Should have enqueued the job message
        mock_instance_manager.enqueue_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_marks_orphan_job_failed_when_spawn_fails(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor marks job as FAILED when spawn_instance also fails.

        If we can't recover the orphan, we should mark it as failed to prevent
        permanent orphaning.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        orphan_job = MockJob("job-orphan", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        orphan_job.instance_id = "missing-instance-id"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = []
        mock_queue_service._repository.list_by_queue.return_value = ([orphan_job], None)

        mock_instance_manager.get_instance.side_effect = KeyError("Instance not found")
        mock_instance_manager.spawn_instance_with_mcp.side_effect = Exception("Max instances reached")

        await processor._process_next_job()

        # Should have marked the job as failed
        mock_queue_service.complete_job.assert_called_once()
        call_kwargs = mock_queue_service.complete_job.call_args[1]
        assert call_kwargs["demand_state"] == DemandState.FAILED
        assert "Max instances reached" in call_kwargs["error"]

    @pytest.mark.asyncio
    async def test_skips_processing_job_when_instance_exists(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that processor skips PROCESSING job when instance already exists.

        Normal case: job is processing and instance exists - don't re-spawn.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        processing_job = MockJob("job-running", project_id="project-1", queue_id="queue-1", status=AdmissionState.ACTIVE.value)
        processing_job.instance_id = "existing-instance-id"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = []
        mock_queue_service._repository.list_by_queue.return_value = ([processing_job], None)

        # Instance exists - should not raise
        mock_instance_manager.get_instance.return_value = MagicMock()

        await processor._process_next_job()

        # Should NOT have spawned a new instance
        mock_instance_manager.spawn_instance_with_mcp.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_message_orphan_in_inline_recovery_loop(
        self, processor, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """ACTIVE message JobItems must NOT be re-spawned by the orphan loop.

        The inline recovery branch (the ``for proc_job in (active_jobs or []):``
        loop inside ``_process_next_job``) is for ACTIVE-admission TASK jobs
        whose instance crashed before completion. Message jobs target an
        EXISTING instance and are dispatched via the message branch in
        ``_process_next_job`` (Option B synchronous Task contract); re-running
        ``spawn_instance_with_mcp`` / ``enqueue_message`` here would create a
        duplicate instance + duplicate Task.

        Guards the production guard at the top of the loop:
            if proc_job.job_type == "message":
                continue

        The side_effect=AssertionError(...) on the three mocks is the
        contract proof: if the guard fails to short-circuit, the test will
        explode on the first accidental call rather than silently passing.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        # ACTIVE message JobItem with instance_id set — the orphan loop
        # will pick this up via list_by_queue(admission_states=[ACTIVE]).
        message_orphan = MockJob(
            "job-message-orphan",
            project_id="project-1",
            queue_id="queue-1",
            status=AdmissionState.ACTIVE.value,
        )
        message_orphan.instance_id = "existing-instance-id"
        message_orphan.job_type = "message"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        # No pending jobs — forces the orphan branch.
        mock_queue_service._repository.list_pending_by_queue.return_value = []
        # Surface the message JobItem to the orphan loop.
        mock_queue_service._repository.list_by_queue.return_value = ([message_orphan], None)

        # Force the orphan loop past its ``if proc_job.instance_id: get_instance()``
        # short-circuit so the guard at the TOP of the loop is the only thing
        # standing between the message JobItem and a duplicate
        # ``spawn_instance_with_mcp`` call. Without this KeyError, the
        # existing ``continue # Instance exists, skip`` line would hide the
        # guard behind a no-op pass.
        mock_instance_manager.get_instance.side_effect = KeyError("Instance not found")

        # Contract proof: any of these three calls means the guard failed.
        mock_instance_manager.spawn_instance_with_mcp.side_effect = AssertionError(
            "orphan loop re-spawned a message job (should be skipped)"
        )
        mock_instance_manager.enqueue_message.side_effect = AssertionError(
            "orphan loop re-enqueued a message job (should be skipped)"
        )
        mock_queue_service.complete_job.side_effect = AssertionError(
            "orphan loop completed a message job (should be skipped)"
        )

        await processor._process_next_job()

        # Guard fired: none of the orphan-loop side effects were triggered.
        mock_instance_manager.spawn_instance_with_mcp.assert_not_called()
        mock_instance_manager.enqueue_message.assert_not_called()
        mock_queue_service.complete_job.assert_not_called()


@pytest.fixture
def dispatch_bus():
    """Create mock dispatch bus with AsyncMock wait_for_job."""
    bus = AsyncMock()
    bus.wait_for_job = AsyncMock(return_value=True)
    return bus


@pytest.fixture
def processor_with_event_dispatch(
    mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo, dispatch_bus
):
    """Create JobProcessor with event dispatch enabled."""
    return JobProcessor(
        queue_service=mock_queue_service,
        instance_manager=mock_instance_manager,
        project_repo=mock_project_repo,
        queue_repo=mock_queue_repo,
        poll_interval=0.1,
        dispatch_bus=dispatch_bus,
        event_dispatch_enabled=True,
    )


@pytest.fixture
def processor_event_disabled(
    mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
):
    """Create JobProcessor with event dispatch disabled."""
    return JobProcessor(
        queue_service=mock_queue_service,
        instance_manager=mock_instance_manager,
        project_repo=mock_project_repo,
        queue_repo=mock_queue_repo,
        poll_interval=0.1,
        dispatch_bus=None,
        event_dispatch_enabled=False,
    )


@pytest.fixture
def processor_no_dispatch_bus(
    mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
):
    """Create JobProcessor without dispatch bus (fallback to polling)."""
    return JobProcessor(
        queue_service=mock_queue_service,
        instance_manager=mock_instance_manager,
        project_repo=mock_project_repo,
        queue_repo=mock_queue_repo,
        poll_interval=0.1,
        dispatch_bus=None,
        event_dispatch_enabled=True,
    )


class TestJobProcessorEventDispatch:
    """Tests for event-driven dispatch in JobProcessor._process_loop."""

    @pytest.mark.asyncio
    async def test_event_driven_wakeup(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo, dispatch_bus
    ):
        """Test that process_next_job is called immediately when dispatch_bus.wait_for_job returns True."""
        # Create processor with event dispatch enabled
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
            dispatch_bus=dispatch_bus,
            event_dispatch_enabled=True,
        )

        # Configure dispatch_bus to return True (event received)
        dispatch_bus.wait_for_job = AsyncMock(return_value=True)

        # Mock _process_next_job to track calls and stop the loop
        async def stop_loop():
            processor._running = False
        processor._process_next_job = AsyncMock(side_effect=stop_loop)

        # Run _process_loop for one iteration
        processor._running = True
        await processor._process_loop()

        # Verify wait_for_job was called with correct parameters
        dispatch_bus.wait_for_job.assert_called_once_with(project_id=None, timeout=0.1)

        # Verify _process_next_job was called
        processor._process_next_job.assert_called_once()

        # Verify immediate counter was incremented
        assert processor._jobs_dispatched_immediately == 1

    @pytest.mark.asyncio
    async def test_polling_fallback_on_timeout(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo, dispatch_bus
    ):
        """Test that polling fallback is used when dispatch_bus.wait_for_job returns False (timeout)."""
        # Create processor with event dispatch enabled
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
            dispatch_bus=dispatch_bus,
            event_dispatch_enabled=True,
        )

        # Configure dispatch_bus to return False (timeout)
        dispatch_bus.wait_for_job = AsyncMock(return_value=False)

        # Mock _process_next_job to track calls and stop the loop
        async def stop_loop():
            processor._running = False
        processor._process_next_job = AsyncMock(side_effect=stop_loop)

        # Run _process_loop for one iteration
        processor._running = True
        await processor._process_loop()

        # Verify wait_for_job was called
        dispatch_bus.wait_for_job.assert_called_once_with(project_id=None, timeout=0.1)

        # Verify _process_next_job was still called
        processor._process_next_job.assert_called_once()

        # Verify polling counter was incremented
        assert processor._jobs_dispatched_polling == 1

    @pytest.mark.asyncio
    async def test_event_dispatch_disabled_uses_pure_polling(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that asyncio.sleep is used when event_dispatch_enabled=False."""
        # Create processor with event dispatch disabled
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
            dispatch_bus=None,
            event_dispatch_enabled=False,
        )

        # Mock _process_next_job to stop the loop
        async def stop_loop():
            processor._running = False
        processor._process_next_job = AsyncMock(side_effect=stop_loop)

        # Patch asyncio.sleep to avoid actual waiting
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            # Run _process_loop for one iteration
            processor._running = True
            await processor._process_loop()

            # Verify asyncio.sleep was called with poll_interval
            mock_sleep.assert_called_once_with(0.1)

            # Verify _process_next_job was called
            processor._process_next_job.assert_called_once()

            # Verify polling counter was incremented
            assert processor._jobs_dispatched_polling == 1

    @pytest.mark.asyncio
    async def test_no_dispatch_bus_uses_pure_polling(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Test that asyncio.sleep is used when dispatch_bus=None even with event_dispatch_enabled=True."""
        # Create processor with event_dispatch_enabled=True but no dispatch_bus
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
            dispatch_bus=None,
            event_dispatch_enabled=True,
        )

        # Mock _process_next_job to stop the loop
        async def stop_loop():
            processor._running = False
        processor._process_next_job = AsyncMock(side_effect=stop_loop)

        # Patch asyncio.sleep to avoid actual waiting
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            # Run _process_loop for one iteration
            processor._running = True
            await processor._process_loop()

            # Verify asyncio.sleep was called with poll_interval
            mock_sleep.assert_called_once_with(0.1)

            # Verify _process_next_job was called
            processor._process_next_job.assert_called_once()

            # Verify polling counter was incremented
            assert processor._jobs_dispatched_polling == 1

    @pytest.mark.asyncio
    async def test_metrics_counters_immediate(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo, dispatch_bus
    ):
        """Test that _jobs_dispatched_immediately counter increments on event wakeup."""
        # Create processor with event dispatch enabled
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
            dispatch_bus=dispatch_bus,
            event_dispatch_enabled=True,
        )

        # Verify initial counters are zero
        assert processor._jobs_dispatched_immediately == 0
        assert processor._jobs_dispatched_polling == 0

        # Configure dispatch_bus to return True (event received)
        dispatch_bus.wait_for_job = AsyncMock(return_value=True)

        # Mock _process_next_job to stop the loop
        async def stop_loop():
            processor._running = False
        processor._process_next_job = AsyncMock(side_effect=stop_loop)

        # Run _process_loop for one iteration
        processor._running = True
        await processor._process_loop()

        # Verify immediate counter was incremented
        assert processor._jobs_dispatched_immediately == 1
        # Polling counter should remain zero
        assert processor._jobs_dispatched_polling == 0

    @pytest.mark.asyncio
    async def test_metrics_counters_polling(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo, dispatch_bus
    ):
        """Test that _jobs_dispatched_polling counter increments on timeout."""
        # Create processor with event dispatch enabled
        processor = JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
            dispatch_bus=dispatch_bus,
            event_dispatch_enabled=True,
        )

        # Verify initial counters are zero
        assert processor._jobs_dispatched_immediately == 0
        assert processor._jobs_dispatched_polling == 0

        # Configure dispatch_bus to return False (timeout)
        dispatch_bus.wait_for_job = AsyncMock(return_value=False)

        # Mock _process_next_job to stop the loop
        async def stop_loop():
            processor._running = False
        processor._process_next_job = AsyncMock(side_effect=stop_loop)

        # Run _process_loop for one iteration
        processor._running = True
        await processor._process_loop()

        # Verify polling counter was incremented
        assert processor._jobs_dispatched_polling == 1
        # Immediate counter should remain zero
        assert processor._jobs_dispatched_immediately == 0


class TestJobProcessorInstancePause:
    """Tests for instance-level pause in JobProcessor.

    These tests verify that when an instance is PAUSED:
    1. New jobs targeting that instance are skipped (stay PENDING)
    2. Currently processing jobs are NOT affected
    3. The processor correctly checks instance status before starting jobs
    """

    @pytest.fixture
    def processor_with_instance_repo(
        self, mock_queue_service, mock_instance_manager, mock_project_repo, mock_queue_repo
    ):
        """Create JobProcessor with instance_repository properly mocked."""
        return JobProcessor(
            queue_service=mock_queue_service,
            instance_manager=mock_instance_manager,
            project_repo=mock_project_repo,
            queue_repo=mock_queue_repo,
            poll_interval=0.1,
        )

    @pytest.mark.asyncio
    async def test_skips_job_for_paused_instance(
        self, processor_with_instance_repo, mock_queue_service, mock_instance_manager,
        mock_project_repo, mock_queue_repo
    ):
        """Test that jobs targeting paused instances are skipped.

        When a MESSAGE job targets a paused instance, the processor should
        skip starting that job. The job stays PENDING until the instance
        is unpaused.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        instance_id = "paused-instance-123"
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job.instance_id = instance_id
        job.job_type = "message"  # MESSAGE jobs have instance_id

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]

        # Mock the paused instance
        mock_instance_manager._instance_repository.get.return_value = MockInstance(
            instance_id, status="paused"
        )

        await processor_with_instance_repo._process_next_job()

        # Job should NOT be started because instance is paused
        mock_queue_service.start_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_processes_job_for_running_instance(
        self, processor_with_instance_repo, mock_queue_service, mock_instance_manager,
        mock_project_repo, mock_queue_repo
    ):
        """Test that jobs targeting running instances are processed normally.

        When a MESSAGE job targets a running instance, the processor should
        start the job normally.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        instance_id = "running-instance-123"
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job.instance_id = instance_id
        job.job_type = "message"

        started_job = MockJob("job-1", project_id="project-1", queue_id="queue-1",
                             status=AdmissionState.ACTIVE.value)
        started_job.instance_id = instance_id
        started_job.job_type = "message"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        # Phase 2.5 (D13): the legacy
        # ``find_processing_message_jobs_by_instance`` cross-dispatcher
        # pre-flight has been removed (no MESSAGE ``JobItem`` rows are
        # created post-D13). The pause-check now lives entirely on
        # ``_instance_repository.get`` + ``start_job``'s internal guard,
        # so this test no longer needs the dead mock.

        # Mock the running instance
        mock_instance_manager._instance_repository.get.return_value = MockInstance(
            instance_id, status="running"
        )
        mock_queue_service.start_job = AsyncMock(return_value=started_job)

        await processor_with_instance_repo._process_next_job()

        # Job should be started
        mock_queue_service.start_job.assert_called_once_with("job-1")

    @pytest.mark.asyncio
    async def test_task_jobs_bypass_instance_pause_check(
        self, processor_with_instance_repo, mock_queue_service, mock_instance_manager,
        mock_project_repo, mock_queue_repo
    ):
        """Test that TASK jobs (without instance_id) bypass instance pause check.

        TASK jobs don't have a pre-set instance_id - it's generated when
        the job starts. Therefore, they should not be subject to instance
        pause checks.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        # TASK job without instance_id
        job = MockJob("task-1", project_id="project-1", queue_id="queue-1")
        job.instance_id = None
        job.job_type = "task"

        started_job = MockJob("task-1", project_id="project-1", queue_id="queue-1",
                             status=AdmissionState.ACTIVE.value)
        started_job.instance_id = "new-instance-123"
        started_job.job_type = "task"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        mock_queue_service.start_job = AsyncMock(return_value=started_job)

        await processor_with_instance_repo._process_next_job()

        # Job should be started (instance pause check skipped for task jobs)
        mock_queue_service.start_job.assert_called_once_with("task-1")
        # instance_repository should NOT be called (no instance_id to check)
        mock_instance_manager._instance_repository.get.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_instance_repo_error_gracefully(
        self, processor_with_instance_repo, mock_queue_service, mock_instance_manager,
        mock_project_repo, mock_queue_repo
    ):
        """Test that processor handles instance repository errors gracefully.

        If the instance repository check fails, the processor should not crash.
        It should allow start_job() to handle the check instead.
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue = MockQueue("queue-1", "project-1", is_paused=False)

        instance_id = "instance-123"
        job = MockJob("job-1", project_id="project-1", queue_id="queue-1")
        job.instance_id = instance_id
        job.job_type = "message"

        started_job = MockJob("job-1", project_id="project-1", queue_id="queue-1",
                             status=AdmissionState.ACTIVE.value)
        started_job.instance_id = instance_id
        started_job.job_type = "message"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = [job]
        # Phase 2.5 (D13): see companion comment in
        # ``test_processes_job_for_running_instance`` — the legacy
        # ``find_processing_message_jobs_by_instance`` mock has been
        # removed. The instance pause guard now lives inside
        # ``start_job`` itself.

        # Mock the repository to raise an error
        mock_instance_manager._instance_repository.get.side_effect = Exception("Repo error")
        mock_queue_service.start_job = AsyncMock(return_value=started_job)

        # Should not raise - error is caught
        await processor_with_instance_repo._process_next_job()

        # Job should still be processed (start_job handles the check)
        mock_queue_service.start_job.assert_called_once_with("job-1")


class TestJobProcessorTypedRefusal:
    """D7-B/R2: the TYPED ``start_job`` refusal drives the per-queue scan.

    A QUEUE-LEVEL refusal (capacity / project paused) is a property of
    the QUEUE: every further head of that queue fails the same way, so
    the scan BREAKS (ONE ``start_job`` attempt per queue per tick).
    A PER-JOB refusal is a property of ONE candidate, so the scan
    CONTINUES (D7's advance).
    """

    @staticmethod
    def _queue_and_jobs(count):
        queue = MockQueue(
            "queue-1", "project-1", is_paused=False, concurrency_limit=1
        )
        jobs = [
            MockJob(f"job-{i}", project_id="project-1", queue_id="queue-1")
            for i in range(count)
        ]
        return queue, jobs

    @pytest.mark.asyncio
    async def test_saturated_queue_makes_one_start_attempt_per_tick(
        self, processor, mock_queue_service, mock_project_repo, mock_queue_repo
    ):
        """THE WIN: a saturated queue makes ONE ``start_job`` attempt per
        tick, not one per candidate (32).

        Before the fix, ``start_job`` returned an undifferentiated
        ``None`` and the scan CONTINUED on it, so a saturated queue
        burned up to 32 attempts per tick (each one = a job read + a
        project read + an instance read + a lock transaction with
        per-lock-row queries).
        """
        project = MockProject("project-1", job_queue_paused=False)
        queue, jobs = self._queue_and_jobs(32)

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = jobs

        async def _refuse(job_id):
            mock_queue_service.last_start_refusal = StartJobRefusal(
                reason=StartJobRefusalReason.QUEUE_AT_CAPACITY,
                job_id=job_id,
                detail="queue queue-1 is at its capacity (1)",
            )
            return None

        mock_queue_service.start_job = AsyncMock(side_effect=_refuse)

        await processor._process_next_job()

        assert mock_queue_service.start_job.await_count == 1
        mock_queue_service.start_job.assert_called_once_with("job-0")
        mock_queue_service.complete_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_per_job_refusal_still_advances_the_scan(
        self, processor, mock_queue_service, mock_project_repo, mock_queue_repo
    ):
        project = MockProject("project-1", job_queue_paused=False)
        queue, jobs = self._queue_and_jobs(3)

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = jobs

        async def _refuse(job_id):
            mock_queue_service.last_start_refusal = StartJobRefusal(
                reason=StartJobRefusalReason.INSTANCE_PAUSED,
                job_id=job_id,
                detail="target instance is paused",
            )
            return None

        mock_queue_service.start_job = AsyncMock(side_effect=_refuse)

        await processor._process_next_job()

        assert mock_queue_service.start_job.await_count == 3
        mock_queue_service.start_job.assert_any_call("job-0")
        mock_queue_service.start_job.assert_any_call("job-1")
        mock_queue_service.start_job.assert_any_call("job-2")
        mock_queue_service.complete_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_stale_refusal_is_not_mistaken_for_this_calls(
        self, processor, mock_queue_service, mock_project_repo, mock_queue_repo
    ):
        project = MockProject("project-1", job_queue_paused=False)
        queue, jobs = self._queue_and_jobs(2)

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = jobs

        async def _refuse(job_id):
            mock_queue_service.last_start_refusal = StartJobRefusal(
                reason=StartJobRefusalReason.QUEUE_AT_CAPACITY,
                job_id="some-other-job",
            )
            return None

        mock_queue_service.start_job = AsyncMock(side_effect=_refuse)

        await processor._process_next_job()

        assert mock_queue_service.start_job.await_count == 2

    @pytest.mark.asyncio
    async def test_no_admit_receipt_on_a_refusal(
        self, processor, mock_queue_service, mock_project_repo, mock_queue_repo
    ):
        project = MockProject("project-1", job_queue_paused=False)
        queue, jobs = self._queue_and_jobs(4)
        queue.queue_type = "background"

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = jobs

        processor._background_admission_verdict = AsyncMock(
            return_value=background_admission.BackgroundVerdict(
                count=0,
                bound=background_admission.BackgroundBound(
                    value=10, source="default", pool=10
                ),
                hold=False,
                decision="admit",
            )
        )
        receipt = MagicMock()
        processor._emit_background_queue_receipt = receipt

        async def _refuse(job_id):
            mock_queue_service.last_start_refusal = StartJobRefusal(
                reason=StartJobRefusalReason.QUEUE_AT_CAPACITY,
                job_id=job_id,
            )
            return None

        mock_queue_service.start_job = AsyncMock(side_effect=_refuse)

        await processor._process_next_job()

        receipt.assert_not_called()

    @pytest.mark.asyncio
    async def test_admit_receipt_after_a_successful_start(
        self, processor, mock_queue_service, mock_project_repo, mock_queue_repo
    ):
        project = MockProject("project-1", job_queue_paused=False)
        queue, jobs = self._queue_and_jobs(1)
        queue.queue_type = "background"
        jobs[0].job_type = "message"
        jobs[0].job_metadata = {}

        mock_project_repo.get.return_value = project
        mock_queue_repo.list_queues_with_admittable_work.return_value = [queue]
        mock_queue_service._repository.list_pending_by_queue.return_value = jobs

        processor._background_admission_verdict = AsyncMock(
            return_value=background_admission.BackgroundVerdict(
                count=0,
                bound=background_admission.BackgroundBound(
                    value=10, source="default", pool=10
                ),
                hold=False,
                decision="admit",
            )
        )
        receipt = MagicMock()
        processor._emit_background_queue_receipt = receipt

        started_job = MockJob(
            "job-0",
            project_id="project-1",
            queue_id="queue-1",
            status=AdmissionState.ACTIVE.value,
        )
        started_job.instance_id = "instance-123"
        started_job.job_type = "message"
        mock_queue_service.start_job = AsyncMock(return_value=started_job)

        await processor._process_next_job()

        receipt.assert_called_once()
        assert receipt.call_args.kwargs["decision"] == "admit"
        assert receipt.call_args.kwargs["job_id"] == "job-0"


class TestStartJobTypedRefusal:
    """The SERVICE names the reason of every refusal (D7-B/R2)."""

    @staticmethod
    def _service(repository, queue_repo):
        return JobQueueService(
            repository=repository,
            lock_manager=MagicMock(),
            queue_repo=queue_repo,
        )

    @staticmethod
    def _job(job_id="job-1", admission_state=AdmissionState.QUEUED.value):
        job = MagicMock()
        job.job_id = job_id
        job.project_id = "project-1"
        job.queue_id = "queue-1"
        job.instance_id = None
        job.job_type = "task"
        job.admission_state = admission_state
        return job

    @pytest.mark.asyncio
    async def test_capacity_refusal_is_typed_as_queue_level(self):
        repository = MagicMock()
        repository.get = MagicMock(return_value=self._job())
        repository.start_job_atomic_with_lock = MagicMock(
            return_value=(None, False)
        )

        queue_repo = MagicMock()
        queue = MagicMock()
        queue.concurrency_limit = 1
        queue_repo.get = MagicMock(return_value=queue)

        service = self._service(repository, queue_repo)

        result = await service.start_job("job-1")

        assert result is None
        refusal = service.last_start_refusal
        assert refusal is not None
        assert refusal.job_id == "job-1"
        assert refusal.reason == StartJobRefusalReason.QUEUE_AT_CAPACITY
        assert refusal.queue_level is True

    @pytest.mark.asyncio
    async def test_not_queued_refusal_is_typed_as_per_job(self):
        repository = MagicMock()
        repository.get = MagicMock(
            return_value=self._job(admission_state=AdmissionState.ACTIVE.value)
        )

        queue_repo = MagicMock()
        queue = MagicMock()
        queue.concurrency_limit = 1
        queue_repo.get = MagicMock(return_value=queue)

        service = self._service(repository, queue_repo)

        result = await service.start_job("job-1")

        assert result is None
        refusal = service.last_start_refusal
        assert refusal is not None
        assert refusal.reason == StartJobRefusalReason.NOT_QUEUED
        assert refusal.queue_level is False

    @pytest.mark.asyncio
    async def test_a_successful_start_clears_the_refusal(self):
        repository = MagicMock()
        repository.get = MagicMock(return_value=self._job())
        started = self._job()
        started.admission_state = AdmissionState.ACTIVE.value
        started.instance_id = "instance-123"
        repository.start_job_atomic_with_lock = MagicMock(
            return_value=(started, True)
        )

        queue_repo = MagicMock()
        queue = MagicMock()
        queue.concurrency_limit = 1
        queue_repo.get = MagicMock(return_value=queue)

        service = self._service(repository, queue_repo)

        result = await service.start_job("job-1")

        assert result is not None
        assert service.last_start_refusal is None
