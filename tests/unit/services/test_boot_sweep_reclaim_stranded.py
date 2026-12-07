"""Boot-sweep reclaim of stranded (death-proof) instances.

Defect: an instance stays status='running' while its LATEST task row is
terminal FAILED/CANCELLED and there are ZERO message rows — the
boot-wipe signature. All three existing reclaim paths demand POSITIVE
COMPLETION EVIDENCE, so this shape is invisible to them.

Fix: extend StaleRunningSweepService's candidate selection with a
DEATH-PROOF disjunct (latest task IN ('failed','cancelled')).

This file pins POSITIVE (selected + reaped) and NEGATIVE (not reaped)
cases hermetically on SQLite.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.constants import TERMINAL_INSTANCE_STATUSES
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.services import stale_running_sweep as srs
from daemon.services.timestamps import now_utc_naive

ROOT = "stranded-root"
EVIDENCE_AGE = timedelta(hours=3)


@pytest.fixture
def stranded_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def dependency_bus():
    bus = MagicMock()

    async def _lock_factory(parent_id):
        return asyncio.Lock()

    bus.count_pending_for_target_sync = MagicMock(return_value=0)
    bus.count_fulfillable_pending_for_target_sync = MagicMock(return_value=0)
    bus.count_pending_for_target = AsyncMock(return_value=0)
    bus.count_fulfillable_pending_for_target = AsyncMock(return_value=0)
    bus.had_parent_error = MagicMock(return_value=False)
    bus.parent_error_message = MagicMock(return_value=None)
    bus.get_generation = MagicMock(return_value=0)
    bus.emit_terminal = AsyncMock(return_value=[])
    bus.emit_terminal_for_child_instance = AsyncMock(return_value=[])
    bus._get_parent_lock = _lock_factory
    bus.mark_enqueued_by_source_target = AsyncMock(return_value=None)

    from daemon.services.dependency_bus import set_dependency_bus
    set_dependency_bus(bus)
    holder = type("BusHolder", (), {"fake": bus})()
    yield holder
    set_dependency_bus(None)


@pytest.fixture
def stranded_harness(stranded_engine):
    instance_repo = SQLModelInstanceRepository(stranded_engine)
    task_repo = __import__(
        "daemon.repositories.task.repository", fromlist=["TaskRepository"]
    ).TaskRepository(stranded_engine)

    manager = MagicMock()
    manager.engine = stranded_engine
    manager._engine = stranded_engine
    manager._instance_repository = instance_repo
    manager._task_repo = task_repo
    from daemon.write_pause_guard import WritePauseGuard
    manager.write_guard = WritePauseGuard()
    manager._live_hub = MagicMock()
    manager._live_hub.stream_status_change = AsyncMock()
    manager.enqueue_message = AsyncMock(
        return_value=MagicMock(message_id="msg-stranded")
    )
    manager.config = MagicMock()
    manager.config.report_repair = MagicMock()
    manager.config.report_repair.enabled = False
    manager.config.report_repair.repair_excluded_agents = []
    manager.config.report_repair.size_ratio_threshold = 5.0
    manager.config.report_repair.lookback_messages = 3
    manager.config.report_integrity = MagicMock()
    manager.config.report_integrity.b_terminal_waiting_guard_enabled = True
    manager._question_manager = MagicMock()
    manager._question_manager.get_pending_packs_for_instances = MagicMock(
        return_value={}
    )

    from daemon.repositories.event.repository import EventRepository
    event_bus = __import__(
        "daemon.services.event_bus", fromlist=["EventBus"]
    ).EventBus(event_repo=EventRepository(stranded_engine))
    manager._event_bus = event_bus

    from daemon.services.child_reports import ChildReportsService
    events_service = MagicMock()
    events_service._publish_instance_lifecycle_event = AsyncMock()
    service = ChildReportsService(manager=manager, events_service=events_service)
    manager._child_reports_service = service
    manager._mission_strand_healer = None

    return type(
        "StrandedHarness",
        (),
        {
            "engine": stranded_engine,
            "manager": manager,
            "instance_repo": instance_repo,
            "service": service,
            "events_service": events_service,
        },
    )()


def _make_sweep(harness, **kwargs):
    kwargs.setdefault("interval_seconds", 300)
    return srs.StaleRunningSweepService(harness.manager, **kwargs)


def _patch_drive_seams(history=None):
    if history is None:
        history = [
            {
                "role": "user",
                "content": "run the mission",
                "created_at": "2026-11-23T09:00:00+00:00",
            },
            {
                "role": "assistant",
                "content": "mission complete — final report",
                "created_at": "2026-11-23T10:00:00+00:00",
            },
        ]

    @contextmanager
    def _cm():
        stack = ExitStack()
        stack.enter_context(patch(
            "daemon.services.child_reports.get_instance_messages",
            new_callable=AsyncMock,
            return_value=history,
        ))
        stack.enter_context(patch(
            "daemon.services.child_reports.get_last_assistant_timestamp",
            new_callable=AsyncMock,
            return_value="2026-11-23T10:00:00+00:00",
        ))
        stack.enter_context(patch(
            "daemon.services.child_reports.MainLoopBridge.run_async_no_wait"
        ))
        try:
            yield stack
        finally:
            stack.close()

    return _cm()


def _insert_instance(engine, instance_id, *, status, parent_id=None,
                     agent_id="leader", version=1, last_activity_at=None):
    now = datetime.now(timezone.utc).isoformat()
    activity_iso = last_activity_at.isoformat() if last_activity_at is not None else None
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, last_activity_at, version,
                     parent_id, metadata)
                VALUES
                    (:instance_id, :agent_id, :agent_dir, :status,
                     :project_id, :created_at, :updated_at,
                     :last_activity_at, :version, :parent_id, '{}')
                """
            ),
            {
                "instance_id": instance_id,
                "agent_id": agent_id,
                "agent_dir": f"agents/{agent_id}",
                "status": status,
                "project_id": "test-project",
                "created_at": now,
                "updated_at": now,
                "last_activity_at": activity_iso,
                "version": version,
                "parent_id": parent_id,
            },
        )


def _insert_task(engine, *, instance_id, status, completed_at,
                 work_id="work-stranded-1", created_at=None):
    created_iso = (created_at or datetime.now(timezone.utc)).isoformat()
    completed_iso = completed_at.isoformat() if completed_at is not None else None
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO task
                    (task_type, instance_id, status, retry_count,
                     created_at, cancel_requested, retry_scheduled,
                     work_id, is_deferred, is_background, completed_at)
                VALUES
                    ('process_message', :instance_id, :status, 0,
                     :created_at, 0, 0, :work_id, 0, 0, :completed_at)
                """
            ),
            {
                "instance_id": instance_id,
                "status": status,
                "created_at": created_iso,
                "work_id": work_id,
                "completed_at": completed_iso,
            },
        )


def _get_instance_row(engine, instance_id):
    with Session(engine) as session:
        return session.get(Instance, instance_id)


# ─────────────────────────────────────────────────────────────────────
# POSITIVE
# ─────────────────────────────────────────────────────────────────────

class TestStrandedPositive:
    @pytest.mark.asyncio
    async def test_failed_task_stranded_instance_reaped(self, stranded_harness):
        """POSITIVE: running + one terminal-FAILED task aged past the
        bound + ZERO message rows + no descendants -> SELECTED and REAPED."""
        engine = stranded_harness.engine
        aged = datetime.now(timezone.utc) - EVIDENCE_AGE
        _insert_instance(
            engine, ROOT, status=InstanceStatus.RUNNING.value,
            agent_id="sonic-leader",
            last_activity_at=now_utc_naive() - timedelta(hours=30),
        )
        _insert_task(
            engine, instance_id=ROOT, status="failed",
            completed_at=aged, work_id="work-failed",
        )
        sweep = _make_sweep(stranded_harness)
        assert sweep.census_stale_running() == 1
        drive = AsyncMock()
        with patch(
            "daemon.services.child_reports.ChildReportsService."
            "_process_child_completion_and_notify_parent",
            new=drive,
        ):
            result = await sweep.sweep_once()
        # The completion chain must NOT be driven for a FAILED turn.
        drive.assert_not_called()
        assert result.healed == 1, result
        assert result.stranded_error == 1, result
        assert result.errors == 0, result
        row = _get_instance_row(engine, ROOT)
        # TRUTHFUL terminal status: the turn FAILED, so the row must not
        # say "completed" (the original pin's rationale: driving the
        # completion chain there would stamp completed over a turn that
        # did not succeed).
        assert row.status == InstanceStatus.ERROR.value
        # The typed reason is the STRANDED one — distinct from the
        # completion-gap reason.
        assert (
            srs.DEATH_PROOF_TERMINAL_REASON_VALUE
            != srs.TERMINAL_REASON_VALUE
        )
        assert (
            stranded_harness.instance_repo.get_metadata_value(
                ROOT, srs.TERMINAL_REASON_METADATA_KEY
            )
            == srs.DEATH_PROOF_TERMINAL_REASON_VALUE
        )
        assert sweep.census_stale_running() == 0

    @pytest.mark.asyncio
    async def test_cancelled_task_stranded_instance_reaped(self, stranded_harness):
        """POSITIVE: cancelled latest task also qualifies (death proof)."""
        engine = stranded_harness.engine
        aged = datetime.now(timezone.utc) - EVIDENCE_AGE
        _insert_instance(
            engine, "stranded-cancelled", status=InstanceStatus.RUNNING.value,
            agent_id="sonic-leader",
            last_activity_at=now_utc_naive() - timedelta(hours=30),
        )
        _insert_task(
            engine, instance_id="stranded-cancelled", status="cancelled",
            completed_at=aged, work_id="work-cancelled",
        )
        sweep = _make_sweep(stranded_harness)
        drive = AsyncMock()
        with patch(
            "daemon.services.child_reports.ChildReportsService."
            "_process_child_completion_and_notify_parent",
            new=drive,
        ):
            result = await sweep.sweep_once()
        drive.assert_not_called()
        assert result.healed == 1, result
        assert result.stranded_error == 1, result
        row = _get_instance_row(engine, "stranded-cancelled")
        assert row.status == InstanceStatus.ERROR.value
        assert (
            stranded_harness.instance_repo.get_metadata_value(
                "stranded-cancelled", srs.TERMINAL_REASON_METADATA_KEY
            )
            == srs.DEATH_PROOF_TERMINAL_REASON_VALUE
        )


# ─────────────────────────────────────────────────────────────────────
# NEGATIVES (assert NOT reaped)
# ─────────────────────────────────────────────────────────────────────

class TestStrandedNegatives:
    @pytest.mark.asyncio
    async def test_root_resting_completed_not_reaped(self, stranded_harness):
        """NEGATIVE (a): root resting — running + latest task COMPLETED.

        AGED past the bound, and carrying NO readable completion
        evidence: the completed task row has ``completed_at = NULL`` and
        there are no completed message rows, so the BASE
        completion-evidence disjunct does not match. That makes the
        DEATH-PROOF disjunct the only gate that could ever select this
        shape — the control genuinely reaches it and must reject it:
        the row is NOT selected at all (``candidates == 0``), hence
        never reaped AND never stranded-stamped. If the disjunct were
        broadened to include ``completed``, the row would be selected
        (candidate-slot theft + a loud probe-error skip) and this test
        FAILS on ``candidates == 0``.

        (The previous young-fixture shape was vacuous: it was rejected
        by the PYTHON age leg before the death-proof logic could matter,
        and a completed root with a SET ``completed_at`` is masked by
        the base disjunct at selection time either way.)
        """
        engine = stranded_harness.engine
        aged = datetime.now(timezone.utc) - EVIDENCE_AGE
        _insert_instance(
            engine, "root-resting", status=InstanceStatus.RUNNING.value,
            agent_id="sonic-leader",
            last_activity_at=now_utc_naive() - timedelta(hours=30),
        )
        _insert_task(
            engine, instance_id="root-resting", status="completed",
            completed_at=None, created_at=aged, work_id="work-completed",
        )
        sweep = _make_sweep(stranded_harness)
        result = await sweep.sweep_once()
        # The death-proof disjunct is the gate that must reject this
        # shape at SELECTION time — the row never becomes a candidate
        # (this is the broadened-disjunct tripwire).
        assert result.candidates == 0, result
        assert result.healed == 0, result
        # The death-proof disposition counter must not move for any
        # negative control. ``getattr`` keeps this assertion valid on
        # the pre-fix source too (the counter does not exist there),
        # so a negative control can only ever fail on BEHAVIOUR.
        assert getattr(result, "stranded_error", 0) == 0, result
        # A broadened disjunct would select the row and then skip it at
        # the unevaluatable-age leg — that mis-selection must also be
        # pinned as absent.
        assert getattr(result, "skipped_probe_error", 0) == 0, result
        assert _get_instance_row(engine, "root-resting").status == "running"

    @pytest.mark.asyncio
    async def test_live_running_task_not_reaped(self, stranded_harness):
        """NEGATIVE (b): running with a live RUNNING task -> not reaped."""
        engine = stranded_harness.engine
        aged = datetime.now(timezone.utc) - EVIDENCE_AGE
        _insert_instance(
            engine, "trap-live-task", status=InstanceStatus.RUNNING.value,
            agent_id="sonic-leader",
            last_activity_at=now_utc_naive() - timedelta(hours=30),
        )
        _insert_task(
            engine, instance_id="trap-live-task", status="failed",
            completed_at=aged, work_id="work-failed",
        )
        _insert_task(
            engine, instance_id="trap-live-task", status="running",
            completed_at=None, work_id="work-running",
        )
        sweep = _make_sweep(stranded_harness)
        result = await sweep.sweep_once()
        assert result.healed == 0, result
        # The death-proof disposition counter must not move for any
        # negative control. ``getattr`` keeps this assertion valid on
        # the pre-fix source too (the counter does not exist there),
        # so a negative control can only ever fail on BEHAVIOUR.
        assert getattr(result, "stranded_error", 0) == 0, result
        assert result.candidates == 0, result
        assert _get_instance_row(engine, "trap-live-task").status == "running"

    @pytest.mark.asyncio
    async def test_non_terminal_message_not_reaped(self, stranded_harness):
        """NEGATIVE (c): running with a non-terminal message row -> not reaped."""
        engine = stranded_harness.engine
        aged = datetime.now(timezone.utc) - EVIDENCE_AGE
        _insert_instance(
            engine, "trap-ready-msg", status=InstanceStatus.RUNNING.value,
            agent_id="sonic-leader",
            last_activity_at=now_utc_naive() - timedelta(hours=30),
        )
        _insert_task(
            engine, instance_id="trap-ready-msg", status="failed",
            completed_at=aged, work_id="work-failed",
        )
        # non-terminal message row
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO message_queue
                        (message_id, instance_id, content, type, source,
                         status, priority, retry_count, max_retries,
                         enqueued_at, completed_at, metadata)
                    VALUES
                        ('msg-ready', 'trap-ready-msg', 'x', 'agent', 'api',
                         'ready', 1, 0, 3, :enq, NULL, '{}')
                    """
                ),
                {"enq": datetime.now(timezone.utc).isoformat()},
            )
        sweep = _make_sweep(stranded_harness)
        result = await sweep.sweep_once()
        assert result.healed == 0, result
        # The death-proof disposition counter must not move for any
        # negative control. ``getattr`` keeps this assertion valid on
        # the pre-fix source too (the counter does not exist there),
        # so a negative control can only ever fail on BEHAVIOUR.
        assert getattr(result, "stranded_error", 0) == 0, result
        assert result.candidates == 0, result
        assert _get_instance_row(engine, "trap-ready-msg").status == "running"

    @pytest.mark.asyncio
    async def test_young_failed_task_not_reaped(self, stranded_harness):
        """NEGATIVE (d): young failed task inside age bound -> not reaped."""
        engine = stranded_harness.engine
        now = datetime.now(timezone.utc)
        _insert_instance(
            engine, "young-failed", status=InstanceStatus.RUNNING.value,
            agent_id="sonic-leader",
            last_activity_at=now_utc_naive() - timedelta(hours=1),
        )
        _insert_task(
            engine, instance_id="young-failed", status="failed",
            completed_at=now, work_id="work-failed-young",
        )
        sweep = _make_sweep(stranded_harness)
        with _patch_drive_seams():
            result = await sweep.sweep_once()
        assert result.healed == 0, result
        # The death-proof disposition counter must not move for any
        # negative control. ``getattr`` keeps this assertion valid on
        # the pre-fix source too (the counter does not exist there),
        # so a negative control can only ever fail on BEHAVIOUR.
        assert getattr(result, "stranded_error", 0) == 0, result
        assert result.skipped_young >= 1, result
        assert _get_instance_row(engine, "young-failed").status == "running"
