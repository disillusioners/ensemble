"""Regression tests for the blueprint build-lease RELEASE path.

The C7 blueprint build lease (``blueprint_build_lease`` project metadata)
is released by TWO seams:

* **AGENT seam** — the blueprinter calls ``blueprint_release_lease`` with
  the coordinator's ``run_token``. The token reaches the agent through the
  JOB MESSAGE body (the ``[blueprint-trigger]`` block).
* **DAEMON seam** — :meth:`JobFeedbackObserver._finalize_job` releases the
  lease when the blueprinter job terminalizes (the safety net for an agent
  that never calls the tool).

Both seams were DEAD before this suite existed:

* the daemon seam read ``project_id`` from ``job_metadata`` — but
  ``project_id`` is a JobItem COLUMN and is NEVER written into
  ``job_metadata``, so the guard could not pass;
* the agent seam had no way to obtain the token: the job→agent delivery
  forwards only ``DISPATCH_CHAIN_KEY`` in the message metadata, and the
  blueprinter has no job-reading tool.

And with no expiry on the lease, a leaked lease blocked every subsequent
trigger until a daemon restart.

Everything here runs on SQLite (in-memory, ``StaticPool``) — no
PostgreSQL, no live DB, no network.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.constants
import daemon.services.blueprint_trigger_coordinator as coordinator_module
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.queue_repository import JobQueueRepository
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.project.repository import SQLModelProjectRepository
from daemon.services.blueprint_job_helper import enqueue_blueprinter_job
from daemon.services.blueprint_trigger_coordinator import (
    LEASE_META_KEY,
    BlueprintTriggerCoordinator,
)
from daemon.services.job_feedback_observer import (
    JobFeedbackObserver,
    _FinalizeJobResult,
    _ProcessingJobContext,
)
from daemon.services.job_lock_manager import JobLockManager
from daemon.services.job_queue_mgmt_service import JobQueueMgmtService
from daemon.services.job_queue_service import JobQueueService
from daemon.tools.blueprint import create_blueprint_tools


# ── Fixtures ──────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _system_default_project(monkeypatch):
    """``normalize_project_id`` needs the system default to be set.

    The job-queue ``enqueue`` path normalizes ``project_id`` through
    :mod:`daemon.services.project_normalizer`, which raises when the
    system default is unset. Mirrors the fixture in
    ``tests/job_queue/conftest.py``.
    """
    monkeypatch.setattr(
        daemon.constants,
        "SYSTEM_DEFAULT_PROJECT_ID",
        "71931ae0-0f25-5fbf-853b-2a78cc978d7e",
        raising=False,
    )


@pytest.fixture
def engine():
    """Fresh in-memory SQLite with all SQLModel tables created.

    Same shape as ``tests/services/test_blueprint_trigger_coordinator.py``.
    """
    e = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(e)
    return e


@pytest.fixture
def project_repo(engine):
    return SQLModelProjectRepository(engine)


@pytest.fixture
def project(project_repo):
    return project_repo.create(name="proj", project_type="general")


@pytest.fixture
def pid(project):
    return project.project_id


@pytest.fixture
def coordinator(project_repo):
    """Real coordinator — no job_queue_service (unit-test default)."""
    return BlueprintTriggerCoordinator(project_repository=project_repo)


@pytest.fixture
def job_repo(engine):
    return JobRepository(engine)


@pytest.fixture
def job_queue_service(engine, job_repo, pid):
    """REAL JobQueueService on SQLite, with the system queues provisioned.

    The queues are provisioned for the project under test — the helper
    resolves ``system_background_queue`` BY PROJECT ID.
    """
    queue_repo = JobQueueRepository(engine)
    lock_manager = JobLockManager(lock_repo=LockRepository(engine))
    mgmt = JobQueueMgmtService(queue_repo=queue_repo, job_repo=job_repo)
    # The helper looks up ``system_background_queue`` by name.
    asyncio.run(mgmt.auto_provision_system_queues(pid))
    return JobQueueService(
        repository=job_repo,
        lock_manager=lock_manager,
        queue_repo=queue_repo,
    )


@pytest.fixture
def tool_manager(coordinator, pid):
    """Manager double exposing the REAL coordinator to the tool layer."""
    manager = MagicMock()
    manager._blueprint_trigger_coordinator = coordinator
    manager._instance_repository.get.return_value = MagicMock(project_id=pid)
    return manager


# ── Helpers ───────────────────────────────────────────────────────────


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


async def _claim_and_enqueue(
    *,
    coordinator: BlueprintTriggerCoordinator,
    job_queue_service: Any,
    project_id: str,
    mode: str = "rebuild",
    trigger_type: str = "rebuild",
    blueprint_id: str | None = None,
    job_id: str | None = None,
):
    """Claim a lease and enqueue a REAL blueprinter job for it.

    Returns ``(claim_result, enqueued_job_id)``.
    """
    job_id = job_id or f"job-{mode}-{project_id[:8]}"
    claim = await coordinator.try_claim(project_id, mode, job_id)
    assert claim.claimed is True
    enqueued = await enqueue_blueprinter_job(
        job_queue_service=job_queue_service,
        project_id=project_id,
        trigger_type=trigger_type,
        message="Rebuild all project blueprints.",
        run_token=claim.run_token,
        job_id=job_id,
        source="admin-endpoint",
        blueprint_id=blueprint_id,
    )
    return claim, enqueued


def _make_observer(
    *,
    job_repo: JobRepository,
    coordinator: BlueprintTriggerCoordinator,
) -> JobFeedbackObserver:
    """A real observer whose DB half is stubbed (house test pattern).

    ``_finalize_job_db_sync`` opens a ``WriteGuardSession`` over the
    instance manager's engine — unavailable in a unit test — so it is
    replaced by a stub that returns the same payload shape the real
    helper returns (see ``tests/job_queue/test_job_feedback_observer.py``).
    The ASYNC half — which owns the blueprint lease release — runs for
    real.
    """
    instance_manager = MagicMock()
    instance_manager._blueprint_trigger_coordinator = coordinator
    instance_manager._events_service = None
    instance_manager._task_repo = None
    instance_manager._get_last_assistant_message_raw = AsyncMock(
        return_value="blueprint build finished"
    )

    job_queue_service = AsyncMock()
    # These are looked up via ``getattr(..., None)`` on the service. Left
    # as auto-created mock children they would return coroutines where
    # the observer expects plain data (the watcher fetch would yield an
    # un-iterable coroutine). None = "no watcher repo / no resolver",
    # which is the production shape for a service that has not been
    # wired with them.
    job_queue_service._watcher_repo = None
    job_queue_service._work_resolver = None

    observer = JobFeedbackObserver(
        event_bus=MagicMock(),
        job_queue_service=job_queue_service,
        job_repo=job_repo,
        lock_repo=MagicMock(),
        project_repo=MagicMock(),
        instance_manager=instance_manager,
    )

    def _fake_sync(
        job_id,
        instance_id,
        terminal_status,
        result_summary,
        error_message,
        already_finalized_job_id=None,
    ):
        return _FinalizeJobResult(
            skip=False,
            terminal_status=terminal_status,
            job_id=job_id,
            instance_id=instance_id,
            parent_id=None,
            agent_id="blueprinter",
            result_summary=result_summary,
            error_message=error_message,
            locks_released=1,
            instance_was_terminal=False,
        )

    observer._finalize_job_db_sync = _fake_sync
    return observer


def _trigger_block(message: str) -> dict[str, Any]:
    """Parse the ``[blueprint-trigger]`` block out of a job message."""
    marker = "[blueprint-trigger]"
    assert marker in message, f"no trigger block in message: {message!r}"
    payload = message.split(marker, 1)[1].strip()
    return json.loads(payload)


def _release_lease_tool(manager: MagicMock):
    """Return the ``blueprint_release_lease`` tool from the factory."""
    tools = create_blueprint_tools(manager, "inst-1", "blueprinter")
    return tools[-1]


# ── 1. The daemon-side safety net (SEAM B) ────────────────────────────


class TestDaemonSideRelease:
    """The daemon releases the lease when the blueprinter job terminalizes."""

    def test_lease_is_released_when_job_terminalizes(
        self,
        coordinator,
        job_queue_service,
        job_repo,
        project_repo,
        pid,
        engine,
    ):
        """THE PRIMARY PRODUCTION PATH.

        claim → enqueue a real job → the job terminalizes → the observer's
        release seam runs → the lease is FREE.

        RE-PINNED (commit 9, B5): the daemon-side release is
        SELF-GUARDED — it fires only when the backing job is TERMINAL.
        Two things this harness must therefore provide (production
        provides both):
          * the coordinator is WIRED to the queue service (the guard's
            authority — ``manager.py`` calls
            ``coordinator.set_job_queue_service(service)``); and
          * the JobItem row is TERMINAL when the release runs. The
            observer's DB half is STUBBED here (it needs a
            WriteGuardSession over the instance manager's engine), so the
            stub's effect on the row is simulated: the row is moved to
            ``done`` before the finalize runs, exactly as the real
            terminalization would.
        """
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coordinator,
                job_queue_service=job_queue_service,
                project_id=pid,
            )
        )

        # Precondition: the lease is held and the job row carries the
        # token in its metadata.
        assert _run(coordinator.is_active(pid)) is True
        row = job_repo.get(job_id)
        assert row is not None
        assert row.job_metadata.get("run_token") == claim.run_token
        # The job row's project lives in the COLUMN — never in the
        # metadata map (this is what made the daemon seam dead).
        assert row.project_id == pid
        assert "project_id" not in row.job_metadata

        # The guard's two production preconditions.
        coordinator.set_job_queue_service(job_queue_service)
        _set_admission_state(engine, job_id, "done")

        observer = _make_observer(job_repo=job_repo, coordinator=coordinator)
        ctx = _ProcessingJobContext(instance_id="inst-1", job_id=job_id)
        _run(observer._finalize_job(ctx, "inst-1", "completed"))

        # The lease must be FREE after the job terminalized.
        assert _run(coordinator.is_active(pid)) is False
        assert project_repo.get_metadata(pid, LEASE_META_KEY) is None

    def test_lease_is_released_when_job_errors(
        self,
        coordinator,
        job_queue_service,
        job_repo,
        project_repo,
        pid,
        engine,
    ):
        """The FAILED/ERROR terminal branch releases the lease too.

        RE-PINNED (commit 9, B5) — see the note on the sibling node:
        the release is self-guarded, so the coordinator is wired to the
        queue service and the JobItem row is TERMINAL (``dead``) when
        the release runs.
        """
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coordinator,
                job_queue_service=job_queue_service,
                project_id=pid,
            )
        )
        assert claim.run_token

        coordinator.set_job_queue_service(job_queue_service)
        _set_admission_state(engine, job_id, "dead")

        observer = _make_observer(job_repo=job_repo, coordinator=coordinator)
        ctx = _ProcessingJobContext(instance_id="inst-1", job_id=job_id)
        _run(observer._finalize_job(ctx, "inst-1", "error", "boom"))

        assert _run(coordinator.is_active(pid)) is False
        assert project_repo.get_metadata(pid, LEASE_META_KEY) is None


# ── 2. The agent-side seam (SEAM A) ───────────────────────────────────


class TestAgentSideRelease:
    """The job message carries the lease token; the agent can release it."""

    def test_job_message_carries_the_lease_token(
        self,
        coordinator,
        job_queue_service,
        job_repo,
        pid,
    ):
        """The ``[blueprint-trigger]`` block carries the COORDINATOR token."""
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coordinator,
                job_queue_service=job_queue_service,
                project_id=pid,
            )
        )
        row = job_repo.get(job_id)
        payload = _trigger_block(row.message)
        # The token in the message IS the coordinator's run_token.
        assert payload["lease_token"] == claim.run_token
        # And it is NOT the pending-queue claim token — the name must be
        # unambiguous against ``blueprint_claim_pending``'s run_token.
        assert "run_token" not in payload
        assert payload["trigger"] == "rebuild"

    def test_single_mode_block_carries_blueprint_id(
        self,
        coordinator,
        job_queue_service,
        job_repo,
        pid,
    ):
        """The ``single`` trigger mode carries its blueprint id."""
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coordinator,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="single",
                trigger_type="single",
                blueprint_id="bp-123",
            )
        )
        row = job_repo.get(job_id)
        payload = _trigger_block(row.message)
        assert payload["trigger"] == "single"
        assert payload["blueprint_id"] == "bp-123"
        assert payload["lease_token"] == claim.run_token

    def test_agent_can_release_with_the_token_from_the_message(
        self,
        coordinator,
        job_queue_service,
        job_repo,
        project_repo,
        tool_manager,
        pid,
    ):
        """An agent that reads the message can release the lease."""
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coordinator,
                job_queue_service=job_queue_service,
                project_id=pid,
            )
        )
        row = job_repo.get(job_id)
        payload = _trigger_block(row.message)

        release = _release_lease_tool(tool_manager)
        result = _run(release.ainvoke({"lease_token": payload["lease_token"]}))

        assert "released" in result.lower()
        assert _run(coordinator.is_active(pid)) is False
        assert project_repo.get_metadata(pid, LEASE_META_KEY) is None


# ── 3. Idempotency + cross-lease safety ───────────────────────────────


class TestReleaseSemantics:
    """A double release is benign; a stale token never frees a live lease."""

    def test_double_release_is_a_benign_noop(
        self, coordinator, tool_manager, pid,
    ):
        """Second release: no exception, benign wording, lease stays free."""
        claim = _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        release = _release_lease_tool(tool_manager)

        first = _run(release.ainvoke({"lease_token": claim.run_token}))
        assert "released" in first.lower()

        second = _run(release.ainvoke({"lease_token": claim.run_token}))
        # Benign — NOT an error-flavoured message.
        assert not second.lower().startswith("error")
        assert "not found" not in second.lower()
        assert "no lease" in second.lower()
        # The lease stays free.
        assert _run(coordinator.is_active(pid)) is False

    def test_legacy_run_token_argument_still_works(
        self, coordinator, tool_manager, pid,
    ):
        """The existing prompt contract (``run_token=``) keeps working."""
        claim = _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        release = _release_lease_tool(tool_manager)
        result = _run(release.ainvoke({"run_token": claim.run_token}))
        assert "released" in result.lower()
        assert _run(coordinator.is_active(pid)) is False

    def test_release_without_any_token_is_benign(
        self, coordinator, tool_manager, pid,
    ):
        """The token argument is optional — a call with none is a no-op."""
        _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        release = _release_lease_tool(tool_manager)
        result = _run(release.ainvoke({}))
        assert not result.lower().startswith("error")
        # The lease is NOT released — no token, no release.
        assert _run(coordinator.is_active(pid)) is True

    def test_stale_token_does_not_release_a_later_lease(
        self, coordinator, tool_manager, pid,
    ):
        """A token from an EARLIER run must not free a LATER run's lease."""
        first = _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        release = _release_lease_tool(tool_manager)
        assert "released" in _run(
            release.ainvoke({"lease_token": first.run_token})
        ).lower()

        # A later run claims the lease again.
        second = _run(coordinator.try_claim(pid, "rebuild", "job-B"))
        assert second.claimed is True
        assert second.run_token != first.run_token

        # The stale token must NOT release the new lease.
        stale = _run(release.ainvoke({"lease_token": first.run_token}))
        assert "no lease" in stale.lower()
        assert _run(coordinator.is_active(pid)) is True

        # The current token still works.
        assert "released" in _run(
            release.ainvoke({"lease_token": second.run_token})
        ).lower()
        assert _run(coordinator.is_active(pid)) is False


# ── 4. Lease expiry (SEAM C) ──────────────────────────────────────────


class TestLeaseExpiry:
    """The lease expires on an absolute TTL measured from ``claimed_at``."""

    def test_expired_lease_is_treated_as_free_by_try_claim(
        self, coordinator_with_queue, job_queue_service, project_repo, pid,
        engine, monkeypatch,
    ):
        """A LOST expired lease does not coalesce forever — it is reclaimed.

        RE-PINNED to the R2 semantics (commit 7, 2026-12-08). The old
        node aged an ancient lease with NO queue service wired and
        asserted the TTL reclaimed it. Under R2 a lease with no queue to
        consult is INDETERMINATE ("I could not look") and is KEPT — so
        the node now wires the REAL queue and makes the backing job
        genuinely GONE (claimed, never enqueued), which is the positive
        LOST proof. ``verdict is True`` (job row absent) ⇒ re-claim.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        claim = _run(coord.try_claim(pid, "rebuild", "job-stale"))
        assert claim.claimed is True
        # No JobItem row was ever created for that job_id — GONE.
        _age_current_lease(project_repo, pid)

        result = _run(coord.try_claim(pid, "rebuild", "job-NEW"))
        assert result.claimed is True
        assert result.job_id == "job-NEW"
        assert result.coalesced is False
        # The stale lease is gone — replaced by the fresh claim.
        lease = project_repo.get_metadata(pid, LEASE_META_KEY)
        assert lease["run_token"] == result.run_token

    def test_fresh_lease_still_coalesces(
        self, coordinator, pid,
    ):
        """A lease inside the TTL still coalesces (no behaviour change)."""
        first = _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        second = _run(coordinator.try_claim(pid, "rebuild", "job-B"))
        assert second.claimed is False
        assert second.coalesced is True
        assert second.job_id == "job-A"
        assert first.run_token

    def test_sweep_releases_an_expired_lost_lease(
        self, coordinator_with_queue, project_repo, pid, monkeypatch,
    ):
        """The sweep frees a LOST lease past the TTL.

        RE-PINNED to R2 (commit 7): the old node relied on the no-service
        arm aging the lease out. Under R2 that arm is INDETERMINATE and
        KEEPS the lease, so this node now proves the positive LOST case —
        an aged lease whose backing job row is GONE (claimed, never
        enqueued) — which the sweep releases.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        claim = _run(coord.try_claim(pid, "rebuild", "job-stale"))
        assert claim.claimed is True
        _age_current_lease(project_repo, pid)

        released = _run(coord.sweep_expired_leases())
        assert released == 1
        assert project_repo.get_metadata(pid, LEASE_META_KEY) is None
        assert _run(coord.is_active(pid)) is False

    def test_sweep_keeps_a_live_lease(
        self, coordinator, project_repo, pid, monkeypatch,
    ):
        """The sweep does NOT free a lease inside the TTL."""
        _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")

        released = _run(coordinator.sweep_expired_leases())
        assert released == 0
        assert _run(coordinator.is_active(pid)) is True

    def test_ttl_is_env_tunable_per_run(
        self, coordinator_with_queue, project_repo, pid, monkeypatch,
    ):
        """``BLUEPRINT_LEASE_TTL_MINUTES`` is read PER RUN.

        RE-PINNED to R2 (commit 7, 2026-12-08), then to LOST-LEASE-ONLY
        (R1 withdrawn). The TTL knob lives on the ``_lease_is_lost``
        surface (``is_active`` / ``try_claim`` / ``_maybe_release_expired``)
        — NOT on the sweep's job-aware leg, which releases a GONE /
        terminal job at ANY age. So the knob is exercised through
        ``is_active`` against a GONE job: inside a huge TTL the aged lease
        is ACTIVE (kept); under a 1-minute TTL it is LOST (absent).
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        claim = _run(coord.try_claim(pid, "rebuild", "job-gone-ttl"))
        assert claim.claimed is True
        # No JobItem row exists for that job_id — GONE (lost when aged).
        _age_current_lease(project_repo, pid)

        # A huge TTL keeps the (ancient) lease ACTIVE. ~19 years — the
        # lease is stamped 2020-01-01.
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "10000000")
        assert _run(coord.is_active(pid)) is True
        assert _run(coord._lease_is_lost(pid, _lease(project_repo, pid))) is False

        # A 1-minute TTL makes the (still ancient) lease LOST — the knob
        # is read per run, not cached.
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "1")
        assert _run(coord._lease_is_lost(pid, _lease(project_repo, pid))) is True
        assert _run(coord.is_active(pid)) is False


# ── 5. Terminality is read from JobItem.admission_state ─────────────────
#
# DEFECT (fixed 2026-12-08): ``_job_is_terminal`` read
# ``getattr(job, "status", None) or getattr(job, "state", None)`` and
# returned True when both were absent — which they ALWAYS are on a real
# ``JobItem``: the table has no ``status`` and no ``state`` column, and
# ``admission_state`` (``queued`` | ``active`` | ``done`` | ``dead``) is
# the sole authority since Phase 4/5. Every live job therefore read as
# terminal, so the boot-time reconciliation released every LIVE
# blueprint build lease.
#
# The tests below use the REAL ``JobQueueService`` and REAL JobItem rows
# so the probe exercises the production path.


@pytest.fixture
def coordinator_with_queue(project_repo, job_queue_service):
    """Coordinator wired to the REAL ``JobQueueService``.

    Mirrors the production wiring (``daemon/manager.py`` calls
    ``coordinator.set_job_queue_service(service)``), so the terminality
    probe reads a REAL ``JobItem`` row.
    """
    return BlueprintTriggerCoordinator(
        project_repository=project_repo,
        job_queue_service=job_queue_service,
    )


def _admission_state(engine, job_id: str) -> str | None:
    """Read a JobItem's ``admission_state`` straight from the DB."""
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT admission_state FROM job_queue_items WHERE job_id = :job_id"
            ),
            {"job_id": job_id},
        ).fetchone()
    return None if row is None else row[0]


def _set_admission_state(engine, job_id: str, state: str) -> None:
    """Force a JobItem's ``admission_state`` (the four-value vocabulary)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE job_queue_items SET admission_state = :state "
                "WHERE job_id = :job_id"
            ),
            {"state": state, "job_id": job_id},
        )


def _set_instance_id(engine, job_id: str, instance_id: str) -> None:
    """Attach a holder instance to a JobItem row (raw SQL)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE job_queue_items SET instance_id = :iid "
                "WHERE job_id = :job_id"
            ),
            {"iid": instance_id, "job_id": job_id},
        )


def _lease(project_repo, pid) -> dict | None:
    return project_repo.get_metadata(pid, LEASE_META_KEY)


def _age_lease(project_repo, pid, lease: dict, iso: str) -> None:
    """Rewrite the lease's ``claimed_at`` so the TTL leg can fire."""
    aged = dict(lease)
    aged["claimed_at"] = iso
    project_repo.set_metadata(pid, LEASE_META_KEY, aged)


class TestTerminalityReadsAdmissionState:
    """``_job_is_terminal`` must read ``JobItem.admission_state``."""

    @pytest.mark.parametrize("state", ["queued", "active"])
    def test_live_job_keeps_the_lease_and_the_claim_coalesces(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine, state,
    ):
        """A live job (queued / active) must NOT release the lease.

        This is the exact defect statement: the old implementation read
        a field the row does not have, concluded "terminal", released
        the lease, and the next trigger claimed a SECOND job instead of
        coalescing onto the in-flight one.
        """
        coord = coordinator_with_queue
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-live",
            )
        )
        assert claim.claimed is True
        assert _admission_state(engine, job_id) == "queued"
        _set_admission_state(engine, job_id, state)

        # The reconciliation must NOT release the lease.
        assert _run(coord.reconcile_on_startup()) == 0
        assert _lease(project_repo, pid) is not None

        # A same-mode trigger COALESCES onto the in-flight job.
        second = _run(coord.try_claim(pid, "rebuild", "job-second"))
        assert second.claimed is False
        assert second.coalesced is True
        assert second.job_id == job_id

    @pytest.mark.parametrize("state", ["done", "dead"])
    def test_terminal_job_releases_the_lease(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine, state,
    ):
        """A terminal job (done / dead) releases the lease."""
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-terminal",
            )
        )
        _set_admission_state(engine, job_id, state)

        assert _run(coord.reconcile_on_startup()) == 1
        assert _lease(project_repo, pid) is None

        # The next trigger claims FRESH (no stale lease to coalesce on).
        third = _run(coord.try_claim(pid, "rebuild", "job-fresh"))
        assert third.claimed is True
        assert third.coalesced is False
        assert third.job_id == "job-fresh"

    def test_missing_job_row_releases_the_lease(
        self, coordinator_with_queue, project_repo, pid,
    ):
        """A lease whose job row is GONE is orphaned — release it."""
        coord = coordinator_with_queue
        claim = _run(coord.try_claim(pid, "rebuild", "job-never-enqueued"))
        assert claim.claimed is True

        # No JobItem row was ever created for that job_id.
        assert _run(coord.reconcile_on_startup()) == 1
        assert _lease(project_repo, pid) is None

    def test_sweep_keeps_a_live_lease_with_a_queued_job(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine, monkeypatch,
    ):
        """The sweep's job-aware leg must NOT release a live lease.

        This is the failure mode the sweep would have shipped with if
        the terminality fix had NOT ridden along with ``fa2935f14``: the
        sweep reuses ``_maybe_release_orphaned`` -> ``_job_is_terminal``,
        so a broken probe turns a boot-time defect into a
        30-minute-interval one.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-sweep-queued",
            )
        )
        assert _admission_state(engine, job_id) == "queued"

        assert _run(coord.sweep_expired_leases()) == 0
        assert _lease(project_repo, pid) is not None

    def test_sweep_releases_a_live_lease_with_a_done_job(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine, monkeypatch,
    ):
        """The sweep's job-aware leg DOES release a terminal job's lease."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-sweep-done",
            )
        )
        _set_admission_state(engine, job_id, "done")

        assert _run(coord.sweep_expired_leases()) == 1
        assert _lease(project_repo, pid) is None

    def test_ttl_backstop_does_not_expire_a_live_job(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine, monkeypatch,
    ):
        """THE LEASE MUST NOT BE EXPIRED WHILE ITS JOB IS STILL ALIVE.

        Leader ruling 2026-12-08: the TTL is a backstop for a LOST
        lease, not a licence to abandon a running one. An aged lease
        whose JobItem is still ``active`` keeps its lease.

        Measured reason: the observed blueprint scan interval is 10-25 h
        — far longer than the 180-minute TTL — so expiring a live
        lease would re-claim and enqueue ANOTHER job on every scan,
        re-introducing the very accumulation the terminality fix
        removes.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-never-ends",
            )
        )
        _set_admission_state(engine, job_id, "active")
        lease = _lease(project_repo, pid)
        assert lease is not None
        _age_lease(project_repo, pid, lease, "2020-01-01T00:00:00+00:00")

        assert _run(coord.sweep_expired_leases()) == 0
        assert _lease(project_repo, pid) is not None
        assert _run(coord.is_active(pid)) is True

    def test_ttl_backstop_does_not_fire_inside_a_huge_ttl(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine, monkeypatch,
    ):
        """With a huge TTL the aged lease is kept (the knob is honoured)."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "10000000")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-huge-ttl",
            )
        )
        _set_admission_state(engine, job_id, "active")
        lease = _lease(project_repo, pid)
        _age_lease(project_repo, pid, lease, "2020-01-01T00:00:00+00:00")

        assert _run(coord.sweep_expired_leases()) == 0
        assert _lease(project_repo, pid) is not None


class _StubJob:
    """A minimal stand-in for ``JobItem`` (attribute bag)."""

    def __init__(self, **attrs: Any) -> None:
        for key, value in attrs.items():
            setattr(self, key, value)


class _StubJobService:
    """A stub whose ``get_job`` returns (or raises) a canned row."""

    def __init__(self, job: Any = None, raises: bool = False) -> None:
        self._job = job
        self._raises = raises

    async def get_job(self, job_id: str) -> Any:
        if self._raises:
            raise RuntimeError("queue down")
        return self._job


class _NoApiJobService:
    """A service that exposes NO job-reading API at all."""


class TestJobIsTerminalTriState:
    """Unit-level tri-state of ``_job_is_terminal``."""

    @pytest.mark.parametrize(
        "admission_state,expected",
        [
            ("done", True),
            ("dead", True),
            ("queued", False),
            ("active", False),
            ("something-else", None),
            (None, None),
        ],
    )
    def test_tri_state_per_admission_state(
        self, project_repo, admission_state, expected,
    ):
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state=admission_state)
            ),
        )
        assert _run(coord._job_is_terminal("job-x")) is expected

    def test_enum_member_is_accepted(self, project_repo):
        """The enum member works as well as the raw column string."""
        from daemon.repositories.job_queue.models import AdmissionState

        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state=AdmissionState.DONE)
            ),
        )
        assert _run(coord._job_is_terminal("job-x")) is True

    def test_raising_service_is_indeterminate(self, project_repo):
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(raises=True),
        )
        assert _run(coord._job_is_terminal("job-x")) is None

    def test_missing_job_row_is_terminal(self, project_repo):
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(job=None),
        )
        assert _run(coord._job_is_terminal("job-x")) is True

    def test_service_without_a_job_api_is_indeterminate(self, project_repo):
        """No usable API -> keep the lease (the TTL sweep is the backstop)."""
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_NoApiJobService(),
        )
        assert _run(coord._job_is_terminal("job-x")) is None


class TestLeaseLifecycleWithARealJob:
    """The whole C7 lease lifecycle against a real queued job."""

    def test_claim_enqueue_reconcile_coalesce_finish_reconcile(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
    ):
        coord = coordinator_with_queue
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-lifecycle",
            )
        )
        assert claim.claimed is True
        assert _admission_state(engine, job_id) == "queued"

        # 1. Reconcile while the job is queued -> the lease stays.
        assert _run(coord.reconcile_on_startup()) == 0
        assert _lease(project_repo, pid) is not None

        # 2. A same-mode trigger coalesces onto the in-flight job.
        second = _run(coord.try_claim(pid, "rebuild", "job-lifecycle-2"))
        assert second.claimed is False
        assert second.coalesced is True
        assert second.job_id == job_id

        # 3. The job finishes -> reconcile releases the lease.
        _set_admission_state(engine, job_id, "done")
        assert _run(coord.reconcile_on_startup()) == 1
        assert _lease(project_repo, pid) is None

        # 4. The next trigger claims fresh.
        third = _run(coord.try_claim(pid, "rebuild", "job-lifecycle-3"))
        assert third.claimed is True
        assert third.coalesced is False
        assert third.job_id == "job-lifecycle-3"


# ── 6. The TTL is a backstop for a LOST lease, never a licence to
#       abandon a running one (leader ruling 2026-12-08) ─────────────────
#
# fa2935f14's 180-minute TTL is SHORTER than the observed 10-25 h
# blueprint scan interval. On its own it would therefore never produce
# a coalescing window: every scan would re-claim and enqueue ANOTHER
# job — the accumulation the terminality fix removes. The TTL now fires
# ONLY for a LOST lease (job row gone / soft-deleted / terminal / no
# queue service wired). A live JobItem (queued / active) is NEVER
# expired, and an INDETERMINATE probe NEVER expires one either.


def _job_row_count(engine) -> int:
    with engine.begin() as conn:
        return conn.execute(
            text("SELECT COUNT(*) FROM job_queue_items")
        ).fetchone()[0]


def _age_current_lease(project_repo, pid, iso: str = "2020-01-01T00:00:00+00:00"):
    lease = _lease(project_repo, pid)
    assert lease is not None
    _age_lease(project_repo, pid, lease, iso)


class TestLostLeaseBackstop:
    """T1-T6 — the TTL fires for a LOST lease and never for a LIVE one."""

    @pytest.mark.parametrize("state", ["active", "queued"])
    def test_t1_old_lease_with_a_live_job_coalesces_and_enqueues_nothing(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
        state,
    ):
        """T1: an aged lease with a live job COALESCES — no second job."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-original",
            )
        )
        assert claim.claimed is True
        _set_admission_state(engine, job_id, state)
        _age_current_lease(project_repo, pid)
        rows_before = _job_row_count(engine)

        second = _run(coord.try_claim(pid, "rebuild", "job-new"))

        assert second.claimed is False
        assert second.coalesced is True
        assert second.job_id == job_id
        # The lease is still held.
        assert _lease(project_repo, pid) is not None
        assert _run(coord.is_active(pid)) is True
        # NO new job was enqueued.
        assert _job_row_count(engine) == rows_before

    def test_t2_old_lease_with_an_active_job_is_not_swept(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
    ):
        """T2: the sweep does not release an aged lease with a live job."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-sweep-active",
            )
        )
        _set_admission_state(engine, job_id, "active")
        _age_current_lease(project_repo, pid)

        assert _run(coord.sweep_expired_leases()) == 0
        assert _run(coord.is_active(pid)) is True
        assert _lease(project_repo, pid) is not None

    def test_t3_old_lease_whose_job_row_is_gone_is_swept_and_reclaimed(
        self, coordinator_with_queue, project_repo, pid, monkeypatch,
    ):
        """T3: a LOST lease (job row gone) ages out and is reclaimed."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        claim = _run(coord.try_claim(pid, "rebuild", "job-never-inserted"))
        assert claim.claimed is True
        _age_current_lease(project_repo, pid)

        assert _run(coord.sweep_expired_leases()) == 1
        assert _lease(project_repo, pid) is None

        # The next claim is fresh.
        second = _run(coord.try_claim(pid, "rebuild", "job-fresh"))
        assert second.claimed is True
        assert second.coalesced is False
        assert second.job_id == "job-fresh"

    def test_t4_old_lease_with_an_indeterminate_probe_is_kept(
        self, project_repo, pid, monkeypatch,
    ):
        """T4: an INDETERMINATE probe (queue raises) KEEPS the lease.

        INVERTED 2026-12-08 (terminality follow-up). "I could not look"
        is NOT "nothing in flight" — the house guideline
        ``guideline-fail-closed-census-gate`` forbids turning a failed
        probe into "nothing in flight". A failed probe must never
        license an actuating decision, so an aged lease whose probe is
        indeterminate is NOT swept, and a same-mode trigger COALESCES
        onto the existing job instead of enqueueing a second one.

        The earlier ruling ("an indeterminate probe ages the lease out")
        was CORRECTED — its "probe indeterminate" clause was imprecise.
        The genuinely-gone case is now covered by a POSITIVE read (a
        soft-deleted row, or a terminal ``admission_state``), so ``None``
        carries no "gone" meaning any more.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(raises=True),
        )
        claim = _run(coord.try_claim(pid, "rebuild", "job-indeterminate"))
        assert claim.claimed is True
        _age_current_lease(project_repo, pid)

        # The sweep does NOT release it — the probe failed.
        assert _run(coord.sweep_expired_leases()) == 0
        assert _lease(project_repo, pid) is not None

        # A same-mode trigger COALESCES onto the existing job.
        second = _run(coord.try_claim(pid, "rebuild", "job-indeterminate-2"))
        assert second.claimed is False
        assert second.coalesced is True
        assert second.job_id == "job-indeterminate"

    def test_t5_old_lease_with_no_queue_service_is_KEPT(
        self, coordinator, project_repo, pid, monkeypatch,
    ):
        """T5 (INVERTED): with NO queue service the aged lease is KEPT.

        RE-PINNED to the R2 semantics (commit 7, 2026-12-08). fa2935f14
        shipped the OPPOSITE arm: with no queue to consult the lease was
        aged out. R2 rules that arm INDETERMINATE — "I could not look" is
        NOT "nothing in flight" (``guideline-fail-closed-census-gate``),
        so a release must never be licensed by it. The lease stays, at
        ANY age, until a queue is wired or the agent releases it.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        claim = _run(coordinator.try_claim(pid, "rebuild", "job-no-queue"))
        assert claim.claimed is True
        _age_current_lease(project_repo, pid)

        assert _run(coordinator.sweep_expired_leases()) == 0
        assert _lease(project_repo, pid) is not None
        # ``try_claim`` also treats it as held (it coalesces, never
        # re-claims behind an indeterminate probe).
        again = _run(coordinator.try_claim(pid, "rebuild", "job-no-queue-2"))
        assert again.claimed is False
        assert again.coalesced is True

    def test_t6_lease_inside_the_ttl_with_a_live_job_coalesces(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
    ):
        """T6: boundary — inside the TTL, behaviour is unchanged."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-inside-ttl",
            )
        )
        _set_admission_state(engine, job_id, "active")

        second = _run(coord.try_claim(pid, "rebuild", "job-inside-ttl-2"))
        assert second.claimed is False
        assert second.coalesced is True
        assert second.job_id == job_id
        assert _lease(project_repo, pid) is not None


# ── 7. A SOFT-DELETED JobItem is GONE (terminality follow-up) ───────────
#
# ``JobRepository.get`` resolves a JobItem with ``db_session.get(...)``
# and applies NO ``deleted_at IS NULL`` filter, so a tombstoned row
# comes back with its DELETION-TIME ``admission_state`` snapshot
# (``active``) intact. Read as ALIVE, it pinned the lease FOREVER and
# the TTL never fired — the exact wedge the TTL was carried to prevent.
#
# The repository-level gap is DELIBERATELY NOT fixed here (it changes
# the contract for every caller of a shared method — the front door
# routed it as a SEPARATE finding). The fix is the coordinator's READ.


class TestSoftDeletedJobIsGone:
    """A soft-deleted JobItem must not pin a blueprint build lease."""

    def _claim_and_soft_delete(
        self,
        coordinator_with_queue,
        job_queue_service,
        job_repo,
        project_repo,
        pid,
        engine,
    ):
        """Claim + enqueue, then tombstone the job while it is ``active``.

        Returns ``(coordinator, job_id)``. The row keeps
        ``admission_state='active'`` — that IS the point: the
        tombstoned row's state is a deletion-time snapshot, NOT a
        liveness claim.
        """
        coord = coordinator_with_queue
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-soft-deleted",
            )
        )
        assert claim.claimed is True
        _set_admission_state(engine, job_id, "active")
        deleted = job_repo.soft_delete(job_id)
        assert deleted is not None
        assert deleted.deleted_at is not None
        assert deleted.admission_state == "active"
        return coord, job_id

    def test_soft_deleted_job_reads_as_terminal(
        self,
        coordinator_with_queue,
        job_queue_service,
        job_repo,
        project_repo,
        pid,
        engine,
    ):
        """The probe sees the tombstoned row as GONE, not as ALIVE."""
        coord, job_id = self._claim_and_soft_delete(
            coordinator_with_queue,
            job_queue_service,
            job_repo,
            project_repo,
            pid,
            engine,
        )
        assert _run(coord._job_is_terminal(job_id)) is True

    def test_soft_deleted_job_releases_the_lease_on_reconcile(
        self,
        coordinator_with_queue,
        job_queue_service,
        job_repo,
        project_repo,
        pid,
        engine,
    ):
        """The startup reconciliation releases the lease."""
        coord, _job_id = self._claim_and_soft_delete(
            coordinator_with_queue,
            job_queue_service,
            job_repo,
            project_repo,
            pid,
            engine,
        )
        assert _run(coord.reconcile_on_startup()) == 1
        assert _lease(project_repo, pid) is None

    def test_soft_deleted_job_ages_out_under_the_ttl(
        self,
        coordinator_with_queue,
        job_queue_service,
        job_repo,
        project_repo,
        pid,
        engine,
        monkeypatch,
    ):
        """An aged lease on a soft-deleted job is swept, then re-claimed."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord, _job_id = self._claim_and_soft_delete(
            coordinator_with_queue,
            job_queue_service,
            job_repo,
            project_repo,
            pid,
            engine,
        )
        _age_current_lease(project_repo, pid)

        # The TTL leg fires: the backing job is GONE.
        assert _run(coord.sweep_expired_leases()) == 1
        assert _lease(project_repo, pid) is None

        # The next trigger claims FRESH (no coalesce onto the dead job).
        second = _run(coord.try_claim(pid, "rebuild", "job-fresh-after-delete"))
        assert second.claimed is True
        assert second.coalesced is False
        assert second.job_id == "job-fresh-after-delete"


class TestStaleTokenDaemonRelease:
    """The STALE-TOKEN LEASE PIN — the daemon-side release keys on job_id."""

    def test_a_lease_naming_a_terminalized_job_is_released_despite_a_token_mismatch(
        self, project_repo, pid,
    ):
        """(a) job_id matches, token does NOT ⇒ RELEASED daemon-side.

        The stranded-build shape: each build job carried a token minted
        at ITS scan time; a later scan minted a NEW token, so the live
        lease names a DIFFERENT token. A token-keyed release returns
        False on the mismatch and the lease pinning the terminal job is
        never freed. ``release_by_job`` keys on the lease's ``job_id``.

        RE-PINNED (commit 9, B5): the daemon-side release is now
        SELF-GUARDED — it releases ONLY when the backing job is
        TERMINAL. The coordinator is therefore wired to a queue service
        whose ``get_job`` reports the terminal row; without one the
        probe is INDETERMINATE and the release is REFUSED (that is the
        guard, not a regression — see ``TestReleaseByJobSelfGuard``).
        """
        # A lease whose token is from an EARLIER scan.
        project_repo.set_metadata(
            pid,
            LEASE_META_KEY,
            {
                "run_token": "token-from-an-earlier-scan",
                "job_id": "job-terminal",
                "mode": "rebuild",
                "claimed_at": "2026-12-08T00:00:00+00:00",
            },
        )
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="done")
            ),
        )
        # The daemon-side release names the terminalized job.
        assert _run(coord.release_by_job(pid, "job-terminal")) is True
        assert project_repo.get_metadata(pid, LEASE_META_KEY) is None

    def test_a_lease_naming_a_DIFFERENT_job_is_NOT_released(
        self, coordinator, project_repo, pid,
    ):
        """(v) A lease naming ANOTHER job is NOT released (over-broad guard)."""
        project_repo.set_metadata(
            pid,
            LEASE_META_KEY,
            {
                "run_token": "tok",
                "job_id": "job-B",
                "mode": "rebuild",
                "claimed_at": "2026-12-08T00:00:00+00:00",
            },
        )
        # Releasing by a DIFFERENT job_id must not touch job-B's lease.
        assert _run(coordinator.release_by_job(pid, "job-A")) is False
        assert project_repo.get_metadata(pid, LEASE_META_KEY) is not None

    def test_a_release_by_job_with_no_lease_is_a_noop(self, coordinator, pid):
        assert _run(coordinator.release_by_job(pid, "job-x")) is False

    def test_the_agent_token_release_is_UNCHANGED_by_the_job_release(
        self, coordinator, tool_manager, pid,
    ):
        """(b) A stale AGENT token still does NOT release a later lease.

        ``release(project_id, run_token)`` keeps its token check — this is
        the carried test that must stay green after the daemon-side
        re-key.
        """
        first = _run(coordinator.try_claim(pid, "rebuild", "job-A"))
        second_claim = _run(coordinator.try_claim(pid, "rebuild", "job-B"))
        # A later run claimed the lease again.
        assert second_claim.claimed is False  # still coalescing on job-A
        release = _release_lease_tool(tool_manager)
        assert "released" in _run(
            release.ainvoke({"lease_token": first.run_token})
        ).lower()
        # A fresh claim now succeeds.
        fresh = _run(coordinator.try_claim(pid, "rebuild", "job-B"))
        assert fresh.claimed is True
        # The STALE (first) token must NOT free the fresh lease.
        stale = _run(release.ainvoke({"lease_token": first.run_token}))
        assert "no lease" in stale.lower()
        assert _run(coordinator.is_active(pid)) is True

    def test_the_observer_releases_by_job_id_on_terminalization(
        self, coordinator, job_queue_service, job_repo, project_repo, pid, engine,
    ):
        """(a, seam-level) The observer's seam keys on the lease's job_id.

        A real blueprinter job terminalizes; the observer's release runs
        for real and frees the lease EVEN IF the lease's token differ
        from the job's stored token (the stranded shape).

        RE-PINNED (commit 9, B5): the release is SELF-GUARDED — it fires
        only when the backing job is TERMINAL. The observer's DB half is
        STUBBED in this harness (it needs a WriteGuardSession over the
        instance manager's engine), so the stub's effect on the JobItem
        row is simulated here: the row is moved to ``done`` BEFORE the
        finalize runs, exactly as the real terminalization would.
        """
        claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coordinator,
                job_queue_service=job_queue_service,
                project_id=pid,
            )
        )
        # Simulate the stale-token shape: replace the lease's token with a
        # DIFFERENT value while keeping its job_id.
        lease = _lease(project_repo, pid)
        stale = dict(lease)
        stale["run_token"] = "token-from-an-earlier-scan"
        project_repo.set_metadata(pid, LEASE_META_KEY, stale)
        # The guard's precondition: the backing job is TERMINAL.
        _set_admission_state(engine, job_id, "done")
        # The coordinator must be able to PROBE the job (the guard's
        # authority is the queue service).
        coordinator.set_job_queue_service(job_queue_service)

        observer = _make_observer(job_repo=job_repo, coordinator=coordinator)
        ctx = _ProcessingJobContext(instance_id="inst-1", job_id=job_id)
        _run(observer._finalize_job(ctx, "inst-1", "completed"))

        # Released daemon-side DESPITE the token mismatch.
        assert _lease(project_repo, pid) is None
        assert _run(coordinator.is_active(pid)) is False



# ── 9. The R2/R3 hazard pin — _lease_is_lost NEVER raises (commit 7) ────
#
# The coordinator's existing except wraps ONLY the terminality call — a
# probe that raises OUTSIDE that wrap would escape _lease_is_lost into
# try_claim / is_active and become a NEW CRASH PATH in the claim path.
# With NO liveness probe added (R1 withdrawn), the pin asserts the
# SURVIVING contract: a raising queue service is INDETERMINATE, and
# _lease_is_lost returns False (KEEP) without raising.


class TestLeaseIsLostNeverRaises:
    def test_a_raising_queue_service_never_escapes_lease_is_lost(
        self, project_repo, pid, monkeypatch,
    ):
        """A raising queue ⇒ indeterminate ⇒ keep; NO exception escapes."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(raises=True),
        )
        claim = _run(coord.try_claim(pid, "rebuild", "job-raise"))
        assert claim.claimed is True
        lease = _lease(project_repo, pid)
        _age_lease(project_repo, pid, lease, "2020-01-01T00:00:00+00:00")

        # Direct call: must not raise, must answer False (keep).
        lost = _run(coord._lease_is_lost(pid, _lease(project_repo, pid)))
        assert lost is False

        # And through the public surfaces: no crash, lease kept.
        assert _run(coord.sweep_expired_leases()) == 0
        assert _run(coord.reconcile_on_startup()) == 0
        assert _run(coord.is_active(pid)) is True
        assert _lease(project_repo, pid) is not None

    def test_no_service_is_indeterminate_and_never_raises(
        self, coordinator, project_repo, pid, monkeypatch,
    ):
        """No queue ⇒ indeterminate ⇒ keep; NO exception escapes (R2)."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        _run(coordinator.try_claim(pid, "rebuild", "job-no-svc"))
        lease = _lease(project_repo, pid)
        _age_lease(project_repo, pid, lease, "2020-01-01T00:00:00+00:00")
        assert _run(coordinator._lease_is_lost(pid, _lease(project_repo, pid))) is False
        assert _run(coordinator.sweep_expired_leases()) == 0
        assert _lease(project_repo, pid) is not None


class TestFirstBootSweepGuard:
    """R2 — the TTL/lost-lease evaluation runs on the FIRST BOOT."""

    def test_the_boot_pass_releases_an_aged_lost_lease(
        self, coordinator_with_queue, project_repo, pid, monkeypatch,
    ):
        """reconcile_on_startup applies _maybe_release_expired (the guard)."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        claim = _run(coord.try_claim(pid, "rebuild", "job-boot-gone"))
        assert claim.claimed is True
        # No JobItem row — GONE (lost).
        _age_current_lease(project_repo, pid)
        assert _run(coord.reconcile_on_startup()) == 1, (
            "the FIRST BOOT must apply the TTL/lost evaluation — waiting "
            "for the 30-minute sweep would leave the project blocked"
        )
        assert _lease(project_repo, pid) is None

    def test_the_boot_pass_never_expires_a_live_job_at_any_age(
        self, coordinator_with_queue, job_queue_service, project_repo, pid, engine,
        monkeypatch,
    ):
        """A LIVE job's aged lease is NOT expired by the boot pass."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-boot-live",
            )
        )
        _set_admission_state(engine, job_id, "active")
        _age_current_lease(project_repo, pid)
        assert _run(coord.reconcile_on_startup()) == 0
        assert _lease(project_repo, pid) is not None


# ── 10. THE AGED-BUT-KEPT LEASE MUST NOT BE SILENT (commit 8, B1) ─────
#
# The keep path (an aged lease whose backing job is still ALIVE) was
# SILENT: the lease stayed held, the project stayed blocked, and NOTHING
# reported it. In a lane whose stated purpose is to END INVISIBLE
# STARVATION, a silent keep is the worst possible outcome — it leaves
# the invisibility in place.
#
# The fix emits a WARNING naming the PROJECT, the JOB, the lease's AGE
# and the TTL, RATE-LIMITED PER PROJECT — the limiter is what makes the
# emission safe on the hot paths (try_claim / is_active both pass
# through the keep path).


_COORDINATOR_LOGGER = "daemon.services.blueprint_trigger_coordinator"


@pytest.fixture(autouse=True)
def _reset_kept_lease_warning_state():
    """The rate limiter is module-global — every test starts clean."""
    coordinator_module.reset_kept_lease_warning_state()
    yield
    coordinator_module.reset_kept_lease_warning_state()


def _kept_lease_warnings(caplog) -> list[str]:
    """Every AGED-lease-KEPT warning line, in emission order."""
    return [
        rec.getMessage()
        for rec in caplog.records
        if rec.levelno == logging.WARNING
        and "AGED lease KEPT" in rec.getMessage()
    ]


class TestAgedButKeptLeaseIsNotSilent:
    """B1 — the keep path WARNS (rate-limited per project)."""

    def test_an_aged_but_kept_lease_emits_one_warning_naming_the_facts(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
        caplog,
    ):
        """ONE WARNING naming the project, the job, the age and the TTL."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-aged-kept",
            )
        )
        _set_admission_state(engine, job_id, "active")
        _age_current_lease(project_repo, pid)

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 1, (
            f"the aged-but-kept path must warn exactly once, got {warnings!r}"
        )
        line = warnings[0]
        assert pid in line, f"the warning must name the project: {line}"
        assert job_id in line, f"the warning must name the job: {line}"
        assert "ttl=180 min" in line, f"the warning must name the TTL: {line}"
        assert "age=" in line, f"the warning must name the age: {line}"
        age_minutes = float(
            line.split("age=", 1)[1].split(" min", 1)[0].split(",")[0]
        )
        assert age_minutes > 180, (
            f"the quoted age must exceed the TTL (it is the lease's age): {line}"
        )

    def test_a_second_evaluation_inside_the_rate_window_is_silent(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
        caplog,
    ):
        """The rate limiter bounds the hot path: ONE line per interval."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-aged-kept-2",
            )
        )
        _set_admission_state(engine, job_id, "active")
        _age_current_lease(project_repo, pid)

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True
            assert _run(coord.is_active(pid)) is True
            assert _run(coord.sweep_expired_leases()) == 0

        assert len(_kept_lease_warnings(caplog)) == 1, (
            "the rate limiter must collapse the repeated hot-path "
            "evaluations into ONE line"
        )

    def test_after_the_rate_window_a_new_line_is_emitted(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
        caplog,
    ):
        """Past the window the signal comes back — the lease stays visible."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        clock = {"now": 1000.0}
        monkeypatch.setattr(
            coordinator_module, "_monotonic_now", lambda: clock["now"]
        )
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-aged-kept-3",
            )
        )
        _set_admission_state(engine, job_id, "active")
        _age_current_lease(project_repo, pid)

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True
            assert len(_kept_lease_warnings(caplog)) == 1
            # Still inside the window → no second line.
            clock["now"] += (
                coordinator_module.KEPT_LEASE_WARNING_INTERVAL_MINUTES * 60
            ) - 1
            assert _run(coord.is_active(pid)) is True
            assert len(_kept_lease_warnings(caplog)) == 1
            # Past the window → a NEW line.
            clock["now"] += 2
            assert _run(coord.is_active(pid)) is True

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 2, (
            f"a new interval must produce a new line, got {warnings!r}"
        )

    def test_a_lease_inside_the_ttl_never_warns(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
        caplog,
    ):
        """Inside the TTL there is nothing to report — no warning."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-fresh-kept",
            )
        )
        _set_admission_state(engine, job_id, "active")

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True

        assert _kept_lease_warnings(caplog) == [], (
            "a lease INSIDE the TTL is not aged — it must not warn"
        )

    def test_a_terminal_job_releases_instead_of_warning(
        self,
        coordinator_with_queue,
        job_queue_service,
        project_repo,
        pid,
        engine,
        monkeypatch,
        caplog,
    ):
        """A gone/terminal job takes the RELEASE path — no keep-warning."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = coordinator_with_queue
        _claim, job_id = _run(
            _claim_and_enqueue(
                coordinator=coord,
                job_queue_service=job_queue_service,
                project_id=pid,
                mode="rebuild",
                trigger_type="rebuild",
                job_id="job-terminal-kept",
            )
        )
        _set_admission_state(engine, job_id, "done")
        _age_current_lease(project_repo, pid)

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.sweep_expired_leases()) == 1

        assert _kept_lease_warnings(caplog) == [], (
            "a terminal job RELEASES the lease — the keep-warning must "
            "not fire"
        )
        assert _lease(project_repo, pid) is None


# ── 12. THE MISSING PINS (commit 14) ────────────────────────────────────
#
# The independent review of commits 12 (785c70d99) + 13 (5142f8276) ran
# the mutation legs and found THREE pins that were CLAIMED but did NOT
# EXIST — every one of the three mutations yielded ZERO red:
#
#   1. the K2/K4 keep-arm reasons (NO-QUEUE-SERVICE / PROBE-RAISED /
#      INDETERMINATE) had NO pin at all — only the ALIVE arm was pinned
#      (``TestAgedButKeptLeaseIsNotSilent`` above);
#   2. the job-less arm of ``_lease_is_lost`` had NO pin;
#   3. the TTL gate on the job-less deletion had NO pin.
#
# A claim that a pin exists when it does not is the exact class this lane
# removes, so the pins are added here. THE PRODUCTION CODE IS UNTOUCHED
# (it is correct and reviewed) — this section is test-only.
#
# THE CODE IS THE AUTHORITY FOR THE EMITTED STRINGS. The keep path warns
# (coordinator.py:929-946):
#
#   "C7: AGED lease KEPT for project %s (job=%s, age=%s, ttl=%s min,
#    reason=%s) — the backing job is %s, so the TTL does not release it;
#    ..."
#
# and the reason is one of NO-QUEUE-SERVICE (no queue service, :864-866),
# ALIVE (the job is live, :876-878), PROBE-RAISED (the probe itself
# raised, :883) and INDETERMINATE (the probe could not determine the
# verdict, :883).
#
# ⚠ THE PROBE-RAISED ARM IS NOT THE "get_job RAISED" ARM. An exception
# raised BY ``get_job`` is caught INSIDE ``_job_is_terminal``
# (coordinator.py:1256-1263), which returns ``None`` — so the caller
# cannot tell a swallowed exception from a clean indeterminate, and the
# emitted reason is ``INDETERMINATE``, NOT ``PROBE-RAISED``.
# ``PROBE-RAISED`` is reached only when the probe ESCAPES
# ``_job_is_terminal`` — the ``getattr(svc, "get_job", None)`` at
# coordinator.py:1254 sits OUTSIDE that method's try block, so a service
# whose ``get_job`` ATTRIBUTE access raises reaches it. The
# ``_RaisingGetJobAttributeService`` double below is exactly that shape.


def _write_lease(project_repo, pid, *, job_id, claimed_at, run_token="tok"):
    """Write a lease with an explicit shape (``job_id`` may be ``None``)."""
    project_repo.set_metadata(
        pid,
        LEASE_META_KEY,
        {
            "run_token": run_token,
            "job_id": job_id,
            "mode": "rebuild",
            "claimed_at": claimed_at,
        },
    )


def _iso_minutes_ago(minutes: float) -> str:
    """An ISO-8601 timestamp ``minutes`` minutes in the past."""
    return (
        datetime.now(timezone.utc) - timedelta(minutes=minutes)
    ).isoformat()


class _RaisingGetJobAttributeService:
    """A service whose ``get_job`` ATTRIBUTE access raises.

    This is the ONLY shape that reaches the ``PROBE-RAISED`` arm: the
    exception escapes ``_job_is_terminal`` (the ``getattr`` at
    coordinator.py:1254 is OUTSIDE that method's try block), so the
    caller in ``_lease_is_lost`` sees a RAISED probe rather than a
    swallowed one.
    """

    @property
    def get_job(self):
        raise RuntimeError("queue probe exploded")


class TestAgedKeepReasonsArePinned:
    """K2/K4 — every aged-keep arm NAMES the reason it kept the lease.

    The keep path is rate-limited per project; the autouse
    ``_reset_kept_lease_warning_state`` fixture gives every test a clean
    limiter, so exactly ONE line is expected per evaluation.
    """

    def test_the_no_queue_service_arm_keeps_the_lease_and_names_the_reason(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """K2 — no queue service: KEEP the lease, name the reason."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(project_repository=project_repo)
        _write_lease(
            project_repo, pid,
            job_id="job-no-queue", claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True, (
                "with no queue service the verdict is INDETERMINATE — the "
                "lease must be KEPT"
            )

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 1, (
            f"the aged-keep path must warn exactly once, got {warnings!r}"
        )
        line = warnings[0]
        assert "reason=NO-QUEUE-SERVICE" in line, (
            f"the no-queue-service arm must name its reason: {line}"
        )
        assert "job-no-queue" in line, f"the warning must name the job: {line}"
        assert _lease(project_repo, pid) is not None, (
            "the lease must stay held while the probe is impossible"
        )

    def test_the_probe_raised_arm_keeps_the_lease_and_names_the_reason(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """K4 — a probe that ESCAPES keeps the lease and says PROBE-RAISED."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_RaisingGetJobAttributeService(),
        )
        _write_lease(
            project_repo, pid,
            job_id="job-probe-raised", claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True, (
                "a probe that raised cannot license a release — the lease "
                "must be KEPT"
            )

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 1, (
            f"the aged-keep path must warn exactly once, got {warnings!r}"
        )
        line = warnings[0]
        assert "reason=PROBE-RAISED" in line, (
            f"a raised probe must name its reason: {line}"
        )
        assert "probe error" in line, (
            f"the raised probe must be reported in the line: {line}"
        )
        assert "queue probe exploded" in line, (
            f"the raised probe must be quoted: {line}"
        )
        assert _lease(project_repo, pid) is not None, (
            "the lease must stay held after a raised probe"
        )

    def test_a_raising_queue_read_keeps_the_lease_as_indeterminate(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """A ``get_job`` that RAISES is swallowed by the probe.

        ``_job_is_terminal`` catches the exception internally and returns
        ``None`` (coordinator.py:1256-1263), so the caller cannot tell it
        from a clean indeterminate — the emitted reason is
        ``INDETERMINATE``, NOT ``PROBE-RAISED``. Pinning the distinction
        keeps the two arms from being silently merged later.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(raises=True),
        )
        _write_lease(
            project_repo, pid,
            job_id="job-queue-raises", claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 1, (
            f"the aged-keep path must warn exactly once, got {warnings!r}"
        )
        line = warnings[0]
        assert "reason=INDETERMINATE" in line, (
            f"a swallowed queue exception is INDETERMINATE: {line}"
        )
        assert "reason=PROBE-RAISED" not in line, (
            f"a swallowed queue exception must NOT claim PROBE-RAISED: {line}"
        )
        assert _lease(project_repo, pid) is not None

    def test_a_service_without_a_usable_api_keeps_the_lease_as_indeterminate(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """No usable read API: INDETERMINATE — "I could not look"."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_NoApiJobService(),
        )
        _write_lease(
            project_repo, pid,
            job_id="job-no-api", claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 1, (
            f"the aged-keep path must warn exactly once, got {warnings!r}"
        )
        assert "reason=INDETERMINATE" in warnings[0], warnings[0]
        assert _lease(project_repo, pid) is not None

    def test_an_unrecognised_admission_state_keeps_the_lease_as_indeterminate(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """An unknown row state: INDETERMINATE, never terminal."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="something-else")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id="job-weird-state", claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.is_active(pid)) is True

        warnings = _kept_lease_warnings(caplog)
        assert len(warnings) == 1, (
            f"the aged-keep path must warn exactly once, got {warnings!r}"
        )
        assert "reason=INDETERMINATE" in warnings[0], warnings[0]
        assert _lease(project_repo, pid) is not None


class TestJobLessLeaseArms:
    """Item 2 + Item 3 — the job-less lease arms (lost, released, TTL-gated)."""

    def test_an_aged_job_less_lease_is_treated_as_absent(
        self, project_repo, pid, monkeypatch,
    ):
        """A job-less lease is LOST — it cannot block a claim.

        ``_lease_is_lost`` (coordinator.py:858-860) has nothing to probe
        without a ``job_id``, so the lease is lost however old it is and
        ``is_active`` reports it as ABSENT.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(project_repository=project_repo)
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(24 * 60),
        )

        assert _run(coord.is_active(pid)) is False, (
            "a job-less lease must not report itself as active"
        )

    def test_an_aged_job_less_lease_is_released_and_the_release_is_recorded(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """The sweep releases the job-less lease AND records the release at WARNING.

        The release happens on the LOST-LEASE (TTL) leg
        (coordinator.py:987), the SHARED release line reached by both the
        job-less arm (``_lease_is_lost`` returns True with a falsy
        ``job_id``) and the general expired-lease arm. The level is chosen
        by the presence of ``job_id``: a job-less (malformed / legacy)
        lease is released at WARNING (leader ruling — commit 15), while the
        general expired-lease release stays at INFO. The job-aware leg's
        own LOUD warning (coordinator.py:1181-1187) is the SECOND line of
        defence and is only reached when the TTL leg did not release.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(project_repository=project_repo)
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord.sweep_expired_leases()) == 1

        assert _lease(project_repo, pid) is None, (
            "an aged job-less lease must be released by the sweep"
        )
        records = [
            rec for rec in caplog.records
            if "released lost lease" in rec.getMessage()
        ]
        assert len(records) == 1, (
            f"the release must be recorded exactly once, got "
            f"{[r.getMessage() for r in records]!r}"
        )
        assert records[0].levelno == logging.WARNING, (
            "the LIVE job-less release must be WARNING (invisible at "
            f"INFO), got {records[0].levelname}"
        )
        message = records[0].getMessage()
        assert "job=None" in message, (
            f"the record must name the (absent) job: {message}"
        )
        # Item 4 (commit 16): the WARNING must say WHY it is loud — the
        # level alone is not a diagnosis. `job=None` states the absence;
        # the message now also names its CAUSE (no job_id on the lease;
        # malformed/legacy). A reader must not have to infer the reason
        # from the level.
        assert "no job_id" in message, (
            "the job-less release WARNING must say WHY it is a WARNING "
            f"(the lease carried no job_id): {message}"
        )
        assert "malformed" in message, (
            f"the warning must classify the lease as malformed/legacy: {message}"
        )
        assert pid in message, f"the record must name the project: {message}"

    def test_an_aged_general_expired_lease_is_released_at_info(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """The GENERAL expired-lease release stays at INFO (do NOT promote).

        A lease WITH a ``job_id`` whose backing job is GONE is released by
        the same shared line at ``coordinator.py:987``. That is a NORMAL,
        expected event — the ruling (commit 15) explicitly says DO NOT
        promote the general expired-lease release. Because the level is
        chosen by the presence of ``job_id``, a job-bearing lease must be
        recorded at INFO.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            # ``get_job`` returns None ⇒ the backing job is GONE ⇒ the
            # lease is LOST via the TTL leg, but it still carries a job_id.
            job_queue_service=_StubJobService(job=None),
        )
        _write_lease(
            project_repo, pid,
            job_id="job-general-gone", claimed_at=_iso_minutes_ago(24 * 60),
        )

        with caplog.at_level(logging.INFO, logger=_COORDINATOR_LOGGER):
            assert _run(coord.sweep_expired_leases()) == 1

        assert _lease(project_repo, pid) is None, (
            "an aged expired lease with a gone job must be released"
        )
        records = [
            rec for rec in caplog.records
            if "released lost lease" in rec.getMessage()
        ]
        assert len(records) == 1, (
            f"the release must be recorded exactly once, got "
            f"{[r.getMessage() for r in records]!r}"
        )
        assert records[0].levelno == logging.INFO, (
            "the GENERAL expired-lease release must stay INFO (a normal, "
            f"expected event), got {records[0].levelname}"
        )
        message = records[0].getMessage()
        assert "job=job-general-gone" in message, (
            f"the record must name the backing job: {message}"
        )
        assert pid in message, f"the record must name the project: {message}"

    def test_an_aged_job_less_lease_is_released_with_a_queue_service_present(
        self, project_repo, pid, monkeypatch,
    ):
        """A queue service does not change the job-less verdict."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(24 * 60),
        )

        assert _run(coord.sweep_expired_leases()) == 1
        assert _lease(project_repo, pid) is None, (
            "an aged job-less lease must be released even with a live job "
            "in the queue — it has no job_id to point at"
        )

    def test_the_startup_reconcile_releases_an_aged_job_less_lease(
        self, project_repo, pid, monkeypatch,
    ):
        """The boot pass releases the job-less lease too."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(project_repository=project_repo)
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(24 * 60),
        )

        assert _run(coord.reconcile_on_startup()) == 1
        assert _lease(project_repo, pid) is None

    def test_a_job_less_lease_inside_its_ttl_is_not_released_by_the_sweep(
        self, project_repo, pid, monkeypatch,
    ):
        """Item 3 — the TTL gate holds: inside the TTL the lease stays.

        Without the gate on the job-less deletion
        (coordinator.py:1175-1176) the job-aware leg would delete a
        FRESH job-less lease — a lease that is not yet even BACKED OFF.
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(5),
        )

        assert _run(coord.sweep_expired_leases()) == 0, (
            "a job-less lease INSIDE its TTL must not be released"
        )
        assert _lease(project_repo, pid) is not None, (
            "a job-less lease INSIDE its TTL must stay held"
        )

    def test_a_job_less_lease_inside_its_ttl_is_not_released_by_the_reconcile(
        self, project_repo, pid, monkeypatch,
    ):
        """The boot pass honours the TTL gate as well."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(5),
        )

        assert _run(coord.reconcile_on_startup()) == 0
        assert _lease(project_repo, pid) is not None

    def test_a_job_less_lease_past_its_ttl_is_released_by_the_sweep(
        self, project_repo, pid, monkeypatch,
    ):
        """The other direction: PAST the TTL the job-less lease goes."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(24 * 60),
        )

        assert _run(coord.sweep_expired_leases()) == 1
        assert _lease(project_repo, pid) is None

    def test_the_job_aware_leg_records_the_job_less_release_loudly(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """Item 2 — the job-aware leg's job-less release is LOUD.

        The lease is released (a job-less lease can never be coalesced,
        so keeping it forever would make the project permanently
        un-buildable) AND the release says so at WARNING
        (coordinator.py:1181-1187).
        """
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(24 * 60),
        )
        lease = _lease(project_repo, pid)

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord._maybe_release_orphaned(pid, lease)) is True

        assert _lease(project_repo, pid) is None, (
            "the job-aware leg must release the job-less lease"
        )
        loud = [
            rec.getMessage() for rec in caplog.records
            if rec.levelno == logging.WARNING
            and "job-less lease" in rec.getMessage()
        ]
        assert len(loud) == 1, (
            f"the job-less release must be recorded loudly, got {loud!r}"
        )
        assert pid in loud[0], f"the record must name the project: {loud[0]}"

    def test_the_job_aware_leg_keeps_a_job_less_lease_inside_its_ttl(
        self, project_repo, pid, monkeypatch, caplog,
    ):
        """Item 3 — the TTL gate on the job-less deletion, unit-level."""
        monkeypatch.setenv("BLUEPRINT_LEASE_TTL_MINUTES", "180")
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        _write_lease(
            project_repo, pid,
            job_id=None, claimed_at=_iso_minutes_ago(5),
        )
        lease = _lease(project_repo, pid)

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(coord._maybe_release_orphaned(pid, lease)) is False

        assert _lease(project_repo, pid) is not None, (
            "a job-less lease INSIDE its TTL must stay held"
        )
        loud = [
            rec.getMessage() for rec in caplog.records
            if rec.levelno == logging.WARNING
            and "job-less lease" in rec.getMessage()
        ]
        assert loud == [], (
            f"nothing is released inside the TTL — nothing to report: {loud!r}"
        )


# ── 11. THE RELEASE SELF-GUARD (commit 9, B5) ──────────────────────────
#
# ``release_by_job`` bypasses the TTL-age test AND the terminality test
# by design — it is the "the job is done, free the lease now" seam — and
# the ONLY thing standing between it and a wrong release was CALL-SITE
# DISCIPLINE. A call-site discipline is not a guard: a release that
# fires while the job is still RUNNING lets the next scan enqueue a
# DUPLICATE build of a live project.
#
# So the release REQUIRES a TERMINAL verdict, REFUSES an ALIVE job and
# REFUSES an INDETERMINATE one, and logs every refusal at WARNING with
# the ACTOR.


class TestReleaseByJobSelfGuard:
    """B5 — the daemon-side release is self-guarding."""

    @staticmethod
    def _lease_naming(project_repo, pid, job_id="job-guarded"):
        project_repo.set_metadata(
            pid,
            LEASE_META_KEY,
            {
                "run_token": "tok",
                "job_id": job_id,
                "mode": "rebuild",
                "claimed_at": "2026-12-08T00:00:00+00:00",
            },
        )

    def test_it_releases_when_the_backing_job_is_terminal(self, project_repo, pid):
        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="done")
            ),
        )
        assert _run(coord.release_by_job(pid, "job-guarded")) is True
        assert _lease(project_repo, pid) is None

    def test_it_refuses_when_the_backing_job_is_alive(self, project_repo, pid):
        """A LIVE job's lease must NOT be released (no duplicate builds)."""
        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        assert _run(coord.release_by_job(pid, "job-guarded")) is False
        assert _lease(project_repo, pid) is not None, (
            "the lease must stay held while its job is alive"
        )

    def test_it_refuses_when_the_probe_is_indeterminate(self, project_repo, pid):
        """"I could not look" never licenses an actuating decision."""
        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(raises=True),
        )
        assert _run(coord.release_by_job(pid, "job-guarded")) is False
        assert _lease(project_repo, pid) is not None

    def test_it_refuses_when_no_queue_service_is_wired(self, project_repo, pid):
        """No probe available ⇒ indeterminate ⇒ REFUSED."""
        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(project_repository=project_repo)
        assert _run(coord.release_by_job(pid, "job-guarded")) is False
        assert _lease(project_repo, pid) is not None

    def test_a_cross_project_release_is_still_impossible(
        self, project_repo, pid,
    ):
        """The guard does not widen the cross-project boundary."""
        other_project = project_repo.create(name="other", project_type="general")
        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="done")
            ),
        )
        # The OTHER project's id must not free THIS project's lease.
        assert _run(
            coord.release_by_job(other_project.project_id, "job-guarded")
        ) is False
        assert _lease(project_repo, pid) is not None

    def test_the_refusal_is_logged_at_warning_with_the_actor(
        self, project_repo, pid, caplog,
    ):
        """A refusal names WHO asked and WHAT the job's state was."""
        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_StubJobService(
                job=_StubJob(admission_state="active")
            ),
        )
        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            assert _run(
                coord.release_by_job(pid, "job-guarded", actor="unit-test-actor")
            ) is False

        refusals = [
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
            and "REFUSING the daemon-side lease release" in rec.getMessage()
        ]
        assert len(refusals) == 1, f"expected ONE refusal line, got {refusals!r}"
        line = refusals[0]
        assert "unit-test-actor" in line, (
            f"the refusal must name the ACTOR: {line}"
        )
        assert "job-guarded" in line, f"the refusal must name the job: {line}"
        assert "ALIVE" in line, (
            f"the refusal must name the job's state (ALIVE / "
            f"INDETERMINATE): {line}"
        )

    # ── the TIMEOUT arm of the release guard (commit 16, MUST-FIX) ───
    #
    # ``release_by_job`` wraps its probe in
    # ``asyncio.wait_for(..., timeout=RELEASE_GUARD_PROBE_TIMEOUT_SECONDS)``
    # (``:628-631``) and treats ``asyncio.TimeoutError`` as INDETERMINATE
    # — ``verdict = None`` — so the lease is KEPT. Before this pin NO test
    # exercised that branch (a whole-tree ``grep TimeoutError`` in
    # ``tests/`` hit only ``tests/conformance/``), which left TWO
    # invisible mutations:
    #
    #   (a) delete the ``wait_for`` altogether — the hung probe then never
    #       raises ``TimeoutError``, so the ``TIMED OUT`` warning is never
    #       emitted and the lease decision silently changes shape;
    #   (b) flip the handler's ``verdict = None`` to ``verdict = True`` —
    #       FAIL-OPEN on a hung probe: the release fires on "I could not
    #       look", the exact class this lane exists to close.
    #
    # Both legs must go RED against this node.

    def test_a_timed_out_probe_keeps_the_lease_and_warns(
        self, project_repo, pid, caplog, monkeypatch,
    ):
        """A probe that HANGS past the timeout must KEEP the lease and WARN.

        "I could not look" never licenses an actuating decision: the
        timeout arm maps the hung probe to INDETERMINATE (``None``), and
        ``release_by_job`` refuses on anything that is not ``True``.

        The timeout is monkeypatched to a tiny value and the fake service
        sleeps just past it, so the node costs ~0.2 s rather than the
        production 5 s.
        """
        monkeypatch.setattr(
            coordinator_module,
            "RELEASE_GUARD_PROBE_TIMEOUT_SECONDS",
            0.05,
        )

        class _HangingJobService:
            """``get_job`` outlives the (patched) guard timeout."""

            async def get_job(self, job_id: str) -> Any:
                await asyncio.sleep(0.2)
                # Never reached under the timeout; a terminal row here
                # would make the mutation-(b) leg release the lease.
                return _StubJob(admission_state="done")

        self._lease_naming(project_repo, pid)
        coord = BlueprintTriggerCoordinator(
            project_repository=project_repo,
            job_queue_service=_HangingJobService(),
        )

        with caplog.at_level(logging.WARNING, logger=_COORDINATOR_LOGGER):
            released = _run(coord.release_by_job(pid, "job-guarded"))

        # ── (ii) FIRST: the TIMEOUT arm actually FIRED. ───────────────
        # Asserted before the lease state so that mutation (a) — the
        # ``wait_for`` deleted — reds on the missing PROVENANCE of the
        # timeout branch (the hung probe never raises, so no warning),
        # not on a downstream symptom that a different bug could mimic.
        timeouts = [
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
            and "TIMED OUT" in rec.getMessage()
        ]
        assert len(timeouts) == 1, (
            "the timeout arm must emit exactly ONE 'TIMED OUT' warning — "
            "without it the probe HANG is invisible (mutation (a): a "
            f"deleted ``wait_for`` reds HERE). Got {timeouts!r}"
        )
        assert "job-guarded" in timeouts[0], (
            f"the timeout warning must name the job: {timeouts[0]}"
        )

        # ── (i) SECOND: the lease is KEPT. ────────────────────────────
        # The safety property, asserted on the ROW rather than on the
        # return value: mutation (b) — the handler's ``verdict = None``
        # flipped to ``True`` — releases the lease (fail-OPEN on "I could
        # not look") and reds HERE.
        assert _lease(project_repo, pid) is not None, (
            "a TIMED-OUT probe must KEEP the lease — releasing on 'I could "
            "not look' is the fail-open this guard exists to prevent "
            "(mutation (b) reds HERE)"
        )

        # ── (i) THIRD: the refusal is reported as such. ───────────────
        assert released is False, (
            "a TIMED-OUT probe is INDETERMINATE — the release must be "
            f"REFUSED, got {released!r}"
        )
        # The refusal is logged too (the INDETERMINATE arm), so the
        # operator sees BOTH the cause and the decision.
        refusals = [
            rec.getMessage()
            for rec in caplog.records
            if "REFUSING the daemon-side lease release" in rec.getMessage()
        ]
        assert len(refusals) == 1, f"expected ONE refusal line, got {refusals!r}"
        assert "INDETERMINATE" in refusals[0], (
            f"the refusal must classify the timed-out probe: {refusals[0]}"
        )


# ── 12. THE MANAGER-SIDE SWEEP GUARD (commit 9, B8) ───────────────────
#
# The manager's ``_run_blueprint_lease_sweep`` wrapper used to skip
# SILENTLY (DEBUG) when the coordinator was not wired. That skip leaves
# the wedged build leases UNRELEASED — the exact condition the sweep
# exists to end — with NO operational signal. The skip is still
# permitted; the SILENCE is not.


class TestManagerSweepGuard:
    """B8 — the manager-side counterpart of the two-line boot guard."""

    def test_the_manager_sweep_skip_is_not_silent(self, caplog):
        """A missing coordinator must be VISIBLE (WARNING), not DEBUG."""
        from daemon.manager import InstanceManager

        class _NoCoordinator:
            pass

        with caplog.at_level(logging.WARNING, logger="daemon.manager"):
            asyncio.run(
                InstanceManager._run_blueprint_lease_sweep(_NoCoordinator())
            )

        warnings = [
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
            and "blueprint_lease_sweep" in rec.getMessage()
        ]
        assert warnings, (
            "the manager's lease-sweep skip must NOT be silent — a silent "
            "skip leaves the wedged build leases unreleased"
        )
        assert "UNRELEASED" in warnings[0], (
            f"the warning must name the consequence: {warnings[0]}"
        )

    def test_the_manager_sweep_still_calls_the_coordinator(self):
        """The guard does not change the wired path — the sweep still runs."""
        from daemon.manager import InstanceManager

        calls = []

        class _Coordinator:
            async def sweep_expired_leases(self):
                calls.append(True)
                return 0

        class _WithCoordinator:
            _blueprint_trigger_coordinator = _Coordinator()

        asyncio.run(
            InstanceManager._run_blueprint_lease_sweep(_WithCoordinator())
        )
        assert calls == [True], "the wired path must still sweep"
