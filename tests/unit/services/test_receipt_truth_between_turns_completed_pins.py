"""Sharpened negative pins for scheduled-fire supervisor receipt truth.

Case (2): A long fire whose instance reads ``completed`` BETWEEN TURNS
while the ``schedule_executions`` row is STILL OPEN (``dispatched``, no
receipt yet), judged inside the 180 s deadline + cap path across
multiple 300 s ticks.

Both between-turns non-active JobItem shapes are pinned on the real
SQLite repository:
  1. JobItem ``done`` (``LANDED``) -> healed to ``executed`` (not
     ``failed-to-dispatch``), never re-claimed across 3 more 300 s ticks.
  2. JobItem ``absent`` with completed ``MessageQueue`` (``BEGAN``) ->
     ``skipped_delivery_began == 1``, row stays ``dispatched`` (not
     ``failed-to-dispatch``), never re-claimed across 3 more 300 s ticks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.repositories.source.models import ExecutionStatus, ScheduleExecution
from daemon.repositories.source.repository import SQLModelSourceRepository
from daemon.services import scheduled_fire_supervisor as sup
from tests.unit.services._supervisor_v5_fakes import _verdict_from_evidence
from tests.unit.services.test_supervisor_riders_b4_pins import (
    FakeInstanceRepo,
    FakeTaskRepo,
    TestReceiptTruthRealSubstrate as _SubstrateBase,
)


def _frozen_datetime_cls(clock_box: list[datetime]):
    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            current = clock_box[0]
            if tz is None:
                return current.replace(tzinfo=None)
            return current.astimezone(tz)

    return _FrozenDatetime


@pytest.fixture(autouse=True)
def _kill_switch_on(monkeypatch):
    monkeypatch.setenv(sup.KILL_SWITCH_ENV, "1")
    yield
    monkeypatch.delenv(sup.KILL_SWITCH_ENV, raising=False)


class TestBetweenTurnsCompletedRealSubstrate:
    """Sharpened negative pins: open dispatched + completed instance between turns."""

    @pytest.fixture
    def src_engine(self):
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(eng)
        yield eng
        eng.dispose()

    @pytest.fixture
    def repo(self, src_engine):
        return SQLModelSourceRepository(src_engine)

    @pytest.mark.asyncio
    async def test_between_turns_completed_instance_done_jobitem_heals_and_never_redrives(
        self, src_engine, repo, monkeypatch,
    ):
        assert callable(_verdict_from_evidence)
        t0 = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
        triggered_at = (t0 - timedelta(minutes=63)).isoformat()
        clock = [t0]

        monkeypatch.setattr(sup, "datetime", _frozen_datetime_cls(clock))
        monkeypatch.setenv(sup.DEADLINE_ENV, "180")
        monkeypatch.setenv(sup.MAX_REDRIVES_ENV, "2")

        S = _SubstrateBase
        S._seed_execution(
            repo,
            "exec-bt-done",
            status=ExecutionStatus.DISPATCHED.value,
            instance_id="inst-bt-1",
            job_item_id="job-bt-done",
            triggered_at=triggered_at,
            schedule_id="sched-bt-done",
        )
        S._seed_job(
            src_engine,
            "job-bt-done",
            "exec-bt-done",
            admission="done",
            terminal_reason="completed",
            created_at=triggered_at,
            instance_id="inst-bt-1",
        )
        with src_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE job_queue_items SET terminal_reason = 'completed' "
                    "WHERE job_id = 'job-bt-done'"
                )
            )

        rec = S._Recording(repo)
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        supervisor = S._supervisor(
            rec,
            cb,
            instance_repo=FakeInstanceRepo({"inst-bt-1": "completed"}),
            task_repo=FakeTaskRepo(),
        )

        out1 = await supervisor.sweep_once()
        assert out1.healed_receipt == 1, out1
        assert out1.terminal_dead_lineage == 0, out1
        assert out1.terminal_cap == 0, out1
        assert out1.redriven == 0 and out1.recovered == 0, out1
        assert rec.terminalized == [], rec.terminalized
        assert rec.claimed == [], rec.claimed
        assert calls == [], calls

        row1 = repo.get_latest_execution("sched-bt-done")
        assert row1 is not None
        assert row1.status != ExecutionStatus.FAILED_TO_DISPATCH.value
        assert row1.status == ExecutionStatus.EXECUTED.value
        assert row1.outcome == "completed"
        assert row1.redrive_attempts == 0 and row1.redrive_count == 0
        assert row1.supervisor_terminalized_at is None

        # Advance clock past 300s per tick and past 180s deadline + cap=2: 3 more ticks.
        for step in (1, 2, 3):
            clock[0] = t0 + timedelta(seconds=305 * step)
            out_k = await supervisor.sweep_once()
            assert out_k.candidates == 0, out_k
            assert out_k.terminal_dead_lineage == 0, out_k
            assert out_k.terminal_cap == 0, out_k
            assert out_k.redriven == 0 and out_k.recovered == 0, out_k

        assert calls == [], calls
        assert rec.claimed == [], rec.claimed
        assert rec.terminalized == [], rec.terminalized

        with Session(src_engine) as session:
            fresh = session.get(ScheduleExecution, "exec-bt-done")
        assert fresh is not None
        assert fresh.status != ExecutionStatus.FAILED_TO_DISPATCH.value
        assert fresh.status == ExecutionStatus.EXECUTED.value
        assert fresh.redrive_attempts == 0 and fresh.redrive_count == 0
        assert fresh.supervisor_terminalized_at is None

    @pytest.mark.asyncio
    async def test_between_turns_completed_instance_absent_jobitem_began_stays_dispatched_across_ticks(
        self, src_engine, repo, monkeypatch,
    ):
        assert callable(_verdict_from_evidence)
        t0 = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
        triggered_at = (t0 - timedelta(minutes=63)).isoformat()
        enqueued_at = (t0 - timedelta(minutes=63)).replace(tzinfo=None)
        clock = [t0]

        monkeypatch.setattr(sup, "datetime", _frozen_datetime_cls(clock))
        monkeypatch.setenv(sup.DEADLINE_ENV, "180")
        monkeypatch.setenv(sup.MAX_REDRIVES_ENV, "2")

        S = _SubstrateBase
        S._seed_execution(
            repo,
            "exec-bt-abs",
            status=ExecutionStatus.DISPATCHED.value,
            instance_id="inst-bt-2",
            triggered_at=triggered_at,
            schedule_id="sched-bt-abs",
        )
        S._seed_message(
            src_engine,
            "msg-bt-abs",
            "exec-bt-abs",
            status="completed",
            enqueued_at=enqueued_at,
        )

        rec = S._Recording(repo)
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        supervisor = S._supervisor(
            rec,
            cb,
            instance_repo=FakeInstanceRepo({"inst-bt-2": "completed"}),
            task_repo=FakeTaskRepo(),
        )

        out1 = await supervisor.sweep_once()
        assert out1.skipped_delivery_began == 1, out1
        assert out1.terminal_dead_lineage == 0, out1
        assert out1.terminal_cap == 0, out1
        assert out1.redriven == 0 and out1.recovered == 0, out1
        assert rec.terminalized == [], rec.terminalized
        assert rec.claimed == [], rec.claimed
        assert calls == [], calls

        row1 = repo.get_latest_execution("sched-bt-abs")
        assert row1 is not None
        assert row1.status != ExecutionStatus.FAILED_TO_DISPATCH.value
        assert row1.status == ExecutionStatus.DISPATCHED.value
        assert row1.redrive_attempts == 0 and row1.redrive_count == 0
        assert row1.supervisor_terminalized_at is None

        # Advance clock past 300s per tick and past 180s deadline + cap=2: 3 more ticks.
        for step in (1, 2, 3):
            clock[0] = t0 + timedelta(seconds=305 * step)
            out_k = await supervisor.sweep_once()
            assert out_k.candidates == 1, out_k
            assert out_k.skipped_delivery_began == 1, out_k
            assert out_k.terminal_dead_lineage == 0, out_k
            assert out_k.terminal_cap == 0, out_k
            assert out_k.redriven == 0 and out_k.recovered == 0, out_k

        assert calls == [], calls
        assert rec.claimed == [], rec.claimed
        assert rec.terminalized == [], rec.terminalized

        with Session(src_engine) as session:
            fresh = session.get(ScheduleExecution, "exec-bt-abs")
        assert fresh is not None
        assert fresh.status != ExecutionStatus.FAILED_TO_DISPATCH.value
        assert fresh.status == ExecutionStatus.DISPATCHED.value
        assert fresh.redrive_attempts == 0 and fresh.redrive_count == 0
        assert fresh.supervisor_terminalized_at is None
