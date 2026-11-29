"""RED harness — watcher-loss terminal strand (commission 2026-10-14).

RCA (adjudicated CONFIRMED, live mission b6e24d78 / receipt 6fc156f3):
a spawned-but-never-dispatched GRANDCHILD worker persisted NON-TERMINAL
(status=idle, last_activity_at=NULL, zero message_queue rows, zero task
rows — the live poison row was 4d41bd67, parent=tester d28b3ce2, depth-2
under the leader root). At the leader's final turn:

  1. The sync stamp path (``_process_child_completion_db_sync`` root
     lane) counts DIRECT children only — all completed → the root is
     stamped COMPLETED (after the FP4 L1 WAITING_CHILDREN → RUNNING
     discharge; the 09:58:10 live event was discharge+stamp, NOT an
     enqueue — zero message_queue rows existed at that instant).
  2. The emission-time ``_root_completion_gate`` runs the RECURSIVE
     tree walk (``evaluate_mission_live``) → finds the idle grandchild
     → any_non_terminal=True → gate BLOCKS (reason=tree_liveness) →
     post-stamp downgrade COMPLETED→WAITING_CHILDREN + suppressed
     publish. The root's own waiting_children status is then itself a
     non-terminal member on every later guard evaluation — the
     self-referential hold.
  3. No publish ⇒ no lifecycle completed event ⇒ the observer's
     ``_finalize_job`` post-commit outbox never runs ⇒ the receipt
     JobItem never terminalizes (admission_state stays ACTIVE) ⇒ the
     watcher never fires.
  4. Terminal-strand gap: after the downgrade there is NO future
     message-completed signal (0 children, 0 queued messages) so the
     event-driven re-check never re-arms. Every 300s the
     WatchReconcileSweepService re-evaluates only; f2 skips with
     "mission-live guard holds JobItem"; the 6h zombie backstop is the
     only natural exit and its anchor re-rolls on any activity touch.

This file pins the RED shape (the wedge), the two GREEN controls that
prove the harness is sound (C1 clean tree publishes; C2 terminalized
straggler publishes), and the f2-lane hold verdict (the adjudication
evidence that job_recovery IS a lane that sees held rows of this shape).

Watcher-row faithfulness (live row f7df7f12): the armed watch carried
the 10 TRANSPORT event kinds (``ALL_WATCHABLE_EVENTS`` — 5 terminal +
in_progress + 4 mid-flight QA) and NO ``mission_terminal`` token; the
assertions ride the actual row contents, never an assumed
mission_terminal registration. ``mission_terminal`` is strictly
opt-in (watcher_models.py) — no display bug.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session

from daemon.constants import TERMINAL_INSTANCE_STATUSES
from daemon.repositories.event.models import Event, EventKind
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.job_queue.watcher_models import (
    ALL_WATCHABLE_EVENTS,
    JobWatcher,
)
from daemon.repositories.job_queue.watcher_repository import (
    JobWatcherRepository,
)
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.message_queue.models import (  # noqa: F401
    MessageQueue,
)
from daemon.repositories.task.models import Task as TaskModel  # noqa: F401
from daemon.services import mission_live_guard as _mlg
from daemon.services.child_reports import ChildReportsService
from daemon.services.job_queue_service import JobQueueService
from daemon.services.job_recovery_service import JobRecoveryService
from daemon.services.timestamps import now_utc_naive
from daemon.services.work_resolver import WorkResolverService

# Timestamps (all UTC). The root's final assistant message is FRESH —
# it is the turn that observed the last child report (live: the final
# child report 7dbd5301 triggered the 09:58:10 discharge+stamp).
T_CHILD_COMPLETED = datetime(2026, 9, 20, 17, 30, 0, tzinfo=timezone.utc)
T_FRESH_ASSISTANT = "2026-09-20T17:40:00+00:00"

ROOT = "root-leader-strand"
TESTER = "child-tester-strand"
GHOST = "grandchild-worker-strand"
RECEIPT_JOB = "job-strand-receipt-1"
WATCHER_INSTANCE = "watcher-inst-strand"


# ─────────────────────────────────────────────────────────────────────────────
# Engine + seed helpers
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def strand_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


def _insert_instance(
    engine,
    instance_id: str,
    *,
    status: str,
    parent_id: str | None = None,
    agent_id: str = "leader",
    version: int = 1,
    last_activity_at: datetime | None = None,
    updated_at: datetime | None = None,
) -> None:
    """Insert an ``instances`` row (raw SQL — mirrors the
    test_mission_live_guard seeder so the ghost row can carry
    ``last_activity_at = NULL`` and ``version = 1`` exactly).

    ``updated_at`` defaults to now; pass an explicit value to model
    a row aged past the shared strand race guard
    (``mission_live_guard.ORPHAN_MIN_AGE_SECONDS``)."""
    now = datetime.now(timezone.utc).isoformat()
    activity_iso = (
        last_activity_at.isoformat() if last_activity_at is not None else None
    )
    updated_iso = (
        updated_at.isoformat() if updated_at is not None else now
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, last_activity_at, version,
                     parent_id)
                VALUES
                    (:instance_id, :agent_id, :agent_dir, :status,
                     :project_id, :created_at, :updated_at,
                     :last_activity_at, :version, :parent_id)
                """
            ),
            {
                "instance_id": instance_id,
                "agent_id": agent_id,
                "agent_dir": f"agents/{agent_id}",
                "status": status,
                "project_id": "test-project",
                "created_at": now,
                "updated_at": updated_iso,
                "last_activity_at": activity_iso,
                "version": version,
                "parent_id": parent_id,
            },
        )


def _seed_poison_tree(engine, *, with_ghost: bool = True) -> None:
    """The RCA tree: root=leader → child=tester(COMPLETED) →
    grandchild=worker(idle, never-dispatched ghost).

    The ghost matches ``ChildReportsService._ghost_child_filter`` and
    ``SQLModelInstanceRepository.filter_never_dispatched_ids`` exactly:
    status=idle, version=1, ZERO message_queue rows, ZERO task rows,
    last_activity_at=NULL (the live poison row 4d41bd67 shape).

    AGE CONTRACT (final hardening 2026-10-14): the ghost is seeded
    AGED — ``updated_at`` 5 minutes in the past, well past the
    shared strand race guard
    (``mission_live_guard.ORPHAN_MIN_AGE_SECONDS``) that BOTH sides
    now run (read-side liveness exclusion + write-side healer).
    The aged strand is the steady-state poison shape the fix
    targets; the too-fresh variant is the explicitly-tested
    exception (``test_race_guard_young_orphan_skipped`` here, and
    the gap suite's G9 read-side age-mirror tests) — re-stamp the
    ghost young in those tests, never here.
    """
    _insert_instance(
        engine, ROOT,
        status=InstanceStatus.WAITING_CHILDREN.value,
        last_activity_at=now_utc_naive(),
    )
    _insert_instance(
        engine, TESTER,
        status=InstanceStatus.COMPLETED.value,
        parent_id=ROOT,
        agent_id="tester",
        last_activity_at=now_utc_naive() - timedelta(minutes=2),
    )
    if with_ghost:
        _insert_instance(
            engine, GHOST,
            status=InstanceStatus.IDLE.value,
            parent_id=TESTER,
            agent_id="worker",
            version=1,
            last_activity_at=None,
            updated_at=now_utc_naive() - timedelta(minutes=5),
        )


def _insert_receipt(engine) -> None:
    """Receipt JobItem (ACTIVE) + its COMPLETED work Task + the armed
    watcher row (10 transport event kinds, NO mission_terminal)."""
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queue_items
                    (job_id, agent_id, agent_dir, message, source,
                     project_id, queue_id, priority, admission_state,
                     created_at, instance_id, job_type, retry_count,
                     metadata)
                VALUES
                    (:job_id, 'leader', 'agents/leader', 'mission',
                     'api', 'test-project', NULL, 0, 'active',
                     :created_at, :instance_id, 'task', 0, :metadata)
                """
            ),
            {
                "job_id": RECEIPT_JOB,
                "created_at": now,
                "instance_id": ROOT,
                "metadata": json.dumps({}),
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO task
                    (task_type, instance_id, status, retry_count,
                     created_at, cancel_requested, retry_scheduled,
                     work_id, is_deferred, is_background, completed_at)
                VALUES
                    ('process_message', :instance_id, 'completed', 0,
                     :created_at, 0, 0, :work_id, 0, 0, :completed_at)
                """
            ),
            {
                "instance_id": ROOT,
                "created_at": now,
                "work_id": RECEIPT_JOB,
                "completed_at": now,
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, last_activity_at, version,
                     parent_id)
                VALUES
                    (:instance_id, 'orchestrator', 'agents/orchestrator',
                     'idle', 'test-project', :created_at, :created_at,
                     NULL, 1, NULL)
                """
            ),
            {"instance_id": WATCHER_INSTANCE, "created_at": now},
        )
    with Session(engine) as session:
        session.add(
            JobWatcher(
                job_id=RECEIPT_JOB,
                instance_id=WATCHER_INSTANCE,
                # DELTA 3 (live row f7df7f12): the ACTUAL transport
                # event set — 10 kinds, NO mission_terminal token.
                watch_events=list(ALL_WATCHABLE_EVENTS),
            )
        )
        session.commit()


def _seed_child_completed_event(engine, when: datetime) -> None:
    with Session(engine) as session:
        session.add(
            Event(
                instance_id=ROOT,
                kind=EventKind.CHILD_COMPLETED.value,
                data="{}",
                created_at=when,
            )
        )
        session.commit()


def _fresh_history() -> list[dict]:
    return [
        {
            "role": "user",
            "content": "run the mission",
            "created_at": "2026-09-20T16:00:00+00:00",
        },
        {
            "role": "assistant",
            "content": "mission complete — final report",
            "created_at": T_FRESH_ASSISTANT,
        },
    ]


def _get_instance_row(engine, instance_id: str) -> Instance:
    with Session(engine) as session:
        return session.get(Instance, instance_id)


def _job_admission_state(engine, job_id: str) -> str:
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT admission_state FROM job_queue_items "
                "WHERE job_id = :j"
            ),
            {"j": job_id},
        ).first()
    return row[0] if row else "<missing>"


class _EmptyBusStub:
    async def pending_watchers(self, source_task_id):
        return []


# ─────────────────────────────────────────────────────────────────────────────
# Harness: real repos + real notify chain + ChildReportsService (fp4 shape)
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def strand_harness(strand_engine):
    instance_repo = SQLModelInstanceRepository(strand_engine)
    task_repo_fq = __import__(
        "daemon.repositories.task.repository", fromlist=["TaskRepository"]
    ).TaskRepository(strand_engine)
    job_repo = JobRepository(strand_engine)
    watcher_repo = JobWatcherRepository(strand_engine)
    from daemon.repositories.event.repository import EventRepository
    event_bus = __import__(
        "daemon.services.event_bus", fromlist=["EventBus"]
    ).EventBus(event_repo=EventRepository(strand_engine))

    manager = MagicMock()
    manager.engine = strand_engine
    manager._engine = strand_engine
    manager._instance_repository = instance_repo
    manager._task_repo = task_repo_fq
    manager._watcher_repo = watcher_repo
    manager._event_bus = event_bus
    from daemon.write_pause_guard import WritePauseGuard
    manager.write_guard = WritePauseGuard()
    manager._live_hub = MagicMock()
    manager._live_hub.stream_status_change = AsyncMock()
    manager._live_hub.stream_question_pack = AsyncMock()
    manager._live_hub.stream_answer_received = AsyncMock()
    manager.enqueue_message = AsyncMock(
        return_value=MagicMock(message_id="msg-strand")
    )
    manager.config = MagicMock()
    manager.config.report_repair = MagicMock()
    manager.config.report_repair.enabled = False
    manager.config.report_repair.repair_excluded_agents = []
    manager.config.report_repair.size_ratio_threshold = 5.0
    manager.config.report_repair.lookback_messages = 3
    manager.config.report_integrity = MagicMock()
    manager.config.report_integrity.b_terminal_waiting_guard_enabled = True

    # Real notify chain (mirrors test_mission_live_guard
    # _make_real_queue_service): real WorkResolverService +
    # JobQueueService over the SAME engine; only enqueue_message is a
    # transport-boundary mock.
    resolver = WorkResolverService(
        task_repo=task_repo_fq,
        job_repo=job_repo,
        instance_repo=instance_repo,
    )
    queue_service = JobQueueService(
        repository=job_repo,
        lock_manager=MagicMock(),
        queue_repo=MagicMock(),
        instance_manager=manager,
    )
    queue_service.set_watcher_repo(watcher_repo)
    queue_service.set_work_resolver(resolver)
    manager._job_queue_service = queue_service

    events_service = MagicMock()
    events_service._publish_instance_lifecycle_event = AsyncMock()

    service = ChildReportsService(
        manager=manager, events_service=events_service,
    )
    # The healer's two seams on the manager: the sanctioned lifecycle
    # lane (REAL service — real H10 terminate transaction over the
    # test engine) and the emission-machinery drive (the service
    # above).
    from daemon.services.instance_lifecycle import InstanceLifecycleService
    manager._lifecycle_service = InstanceLifecycleService(
        manager,
        MagicMock(),  # cancellation_service — no live requests in tests
        events_service=events_service,
        job_queue_service=queue_service,
    )
    manager._child_reports_service = service

    return type(
        "StrandHarness",
        (),
        {
            "engine": strand_engine,
            "manager": manager,
            "instance_repo": instance_repo,
            "task_repo": task_repo_fq,
            "job_repo": job_repo,
            "watcher_repo": watcher_repo,
            "queue_service": queue_service,
            "events_service": events_service,
            "service": service,
        },
    )()


def _patch_drive_seams(history: list[dict] | None = None):
    """Context manager with the drive-seam patch set (checkpoint
    history extractor + timestamp + bridge). Shared by the direct
    drive and the healer's internal drive — both enter the production
    completion path, whose checkpoint seams need the same stubs."""
    if history is None:
        history = _fresh_history()
    from contextlib import ExitStack
    return _DrivePatchStack(history)


class _DrivePatchStack:
    """Reusable context-manager wrapper (contextlib.ExitStack based)
    so healer tests can wrap ``heal_instance`` in the same patches the
    direct drive uses."""

    def __init__(self, history: list[dict]):
        self._history = history

    def __enter__(self):
        from contextlib import ExitStack
        self._stack = ExitStack()
        self._stack.enter_context(patch(
            "daemon.services.child_reports.get_instance_messages",
            new_callable=AsyncMock,
            return_value=self._history,
        ))
        self._stack.enter_context(patch(
            "daemon.services.child_reports.get_last_assistant_timestamp",
            new_callable=AsyncMock,
            return_value=T_FRESH_ASSISTANT,
        ))
        self._stack.enter_context(patch(
            "daemon.services.child_reports.MainLoopBridge"
            ".run_async_no_wait"
        ))
        return self._stack

    def __exit__(self, *exc):
        return self._stack.__exit__(*exc)


async def _adrive_root_completion(harness) -> None:
    """Async drive — awaited inside the tests."""
    with _patch_drive_seams():
        await harness.service._process_child_completion_and_notify_parent(
            ROOT, "root-final-msg-1",
        )


# ─────────────────────────────────────────────────────────────────────────────
# RED→GREEN — the fix contract (FAILS at base = RED evidence; PASSES
# once components 1-3 land = GREEN)
# ─────────────────────────────────────────────────────────────────────────────


class TestWatcherLossStrandRed:
    @pytest.mark.asyncio
    async def test_stranded_grandchild_must_not_hold_mission(
        self, strand_harness,
    ):
        """RED→GREEN fix contract: a never-dispatched idle grandchild
        stranded under a TERMINAL parent must NOT hold the mission.

        At base this FAILS — the observed (bug) behavior, captured as
        the RED evidence: the sync helper stamps the root COMPLETED
        (direct-children check passes — the strand is depth-2), the
        emission gate's recursive walk counts the idle grandchild,
        BLOCKS (reason=tree_liveness), downgrades COMPLETED →
        WAITING_CHILDREN and suppresses the publish. No lifecycle
        completed event; the receipt JobItem stays ACTIVE; the armed
        watcher never fires; no future signal ever re-arms.

        After the fix the strand is excluded from liveness semantics:
        the gate passes, the publish fires, the watcher is
        CAS-claimed."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )

        await _adrive_root_completion(strand_harness)

        # 1. Root must be COMPLETED — the strand must not force the
        #    stamp→downgrade churn nor hold the root at WC forever.
        row = _get_instance_row(strand_harness.engine, ROOT)
        assert row.status == InstanceStatus.COMPLETED.value, (
            "FIX CONTRACT: the stranded never-dispatched grandchild "
            "must not hold the mission (base behavior: stamp → "
            f"gate downgrade → stuck at {row.status!r})"
        )

        # 2. The lifecycle completed event MUST fire.
        completed = [
            c for c in strand_harness.events_service
            ._publish_instance_lifecycle_event.await_args_list
            if c.kwargs.get("status") == "completed"
            and c.kwargs.get("instance_id") == ROOT
        ]
        assert completed, (
            "FIX CONTRACT: lifecycle completed event must fire for "
            "the stranded-tree mission (base behavior: publish "
            "suppressed by the tree_liveness gate block)"
        )

        # 3. The armed watcher MUST fire (CAS-claimed by the real
        #    notify chain), on its ACTUAL transport event set — the
        #    live row f7df7f12 shape: 10 transport kinds, NO
        #    mission_terminal token.
        assert strand_harness.watcher_repo.get_watchers_for_job(
            RECEIPT_JOB
        ) == [], (
            "FIX CONTRACT: the armed watcher row must be CAS-claimed "
            "(fired) once the mission closes"
        )

        # 4. The strand row itself is left for the healer (component
        #    3) — the read-side exclusion must not silently mutate it.
        ghost = _get_instance_row(strand_harness.engine, GHOST)
        assert ghost.status == InstanceStatus.IDLE.value

    @pytest.mark.asyncio
    async def test_no_stamp_downgrade_churn_for_stranded_tree(
        self, strand_harness,
    ):
        """Component 2 (asymmetry) pin: the stranded-tree drive must
        NOT go through stamp COMPLETED → gate block → downgrade
        WAITING_CHILDREN. The pre-stamp recursive eval skips the
        stamp entirely — the churn signature (the downgrade SSE
        ``stream_status_change(root, 'waiting_children')`` emitted by
        the post-stamp downgrade path at base) must never fire."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )

        await _adrive_root_completion(strand_harness)

        sse = [
            c for c in strand_harness.manager._live_hub
            .stream_status_change.await_args_list
            if c.args and c.args[0] == ROOT
            and c.args[1] == "waiting_children"
        ]
        assert not sse, (
            "FIX CONTRACT: no stamp→downgrade churn for the stranded "
            f"tree — the pre-stamp eval must skip the stamp (got {sse})"
        )
        assert _get_instance_row(
            strand_harness.engine, ROOT
        ).status == InstanceStatus.COMPLETED.value

    @pytest.mark.asyncio
    async def test_guard_must_not_hold_on_stranded_orphan(
        self, strand_harness,
    ):
        """Guard-level RED→GREEN: ``evaluate_mission_live`` must NOT
        report live for a tree whose only non-terminal member is a
        never-dispatched ghost stranded under a TERMINAL parent.

        Seeded at the EMISSION-GATE-TIME posture: the root is already
        stamped COMPLETED (the sync helper's direct-children check
        passed) and the gate's recursive walk re-checks the tree. (A
        non-terminal ROOT correctly holds — that is leg (c), the
        self-referential hold the healer closes; it is not this
        test's subject.)

        Base behavior (RED evidence): live=True, reason="non-terminal
        member present" — the idle grandchild counts live and holds
        every guard consumer (emission gate, f2, boot sweep)."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        # Stamp the root (the gate-time posture — at the emission gate
        # the sync helper has already stamped COMPLETED).
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET status = 'completed' "
                    "WHERE instance_id = :r"
                ),
                {"r": ROOT},
            )
        verdict = await _mlg.evaluate_mission_live(
            instance_repository=strand_harness.instance_repo,
            instance_id=ROOT,
        )
        assert verdict.live is False, (
            "FIX CONTRACT: the stranded never-dispatched orphan must "
            f"not hold mission liveness (base behavior: {verdict.reason})"
        )
        assert verdict.error is False
        assert "strand member(s) excluded" in verdict.reason

    @pytest.mark.asyncio
    async def test_genuinely_running_descendant_still_holds(
        self, strand_harness,
    ):
        """SAFETY BOUND (fail-closed direction — must hold at base AND
        after the fix): a RUNNING descendant is genuinely-live shaped
        (it ran a turn — it is NOT never-dispatched) and MUST keep
        holding the mission even though its direct parent is
        terminal. The strand exclusion is scoped to the
        never-dispatched ghost signature (idle + version 1 + zero
        messages + zero tasks); it must never exclude a member that
        shows execution evidence."""
        _seed_poison_tree(strand_harness.engine, with_ghost=False)
        # Replace the ghost with a RUNNING grandchild (has "run" —
        # give it a message_queue row so it is not ghost-shaped).
        _insert_instance(
            strand_harness.engine, GHOST,
            status=InstanceStatus.RUNNING.value,
            parent_id=TESTER,
            agent_id="worker",
            last_activity_at=now_utc_naive(),
        )
        with Session(strand_harness.engine) as session:
            session.add(MessageQueue(
                message_id="mq-running-proof",
                instance_id=GHOST,
                content="work",
                type="process_message",
                source="internal:test",
                status="completed",
                priority=0,
            ))
            session.commit()

        verdict = await _mlg.evaluate_mission_live(
            instance_repository=strand_harness.instance_repo,
            instance_id=ROOT,
        )
        assert verdict.live is True, (
            "SAFETY BOUND: a RUNNING descendant must keep holding "
            f"mission liveness (got: {verdict.reason})"
        )

        # Full drive: the mission stays held (publish suppressed).
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )
        await _adrive_root_completion(strand_harness)
        row = _get_instance_row(strand_harness.engine, ROOT)
        assert row.status == InstanceStatus.WAITING_CHILDREN.value, (
            "SAFETY BOUND: a genuinely-live descendant must hold the "
            f"root at WAITING_CHILDREN (got: {row.status!r})"
        )
        completed = [
            c for c in strand_harness.events_service
            ._publish_instance_lifecycle_event.await_args_list
            if c.kwargs.get("status") == "completed"
        ]
        assert not completed, "SAFETY BOUND: publish must stay suppressed"
        assert _job_admission_state(
            strand_harness.engine, RECEIPT_JOB
        ) == AdmissionState.ACTIVE.value
        assert strand_harness.watcher_repo.get_watchers_for_job(RECEIPT_JOB)


# ─────────────────────────────────────────────────────────────────────────────
# f2 lane — hold verdict observable (adjudication evidence)
# ─────────────────────────────────────────────────────────────────────────────


class TestF2LaneHoldsPoisonShape:
    @pytest.mark.asyncio
    async def test_f2_skips_with_mission_live_guard_hold(
        self, strand_harness,
    ):
        """The drift-reconciler f2 lane SEES the wedged row of this
        shape and SKIPS with the mission-live guard hold (the
        log-verified 09:59→10:59 skip cadence). Resolves the
        placement adjudication by test: job_recovery is a lane that
        provably evaluates held rows of this shape."""
        from unittest.mock import patch as _patch

        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        # f2 needs the work Task's completed_at to clear its age
        # floor — backdate it 1h (the shape is hours old when wedged).
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE task SET completed_at = :c "
                    "WHERE work_id = :w"
                ),
                {
                    "c": (
                        now_utc_naive() - timedelta(hours=1)
                    ).isoformat(),
                    "w": RECEIPT_JOB,
                },
            )

        recovery = JobRecoveryService(
            job_repository=strand_harness.job_repo,
            lock_repository=MagicMock(),
            instance_repository=strand_harness.instance_repo,
            job_queue_service=strand_harness.queue_service,
            task_repository=strand_harness.task_repo,
            stale_task_recovery=None,
        )
        with _patch(
            "daemon.services.job_recovery_service.get_dependency_bus",
            return_value=_EmptyBusStub(),
        ):
            stats = await recovery.reconcile_drift_states(
                min_pending_age_seconds=0,
                min_orphan_age_seconds=0,
            )

        skips = [
            d for d in stats["details"]
            if d.get("pattern") == "orphan_active_skipped_mission_live"
            and d.get("job_id") == RECEIPT_JOB
        ]
        assert skips, (
            "f2 lane must observably SKIP with the mission-live guard "
            f"hold for the poison shape: {stats['details']}"
        )
        # Receipt stays ACTIVE; watcher survives (nothing fired).
        assert _job_admission_state(
            strand_harness.engine, RECEIPT_JOB
        ) == AdmissionState.ACTIVE.value
        assert strand_harness.watcher_repo.get_watchers_for_job(RECEIPT_JOB)


# ─────────────────────────────────────────────────────────────────────────────
# Controls — the harness itself is sound (must PASS at base)
# ─────────────────────────────────────────────────────────────────────────────


class TestControls:
    @pytest.mark.asyncio
    async def test_c1_clean_tree_publishes_and_fires_watcher(
        self, strand_harness,
    ):
        """C1: the SAME tree WITHOUT the straggler → gate passes →
        lifecycle completed event fires → watcher row CAS-claimed
        (delivered)."""
        _seed_poison_tree(strand_harness.engine, with_ghost=False)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )

        await _adrive_root_completion(strand_harness)

        row = _get_instance_row(strand_harness.engine, ROOT)
        assert row.status == InstanceStatus.COMPLETED.value
        completed = [
            c for c in strand_harness.events_service
            ._publish_instance_lifecycle_event.await_args_list
            if c.kwargs.get("status") == "completed"
            and c.kwargs.get("instance_id") == ROOT
        ]
        assert completed, "C1: clean tree must publish completed"
        assert strand_harness.watcher_repo.get_watchers_for_job(
            RECEIPT_JOB
        ) == [], "C1: watcher row must be CAS-claimed (fired)"

    @pytest.mark.asyncio
    async def test_c2_terminalized_straggler_unblocks(
        self, strand_harness,
    ):
        """C2 (causal control, fix-stable): a non-terminal straggler
        the strand exclusion does NOT cover (PAUSED — execution
        evidence, operator domain) blocks the mission; once
        terminalized, the next gate pass publishes. Proves the block
        is CAUSED by the non-terminal straggler and nothing else."""
        _seed_poison_tree(strand_harness.engine, with_ghost=False)
        _insert_instance(
            strand_harness.engine, "straggler-paused",
            status=InstanceStatus.PAUSED.value,
            parent_id=TESTER,
            agent_id="worker",
        )
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )

        # Drive 1: held (paused straggler blocks — no publish).
        await _adrive_root_completion(strand_harness)
        assert _get_instance_row(
            strand_harness.engine, ROOT
        ).status == InstanceStatus.WAITING_CHILDREN.value
        assert strand_harness.watcher_repo.get_watchers_for_job(RECEIPT_JOB)

        # Terminalize the straggler (operator-style cleanup).
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET status = 'terminated' "
                    "WHERE instance_id = :g"
                ),
                {"g": "straggler-paused"},
            )

        # Drive 2: gate passes now → publish fires.
        await _adrive_root_completion(strand_harness)
        row = _get_instance_row(strand_harness.engine, ROOT)
        assert row.status == InstanceStatus.COMPLETED.value
        completed = [
            c for c in strand_harness.events_service
            ._publish_instance_lifecycle_event.await_args_list
            if c.kwargs.get("status") == "completed"
            and c.kwargs.get("instance_id") == ROOT
        ]
        assert completed, "C2: terminalized straggler must unblock"
        assert strand_harness.watcher_repo.get_watchers_for_job(
            RECEIPT_JOB
        ) == []


# ─────────────────────────────────────────────────────────────────────────────
# Guard unit evidence — captured in the RED run, superseded above by the
# flipped fix-contract assertions (test_guard_must_not_hold_on_stranded_orphan).
# ─────────────────────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────────────────────
# Component 3 — the mission-strand healer (write-side durable fix)
# ─────────────────────────────────────────────────────────────────────────────


class TestMissionStrandHealer:
    """The healer closes BOTH legs of the perpetual hold in ONE
    invocation: (i) terminal-ancestry orphan members via the
    SANCTIONED lifecycle lane (terminate_instance — no raw UPDATE),
    and (ii) the zero-obligation WAITING_CHILDREN root itself, driven
    through the EXISTING emission machinery (stamp→gate→publish)."""

    @staticmethod
    def _make_healer(harness):
        from daemon.services.mission_strand_healer import MissionStrandHealer
        return MissionStrandHealer(
            manager=harness.manager, interval_seconds=300,
        )

    @staticmethod
    def _seed_stale_task_result(engine, stale_body: str) -> None:
        """Stamp the work Task's ``result`` column with a STALE
        summary (the 19:40Z-frozen receipt surface — DELTA 3: the
        result surface is ``tasks.result`` read via WorkRecord, NOT a
        JobItem column)."""
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE task SET result = :r WHERE work_id = :w"),
                {"r": stale_body, "w": RECEIPT_JOB},
            )

    @pytest.mark.asyncio
    async def test_heals_wedge_within_one_invocation(
        self, strand_harness,
    ):
        """DELTA-1 + component-3 core: ONE heal_instance invocation
        terminalizes the orphan (status flips via the REAL lifecycle
        lane) AND drives the WC root to terminal with the publish
        chain firing (lifecycle completed event + watcher
        CAS-claimed)."""
        from daemon.constants import TERMINAL_INSTANCE_STATUSES as T

        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )
        # Backdate the ghost's updated_at past the race guard.
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET updated_at = :u "
                    "WHERE instance_id = :g"
                ),
                {
                    "u": (
                        datetime.now(timezone.utc)
                        - timedelta(hours=1)
                    ).isoformat(),
                    "g": GHOST,
                },
            )

        healer = self._make_healer(strand_harness)
        with _patch_drive_seams():
            outcome = await healer.heal_instance(ROOT)

        assert outcome["healed"] is True, outcome
        assert outcome["terminalized"] == [GHOST]
        # Orphan terminalized via the lifecycle lane (audited status
        # flip — the row is TERMINATED, not COMPLETED-stamped).
        ghost_row = _get_instance_row(strand_harness.engine, GHOST)
        assert ghost_row.status == "terminated"
        assert ghost_row.status in T
        # Root driven to terminal by the drive.
        root_row = _get_instance_row(strand_harness.engine, ROOT)
        assert root_row.status == InstanceStatus.COMPLETED.value
        # Publish chain fired.
        completed = [
            c for c in strand_harness.events_service
            ._publish_instance_lifecycle_event.await_args_list
            if c.kwargs.get("status") == "completed"
            and c.kwargs.get("instance_id") == ROOT
        ]
        assert completed, "healer drive must publish the terminal event"
        assert strand_harness.watcher_repo.get_watchers_for_job(
            RECEIPT_JOB
        ) == [], "the armed watcher must fire (CAS-claimed)"

    @pytest.mark.asyncio
    async def test_sweep_once_heals_in_single_invocation(
        self, strand_harness,
    ):
        """DELTA 4 / user spec: the 300s-class sweep must close the
        wedge within ONE sweep invocation (asserted as
        sweep_once() → healed=1; NOT wall-clock)."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET updated_at = :u "
                    "WHERE instance_id = :g"
                ),
                {
                    "u": (
                        datetime.now(timezone.utc)
                        - timedelta(hours=1)
                    ).isoformat(),
                    "g": GHOST,
                },
            )
        healer = self._make_healer(strand_harness)
        with _patch_drive_seams():
            stats = await healer.sweep_once()
        assert stats["scanned"] == 1
        assert stats["healed"] == 1
        assert stats["terminalized_orphans"] == 1
        assert _get_instance_row(
            strand_harness.engine, ROOT
        ).status == InstanceStatus.COMPLETED.value

    @pytest.mark.asyncio
    async def test_live_parent_ghost_never_terminalized(
        self, strand_harness,
    ):
        """SAFETY BOUND (user-spec'd): a never-dispatched child under
        a LIVE parent (the WC root itself) is the legitimate
        spawn-then-message ritual — the healer must NOT terminalize
        it and must NOT heal the root."""
        _seed_poison_tree(strand_harness.engine, with_ghost=False)
        _insert_instance(
            strand_harness.engine, "ghost-under-live-root",
            status=InstanceStatus.IDLE.value,
            parent_id=ROOT,
            agent_id="worker",
            version=1,
            last_activity_at=None,
        )
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET updated_at = :u "
                    "WHERE instance_id = :g"
                ),
                {
                    "u": (
                        datetime.now(timezone.utc)
                        - timedelta(hours=1)
                    ).isoformat(),
                    "g": "ghost-under-live-root",
                },
            )
        healer = self._make_healer(strand_harness)
        outcome = await healer.heal_instance(ROOT)
        assert outcome["healed"] is False
        assert "safety bound" in (outcome["reason"] or "") or (
            "not terminal" in (outcome["reason"] or "")
        ), outcome
        # Untouched.
        ghost_row = _get_instance_row(
            strand_harness.engine, "ghost-under-live-root"
        )
        assert ghost_row.status == InstanceStatus.IDLE.value
        assert _get_instance_row(
            strand_harness.engine, ROOT
        ).status == InstanceStatus.WAITING_CHILDREN.value

    @pytest.mark.asyncio
    async def test_genuinely_live_member_blocks_heal(
        self, strand_harness,
    ):
        """FAIL-CLOSED: a RUNNING member (execution evidence — not
        never-dispatched-shaped) aborts the whole heal; nothing is
        terminalized."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET status = 'running', "
                    "updated_at = :u WHERE instance_id = :g"
                ),
                {
                    "u": (
                        datetime.now(timezone.utc)
                        - timedelta(hours=1)
                    ).isoformat(),
                    "g": GHOST,
                },
            )
        healer = self._make_healer(strand_harness)
        outcome = await healer.heal_instance(ROOT)
        assert outcome["healed"] is False
        assert "not never-dispatched" in (outcome["reason"] or "")
        assert _get_instance_row(
            strand_harness.engine, GHOST
        ).status == InstanceStatus.RUNNING.value

    @pytest.mark.asyncio
    async def test_race_guard_young_orphan_skipped(
        self, strand_harness,
    ):
        """Race guard: a strand-shaped member whose updated_at is
        younger than ORPHAN_MIN_AGE_SECONDS is skipped (it may be a
        mid-flight spawn-then-message ritual); nothing mutates."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        # The seed models the AGED steady-state poison shape — re-stamp
        # the ghost YOUNG for this test (the too-fresh exception).
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET updated_at = :u "
                    "WHERE instance_id = :g"
                ),
                {
                    "u": datetime.now(timezone.utc).isoformat(),
                    "g": GHOST,
                },
            )
        healer = self._make_healer(strand_harness)
        outcome = await healer.heal_instance(ROOT)
        assert outcome["healed"] is False
        assert "race guard" in (outcome["reason"] or "")
        assert _get_instance_row(
            strand_harness.engine, GHOST
        ).status == InstanceStatus.IDLE.value

    @pytest.mark.asyncio
    async def test_paused_root_skipped(self, strand_harness):
        """Operator domain: a PAUSED root is never healed."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET status = 'paused' "
                    "WHERE instance_id = :r"
                ),
                {"r": ROOT},
            )
        healer = self._make_healer(strand_harness)
        outcome = await healer.heal_instance(ROOT)
        assert outcome["healed"] is False
        assert "paused" in (outcome["reason"] or "")
        assert _get_instance_row(
            strand_harness.engine, GHOST
        ).status == InstanceStatus.IDLE.value

    @pytest.mark.asyncio
    async def test_open_report_injection_skips_heal(
        self, strand_harness,
    ):
        """A declared-wait (b) obligation owns the root (L6 machinery)
        — the healer must not drive it."""
        from daemon.repositories.report_injection.models import (
            ReportInjection,
            ReportInjectionState,
        )
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET updated_at = :u "
                    "WHERE instance_id = :g"
                ),
                {
                    "u": (
                        datetime.now(timezone.utc)
                        - timedelta(hours=1)
                    ).isoformat(),
                    "g": GHOST,
                },
            )
        with Session(strand_harness.engine) as session:
            session.add(ReportInjection(
                injection_id=str(uuid.uuid4()),
                parent_instance_id=ROOT,
                child_instance_id=TESTER,
                child_message_id="cm-1",
                report_message_id="rm-1",
                state=ReportInjectionState.PENDING.value,
            ))
            session.commit()
        healer = self._make_healer(strand_harness)
        outcome = await healer.heal_instance(ROOT)
        assert outcome["healed"] is False
        assert "open_report_injections" in (outcome["reason"] or "")

    @pytest.mark.asyncio
    async def test_receipt_finalizes_with_fresh_summary(
        self, strand_harness,
    ):
        """Full receipt chain (user spec: _finalize_job re-enters →
        result_summary REFRESHED): after the heal drive, driving the
        observer's lifecycle handler finalizes the receipt JobItem to
        DONE and the delivered watcher envelope carries the
        FRESH-at-heal body — NOT the stale 19:40Z ``task.result``
        value (DELTA 3: the result surface is ``tasks.result`` via
        WorkRecord, not a JobItem column)."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )
        self._seed_stale_task_result(
            strand_harness.engine, "STALE 19:40Z frozen summary"
        )
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET updated_at = :u "
                    "WHERE instance_id = :g"
                ),
                {
                    "u": (
                        datetime.now(timezone.utc)
                        - timedelta(hours=1)
                    ).isoformat(),
                    "g": GHOST,
                },
            )

        healer = self._make_healer(strand_harness)
        with _patch_drive_seams():
            outcome = await healer.heal_instance(ROOT)
        assert outcome["healed"] is True

        # The delivered envelope (transport mock) must carry the
        # FRESH body (the drive's in-scope last_content), not the
        # stale task.result.
        envelope_calls = (
            strand_harness.manager.enqueue_message.await_args_list
        )
        assert envelope_calls, "watcher delivery must enqueue"
        delivered = envelope_calls[-1].kwargs.get("message", "")
        assert "FRESH" in delivered or "final report" in delivered, (
            f"envelope must carry fresh content: {delivered!r}"
        )
        assert "STALE 19:40Z" not in delivered

        # The observer's lifecycle handler finalizes the receipt:
        # ACTIVE → DONE (fresh result fetched at finalize time).
        from daemon.services.job_feedback_observer import (
            JobFeedbackObserver,
        )
        observer = JobFeedbackObserver(
            event_bus=MagicMock(),
            job_queue_service=strand_harness.queue_service,
            job_repo=strand_harness.job_repo,
            lock_repo=MagicMock(),
            project_repo=MagicMock(),
            instance_manager=strand_harness.manager,
        )
        strand_harness.manager._get_last_assistant_message_raw = AsyncMock(
            return_value="FRESH post-heal report body"
        )
        await observer._process_event({
            "event_type": "instance_lifecycle",
            "data": {
                "instance_id": ROOT,
                "status": "completed",
                "error": None,
            },
        })
        assert _job_admission_state(
            strand_harness.engine, RECEIPT_JOB
        ) == AdmissionState.DONE.value
        strand_harness.manager \
            ._get_last_assistant_message_raw.assert_awaited_with(ROOT)


# ─────────────────────────────────────────────────────────────────────────────
# Component 2b — the event-driven downgrade→heal hand-off
# ─────────────────────────────────────────────────────────────────────────────


class TestDowngradeHealHandoff:
    @pytest.mark.asyncio
    async def test_tree_liveness_downgrade_schedules_heal(
        self, strand_harness,
    ):
        """A tree_liveness gate block at the downgrade path must hand
        the root to the strand healer EVENT-DRIVEN (the block class
        with no future message-completed signal)."""
        import asyncio as _asyncio

        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )
        healer = MagicMock()
        healer.heal_instance = AsyncMock(
            return_value={"healed": False, "reason": "unit-mock"}
        )
        strand_harness.manager._mission_strand_healer = healer

        # Force the stage-6 gate to block with the strand reason
        # (the wiring under test is block→schedule, not the gate's
        # own decision — that is pinned elsewhere).
        with patch(
            "daemon.services.child_reports.get_instance_messages",
            new_callable=AsyncMock,
            return_value=_fresh_history(),
        ), patch(
            "daemon.services.child_reports.get_last_assistant_timestamp",
            new_callable=AsyncMock,
            return_value=T_FRESH_ASSISTANT,
        ), patch(
            "daemon.services.child_reports.MainLoopBridge"
            ".run_async_no_wait"
        ), patch.object(
            strand_harness.service,
            "_root_completion_gate",
            new_callable=AsyncMock,
            return_value=(False, "tree_liveness: unit-forced", False),
        ):
            await (
                strand_harness.service
                ._process_child_completion_and_notify_parent(
                    ROOT, "root-final-msg-1",
                )
            )
        # Let the fire-and-forget task run.
        for _ in range(3):
            await _asyncio.sleep(0)
        healer.heal_instance.assert_awaited_once_with(ROOT)
        # Downgrade happened (the block path ran).
        assert _get_instance_row(
            strand_harness.engine, ROOT
        ).status == InstanceStatus.WAITING_CHILDREN.value

    @pytest.mark.asyncio
    async def test_non_liveness_block_does_not_schedule_heal(
        self, strand_harness,
    ):
        """Other block classes (bus_pending, pending_count,
        freshness) keep the EXISTING contract: the next
        message-completed signal re-checks. No heal hand-off."""
        import asyncio as _asyncio

        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        healer = MagicMock()
        healer.heal_instance = AsyncMock(return_value={})
        strand_harness.manager._mission_strand_healer = healer
        with patch(
            "daemon.services.child_reports.get_instance_messages",
            new_callable=AsyncMock,
            return_value=_fresh_history(),
        ), patch(
            "daemon.services.child_reports.get_last_assistant_timestamp",
            new_callable=AsyncMock,
            return_value=T_FRESH_ASSISTANT,
        ), patch(
            "daemon.services.child_reports.MainLoopBridge"
            ".run_async_no_wait"
        ), patch.object(
            strand_harness.service,
            "_root_completion_gate",
            new_callable=AsyncMock,
            return_value=(False, "pending_count=2", False),
        ):
            await (
                strand_harness.service
                ._process_child_completion_and_notify_parent(
                    ROOT, "root-final-msg-1",
                )
            )
        for _ in range(3):
            await _asyncio.sleep(0)
        healer.heal_instance.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unwired_healer_is_silent_noop(self, strand_harness):
        """Fail-soft: an unwired healer (partial boot) is a silent
        no-op — no raise, no crash."""
        strand_harness.manager._mission_strand_healer = None
        strand_harness.service._schedule_strand_heal(ROOT)  # must not raise


# ─────────────────────────────────────────────────────────────────────────────
# Component 4 — regression families (a)-(g) + lane adjudication
# ─────────────────────────────────────────────────────────────────────────────


class TestEpochReadModelPin:
    """(a) mint-race shape — the epoch read-model is a PURE read
    (exoneration pin): epoch is the constant 1, started_at tracks
    ``last_activity_at`` (created_at fallback), and no ``ended_at``
    truthmaker exists until the work row carries a terminal_reason —
    the epoch mint cannot race the completion path because it never
    writes."""

    def test_epoch_is_constant_one_and_started_tracks_activity(
        self, strand_harness,
    ):
        from daemon.services.mission_resolver import MissionResolver

        activity = now_utc_naive() - timedelta(minutes=5)
        _insert_instance(
            strand_harness.engine, ROOT,
            status=InstanceStatus.WAITING_CHILDREN.value,
            last_activity_at=activity,
        )
        _insert_receipt(strand_harness.engine)
        resolver = MissionResolver(
            strand_harness.instance_repo, strand_harness.job_repo,
        )
        record = resolver.resolve(ROOT)
        assert record is not None
        assert record.epoch == 1, (
            "epoch is the honest constant-1 read — no mint race"
        )
        # started_at := last_activity_at (to_utc_iso of the row value).
        assert record.started_at is not None
        assert record.started_at.startswith(
            activity.isoformat()[:19]
        ), f"started_at must track last_activity_at: {record.started_at!r}"
        assert record.terminal_reason is None
        # No ended_at truthmaker exists on the read model at all
        # (historical epoch timestamps are NOT derivable — M4(ii)).
        assert not hasattr(record, "ended_at") or (
            getattr(record, "ended_at", None) is None
        )

    def test_instances_table_has_no_terminal_reason_column(self):
        """DELTA 3 schema pin: ``instances`` carries NO
        ``terminal_reason`` column (the mirror stamp lives on
        JobItem only)."""
        cols = {
            c.name for c in Instance.__table__.columns
        }
        assert "terminal_reason" not in cols

    def test_job_queue_items_has_no_result_summary_column(self):
        """DELTA 3 schema pin: ``job_queue_items`` carries NO
        ``result_summary`` column (dropped in Phase 5) — the receipt
        result surface is ``tasks.result`` via WorkRecord."""
        from daemon.repositories.job_queue.models import JobItem
        cols = {c.name for c in JobItem.__table__.columns}
        assert "result_summary" not in cols
        # The actual surface: Task.result.
        assert "result" in {c.name for c in TaskModel.__table__.columns}


class TestLeaseWrappedCompletion:
    """(b) lease-wrapped completion — the blueprint trigger lease is
    blueprinter-job dedup ONLY (project-row metadata via the C7
    coordinator); it is inert to the instance-completion path. A root
    carrying lease-shaped metadata must behave IDENTICALLY to a bare
    one."""

    @pytest.mark.asyncio
    async def test_lease_metadata_is_inert_to_completion(
        self, strand_harness,
    ):
        """Drive with lease metadata present vs absent: identical
        completion behavior (both publish + fire the watcher in the
        healed tree)."""
        lease_metadata = {
            "blueprint_lease": {
                "job_id": "blueprinter-job-1",
                "run_token": "run-token-abc",
                "project_id": "test-project",
            },
        }
        for metadata in (lease_metadata, {}):
            # Fresh engine per leg.
            strand_harness2 = strand_harness
            _seed_poison_tree(strand_harness.engine, with_ghost=False)
            _insert_receipt(strand_harness.engine)
            _seed_child_completed_event(
                strand_harness.engine, T_CHILD_COMPLETED,
            )
            if metadata:
                with Session(strand_harness.engine) as session:
                    row = session.get(Instance, ROOT)
                    row.instance_metadata = metadata
                    session.add(row)
                    session.commit()
            await _adrive_root_completion(strand_harness)
            row = _get_instance_row(strand_harness.engine, ROOT)
            assert row.status == InstanceStatus.COMPLETED.value, (
                f"lease metadata must be inert (metadata={metadata!r}: "
                f"got {row.status!r})"
            )
            assert strand_harness.watcher_repo.get_watchers_for_job(
                RECEIPT_JOB
            ) == []
            # Reset the singleton engine state for the second leg by
            # truncating (the conftest truncates between TESTS, not
            # within — do it manually here).
            from sqlmodel import text as _text
            with strand_harness.engine.begin() as conn:
                for table in (
                    "job_watchers", "job_queue_items", "task",
                    "message_queue", "events", "instances",
                    "report_injections", "instance_hierarchy",
                ):
                    try:
                        conn.execute(_text(f'DELETE FROM "{table}"'))
                    except Exception:
                        pass


class TestSpawnAclBlockedFinalTurn:
    """(c) spawn-ACL-blocked final turn — the deny path is PURE and
    PRE-TRANSACTION (instance.py:2592-2612 — the membership gate
    returns before any DB work): a denied spawn leaves ZERO residue —
    the parent row, hierarchy, bus watchers, queue and task tables
    are all untouched. Locks the exoneration."""

    @pytest.mark.asyncio
    async def test_denied_spawn_leaves_zero_residue(
        self, strand_harness,
    ):
        import asyncio

        _seed_poison_tree(strand_harness.engine, with_ghost=False)
        _insert_receipt(strand_harness.engine)

        def _counts():
            with strand_harness.engine.begin() as conn:
                out = {}
                for table in (
                    "instances", "instance_hierarchy",
                    "dependency_watchers", "message_queue", "task",
                    "job_queue_items",
                ):
                    out[table] = conn.execute(
                        text(f"SELECT COUNT(*) FROM {table}")
                    ).scalar()
                return out

        before = _counts()
        root_before = _get_instance_row(strand_harness.engine, ROOT)

        # Build the real spawn tool closure with the harness manager
        # (real repo — any stray write would land in the DB and be
        # counted). 'leader' spawning 'leader' is denied by the real
        # registry (leader's team_members excludes itself).
        from daemon.tools.instance import create_instance_tools

        manager = strand_harness.manager
        manager.spawn_instance = MagicMock(
            return_value=("should-never-spawn", None)
        )
        with patch("daemon.tools.instance.is_rag_enabled", return_value=False), \
             patch("daemon.tools.instance.create_rag_tools", return_value=[]), \
             patch("daemon.tools.instance.create_knowledge_tools", return_value=[]), \
             patch("daemon.tools.instance.create_inner_soul_tool", return_value=MagicMock()), \
             patch("daemon.tools.instance.create_access_memory_tool", return_value=MagicMock()), \
             patch("daemon.tools.instance.create_project_tools", return_value=[]), \
             patch("daemon.tools.instance.create_job_tools_if_available", return_value=[]), \
             patch("daemon.tools.instance.create_help_tool", return_value=MagicMock()), \
             patch("daemon.tools.instance.create_critical_notes_tools", return_value=[]), \
             patch("daemon.tools.instance.create_project_history_tools", return_value=[]), \
             patch("daemon.tools.instance.create_db_tools", return_value=[]), \
             patch("daemon.tools.instance.create_infra_tools", return_value=[]), \
             patch("daemon.tools.instance.create_context_tools", return_value=[]), \
             patch("daemon.tools.instance.create_chart_tools", return_value=[]), \
             patch("daemon.tools.instance.create_compare_tools", return_value=[]), \
             patch("daemon.tools.instance._load_mcp_tools", return_value=[]), \
             patch("daemon.tools.instance.scan_tools_for_full_docs"), \
             patch("daemon.tools.instance._apply_tool_filter",
                   side_effect=lambda tools, *a, **kw: tools):
            tools = create_instance_tools(
                manager, ROOT, "leader",
            )
        spawn_tool = next(
            t for t in tools if getattr(t, "name", None) == "spawn_instance"
        )
        result = await spawn_tool.coroutine(
            agent_id="leader",
            project_id="test-project",
        )
        assert result.startswith("ERROR"), (
            f"denial expected: {result!r}"
        )
        manager.spawn_instance.assert_not_called()

        after = _counts()
        assert before == after, (
            f"ZERO residue: {before!r} != {after!r}"
        )
        root_after = _get_instance_row(strand_harness.engine, ROOT)
        assert root_after.status == root_before.status
        assert (
            root_after.last_activity_at == root_before.last_activity_at
        )


class TestBackstopReachability:
    """(g) backstop reachability resolution — the 6h zombie backstop
    (MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS) is NOT a bounded exit for
    the strand wedge: the anchor is the FRESHEST tree activity and
    ANY activity touch (a watchdog wake, a human message, ANY
    last_activity_at roll) re-rolls it. The healer must not depend on
    it (it does not). The backstop remains the last-resort exit for a
    GENUINELY quiet tree — existing behavior, preserved."""

    @pytest.mark.asyncio
    async def test_anchor_reroll_starves_backstop(
        self, strand_harness,
    ):
        """The wedge posture with a RE-ROLLED anchor: even with a
        1h window, a fresh root activity (10 min old) starves the
        backstop — live=True, timed_out=False. The 6h backstop can
        be pushed out indefinitely by activity touches."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        verdict = await _mlg.evaluate_mission_live(
            instance_repository=strand_harness.instance_repo,
            instance_id=ROOT,
            timeout_seconds=3600,  # 1h — far tighter than prod's 6h
        )
        assert verdict.live is True
        assert verdict.timed_out is False, (
            "a re-rolled anchor must starve the backstop — the strand "
            "wedge is NOT bounded by the 6h window while activity "
            "touches keep rolling the anchor"
        )

    @pytest.mark.asyncio
    async def test_backstop_fires_on_genuinely_quiet_tree(
        self, strand_harness,
    ):
        """Last resort preserved: a genuinely quiet tree (freshest
        activity older than the window) fires the backstop
        (timed_out=True) — the at-least-once exit survives."""
        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET last_activity_at = :a "
                    "WHERE instance_id IN (:r, :t, :g)"
                ),
                {
                    "a": (
                        now_utc_naive() - timedelta(hours=7)
                    ).isoformat(),
                    "r": ROOT, "t": TESTER, "g": GHOST,
                },
            )
        # Witness rows must be stale too (W7): add a task row for the
        # non-ghost terminal member so freshest_witness_at is 7h old.
        stale_iso = (now_utc_naive() - timedelta(hours=7)).isoformat()
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO task (work_id, task_type, instance_id, status, "
                    "retry_count, retry_scheduled, cancel_requested, is_deferred, is_background, "
                    "created_at, started_at, last_heartbeat_at) "
                    "VALUES (:w, 'process_message', :iid, 'completed', "
                    "0, 0, 0, 0, 0, :ts, :ts, :ts)"
                ),
                {"w": str(__import__("uuid").uuid4()), "iid": TESTER, "ts": stale_iso},
            )
        verdict = await _mlg.evaluate_mission_live(
            instance_repository=strand_harness.instance_repo,
            instance_id=ROOT,
        )
        assert verdict.live is False
        assert verdict.timed_out is True


class TestLaneAdjudication:
    """Adjudication by test (user spec): which lanes provably see —
    and which can CLOSE — held/wedged rows of this shape.

    Resolution: the watch-reconcile lane (WatchReconcileSweepService
    → reconcile_held_watches_for_instance) is WORK-STATUS-GATED for
    this shape (the receipt JobItem is ACTIVE — non-terminal work
    status short-circuits before mission liveness is consulted), so
    it can NEVER close the wedge; the boot sweep has the same gate
    family. The lanes that ACT are (1) the drift-reconciler f2 lane —
    which provably EVALUATES the held row every tick (the
    mission-live-hold skip observable, pinned in
    TestF2LaneHoldsPoisonShape) — and (2) the MissionStrandHealer,
    which is the only lane that closes it (pinned in
    TestMissionStrandHealer)."""

    @pytest.mark.asyncio
    async def test_watch_reconcile_lane_cannot_close_wedge(
        self, strand_harness,
    ):
        from daemon.services.watch_reconcile_sweep import (
            WatchReconcileSweepService,
        )

        _seed_poison_tree(strand_harness.engine, with_ghost=True)
        _insert_receipt(strand_harness.engine)
        _seed_child_completed_event(
            strand_harness.engine, T_CHILD_COMPLETED,
        )
        # Backdate the work Task so the work-status gate sees a
        # long-settled turn (the lane's hold is the ACTIVE JobItem,
        # not freshness).
        with strand_harness.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE task SET completed_at = :c "
                    "WHERE work_id = :w"
                ),
                {
                    "c": (
                        now_utc_naive() - timedelta(hours=1)
                    ).isoformat(),
                    "w": RECEIPT_JOB,
                },
            )

        sweep = WatchReconcileSweepService(
            job_queue_service=strand_harness.queue_service,
            interval_seconds=1,
        )
        result = await sweep.sweep_once()
        assert result.get("fired", result.get("notified", 0)) in (0,) or (
            result.get("fired") == 0
        ), f"the lane must not fire: {result!r}"
        rows = strand_harness.watcher_repo.get_watchers_for_job(RECEIPT_JOB)
        assert rows, (
            "ADJUDICATION: the watch-reconcile lane cannot close the "
            "wedged shape (ACTIVE work row gates the lane before "
            "mission liveness) — the row survives; only f2 evaluates "
            "it and only the healer closes it"
        )
        # And the root is still wedged.
        assert _get_instance_row(
            strand_harness.engine, ROOT
        ).status == InstanceStatus.WAITING_CHILDREN.value
