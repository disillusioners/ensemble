"""Regression assertions 6 + 7 of the ari-wedge acceptance contract (2026-12-24).

Authority (read-only, production incident):
``/home/nea/ari-wedge-handoff-20261224/REPORT-ari-chat-wedge-2026-12-24.md``
— §2 (the defect chain: **D2** = orphaned job claims are never finalised so
the claim gate blocks everything downstream; **D6** = a terminated instance is
revived by the next message, so the wedge re-forms itself) and §11.4 (the
seven regression assertions — this file owns **#6** and **#7**).

TEST-ONLY module: no production file is edited. Both assertions exercise the
REAL production code paths:

* assertion 6 — ``daemon/services/job_recovery_service.py``
  ``_pattern_h_zombie_active_close`` (the pattern-(h) reconciler, the D2
  site) and ``daemon/services/job_queue_service.py::JobQueueService.start_job``
  (the queue-slot admission);
* assertion 7 — the claim-gate sibling-deadlock belt at
  ``daemon/services/job_queue_service.py`` (the
  ``find_active_message_job_for_instance`` sibling lookup). The belt is
  DELIBERATELY UNTOUCHED by this release; §11.5 of the authority report
  requires it to stay in place while D1/D2 change dispatch eligibility.

Observed incident shape (the live census in the authority handoff, read-only):
instance ``1ec24f9a`` (agent ``ari``) held ACTIVE message job ``ffc749e2``
while four further message jobs for the SAME instance sat ``queued`` — the
belt deferral in its purest form. The instance was terminated and resurrected
TWICE in 15 minutes; each resurrection re-created the same claim and the
wedge re-formed itself. Nine orphaned claims had accumulated across the
fleet, seven of them dated 2026-12-23.

Two house conventions this file follows:

* file-local engine + raw-SQL seeders (the shape of
  ``tests/job_queue/test_claim_gate_sibling_deadlock_pins.py`` and
  ``tests/job_queue/zombie_close_helpers.py``) — per-test DB isolation, no
  external DB, no daemon boot, no env-poison risk;
* the belt's observable is its own log line
  (``"sibling ACTIVE message job Y already drives instance Z"``) — the
  deferral has no other externally-visible signal, so a caplog assertion is
  what separates "the belt fired" from "the belt did not fire" (a belt that
  defers EVERYTHING must fail the control leg, assertion 7b).
"""

from __future__ import annotations

import logging
import types
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, text
from sqlmodel import SQLModel

from daemon.repositories.instance.models import InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.job_queue.queue_repository import JobQueueRepository
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.task.models import TaskStatus, TaskType
from daemon.repositories.task.repository import TaskRepository
from daemon.services.dependency_bus import set_dependency_bus
from daemon.services.job_queue_service import JobQueueService
from daemon.services.job_recovery_service import JobRecoveryService


# ── Fixtures (file-local, per-test) ─────────────────────────────────────
#
# The fixture is deliberately NOT named ``engine``: ``tests/job_queue/
# conftest.py`` owns an autouse ``_truncate_tables(engine)`` fixture, and a
# module-level fixture of the same name would shadow the conftest's
# session-scoped engine for it — the truncate would then run against THIS
# file's FK-enabled engine and fail on delete order. The house belt pack
# avoids the same collision by naming its fixture ``bug_engine``.


@pytest.fixture
def rc_engine(tmp_path):
    """File-backed SQLite engine for the revive/claim assertions.

    File-backed (not ``:memory:``) so every test gets a clean DB and the
    ``asyncio.to_thread`` calls inside ``start_job`` /
    ``reconcile_drift_states`` can open their own connections without
    tripping SQLite's per-thread ``:memory:`` isolation. Mirrors the
    ``bug_engine`` fixture of
    ``tests/job_queue/test_claim_gate_sibling_deadlock_pins.py``.
    """
    db_path = tmp_path / "revive_no_stale_claim.db"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(eng, "connect")
    def _enable_fk(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


def _async_return(value):
    """A tiny awaitable-returning callable (no unittest.mock needed)."""

    async def _call(*_args, **_kwargs):
        return value

    return _call


@pytest.fixture
def bus():
    """Dependency bus with an EXPLICIT pending-watcher count.

    The pattern-(h) reconciler's bus gate treats an UNAVAILABLE bus as a
    fail-safe SKIP ("bus unavailable ⇒ fail-safe SKIP", the f2 Gate-1
    precedent), so an unwired bus would make the reconciler a no-op and the
    assertion vacuous. The mock shape is the house one
    (``tests/job_queue/zombie_close_helpers.py::make_bus_mock``): the
    AVAILABLE-0 shape, which lets the reconciler actually decide.
    """
    mock = types.SimpleNamespace()
    mock.pending_watchers = _async_return([])
    mock.count_pending_for_target = _async_return(0)
    mock.count_fulfillable_pending_for_target = _async_return(0)
    mock.count_pending_for_target_sync = lambda *a, **k: 0
    mock.count_fulfillable_pending_for_target_sync = lambda *a, **k: 0
    set_dependency_bus(mock)
    try:
        yield mock
    finally:
        set_dependency_bus(None)


# ── Seed helpers (raw SQL — house zombie-close helper style) ────────────


def _naive_now(offset_seconds: int = 0) -> datetime:
    """Naive-UTC datetime offset from now.

    Naive-UTC binds (the tz discipline of
    ``daemon/services/timestamps.py``): aware binds render ``+00:00``
    suffixes that make SQLite lexicographic comparisons against
    naive-bound cutoffs fragile.
    """
    return (
        datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(seconds=offset_seconds)
    )


def _iso_now(offset_seconds: int = 0) -> str:
    return (
        datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    ).isoformat()


def _seed_instance(
    engine,
    *,
    instance_id: str,
    status: str = InstanceStatus.RUNNING.value,
    agent_id: str = "ari",
    agent_dir: str = "agents/ari",
    project_id: str = "test-project",
    parent_id: str | None = None,
    age_seconds: int = 0,
) -> None:
    """Insert an ``instances`` row (the shape used by the house helpers)."""
    now_iso = _iso_now(age_seconds)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, version, parent_id,
                     last_activity_at)
                VALUES
                    (:instance_id, :agent_id, :agent_dir, :status, :project_id,
                     :created_at, :updated_at, 1, :parent_id,
                     :last_activity_at)
                """
            ),
            {
                "instance_id": instance_id,
                "agent_id": agent_id,
                "agent_dir": agent_dir,
                "status": status,
                "project_id": project_id,
                "created_at": now_iso,
                "updated_at": now_iso,
                "parent_id": parent_id,
                "last_activity_at": now_iso,
            },
        )


def _seed_queue(
    engine,
    *,
    queue_id: str,
    concurrency_limit: int = 1,
    project_id: str = "test-project",
) -> None:
    now_iso = _iso_now()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queues
                    (queue_id, project_id, queue_name, queue_name_lower,
                     queue_type, concurrency_limit, is_system, is_paused,
                     created_at, updated_at)
                VALUES
                    (:queue_id, :project_id, :queue_name, :queue_name_lower,
                     'fifo', :concurrency_limit, False, False,
                     :created_at, :updated_at)
                """
            ),
            {
                "queue_id": queue_id,
                "project_id": project_id,
                "queue_name": queue_id,
                "queue_name_lower": queue_id,
                "concurrency_limit": concurrency_limit,
                "created_at": now_iso,
                "updated_at": now_iso,
            },
        )


def _seed_job_item(
    engine,
    *,
    job_id: str,
    instance_id: str,
    job_type: str = "message",
    admission_state: str = AdmissionState.QUEUED.value,
    queue_id: str | None = None,
    age_seconds: int = 0,
    project_id: str = "test-project",
) -> None:
    """Seed a ``job_queue_items`` row.

    The column set matches the production mint sites: a ``message`` mirror
    (``daemon/services/instance_messaging.py``) and a ``task`` mirror (the
    agent-mission jobs that accumulate as orphans) share the same table and
    differ only in ``job_type``.
    """
    now_iso = _iso_now(age_seconds)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queue_items
                    (job_id, agent_id, agent_dir, message, source,
                     project_id, queue_id, priority, admission_state,
                     created_at, instance_id, job_type, retry_count,
                     terminal_reason, failed_at, deleted_at, version)
                VALUES
                    (:job_id, :agent_id, :agent_dir, 'hi', :source,
                     :project_id, :queue_id, 0, :admission_state,
                     :created_at, :instance_id, :job_type, 0,
                     NULL, NULL, NULL, 0)
                """
            ),
            {
                "job_id": job_id,
                "agent_id": "ari",
                "agent_dir": "agents/ari",
                "source": "agent:ari" if job_type == "task" else "api",
                "project_id": project_id,
                "queue_id": queue_id,
                "admission_state": admission_state,
                "created_at": now_iso,
                "instance_id": instance_id,
                "job_type": job_type,
            },
        )


def _seed_task(
    engine,
    *,
    work_id: str,
    instance_id: str,
    status: str = TaskStatus.COMPLETED.value,
    age_seconds: int = 0,
    completed: bool = True,
) -> None:
    """Insert a ``task`` row.

    ``work_id`` is the linkage handle between the JobItem and its Task
    (``job_queue_items.job_id == task.work_id`` — the documented mirror
    contract). ``age_seconds`` ages ``created_at``/``started_at``;
    ``completed_at`` is stamped only for a terminal verdict (the age clock
    the pattern-(h) candidate query reads).
    """
    stamp = _naive_now(age_seconds)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO task
                    (task_type, instance_id, message_id, status,
                     retry_count, created_at, cancel_requested,
                     retry_scheduled, work_id, is_deferred, is_background,
                     completed_at, started_at, last_heartbeat_at)
                VALUES
                    (:task_type, :instance_id, NULL, :status,
                     0, :created_at, FALSE, FALSE,
                     :work_id, FALSE, FALSE,
                     :completed_at, :started_at, :last_heartbeat_at)
                """
            ),
            {
                "task_type": TaskType.PROCESS_MESSAGE.value,
                "instance_id": instance_id,
                "status": status,
                "created_at": stamp,
                "work_id": work_id,
                "completed_at": stamp if completed else None,
                "started_at": stamp,
                "last_heartbeat_at": stamp,
            },
        )


def _seed_job_lock(
    engine,
    *,
    job_id: str,
    instance_id: str,
    queue_id: str = "test-queue",
    lock_slot: int = 0,
    age_seconds: int = 0,
) -> None:
    """Insert a ``job_locks`` row.

    Required for ACTIVE JobItems: the ``active``/``has_lock`` turn-mirror
    invariant raises ``InvalidTransitionError`` when an active row has no
    lock, and the pattern-(h) close asserts the lock is released in the
    SAME transaction as the finalize. The slot uniqueness
    ``(project_id, queue_id, lock_slot)`` is what makes an orphaned claim
    hold a whole ``concurrency_limit=1`` queue.
    """
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_locks
                    (lock_id, project_id, queue_id, job_id, instance_id,
                     lock_slot, acquired_at)
                VALUES
                    (:lock_id, 'test-project', :queue_id, :job_id,
                     :instance_id, :lock_slot, :acquired_at)
                """
            ),
            {
                "lock_id": f"lock-{job_id}",
                "queue_id": queue_id,
                "job_id": job_id,
                "instance_id": instance_id,
                "lock_slot": lock_slot,
                "acquired_at": _iso_now(age_seconds),
            },
        )


def _read_admission_state(engine, job_id: str) -> str | None:
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT admission_state FROM job_queue_items "
                "WHERE job_id = :job_id"
            ),
            {"job_id": job_id},
        ).first()
    return row[0] if row else None


def _read_instance_status(engine, instance_id: str) -> str | None:
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT status FROM instances WHERE instance_id = :instance_id"
            ),
            {"instance_id": instance_id},
        ).first()
    return row[0] if row else None


def _count_locks(engine, job_id: str) -> int:
    with engine.begin() as conn:
        return int(
            conn.execute(
                text("SELECT COUNT(*) FROM job_locks WHERE job_id = :j"),
                {"j": job_id},
            ).scalar()
            or 0
        )


#: The belt's own log marker. The deferral has NO other externally visible
#: signal, so this string is the difference between "the belt fired" and
#: "the belt did not fire" — the discriminator the control leg needs.
BELT_LOG_MARKER = "already drives"

#: The admission-slot denial marker (the queue-concurrency half of the
#: blocking chain an orphaned claim creates).
SLOT_LOG_MARKER = "lock NOT acquired"


def _belt_service(engine) -> JobQueueService:
    """Wire the REAL ``JobQueueService`` over the REAL repositories.

    ``_project_repo`` is disabled (no ProjectRepository in this harness) and
    ``_instance_manager`` is a thin stub over the REAL
    ``SQLModelInstanceRepository`` so the instance-status gate inside
    ``start_job`` stays LIVE (a terminated/paused target must still be
    refused) while the belt remains the subject under test.
    """
    job_repo = JobRepository(engine)
    queue_repo = JobQueueRepository(engine)
    lock_manager = LockRepository(engine)
    service = JobQueueService(job_repo, lock_manager, queue_repo)
    service._project_repo = None
    service._instance_manager = types.SimpleNamespace(
        _instance_repository=SQLModelInstanceRepository(engine=engine)
    )
    return service


# ─────────────────────────────────────────────────────────────────────────
# ASSERTION 7 — the belt still holds: TWO TURNS NEVER DRIVE ONE INSTANCE
# ─────────────────────────────────────────────────────────────────────────
#
# Report §11.5: "ship #1 and #2 with the belt untouched, prove assertion 7
# still holds, and only then consider relaxing #3."  D1 (waiting_children is
# dispatchable again) and D2 (the mission-live hold is job-scoped) BOTH
# change dispatch eligibility — the belt is the guard that stops two turns
# driving one instance, so it must be re-proven after they land.
#
# BOTH directions are asserted: (a) the deferral happens when the instance
# HAS an active sibling job; (b) NO deferral when it has NO active job —
# the control, without which a belt that defers EVERYTHING would also pass
# (a).


class TestAssertion7BeltStillHolds:
    """The claim-gate sibling-deadlock belt must survive D1 + D2."""

    async def test_belt_defers_second_message_when_sibling_is_active(
        self, rc_engine, caplog
    ):
        """7(a): a SECOND message job for an instance that already holds an
        ACTIVE message job is DEFERRED — not dispatched.

        The belt lives in ``JobQueueService.start_job`` and calls
        ``JobRepository.find_active_message_job_for_instance`` (the
        ACTIVE-only filter: ``admission_state='active'`` AND
        ``job_type='message'``). The deferral leaves the candidate in
        ``admission_state='queued'`` so the FIFO head is re-evaluated on
        the next cycle.
        """
        inst = "inst-belt-active"
        job_a = "job-belt-active-A"
        job_b = "job-belt-active-B"

        _seed_instance(rc_engine, instance_id=inst)
        # The sibling that already drives the instance.
        _seed_job_item(
            rc_engine,
            job_id=job_a,
            instance_id=inst,
            job_type="message",
            admission_state=AdmissionState.ACTIVE.value,
        )
        _seed_job_lock(rc_engine, job_id=job_a, instance_id=inst)
        # The candidate — same instance, so the belt must fire.
        _seed_job_item(
            rc_engine,
            job_id=job_b,
            instance_id=inst,
            job_type="message",
            admission_state=AdmissionState.QUEUED.value,
        )

        service = _belt_service(rc_engine)

        with caplog.at_level(logging.INFO):
            result = await service.start_job(job_b)

        assert result is None, (
            "start_job did NOT decline the second message job even "
            "though an ACTIVE sibling message job already drives the "
            "same instance — the no-double-drive belt is BROKEN. "
            f"Got {result!r}."
        )
        assert _read_admission_state(rc_engine, job_b) == (
            AdmissionState.QUEUED.value
        ), (
            "the second message job left 'queued' — the belt must "
            "defer it, not admit it (two turns would then drive one "
            "instance)."
        )
        assert any(
            BELT_LOG_MARKER in record.getMessage()
            for record in caplog.records
        ), (
            "the belt did not log its deferral line "
            f"({BELT_LOG_MARKER!r}) — the deferral signal the incident "
            "report quotes is gone; the belt may have been bypassed."
        )

    async def test_belt_defers_second_message_for_waiting_children_instance(
        self, rc_engine, caplog
    ):
        """7(a), D1 class: the belt holds for the exact instance class D1
        re-enabled.

        D1 removes ``WAITING_CHILDREN`` from the dispatch-exclusion list
        (``daemon/repositories/task/repository.py::find_auto_continue_candidates``),
        so a ``waiting_children`` instance becomes dispatchable again. That
        is precisely the instance class in which the belt must keep doing
        its job: if the belt did not hold here, two messages would both
        drive the newly-dispatchable instance and re-form the wedge the
        incident describes ("every new message job for it is DEFERRED").
        """
        inst = "inst-belt-waiting-children"
        job_a = "job-belt-wc-A"
        job_b = "job-belt-wc-B"

        _seed_instance(
            rc_engine,
            instance_id=inst,
            status=InstanceStatus.WAITING_CHILDREN.value,
        )
        _seed_job_item(
            rc_engine,
            job_id=job_a,
            instance_id=inst,
            job_type="message",
            admission_state=AdmissionState.ACTIVE.value,
        )
        _seed_job_lock(rc_engine, job_id=job_a, instance_id=inst)
        _seed_job_item(
            rc_engine,
            job_id=job_b,
            instance_id=inst,
            job_type="message",
            admission_state=AdmissionState.QUEUED.value,
        )

        service = _belt_service(rc_engine)

        with caplog.at_level(logging.INFO):
            result = await service.start_job(job_b)

        assert result is None, (
            "the belt did NOT defer the second message job for a "
            "waiting_children instance — after D1 makes that status "
            "dispatchable, the belt is the ONLY guard against two turns "
            "driving one instance."
        )
        assert _read_admission_state(rc_engine, job_b) == (
            AdmissionState.QUEUED.value
        )
        assert any(
            BELT_LOG_MARKER in record.getMessage()
            for record in caplog.records
        ), "the belt did not log its deferral line."

    async def test_belt_does_not_defer_when_instance_has_no_active_job(
        self, rc_engine, caplog
    ):
        """7(b) — THE CONTROL: with NO active sibling job, the belt must
        NOT defer.

        Without this leg, a belt broken into "defer everything" would pass
        7(a) and the pack would ship a house-wide message freeze — the
        exact opposite failure of the incident (a chat that never answers).
        The belt's filter is ACTIVE-only: a QUEUED sibling is not a
        blocker, and an instance with no active job at all is never
        blocked.
        """
        inst = "inst-belt-control"
        job_only = "job-belt-control-only"

        _seed_instance(rc_engine, instance_id=inst)
        _seed_job_item(
            rc_engine,
            job_id=job_only,
            instance_id=inst,
            job_type="message",
            admission_state=AdmissionState.QUEUED.value,
        )

        service = _belt_service(rc_engine)

        with caplog.at_level(logging.INFO):
            result = await service.start_job(job_only)

        assert result is not None, (
            "the belt deferred a message job for an instance that has NO "
            "active sibling job — the belt is over-matching (it would "
            "defer EVERYTHING and freeze the chat). The no-deferral "
            "control is what separates a correct belt from a "
            "defer-everything belt."
        )
        assert result.admission_state == AdmissionState.ACTIVE.value, (
            f"start_job returned a job with admission_state "
            f"{result.admission_state!r} (expected 'active') — the "
            "admission transition did not land."
        )
        assert not any(
            BELT_LOG_MARKER in record.getMessage()
            for record in caplog.records
        ), (
            "the belt logged a deferral for an instance with NO active "
            "sibling job — the belt is over-matching and would defer "
            "every message on the fleet."
        )
        assert _read_admission_state(rc_engine, job_only) == (
            AdmissionState.ACTIVE.value
        )


# ─────────────────────────────────────────────────────────────────────────
# ASSERTION 6 — a REVIVED instance inherits NO stale claim
# ─────────────────────────────────────────────────────────────────────────
#
# Report §2 D6: a terminated instance is revived by the next message and
# RE-CREATES / RE-INHERITS the same orphaned claim; the claim gate then
# defers every sibling message job and the wedge re-forms itself.
#
# The assertion is an END-STATE assertion (the brief's contract): after a
# terminated instance with an orphaned ACTIVE claim is revived by a new
# message, the revived instance must NOT be blocked by that stale claim —
# either the claim is FINALISED (the pattern-(h) reconciler finalises it;
# the D2 fix of module ari-m1-mission-live makes the mission-live hold
# job-scoped so it can) OR the revived instance's message is dispatched.
#
# RED BY DESIGN at this module's base (ddfb9a903): the D2 fix lands in
# module ari-m1-mission-live, which merges in slot 1 — BEFORE this module.
# The test is committed RED on purpose (a RED-by-design regression test is
# a house-accepted pattern) and must NOT be weakened to pass at this base.


class TestAssertion6ReviveInheritsNoStaleClaim:
    """A revived instance must not come back holding a stale ACTIVE claim."""

    async def test_revived_instance_does_not_inherit_stale_active_claim(
        self, rc_engine, bus, caplog
    ):
        """The end state of the revive: no stale claim, no blocked message.

        Fixture — the incident shape, built from the live census in the
        authority handoff (``inventory-active-and-queued-jobs.txt``):

        * ``inst-revive`` — the ``ari`` instance, TERMINATED (the terminate
          cascade ran) while it still held an orphaned ACTIVE claim;
        * ``job-stale`` — that orphaned claim: a ``task``-kind JobItem with
          ``admission_state='active'`` whose OWN Task is ``completed``
          (it is an orphan by definition) and whose lock was never
          released. This is the claim the instance re-inherits. It holds
          slot 0 of a ``concurrency_limit=1`` queue, which is HOW an
          orphaned claim blocks everything behind it: "its ``job_locks``
          row is IMMORTAL and with ``concurrency_limit=1`` queues a single
          zombie blocks the whole queue indefinitely"
          (``_pattern_h_zombie_active_close``'s own docstring);
        * ``inst-revive-child`` — a LIVE child in the permanent tree with a
          RUNNING turn. This is the tree-scoped evidence that made the D2
          hold permanent: "a long-lived child with a continuously
          refreshed task row makes the hold permanent, so a job whose OWN
          task is already completed/cancelled is never finalized";
        * ``job-new`` — the NEW message that revives the instance. It sits
          in the SAME queue as the stale claim, so the claim's immortal
          slot is what denies the message its admission ("start_job: ...
          SKIP — lock NOT acquired (concurrency limit)").

        The revive itself is modelled as the status flip the production
        revive path performs
        (``daemon/services/instance_messaging.py:3406`` — "Reactivating
        terminal instance ... for new message": TERMINATED → RUNNING).

        NOTE on what is deliberately NOT modelled: the revive's own
        PROCESS_MESSAGE Task. The pattern-(h) candidate query's inflight
        probe is instance-scoped (no PENDING/RUNNING/PAUSED Task on the
        CLAIM's own instance), so a live own-turn would exclude the claim
        from the candidate set — testing that probe instead of the D2
        mission-live hold this assertion is about.
        """
        inst = "inst-revive"
        child = "inst-revive-child"
        job_stale = "job-stale-claim"
        job_new = "job-revive-new"
        queue = "q-revive-shared"

        three_hours = -3 * 3600
        half_hour = -1800

        # ── Seed the post-terminate state ──────────────────────────
        _seed_instance(
            rc_engine,
            instance_id=inst,
            status=InstanceStatus.TERMINATED.value,
        )
        _seed_instance(
            rc_engine,
            instance_id=child,
            status=InstanceStatus.RUNNING.value,
            agent_id="developer",
            agent_dir="agents/developer",
            parent_id=inst,
        )
        # One slot, shared: the orphaned claim holds it, the new message
        # needs it.
        _seed_queue(rc_engine, queue_id=queue, concurrency_limit=1)

        # The orphaned ACTIVE claim the terminated instance still holds.
        _seed_job_item(
            rc_engine,
            job_id=job_stale,
            instance_id=inst,
            job_type="task",
            admission_state=AdmissionState.ACTIVE.value,
            queue_id=queue,
            age_seconds=three_hours,
        )
        _seed_task(
            rc_engine,
            work_id=job_stale,
            instance_id=inst,
            status=TaskStatus.COMPLETED.value,
            age_seconds=three_hours,
        )
        _seed_job_lock(
            rc_engine,
            job_id=job_stale,
            instance_id=inst,
            queue_id=queue,
            age_seconds=three_hours,
        )

        # The live child turn — the tree-scoped liveness evidence.
        _seed_task(
            rc_engine,
            work_id="job-revive-child-turn",
            instance_id=child,
            status=TaskStatus.RUNNING.value,
            age_seconds=half_hour,
            completed=False,
        )

        # The NEW message that revives the instance.
        _seed_job_item(
            rc_engine,
            job_id=job_new,
            instance_id=inst,
            job_type="message",
            admission_state=AdmissionState.QUEUED.value,
            queue_id=queue,
        )

        # Pre-state: the terminated instance DOES still hold the stale
        # ACTIVE claim — the defect under test.
        assert _read_instance_status(rc_engine, inst) == (
            InstanceStatus.TERMINATED.value
        )
        assert _read_admission_state(rc_engine, job_stale) == (
            AdmissionState.ACTIVE.value
        )

        # ── The revive (instance_messaging.py:3406) ─────────────────
        with rc_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET status = :status, "
                    "updated_at = :updated_at WHERE instance_id = :iid"
                ),
                {
                    "status": InstanceStatus.RUNNING.value,
                    "updated_at": _iso_now(),
                    "iid": inst,
                },
            )
        assert _read_instance_status(rc_engine, inst) == (
            InstanceStatus.RUNNING.value
        )

        # ── One reconciler cycle (the D2 site) ──────────────────────
        recovery = JobRecoveryService(
            job_repository=JobRepository(rc_engine),
            lock_repository=LockRepository(rc_engine),
            instance_repository=SQLModelInstanceRepository(engine=rc_engine),
            task_repository=TaskRepository(rc_engine),
        )
        stats = await recovery.reconcile_drift_states(
            min_pending_age_seconds=0,
            min_orphan_age_seconds=60,
            zombie_close_age_bound_seconds=7200,
            zombie_close_batch_cap=25,
        )

        # ── The new message tries to dispatch ───────────────────────
        service = _belt_service(rc_engine)
        with caplog.at_level(logging.INFO):
            await service.start_job(job_new)

        # ── END STATE ───────────────────────────────────────────────
        claim_state = _read_admission_state(rc_engine, job_stale)
        message_state = _read_admission_state(rc_engine, job_new)
        claim_finalised = claim_state != AdmissionState.ACTIVE.value
        message_dispatched = message_state == AdmissionState.ACTIVE.value

        assert claim_finalised or message_dispatched, (
            "the revived instance came back HOLDING its stale ACTIVE "
            "claim and its new message was still blocked — the D6 "
            "wedge re-formed itself.\n"
            f"  stale claim {job_stale} admission_state={claim_state!r} "
            f"(locks={_count_locks(rc_engine, job_stale)}); expected it "
            "to be FINALISED — the D2 fix makes the mission-live hold "
            "job-scoped, so the reconciler finalises a job whose OWN "
            "task is terminal, and releases its lock with it.\n"
            f"  new message {job_new} admission_state={message_state!r} "
            "(expected 'active' if it was dispatched instead).\n"
            f"  reconciler zombie_close stats: "
            f"{stats.get('zombie_close')}\n"
            f"  admission denied by the queue slot: "
            f"{any(SLOT_LOG_MARKER in r.getMessage() for r in caplog.records)}"
        )

        if claim_finalised:
            # A finalised claim must not keep its lock — the pattern-(h)
            # close releases it in the SAME transaction as the finalize
            # (finalize FIRST, release LAST). An immortal lock is what
            # keeps the queue slot denied.
            assert _count_locks(rc_engine, job_stale) == 0, (
                "the stale claim was finalised but its job_locks row "
                "survived — an immortal lock keeps the queue slot denied "
                "and the queue blocked (the D7 head-of-line blocking "
                "class)."
            )
