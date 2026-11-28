"""Positive control pin for scheduled-fire supervisor receipt truth.

Case (1): A real fire whose instance STAYS ``running`` for the whole
supervision window ends with a truthful receipt: ``status='executed'``,
``completed_at`` == the turn's end (written by the normal turn-end
callback path), and while the instance is running the supervisor performs
NO terminalization and NO re-drive (and does not touch the row after it
closes).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.repositories.source import repository as source_repo_mod
from daemon.repositories.source.models import ExecutionStatus, ScheduleExecution
from daemon.repositories.source.repository import SQLModelSourceRepository
from daemon.services import scheduled_fire_supervisor as sup
from daemon.services.execution_receipt import make_execution_receipt_callback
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


class TestReceiptTruthPositiveControl:
    """Hermetic real-substrate positive control (instance running -> executed)."""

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
    async def test_running_instance_closes_truthfully_via_callback_with_completed_at(
        self, src_engine, repo, monkeypatch,
    ):
        assert callable(_verdict_from_evidence)
        t0 = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
        triggered_at = (t0 - timedelta(minutes=63)).isoformat()
        turn_end = t0 + timedelta(seconds=42)
        clock = [t0]

        monkeypatch.setattr(sup, "datetime", _frozen_datetime_cls(clock))

        S = _SubstrateBase
        S._seed_execution(
            repo,
            "exec-pos-1",
            status=ExecutionStatus.DISPATCHED.value,
            instance_id="inst-pos-1",
            job_item_id="job-pos-1",
            triggered_at=triggered_at,
            schedule_id="sched-pos-1",
        )
        S._seed_job(
            src_engine,
            "job-pos-1",
            "exec-pos-1",
            admission="active",
            terminal_reason=None,
            created_at=triggered_at,
            instance_id="inst-pos-1",
        )

        rec = S._Recording(repo)
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        supervisor = S._supervisor(
            rec,
            cb,
            instance_repo=FakeInstanceRepo({"inst-pos-1": "running"}),
            task_repo=FakeTaskRepo(),
        )

        # (1) While instance stays running past the 180s window: no terminalization,
        #     no re-drive, row stays open 'dispatched'.
        out1 = await supervisor.sweep_once()
        assert out1.skipped_delivery_in_flight == 1, out1
        assert out1.terminal_dead_lineage == 0, out1
        assert out1.terminal_cap == 0, out1
        assert out1.redriven == 0 and out1.recovered == 0, out1
        assert rec.terminalized == [], rec.terminalized
        assert rec.claimed == [], rec.claimed
        assert calls == [], calls

        row1 = repo.get_latest_execution("sched-pos-1")
        assert row1 is not None
        assert row1.status == ExecutionStatus.DISPATCHED.value
        assert row1.completed_at is None

        # (2) Normal turn-end callback closes the receipt with completed_at == turn_end.
        cb_clock = [turn_end]
        monkeypatch.setattr(
            source_repo_mod, "datetime", _frozen_datetime_cls(cb_clock),
        )
        turn_end_cb = make_execution_receipt_callback(rec)
        cb_out = await turn_end_cb("job-pos-1", "completed")
        assert cb_out["closed"] is True, cb_out

        row2 = repo.get_latest_execution("sched-pos-1")
        assert row2 is not None
        assert row2.status == ExecutionStatus.EXECUTED.value
        assert row2.outcome == "completed"
        assert row2.completed_at is not None
        assert row2.completed_at == turn_end.isoformat()
        assert row2.completed_at != triggered_at
        assert row2.redrive_count == 0 and row2.redrive_attempts == 0
        assert row2.supervisor_terminalized_at is None

        # (3) Second supervisor tick after turn end: executed row is closed,
        #     still no terminalization and no re-drive.
        clock[0] = t0 + timedelta(seconds=305)
        out2 = await supervisor.sweep_once()
        assert out2.candidates == 0, out2
        assert out2.terminal_dead_lineage == 0, out2
        assert out2.terminal_cap == 0, out2
        assert out2.redriven == 0 and out2.recovered == 0, out2
        assert rec.terminalized == [], rec.terminalized
        assert rec.claimed == [], rec.claimed
        assert calls == [], calls

        with Session(src_engine) as session:
            fresh = session.get(ScheduleExecution, "exec-pos-1")
        assert fresh is not None
        assert fresh.status == ExecutionStatus.EXECUTED.value
        assert fresh.completed_at == turn_end.isoformat()
