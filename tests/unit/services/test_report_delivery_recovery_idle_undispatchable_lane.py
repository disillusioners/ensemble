"""Unit pins for the D8 IDLE-UNDISPATCHABLE re-evaluation lane.

THE WEDGE (2026-12-24, sonic-coder 75c97040): ``child_reports`` runs at
TURN END. When the completion DEFERS because the child still owns a
PENDING task whose linked job was never admitted, NOTHING re-runs the
completion later — the tree stays pinned for hours (the parent sits in
``waiting_children``, the grandparent in ``running``).

THE LANE (this module's subject): ONE bounded lane in the periodic
report-delivery recovery sweep (:class:`ReportDeliveryRecoveryService`)
that FINDS the stuck child and RE-ENTERS the completion path exactly
once per sweep. The lane NEVER writes a terminal state itself — the
completion guards decide (the guard's own pending-count conjunct is the
D8 SIBLING module's contract: slot 2, ``d8-undispatchable``, which
lands ``child_reports.P_C_DISPATCH_GRACE_SECONDS`` and the
undispatchable-task conjunct).

CANDIDATE SHAPE (the brief's query, verbatim):

* ``instances.status = 'running'`` AND ``parent_id IS NOT NULL``;
* NO ``task`` row with ``status = 'running'`` for the instance;
* at least one PENDING ``task`` whose linked non-deleted ``JobItem``
  (``job_queue_items.job_id = task.work_id``) is ``admission_state =
  'queued'`` and whose age exceeds the dispatch grace;
* NO completion report already delivered for the instance (the
  ``report_injections`` delivered-pair probe + the queue-side
  ``internal_report:{child}:%`` PREFIX ledger the other lanes use).

R2 (2026-12-25) — THE ORIGIN DISCRIMINATOR: the lane MIRRORS the
completion guard's ``P-C-UNDISPATCHABLE`` conjunct, so it must mirror
the guard's R2 narrowing too. The lane's own shape is a system NOTICE
whose ticket the D8-C instance-status guard DEFERRED (it can never be
admitted ⇒ the completion can never be re-evaluated on its own). A
CLASS-D delivery (``source='api'`` — a real user message whose ticket
is merely NOT YET admitted) is NOT stuck: it will run a turn once the
queue slot frees. The DISCRIMINATOR is the ORIGIN of the work — the
signal that CANNOT be true of the rows the guard must not touch.

THE GUARD DOUBLE (honest scope note): the completion path itself lives
in ``child_reports`` and its VERDICT (pending count 0 ⇒ the report
FLOWS) depends on the sibling module's conjunct, which is NOT in this
branch. These pins therefore drive the guard through a double that
models the sibling's post-slot-2 verdict — the aged queued-job notice
task is not pending work, so the count is 0 and the report flows. The
lane's OWN contract (the TRIGGER: find the candidate, re-enter once,
never write a terminal state) is what this suite asserts.
"""

from __future__ import annotations

import asyncio
import inspect
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, select

# Register every table the helper touches before create_all().
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.report_injection.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.job_queue.models import AdmissionState, JobItem
from daemon.repositories.message_queue.models import (
    MessageQueue,
    MessageStatus,
    MessageType,
)
from daemon.repositories.report_injection.models import (
    ReportInjection,
    ReportInjectionState,
)
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services import child_reports as child_reports_module
from daemon.services.report_delivery_recovery import (
    ReportDeliveryRecoveryService,
)
from daemon.services.timestamps import now_utc, now_utc_naive

#: The sibling module's constant (slot 2 — ``d8-undispatchable``). The
#: lane resolves it DYNAMICALLY (per sweep), so the tests can pin both
#: the present and the absent shape.
GRACE_ATTRIBUTE = "P_C_DISPATCH_GRACE_SECONDS"

#: The dispatch-grace window the fixtures age their rows past.
GRACE_SECONDS = 300

#: The system-NOTICE provenance markers — the CLASS-N producers the D8-C
#: instance-status guard covers. The R2 discriminator reads the ORIGIN
#: of the work: a CLASS-D delivery (``'api'`` — a real user message)
#: is NOT a notice, and a notice is NOT a CLASS-D delivery.
#:
#: ``system:schedule_fire_notify`` is the STABLE member of the
#: notice family (it is present under EVERY variant of the narrowing —
#: the family also holds the watchdog sources ``system:watchdog`` /
#: ``system:watchdog:wedge`` and ``disk_watchdog``), so it is the
#: notice-family source the pins seed.
NOTICE_SOURCE = "system:schedule_fire_notify"
NOTICE_SOURCES = ("system:schedule_fire_notify",)

#: The CLASS-D (delivery that REQUIRES a turn) provenance marker.
CLASS_D_SOURCE = "api"


# =============================================================================
# Fixtures + helpers
# =============================================================================


@pytest.fixture
def engine() -> Engine:
    """Real in-memory SQLite engine with all tables created."""
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _enable_fk(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def manager_loop():
    """A REAL event loop on a background thread.

    The lane bridges the completion re-entry onto the manager's own
    loop (the house ``run_coroutine_threadsafe`` seam) — the test
    drives the REAL bridge, not a stub.
    """
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)
    loop.close()


@pytest.fixture
def grace_constant(monkeypatch):
    """Arm the sibling module's dispatch-grace constant."""
    monkeypatch.setattr(
        child_reports_module,
        GRACE_ATTRIBUTE,
        GRACE_SECONDS,
        raising=False,
    )
    return GRACE_SECONDS


class _ManagerDouble:
    """The manager double — the completion re-entry spy + the guard.

    The lane's contract is the TRIGGER: re-enter
    ``_process_child_completion_and_notify_parent(instance_id, "")`` on
    the manager's event loop, exactly once per candidate per sweep.

    The completion path's VERDICT lives in ``child_reports`` and depends
    on the D8 sibling module's pending-count conjunct (slot 2). This
    double models the post-slot-2 verdict — the aged queued-job notice
    task is NOT pending work, so the count is 0 and the report FLOWS —
    and mints the ONE report the real path would mint (so the end state
    is observable end-to-end).
    """

    def __init__(self, engine: Engine, loop: asyncio.AbstractEventLoop):
        self.engine = engine
        self._loop = loop
        self._checkpointer = None
        #: every completion re-entry the lane made (instance_id, message_id)
        self.calls: list[tuple[str, str]] = []

    async def _process_child_completion_and_notify_parent(
        self, instance_id: str, completed_message_id: str
    ) -> None:
        """The completion path — modelled (the guard's verdict)."""
        self.calls.append((instance_id, completed_message_id))
        with Session(self.engine) as session:
            row = session.get(Instance, instance_id)
            if row is None:
                return
            parent_id = row.parent_id
            row.status = InstanceStatus.COMPLETED.value
            session.add(row)
            if parent_id:
                session.add(
                    MessageQueue(
                        message_id=f"msg-{uuid.uuid4().hex[:8]}",
                        instance_id=parent_id,
                        content="child completion report",
                        type=MessageType.COMPLETION_REPORT.value,
                        source=f"internal_report:{instance_id}:"
                        f"{uuid.uuid4().hex[:8]}",
                        status=MessageStatus.READY.value,
                        enqueued_at=now_utc_naive(),
                    )
                )
            session.commit()


def _build_service(
    engine: Engine,
    *,
    manager_loop: asyncio.AbstractEventLoop,
    lane_enabled: bool | None = None,
    batch_cap: int = 100,
) -> tuple[ReportDeliveryRecoveryService, _ManagerDouble]:
    """Build the sweep service with the D8 lane's collaborators wired.

    ``lane_enabled=None`` (the default) leaves the lane's kill-switch at
    its constructor DEFAULT — so the base tree (lane absent) still
    constructs the service and the pins fail BEHAVIOURALLY (the
    re-entry never happens) rather than on a constructor TypeError.
    """
    from daemon.repositories.message_queue.repository import (
        SQLModelMessageQueueRepository,
    )
    from daemon.repositories.report_injection.repository import (
        ReportInjectionRepository,
    )

    manager = _ManagerDouble(engine, manager_loop)
    lane_kwargs: dict[str, Any] = {}
    if lane_enabled is not None:
        lane_kwargs["lane_idle_undispatchable"] = lane_enabled

    service = ReportDeliveryRecoveryService(
        task_repo=None,
        report_injection_repo=ReportInjectionRepository(engine=engine),
        queue_repo=SQLModelMessageQueueRepository(engine=engine),
        instance_repo=None,
        manager_ref=manager,
        interval_seconds=300,
        age_bound_minutes=10,
        batch_cap=batch_cap,
        recovery_retry_minutes=1,
        enabled=True,
        # The other lanes are OFF: this suite pins the D8 lane alone.
        lane_deferred=False,
        lane_no_row_backstop=False,
        lane_pending_age=False,
        lane_recovery_retry=False,
        lane_orphan=False,
        lane_stuck_wake=False,
        lane_mission_reconciliation=False,
        lane_wc_orphan_detector=False,
        **lane_kwargs,
    )
    return service, manager


def _seed_instance(
    engine: Engine,
    *,
    instance_id: str | None = None,
    parent_id: str | None = None,
    status: str = InstanceStatus.RUNNING.value,
) -> str:
    """Insert an Instance row. Returns the instance_id."""
    instance_id = instance_id or f"inst-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="test",
                agent_name="test",
                agent_dir="/tmp",
                parent_id=parent_id,
                status=status,
                version=1,
                instance_metadata={},
            )
        )
        session.commit()
    return instance_id


def _seed_task(
    engine: Engine,
    *,
    instance_id: str,
    work_id: str | None = None,
    message_id: str | None = None,
    status: str = TaskStatus.PENDING.value,
    age_seconds: float = 0.0,
) -> str:
    """Insert a Task row. Returns the work_id (the JobItem linkage key).

    ``message_id`` links the task to the QUEUE ROW it was minted for —
    the provenance link the R2 origin discriminator reads.
    """
    work_id = work_id or f"work-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Task(
                work_id=work_id,
                task_type="process_message",
                instance_id=instance_id,
                message_id=message_id,
                status=status,
                created_at=now_utc_naive() - timedelta(seconds=age_seconds),
            )
        )
        session.commit()
    return work_id


def _seed_message_row(
    engine: Engine,
    *,
    instance_id: str,
    source: str,
    message_id: str | None = None,
    status: str = MessageStatus.READY.value,
    content: str = "a queued message",
) -> str:
    """Insert a MessageQueue row — the task's PROVENANCE.

    ``source`` is the work's ORIGIN marker: ``'api'`` for a CLASS-D
    delivery (a real user message) and the system-notice marker for a
    CLASS-N notice. The R2 discriminator reads the ORIGIN of the work —
    the signal that CANNOT be true of the rows the guard must not
    touch.
    """
    mid = message_id or f"msg-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            MessageQueue(
                message_id=mid,
                instance_id=instance_id,
                content=content,
                type=(
                    MessageType.SYSTEM.value
                    if source.startswith("system:")
                    else MessageType.HUMAN.value
                ),
                source=source,
                status=status,
                message_metadata={},
                enqueued_at=now_utc_naive(),
            )
        )
        session.commit()
    return mid


def _seed_job(
    engine: Engine,
    *,
    job_id: str,
    instance_id: str,
    admission_state: str = AdmissionState.QUEUED.value,
    age_seconds: float = 0.0,
    source: str = "api",
) -> str:
    """Insert a JobItem row. Returns the job_id.

    ``source`` is the ticket's OWN provenance marker — seeded
    consistently with the linked message's source so the pin does not
    depend on WHICH provenance column the discriminator reads.
    """
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="test",
                agent_dir="/tmp",
                message="a job that was never admitted",
                source=source,
                admission_state=admission_state,
                created_at=(
                    now_utc() - timedelta(seconds=age_seconds)
                ).isoformat(),
                instance_id=instance_id,
            )
        )
        session.commit()
    return job_id


def _seed_deferred_marker(
    engine: Engine, *, parent_id: str, child_id: str
) -> str:
    """Insert the DEFERRED report-injection marker (deferred ONCE).

    A DEFERRED marker is an UNFULFILLED obligation — NOT delivery
    evidence (``find_delivered_for_pair`` reads INJECTED +
    TASK_DELIVERED only). The lane must not mistake it for a delivered
    report.
    """
    injection_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(
            ReportInjection(
                injection_id=injection_id,
                parent_instance_id=parent_id,
                child_instance_id=child_id,
                child_message_id=f"msg-{uuid.uuid4().hex[:8]}",
                state=ReportInjectionState.DEFERRED.value,
                created_at=now_utc().isoformat(),
            )
        )
        session.commit()
    return injection_id


def _seed_three_way_wait(
    engine: Engine,
    *,
    age_seconds: float | None = None,
    source: str = NOTICE_SOURCE,
) -> tuple[str, str]:
    """Seed the D8 THREE-WAY WAIT for one child.

    * the child is RUNNING and has a parent (the parent is parked in
      ``waiting_children``);
    * a REAL task COMPLETED (the child's own turn finished);
    * an AGED PENDING task whose linked JobItem is still ``queued``
      (the notice task that will never be dispatched);
    * the completion was ALREADY deferred once (the DEFERRED marker).

    ``source`` is the ORIGIN of the pending work — the provenance the
    R2 discriminator reads: the system-notice marker by DEFAULT (the
    shape the lane exists for) and ``'api'`` for a CLASS-D delivery
    (a real user message whose ticket is merely NOT YET admitted — the
    lane must NOT treat it as a stuck notice).
    """
    if age_seconds is None:
        age_seconds = GRACE_SECONDS + 60.0
    parent_id = _seed_instance(
        engine, status=InstanceStatus.WAITING_CHILDREN.value
    )
    child_id = _seed_instance(engine, parent_id=parent_id)
    _seed_task(
        engine,
        instance_id=child_id,
        status=TaskStatus.COMPLETED.value,
        age_seconds=age_seconds,
    )
    job_id = f"job-{uuid.uuid4().hex[:8]}"
    message_id = _seed_message_row(
        engine,
        instance_id=child_id,
        source=source,
        content=f"[{source}] the queued work",
    )
    _seed_task(
        engine,
        instance_id=child_id,
        work_id=job_id,
        message_id=message_id,
        status=TaskStatus.PENDING.value,
        age_seconds=age_seconds,
    )
    _seed_job(
        engine,
        job_id=job_id,
        instance_id=child_id,
        admission_state=AdmissionState.QUEUED.value,
        age_seconds=age_seconds,
        source=source,
    )
    _seed_deferred_marker(engine, parent_id=parent_id, child_id=child_id)
    return parent_id, child_id


def _report_rows_for_parent(engine: Engine, parent_id: str) -> list[Any]:
    """Every completion-report row the parent received."""
    with Session(engine) as session:
        return list(
            session.exec(
                select(MessageQueue).where(
                    MessageQueue.instance_id == parent_id
                )
            )
        )


# =============================================================================
# The wedge — one sweep re-enters the completion once
# =============================================================================


class TestTheThreeWayWait:
    """The seeded wedge: ONE sweep ⇒ ONE re-entry ⇒ the report flows."""

    def test_one_sweep_reenters_the_completion_exactly_once(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """The lane finds the stuck child and re-enters ONCE."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id, child_id = _seed_three_way_wait(engine)

        result = service.recover_now()

        # The completion re-entry was invoked for the stuck child ONLY.
        assert manager.calls == [(child_id, "")], (
            "the D8 lane must re-enter the completion path exactly once "
            f"for the stuck child (calls={manager.calls})"
        )
        lane = result.lanes["idle_undispatchable"]
        assert lane.candidates == 1
        assert lane.reentries == 1
        assert lane.errors == 0

        # The guard's verdict: the child completed and the parent
        # received EXACTLY ONE report.
        with Session(engine) as session:
            child_row = session.get(Instance, child_id)
            assert child_row is not None
            assert child_row.status == InstanceStatus.COMPLETED.value
        reports = [
            row
            for row in _report_rows_for_parent(engine, parent_id)
            if (row.source or "").startswith(f"internal_report:{child_id}")
        ]
        assert len(reports) == 1, (
            "the parent must receive EXACTLY ONE completion report"
        )

    def test_the_lane_is_wired_into_the_sweep(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """The lane key is present in the sweep result (the wiring pin)."""
        service, _ = _build_service(engine, manager_loop=manager_loop)
        result = service.recover_now()
        assert "idle_undispatchable" in result.lanes
        assert result.lanes["idle_undispatchable"].reentries == 0

    def test_the_lane_has_a_constructor_kill_switch(self) -> None:
        """The lane's constructor flag exists and defaults to True."""
        params = inspect.signature(
            ReportDeliveryRecoveryService.__init__
        ).parameters
        assert "lane_idle_undispatchable" in params, (
            "the D8 lane must carry a `lane_*` constructor kill-switch"
        )
        assert (
            params["lane_idle_undispatchable"].default is True
        ), "the lane's kill-switch must default to True"

    def test_the_kill_switch_removes_the_lane(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """``lane_idle_undispatchable=False`` ⇒ the lane does not run."""
        service, manager = _build_service(
            engine, manager_loop=manager_loop, lane_enabled=False
        )
        _seed_three_way_wait(engine)
        result = service.recover_now()
        assert "idle_undispatchable" not in result.lanes
        assert manager.calls == []


# =============================================================================
# The candidate controls — the query's negative space
# =============================================================================


class TestTheCandidateControls:
    """Every non-candidate shape stays out of the lane."""

    def test_a_running_task_is_not_a_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """A child with a RUNNING task is LIVE ⇒ not a candidate."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id, child_id = _seed_three_way_wait(engine)
        _seed_task(
            engine,
            instance_id=child_id,
            status=TaskStatus.RUNNING.value,
            age_seconds=GRACE_SECONDS + 60.0,
        )
        service.recover_now()
        assert manager.calls == []

    def test_a_young_queued_job_task_is_not_a_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """A queued-job task YOUNGER than the grace ⇒ not a candidate."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id = _seed_instance(
            engine, status=InstanceStatus.WAITING_CHILDREN.value
        )
        child_id = _seed_instance(engine, parent_id=parent_id)
        job_id = f"job-{uuid.uuid4().hex[:8]}"
        _seed_task(
            engine,
            instance_id=child_id,
            work_id=job_id,
            status=TaskStatus.PENDING.value,
            age_seconds=1.0,
        )
        _seed_job(
            engine,
            job_id=job_id,
            instance_id=child_id,
            admission_state=AdmissionState.QUEUED.value,
            age_seconds=1.0,
        )
        service.recover_now()
        assert manager.calls == []

    def test_a_child_with_no_pending_task_is_not_a_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """No PENDING task ⇒ nothing to re-evaluate ⇒ not a candidate."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id = _seed_instance(
            engine, status=InstanceStatus.WAITING_CHILDREN.value
        )
        child_id = _seed_instance(engine, parent_id=parent_id)
        _seed_task(
            engine,
            instance_id=child_id,
            status=TaskStatus.COMPLETED.value,
            age_seconds=GRACE_SECONDS + 60.0,
        )
        service.recover_now()
        assert manager.calls == []

    def test_a_root_is_not_a_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """A root (parent_id NULL) has no parent to report to."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        root_id = _seed_instance(engine, parent_id=None)
        job_id = f"job-{uuid.uuid4().hex[:8]}"
        _seed_task(
            engine,
            instance_id=root_id,
            work_id=job_id,
            status=TaskStatus.PENDING.value,
            age_seconds=GRACE_SECONDS + 60.0,
        )
        _seed_job(
            engine,
            job_id=job_id,
            instance_id=root_id,
            admission_state=AdmissionState.QUEUED.value,
            age_seconds=GRACE_SECONDS + 60.0,
        )
        service.recover_now()
        assert manager.calls == []

    def test_an_admitted_job_is_not_a_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """The job was ADMITTED (active) ⇒ the work is live, not stuck."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id = _seed_instance(
            engine, status=InstanceStatus.WAITING_CHILDREN.value
        )
        child_id = _seed_instance(engine, parent_id=parent_id)
        job_id = f"job-{uuid.uuid4().hex[:8]}"
        _seed_task(
            engine,
            instance_id=child_id,
            work_id=job_id,
            status=TaskStatus.PENDING.value,
            age_seconds=GRACE_SECONDS + 60.0,
        )
        _seed_job(
            engine,
            job_id=job_id,
            instance_id=child_id,
            admission_state=AdmissionState.ACTIVE.value,
            age_seconds=GRACE_SECONDS + 60.0,
        )
        service.recover_now()
        assert manager.calls == []

    def test_a_delivered_report_is_not_a_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """The report was ALREADY delivered ⇒ never mint a second one."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id, child_id = _seed_three_way_wait(engine)
        with Session(engine) as session:
            session.add(
                MessageQueue(
                    message_id=f"msg-{uuid.uuid4().hex[:8]}",
                    instance_id=parent_id,
                    content="already delivered",
                    type=MessageType.COMPLETION_REPORT.value,
                    source=f"internal_report:{child_id}:"
                    f"{uuid.uuid4().hex[:8]}",
                    status=MessageStatus.READY.value,
                    enqueued_at=now_utc_naive(),
                )
            )
            session.commit()
        result = service.recover_now()
        assert manager.calls == []
        lane = result.lanes["idle_undispatchable"]
        # The structural scan admits the row; the DELIVERED-report
        # predicate (the house's own probes) then refuses the re-entry —
        # never a second report.
        #
        # R2: the candidate set must be NON-EMPTY here — otherwise this
        # pin would go vacuous (zero candidates for an unrelated reason)
        # instead of failing for its OWN reason (the report was already
        # delivered). The scan admits the notice-family shape; the
        # DELIVERED-report predicate is what refuses the re-entry.
        assert lane.candidates == 1, (
            "the candidate scan must still admit the notice shape — this "
            "pin must fail for its OWN reason (the report was already "
            f"delivered), not vacuously (candidates={lane.candidates})"
        )
        assert lane.reentries == 0
        assert lane.skipped_already_reported == 1


# =============================================================================
# The bounds
# =============================================================================


class TestTheBounds:
    """The lane is bounded: batch cap + stop event."""

    def test_the_batch_cap_is_honoured(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """At most ``batch_cap`` candidates are re-entered per sweep."""
        service, manager = _build_service(
            engine, manager_loop=manager_loop, batch_cap=2
        )
        for _ in range(4):
            _seed_three_way_wait(engine)
        result = service.recover_now()
        lane = result.lanes["idle_undispatchable"]
        assert lane.candidates == 2
        assert lane.reentries == 2
        assert len(manager.calls) == 2

    def test_the_stop_event_is_honoured(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """A set stop event ⇒ the lane re-enters NOTHING."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        _seed_three_way_wait(engine)
        service._stop_event.set()
        result = service.recover_now()
        lane = result.lanes["idle_undispatchable"]
        assert lane.reentries == 0
        assert manager.calls == []


# =============================================================================
# The guards — the lane is a NO-OP when it cannot act
# =============================================================================


class TestTheGuards:
    """Unwired ⇒ zero candidates, logged once, never a crash."""

    def test_the_absent_grace_constant_is_a_no_op(
        self, engine: Engine, manager_loop, monkeypatch
    ) -> None:
        """Without the sibling module's constant the lane stays inert."""
        monkeypatch.delattr(
            child_reports_module, GRACE_ATTRIBUTE, raising=False
        )
        service, manager = _build_service(engine, manager_loop=manager_loop)
        _seed_three_way_wait(engine)
        result = service.recover_now()
        lane = result.lanes["idle_undispatchable"]
        assert lane.candidates == 0
        assert lane.reentries == 0
        assert manager.calls == []

    def test_the_unwired_manager_hook_is_a_no_op(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """A manager without the completion hook ⇒ zero candidates."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        _seed_three_way_wait(engine)
        # Duck-typed gate: the hook is NOT callable ⇒ the lane is inert.
        manager._process_child_completion_and_notify_parent = None
        result = service.recover_now()
        lane = result.lanes["idle_undispatchable"]
        assert lane.candidates == 0
        assert lane.reentries == 0
        assert lane.errors == 0

    def test_a_failing_re_entry_is_counted_not_raised(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """A per-row failure is counted; the sweep survives it."""
        service, manager = _build_service(engine, manager_loop=manager_loop)
        _seed_three_way_wait(engine)

        async def _boom(instance_id: str, completed_message_id: str) -> None:
            raise RuntimeError("the completion path exploded")

        manager._process_child_completion_and_notify_parent = _boom
        result = service.recover_now()
        lane = result.lanes["idle_undispatchable"]
        assert lane.errors == 1
        assert lane.reentries == 0


# =============================================================================
# The origin discriminator — the lane's candidate scope (R2)
# =============================================================================


class TestTheOriginDiscriminator:
    """D8-K/D8-L — the lane selects NOTICE-origin shapes ONLY.

    THE R2 NARROWING (2026-12-25): the lane's candidate scan mirrors
    the completion guard's ``P-C-UNDISPATCHABLE`` conjunct, so it MUST
    mirror the guard's R2 narrowing too. The lane exists to re-enter
    the completion for a child stuck on a task that can NEVER run — a
    system NOTICE whose ticket the D8-C guard deferred. A CLASS-D
    delivery (``source='api'`` — a real user message whose ticket is
    merely NOT YET admitted) WILL run a turn once the queue slot
    frees: it is not stuck, and re-entering the completion for it
    would complete the child EARLY and drop the user's message — the
    very defect the R2 narrowing fixes in the guard.

    The DISCRIMINATOR is the ORIGIN of the work — the signal that CAN
    NOT be true of the rows the guard must not touch.
    """

    def test_d8k_class_d_api_shape_is_not_a_lane_candidate(
        self, engine: Engine, manager_loop, grace_constant
    ) -> None:
        """D8-K — a CLASS-D ('api') shape is NOT a lane candidate.

        RED at the R2 base by design: the R1 scan selects it (the lane
        still re-enters the completion for a child whose user message
        is merely waiting for a queue slot) ⇒ the defect reproduces.
        """
        service, manager = _build_service(engine, manager_loop=manager_loop)
        _seed_three_way_wait(engine, source=CLASS_D_SOURCE)

        result = service.recover_now()

        lane = result.lanes["idle_undispatchable"]
        assert lane.errors == 0, (
            "D8-K: the candidate scan must RUN — a scan that FAILS "
            "degrades the lane to zero candidates, which would make this "
            "pin pass for the wrong reason (errors="
            f"{lane.errors})"
        )
        assert lane.candidates == 0, (
            "D8-K: a CLASS-D ('api') shape is NOT stuck — its ticket is "
            "merely not yet admitted, so the task WILL run a turn; the "
            "lane must not select it (candidates="
            f"{lane.candidates})"
        )
        assert lane.reentries == 0
        assert manager.calls == [], (
            "D8-K: the lane must not re-enter the completion path for a "
            f"CLASS-D shape (calls={manager.calls})"
        )

    @pytest.mark.parametrize("notice_source", NOTICE_SOURCES)
    def test_d8l_notice_shape_is_a_lane_candidate(
        self, engine: Engine, manager_loop, grace_constant, notice_source: str
    ) -> None:
        """D8-L — a NOTICE-origin shape IS still a lane candidate.

        The lane's own shape survives the R2 narrowing: the notice's
        ticket was DEFERRED by the D8-C guard and can never be
        admitted, so the completion must be re-entered exactly once.
        """
        service, manager = _build_service(engine, manager_loop=manager_loop)
        parent_id, child_id = _seed_three_way_wait(engine, source=notice_source)

        result = service.recover_now()

        lane = result.lanes["idle_undispatchable"]
        assert lane.candidates == 1, (
            "D8-L: the NOTICE shape is the lane's own shape — it must "
            "still be selected (candidates="
            f"{lane.candidates})"
        )
        assert lane.reentries == 1
        assert manager.calls == [(child_id, "")], (
            "D8-L: the lane must re-enter the completion exactly once for "
            f"the stuck notice child (calls={manager.calls})"
        )
