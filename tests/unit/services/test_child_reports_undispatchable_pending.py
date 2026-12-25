"""D8 pins — the UNDISPATCHABLE conjunct of the completion guard's
pending-task count (``ChildReportsService._count_actionable_pending_tasks``).

Lane ``sonic/ari-d8-undispatchable`` (2026-12-25), follow-up to the
ari-wedge hotfix. Plan of record: the D8 section of the developer's
``ari-wedge-d7-d8-followup`` commission.

THE DEFECT (the three-way circular wait, 2026-12-24): the completion
guard's PENDING-TASK COUNT treats EVERY PENDING task as "will run a
turn", so it DEFERS completion (ROOT ``pending-tasks guard``,
NON-ROOT ``child_still_running_defer``) while such a task exists. But a
task whose linked JobItem is still ``admission_state='queued'`` can
NEVER be claimed:

  * ``daemon/repositories/task/repository.py:4679-4709`` — the
    QUEUE-AWARENESS GUARD on the claim path: a Task is claimable only
    when its linked JobItem (``job_queue_items.job_id ==
    task.work_id``) is ``active`` (slot held) or ABSENT. A linked
    JobItem that is still ``queued`` denies the slot ⇒ the Task waits
    for the sibling job to complete.
  * The dispatcher (``daemon/services/job_processor.py``) only admits a
    JobItem when it can start it; a JobItem that stays ``queued``
    forever is never started ⇒ the Task never runs.
  * The sweeps treat the pending row as a live-task witness
    (``class=member-live-task``) ⇒ they skip the tree.

⇒ completion deferred forever + task never dispatched + sweeps skip =
the tree stays pinned for hours (live: ``sonic-coder`` 75c97040,
pending task 85937 = a ``system:disk_watchdog_owner_tap`` notice, job
0d3ca443 ``queued`` forever).

THE FIX (D8): ONE more conjunct on the SAME single COUNT query — the
``P-C-UNDISPATCHABLE`` exclusion, applied UNCONDITIONALLY at BOTH call
sites (like ``P-C-NOTICES-EXCLUDED``): a PENDING task whose linked
(non-deleted) JobItem is ``queued`` AND whose age exceeds the NAMED
grace bound ``P_C_DISPATCH_GRACE_SECONDS`` (BOUND to the repo's own
``DEFAULT_MIN_PENDING_AGE_SECONDS``) is NOT pending work.

The grace bound is the PREMATURE-COMPLETION guard (incident 777eff96):
a just-enqueued message is transiently ``queued`` and MUST still count
— a task that has been waiting longer than the repo's own age boundary
is no longer proof of life.

THE PINS (this file):

  D8-A  NON-ROOT — a pending task whose linked JobItem is ``queued`` and
        older than the grace bound does NOT defer: the child reports to
        its parent and completes. (RED at base.)
  D8-B  ROOT — the same shape at the ROOT guard: no
        ``deferred_waiting_children``. (RED at base.)
  D8-C  CONTROL — a ``queued`` job that is YOUNGER than the grace bound
        still counts (it is transient) ⇒ still defers.
  D8-D  CONTROL — an ``active`` job still counts ⇒ still defers.
  D8-E  CONTROL — a PROCESS_REPORT task with NO linked JobItem still
        counts ⇒ still defers (the report-turn path).
  D8-F  CONTROL — a SOFT-DELETED ``queued`` JobItem is not a linked
        JobItem ⇒ the task still counts ⇒ still defers.
  D8-G  PIN — the grace bound IS the repo's own constant (never a bare
        literal).

SENSITIVITY: dropping the new conjunct turns D8-A and D8-B RED.

FENCE: unit-only, hermetic — an in-memory SQLite engine (StaticPool),
no PostgreSQL, no live DB, no daemon boot, no network, no lifecycle
action. Time handling is DETERMINISTIC: the grace bound is exercised by
BACKDATING the seeded row's ``created_at`` — never by sleeping.

WHY THE ROOT ACCEPTANCE ARM SEEDS ``is_deferred=True``: the ROOT call
site ALREADY applies the pre-existing ``P-C-RECENCY`` conjunct, which
excludes a NON-deferred task that is older than
``P_C_RECENCY_BOUND_SECONDS`` (the same 60s boundary). The ROOT
population the new conjunct actually changes is therefore the DEFERRED
task shape (``is_deferred=True`` is the repo's own "this row is not
claimable as-is" marker) — the non-deferred old task is already
excluded at the ROOT site by the pre-existing backstop (asserted
explicitly in D8-B's second arm). The NON-ROOT ladder has no recency
backstop (P-C-RECENCY-ROOT-ONLY), so the NON-ROOT acceptance arm is
the un-confounded specimen of the live wedge.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

# Model imports — required so SQLModel.metadata sees the tables when
# create_all() runs on the test engine.
from daemon.repositories.dependency_bus.models import (  # noqa: F401
    DependencyWatcher,
    DependencyWatcherState,
)
from daemon.repositories.dependency_bus.repository import DependencyWatcherRepository
from daemon.repositories.event.models import Event, EventKind  # noqa: F401
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.job_queue.models import (  # noqa: F401
    AdmissionState,
    JobItem,
    JobStatus,
)
from daemon.repositories.message_queue.models import (  # noqa: F401
    MessageQueue,
    MessageStatus,
    MessageType,
)
from daemon.repositories.report_injection.models import (  # noqa: F401
    ReportInjection,
    ReportInjectionState,
)
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services import child_reports as _child_reports_module
from daemon.services.child_reports import ChildReportsService
from daemon.services.dependency_bus import DependencyBus, set_dependency_bus
from daemon.services.eligible_pending_sweep import DEFAULT_MIN_PENDING_AGE_SECONDS
from daemon.services.timestamps import now_utc_naive
from daemon.write_pause_guard import WritePauseGuard


# ─────────────────────────────────────────────────────────────────────────────
# Engine + service helpers (mirrors tests/unit/services/
# test_parent_completion_guard_pins.py — the house template for driving the
# completion guard hermetically)
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine() -> Engine:
    """In-memory SQLite engine (StaticPool for cross-thread safety)."""
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture(autouse=True)
def bus(engine: Engine):
    """Started DependencyBus bound to the test engine (autouse).

    The bus is the SOLE completion authority for the ROOT path — the root
    branch raises a hard error when the bus singleton is ``None``.
    """
    repo = DependencyWatcherRepository(engine)
    b = DependencyBus(repo)
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                ex.submit(asyncio.run, b.start()).result()
        else:
            loop.run_until_complete(b.start())
    except RuntimeError:
        asyncio.run(b.start())
    set_dependency_bus(b)
    # Harness fix (mirrors ``tests/unit/services/test_child_reports.py``):
    # the bus repository opens its OWN Session on the test engine; under
    # ``StaticPool`` that session's close() rolls back the production
    # transaction on the shared connection. These tests seed no watchers,
    # so the correct value is 0.
    b._repo.count_pending_for_target = lambda target_instance_id: 0
    try:
        yield b
    finally:
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    ex.submit(asyncio.run, b.stop()).result()
            else:
                loop.run_until_complete(b.stop())
        except RuntimeError:
            asyncio.run(b.stop())
        set_dependency_bus(None)


@pytest.fixture(autouse=True)
def _reset_dependency_bus():
    """No DependencyBus singleton leaks between tests."""
    set_dependency_bus(None)
    yield
    set_dependency_bus(None)


def _build_child_reports_service(engine: Engine) -> ChildReportsService:
    """Build a real ``ChildReportsService`` with a mock manager."""
    manager = MagicMock(name="InstanceManager")
    manager.engine = engine
    manager.write_guard = WritePauseGuard()
    manager._checkpointer = None
    manager._live_hub = None  # SSE no-op (guarded on truthiness)
    manager._queue_repository = MagicMock()
    manager._instance_repository = MagicMock()

    service = ChildReportsService.__new__(ChildReportsService)
    service._manager = manager
    service._events_service = None  # lifecycle event publish is guarded
    service._strand_heal_inflight = set()
    return service


def _seed_root_instance(
    engine: Engine,
    *,
    instance_id: str | None = None,
    status: str = InstanceStatus.RUNNING.value,
) -> str:
    """Insert a root Instance row (parent_id=None)."""
    iid = instance_id or f"root-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=iid,
                agent_id="leader",
                agent_name="leader",
                agent_dir="/tmp/leader",
                parent_id=None,
                status=status,
                version=1,
                instance_metadata={},
            )
        )
        session.commit()
    return iid


def _seed_child_instance(
    engine: Engine,
    *,
    parent_id: str,
    status: str = InstanceStatus.RUNNING.value,
    instance_metadata: dict | None = None,
) -> str:
    """Insert a non-root Instance row (the child reports to ``parent_id``)."""
    cid = f"child-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=cid,
                agent_id="worker",
                agent_name="worker",
                agent_dir="/tmp/worker",
                parent_id=parent_id,
                status=status,
                version=1,
                instance_metadata=instance_metadata or {},
            )
        )
        session.commit()
    return cid


def _seed_message_row(
    engine: Engine,
    *,
    instance_id: str,
    message_id: str | None = None,
    source: str | None = None,
    metadata: dict | None = None,
    status: str = MessageStatus.READY.value,
    content: str = "queued message",
) -> str:
    """Insert a MessageQueue row for ``instance_id``."""
    mid = message_id or f"msg-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        session.add(
            MessageQueue(
                message_id=mid,
                instance_id=instance_id,
                content=content,
                type=MessageType.SYSTEM.value
                if source and source.startswith("system:")
                else MessageType.HUMAN.value,
                source=source,
                status=status,
                message_metadata=metadata or {},
            )
        )
        session.commit()
    return mid


def _seed_task(
    engine: Engine,
    *,
    instance_id: str,
    work_id: str | None = None,
    message_id: str | None = None,
    task_type: str = "process_message",
    status: str = TaskStatus.PENDING.value,
    age_seconds: int = 0,
    is_deferred: bool = False,
) -> tuple[int, str]:
    """Insert a Task row for ``instance_id``.

    Returns ``(task_id, work_id)`` — ``work_id`` is the JOIN key the
    claim path uses to find the linked JobItem
    (``job_queue_items.job_id == task.work_id``), so the caller can
    link a JobItem to THIS task.

    ``age_seconds`` BACKDATES ``created_at`` (the deterministic grace
    lever — the tests never sleep). ``created_at`` is naive-UTC (the
    column's own frame).
    """
    wid = work_id or str(uuid.uuid4())
    with Session(engine) as session:
        task = Task(
            work_id=wid,
            task_type=task_type,
            instance_id=instance_id,
            message_id=message_id,
            status=status,
            is_deferred=is_deferred,
        )
        if age_seconds:
            task.created_at = now_utc_naive() - timedelta(seconds=age_seconds)
        session.add(task)
        session.commit()
        return task.id, wid


def _seed_job_item(
    engine: Engine,
    *,
    job_id: str,
    admission_state: str = AdmissionState.QUEUED.value,
    instance_id: str | None = None,
    deleted_at: str | None = None,
    message: str = "a queued job",
) -> str:
    """Insert a JobItem row (the queue ticket the task is linked to)."""
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="worker",
                agent_dir="/tmp/worker",
                message=message,
                source="api",
                admission_state=admission_state,
                instance_id=instance_id,
                deleted_at=deleted_at,
            )
        )
        session.commit()
    return job_id


def _instance_status(engine: Engine, instance_id: str) -> str | None:
    with Session(engine) as session:
        inst = session.get(Instance, instance_id)
        return inst.status if inst is not None else None


def _report_rows_for_parent(engine: Engine, parent_id: str) -> list[str]:
    """The ``source`` values of the completion_report rows minted for a parent."""
    with Session(engine) as session:
        rows = session.exec(
            SQLModel.metadata.tables["message_queue"]
            .select()
            .where(
                SQLModel.metadata.tables["message_queue"].c.instance_id
                == parent_id
            )
        ).all()
        return [row._mapping["source"] for row in rows]


#: The grace bound used by the acceptance arms — strictly OLDER than the
#: bound (the deterministic lever: BACKDATE, never sleep).
_OLD_AGE_SECONDS = DEFAULT_MIN_PENDING_AGE_SECONDS + 60


# ─────────────────────────────────────────────────────────────────────────────
# The pins
# ─────────────────────────────────────────────────────────────────────────────


class TestUndispatchablePendingTasks:
    """D8-A..D8-G — the ``P-C-UNDISPATCHABLE`` conjunct of the seam."""

    # ── D8-A ────────────────────────────────────────────────────────────────
    def test_d8a_non_root_queued_job_task_does_not_defer(self, engine: Engine):
        """D8-A — NON-ROOT: an UNDISPATCHABLE pending task does NOT defer.

        THE LIVE WEDGE (2026-12-24): parent P, child X (running); X's real
        task COMPLETED; X still holds a PENDING task T2 whose linked
        JobItem is still ``queued`` (never admitted ⇒ never claimable),
        created well beyond the grace bound.

        At the pre-fix base T2 is counted as "will run a turn" ⇒ the
        NON-ROOT guard defers (``child_still_running_defer``) ⇒ RED.

        After the fix the child reports to its parent and completes.
        """
        service = _build_child_reports_service(engine)
        parent_id = _seed_root_instance(engine)
        child_id = _seed_child_instance(engine, parent_id=parent_id)

        # X's REAL task — the turn that just ran (COMPLETED ⇒ not counted).
        _seed_task(
            engine,
            instance_id=child_id,
            status=TaskStatus.COMPLETED.value,
            task_type="process_message",
        )

        # T2 — the pending task whose linked JobItem is still ``queued``.
        notice_message_id = _seed_message_row(
            engine,
            instance_id=child_id,
            source="system:disk_watchdog_owner_tap",
            status=MessageStatus.COMPLETED.value,
            content="[system:disk_watchdog_owner_tap] owner tap",
        )
        _, work_id = _seed_task(
            engine,
            instance_id=child_id,
            message_id=notice_message_id,
            age_seconds=_OLD_AGE_SECONDS,
        )
        _seed_job_item(
            engine,
            job_id=work_id,
            admission_state=AdmissionState.QUEUED.value,
            instance_id=child_id,
        )

        result = service._process_child_completion_db_sync(
            instance_id=child_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )

        assert result.outcome != "child_still_running_defer", (
            "D8-A: a pending task whose linked JobItem is still 'queued' "
            "(never claimable — the queue-awareness guard) and older than "
            "the grace bound must NOT defer the child's report to its "
            f"parent; got {result.outcome!r}"
        )
        assert result.outcome == "regular_child_completed"
        assert result.parent_id == parent_id
        report_sources = _report_rows_for_parent(engine, parent_id)
        assert any(
            src and src.startswith(f"internal_report:{child_id}:")
            for src in report_sources
        ), (
            "D8-A: the child must have reported to its parent; rows="
            f"{report_sources!r}"
        )
        assert _instance_status(engine, child_id) == InstanceStatus.COMPLETED.value

    # ── D8-B ────────────────────────────────────────────────────────────────
    def test_d8b_root_queued_job_task_does_not_defer(self, engine: Engine):
        """D8-B — ROOT: the same shape ⇒ no ``deferred_waiting_children``.

        Arm 1 (the acceptance arm) seeds the DEFERRED task shape
        (``is_deferred=True``): the ROOT call site ALREADY applies the
        pre-existing ``P-C-RECENCY`` conjunct, which excludes a
        NON-deferred task older than the same 60s boundary — so the
        ROOT population the new conjunct changes is the deferred shape
        (the repo's own "not claimable as-is" marker).

        Arm 2 (control, GREEN at base): the NON-deferred old task is
        ALREADY excluded at the ROOT site by the pre-existing recency
        backstop — the two backstops overlap there.
        """
        service = _build_child_reports_service(engine)

        # ── Arm 1: the acceptance arm (deferred task shape) ─────────────────
        root_id = _seed_root_instance(engine)
        notice_message_id = _seed_message_row(
            engine,
            instance_id=root_id,
            source="system:disk_watchdog_owner_tap",
            status=MessageStatus.COMPLETED.value,
            content="[system:disk_watchdog_owner_tap] owner tap",
        )
        _, work_id = _seed_task(
            engine,
            instance_id=root_id,
            message_id=notice_message_id,
            age_seconds=_OLD_AGE_SECONDS,
            is_deferred=True,
        )
        _seed_job_item(
            engine,
            job_id=work_id,
            admission_state=AdmissionState.QUEUED.value,
            instance_id=root_id,
        )

        result = service._process_child_completion_db_sync(
            instance_id=root_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )

        assert result.outcome != "deferred_waiting_children", (
            "D8-B: an UNDISPATCHABLE pending task (linked JobItem still "
            "'queued', older than the grace bound) must NOT defer the "
            f"ROOT's completion; got {result.outcome!r}"
        )
        assert result.outcome == "root_completed"
        assert _instance_status(engine, root_id) == InstanceStatus.COMPLETED.value

        # ── Arm 2: the pre-existing recency backstop already covers the
        #    non-deferred old task at the ROOT site (documented overlap) ──
        root_b = _seed_root_instance(engine)
        old_message_id = _seed_message_row(
            engine,
            instance_id=root_b,
            status=MessageStatus.COMPLETED.value,
            content="an old, already-consumed message",
        )
        _, work_id_b = _seed_task(
            engine,
            instance_id=root_b,
            message_id=old_message_id,
            age_seconds=_OLD_AGE_SECONDS,
        )
        _seed_job_item(
            engine,
            job_id=work_id_b,
            admission_state=AdmissionState.QUEUED.value,
            instance_id=root_b,
        )
        result_b = service._process_child_completion_db_sync(
            instance_id=root_b,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert result_b.outcome == "root_completed", (
            "D8-B arm 2: the pre-existing P-C-RECENCY backstop already "
            "excludes a non-deferred task older than the boundary at the "
            f"ROOT site; got {result_b.outcome!r}"
        )

    # ── D8-C ────────────────────────────────────────────────────────────────
    def test_d8c_queued_but_young_task_still_defers(self, engine: Engine):
        """D8-C — CONTROL: a ``queued`` job YOUNGER than the grace still counts.

        A just-enqueued message is transiently ``queued`` and MUST still
        count — excluding it would complete the parent prematurely and
        DROP the user's message (incident 777eff96).
        """
        service = _build_child_reports_service(engine)

        # ── NON-ROOT site ──────────────────────────────────────────────────
        parent_id = _seed_root_instance(engine)
        child_id = _seed_child_instance(engine, parent_id=parent_id)
        message_id = _seed_message_row(
            engine,
            instance_id=child_id,
            status=MessageStatus.COMPLETED.value,
            content="a just-enqueued message",
        )
        _, work_id = _seed_task(
            engine,
            instance_id=child_id,
            message_id=message_id,
            age_seconds=DEFAULT_MIN_PENDING_AGE_SECONDS - 30,
        )
        _seed_job_item(
            engine,
            job_id=work_id,
            admission_state=AdmissionState.QUEUED.value,
            instance_id=child_id,
        )
        result = service._process_child_completion_db_sync(
            instance_id=child_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert result.outcome == "child_still_running_defer", (
            "D8-C: a queued job that is YOUNGER than the grace bound is "
            "transient — the task must still count and defer; got "
            f"{result.outcome!r}"
        )

        # ── ROOT site ───────────────────────────────────────────────────────
        root_id = _seed_root_instance(engine)
        root_message_id = _seed_message_row(
            engine,
            instance_id=root_id,
            status=MessageStatus.COMPLETED.value,
            content="a just-enqueued message at the root",
        )
        _, root_work_id = _seed_task(
            engine,
            instance_id=root_id,
            message_id=root_message_id,
            age_seconds=DEFAULT_MIN_PENDING_AGE_SECONDS - 30,
            is_deferred=True,
        )
        _seed_job_item(
            engine,
            job_id=root_work_id,
            admission_state=AdmissionState.QUEUED.value,
            instance_id=root_id,
        )
        root_result = service._process_child_completion_db_sync(
            instance_id=root_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert root_result.outcome == "deferred_waiting_children", (
            "D8-C: the ROOT site must also keep counting a queued-but-young "
            f"task; got {root_result.outcome!r}"
        )

    # ── D8-D ────────────────────────────────────────────────────────────────
    def test_d8d_active_job_task_still_defers(self, engine: Engine):
        """D8-D — CONTROL: an ``active`` JobItem is DISPATCHABLE ⇒ counts.

        An ``active`` JobItem holds the queue slot; the claim path admits
        its task, so the task WILL run a turn and must keep deferring the
        completion.
        """
        service = _build_child_reports_service(engine)

        parent_id = _seed_root_instance(engine)
        child_id = _seed_child_instance(engine, parent_id=parent_id)
        message_id = _seed_message_row(
            engine,
            instance_id=child_id,
            status=MessageStatus.COMPLETED.value,
            content="a dispatchable message",
        )
        _, work_id = _seed_task(
            engine,
            instance_id=child_id,
            message_id=message_id,
            age_seconds=_OLD_AGE_SECONDS,
        )
        _seed_job_item(
            engine,
            job_id=work_id,
            admission_state=AdmissionState.ACTIVE.value,
            instance_id=child_id,
        )
        result = service._process_child_completion_db_sync(
            instance_id=child_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert result.outcome == "child_still_running_defer", (
            "D8-D: a task whose linked JobItem is 'active' IS dispatchable "
            "— it must still count and defer; got " f"{result.outcome!r}"
        )

        root_id = _seed_root_instance(engine)
        root_message_id = _seed_message_row(
            engine,
            instance_id=root_id,
            status=MessageStatus.COMPLETED.value,
            content="a dispatchable message at the root",
        )
        _, root_work_id = _seed_task(
            engine,
            instance_id=root_id,
            message_id=root_message_id,
            age_seconds=_OLD_AGE_SECONDS,
            is_deferred=True,
        )
        _seed_job_item(
            engine,
            job_id=root_work_id,
            admission_state=AdmissionState.ACTIVE.value,
            instance_id=root_id,
        )
        root_result = service._process_child_completion_db_sync(
            instance_id=root_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert root_result.outcome == "deferred_waiting_children", (
            "D8-D: the ROOT site must also keep counting an 'active'-job "
            f"task; got {root_result.outcome!r}"
        )

    # ── D8-E ────────────────────────────────────────────────────────────────
    def test_d8e_process_report_task_without_jobitem_still_defers(
        self, engine: Engine
    ):
        """D8-E — CONTROL: a PROCESS_REPORT task with NO JobItem counts.

        The report-turn path mints tasks WITHOUT a JobItem — those ARE
        dispatchable (the claim path admits a task with no linked
        JobItem) and must keep deferring the completion.
        """
        service = _build_child_reports_service(engine)

        parent_id = _seed_root_instance(engine)
        child_id = _seed_child_instance(engine, parent_id=parent_id)
        message_id = _seed_message_row(
            engine,
            instance_id=child_id,
            status=MessageStatus.COMPLETED.value,
            content="a completion report to deliver",
        )
        _seed_task(
            engine,
            instance_id=child_id,
            message_id=message_id,
            task_type="process_report",
            age_seconds=_OLD_AGE_SECONDS,
        )
        result = service._process_child_completion_db_sync(
            instance_id=child_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert result.outcome == "child_still_running_defer", (
            "D8-E: a PROCESS_REPORT task with NO linked JobItem is "
            "dispatchable — it must still count and defer; got "
            f"{result.outcome!r}"
        )

        root_id = _seed_root_instance(engine)
        root_message_id = _seed_message_row(
            engine,
            instance_id=root_id,
            status=MessageStatus.COMPLETED.value,
            content="a completion report to deliver at the root",
        )
        _seed_task(
            engine,
            instance_id=root_id,
            message_id=root_message_id,
            task_type="process_report",
            age_seconds=_OLD_AGE_SECONDS,
            is_deferred=True,
        )
        root_result = service._process_child_completion_db_sync(
            instance_id=root_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert root_result.outcome == "deferred_waiting_children", (
            "D8-E: the ROOT site must also keep counting a JobItem-less "
            f"PROCESS_REPORT task; got {root_result.outcome!r}"
        )

    # ── D8-F ────────────────────────────────────────────────────────────────
    def test_d8f_soft_deleted_queued_job_still_defers(self, engine: Engine):
        """D8-F — CONTROL: a SOFT-DELETED ``queued`` JobItem is not linked.

        The exclusion only fires on a LIVE linked JobItem
        (``deleted_at IS NULL`` — the same predicate the claim-side
        queue-awareness guard uses). A soft-deleted ticket is not a
        denial, so the task keeps counting.
        """
        service = _build_child_reports_service(engine)

        parent_id = _seed_root_instance(engine)
        child_id = _seed_child_instance(engine, parent_id=parent_id)
        message_id = _seed_message_row(
            engine,
            instance_id=child_id,
            status=MessageStatus.COMPLETED.value,
            content="a message whose job ticket was deleted",
        )
        _, work_id = _seed_task(
            engine,
            instance_id=child_id,
            message_id=message_id,
            age_seconds=_OLD_AGE_SECONDS,
        )
        _seed_job_item(
            engine,
            job_id=work_id,
            admission_state=AdmissionState.QUEUED.value,
            instance_id=child_id,
            deleted_at="2026-12-25T00:00:00+00:00",
        )
        result = service._process_child_completion_db_sync(
            instance_id=child_id,
            completed_message_id="msg-unrelated",
            last_content="assistant text",
        )
        assert result.outcome == "child_still_running_defer", (
            "D8-F: a SOFT-DELETED queued JobItem is not a linked ticket — "
            "the task must still count and defer; got " f"{result.outcome!r}"
        )

    # ── D8-G ────────────────────────────────────────────────────────────────
    def test_d8g_grace_bound_is_the_repo_constant(self, engine: Engine):
        """D8-G — PIN: the grace bound IS the repo's own age boundary.

        ``P_C_DISPATCH_GRACE_SECONDS`` must be BOUND to
        ``DEFAULT_MIN_PENDING_AGE_SECONDS`` (the same boundary the
        eligible-pending sweep and the orphan rule use) — never a bare
        literal (the two backstops must not drift).
        """
        assert getattr(
            _child_reports_module, "P_C_DISPATCH_GRACE_SECONDS", None
        ) == DEFAULT_MIN_PENDING_AGE_SECONDS, (
            "D8-G: the dispatch grace bound must be the repo's own "
            f"constant; got {getattr(_child_reports_module, 'P_C_DISPATCH_GRACE_SECONDS', None)!r}"
        )
        assert DEFAULT_MIN_PENDING_AGE_SECONDS == 60, (
            "D8-G: the repo's age boundary is 60s — the sweep's re-notify "
            "threshold and the orphan rule share it"
        )
