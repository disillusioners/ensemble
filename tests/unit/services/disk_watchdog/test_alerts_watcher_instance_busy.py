"""D8 — the disk-watchdog WATCHER FAN-OUT must not notify a BUSY instance.

A system-originated notice into a BUSY target (``running`` or
``waiting_children``) durable-enqueues and mints a PENDING ``task`` row
that can never dispatch — the D8 circular wait.  The fan-out therefore
DEFERS the notice instead of delivering it:

* the per-watcher receipt carries ``skipped_reason="instance-busy"``;
* the watcher is NOT counted as notified (``watchers_notified`` stays 0
  and ``watchers_skipped`` counts it);
* NO ``task`` row is minted (the durable enqueue never runs);
* the fan-out is re-derived from the active-watcher census on the next
  watchdog tick, so the notice lands once the instance is idle (the
  DEFER-never-DROP leg is pinned below by flipping the status to idle
  and emitting again).

The FAIL-OPEN leg is pinned here too: a status read that raises must
still DELIVER the notice — an operator-safety signal is never silenced
by a transient DB error.

The ``task`` census is a REAL one: the manager stand-in writes the same
rows the real ``InstanceMessagingService.enqueue_message_job`` writes (a
``message_queue`` row + a PENDING ``task`` row), so "no Task row was
minted" is measured, not asserted on a mock call count.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.models.disk_watchdog import DiskWatchdogWatcher
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.disk_watchdog.alerts import Alerter


def _task_counts(engine) -> tuple[int, int]:
    """``(task_count, pending_task_count)`` — the durable-enqueue census."""
    with Session(engine) as session:
        total = len(list(session.exec(select(Task))))
        pending = len(
            list(
                session.exec(
                    select(Task).where(Task.status == TaskStatus.PENDING.value)
                )
            )
        )
    return total, pending


def _watch(engine, instance_id: str) -> None:
    """Subscribe ONE watcher (the alert fan-out roster)."""
    with Session(engine) as session:
        session.add(
            DiskWatchdogWatcher(
                instance_id=instance_id,
                active=True,
                created_at="2026-12-25T12:00:00",
                updated_at="2026-12-25T12:00:00",
            )
        )
        session.commit()


class _FakeInstanceRepo:
    """The instance repository stand-in (status reads only).

    ``raise_on_call`` makes ONE read raise — the fail-open leg needs the
    busy guard's read to fail while the rest of the path still works.
    """

    def __init__(
        self,
        statuses: dict[str, str] | None = None,
        *,
        raise_on_call: int | None = None,
    ) -> None:
        self._statuses = dict(statuses or {})
        self._raise_on_call = raise_on_call
        self.reads: list[str] = []

    def get(self, instance_id: str):
        self.reads.append(instance_id)
        if self._raise_on_call == len(self.reads):
            raise RuntimeError("instance repo is down")
        status = self._statuses.get(instance_id)
        if status is None:
            return None
        return SimpleNamespace(status=status)


class _RecordingManager:
    """The manager stand-in: the durable enqueue's ROW EFFECT + the repo."""

    def __init__(self, engine, repo: _FakeInstanceRepo) -> None:
        self._engine = engine
        self._instance_repository = repo
        self.enqueued: list[dict] = []

    async def enqueue_message_job(self, **kwargs):
        """The durable enqueue — it writes the MessageQueue + PENDING Task
        rows the real service writes, so the task census is real."""
        self.enqueued.append(kwargs)
        instance_id = str(kwargs.get("instance_id") or "")
        message = str(kwargs.get("message") or "")
        source = kwargs.get("source")
        with Session(self._engine) as session:
            msg = MessageQueue(
                instance_id=instance_id, content=message, source=source
            )
            session.add(msg)
            session.commit()
            session.refresh(msg)
            session.add(
                Task(
                    instance_id=instance_id,
                    message_id=msg.message_id,
                    status=TaskStatus.PENDING.value,
                )
            )
            session.commit()
        return {"status": "queued"}


def _alerter(engine, manager) -> Alerter:
    """The alerter under test (no room, no anomaly ledger — the watcher
    leg is the one under test)."""
    return Alerter(
        engine,
        manager=manager,
        room_message_provider=lambda: None,
        anomaly_reporter_provider=lambda: None,
    )


async def _emit(alerter: Alerter):
    return await alerter.emit(
        severity="critical",
        state="firing",
        text="disk pressure",
        used_ratio=0.97,
        avail_bytes=42,
    )


@pytest.mark.asyncio
async def test_a_running_watcher_mints_no_task_row(engine):
    """D8: a RUNNING watcher is BUSY — the notice is deferred, so NO
    durable enqueue runs and NO PENDING Task row is minted."""
    repo = _FakeInstanceRepo({"watcher-1": "running"})
    manager = _RecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    before = _task_counts(engine)
    outcome = await _emit(alerter)
    after = _task_counts(engine)

    assert after[0] == before[0], "a busy watcher must not mint a Task row"
    assert after[1] == before[1], "the pending Task count must be unchanged"
    assert manager.enqueued == []
    assert outcome.watchers_notified == 0
    assert outcome.watchers_skipped == 1
    receipt = outcome.watcher_receipts[0]
    assert receipt.instance_id == "watcher-1"
    assert receipt.delivered is False
    assert receipt.skipped_reason == "instance-busy"


@pytest.mark.asyncio
async def test_a_waiting_children_watcher_mints_no_task_row(engine):
    """D8: a WAITING_CHILDREN watcher is BUSY too — same deferred shape."""
    repo = _FakeInstanceRepo({"watcher-1": "waiting_children"})
    manager = _RecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    before = _task_counts(engine)
    outcome = await _emit(alerter)
    after = _task_counts(engine)

    assert after[0] == before[0]
    assert after[1] == before[1]
    assert manager.enqueued == []
    assert outcome.watchers_notified == 0
    assert outcome.watchers_skipped == 1
    assert outcome.watcher_receipts[0].skipped_reason == "instance-busy"


@pytest.mark.asyncio
async def test_an_idle_watcher_receives_the_notice(engine):
    """The guard is NARROW: an IDLE target is notified exactly as before
    (one durable enqueue, one PENDING Task row)."""
    repo = _FakeInstanceRepo({"watcher-1": "idle"})
    manager = _RecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    before = _task_counts(engine)
    outcome = await _emit(alerter)
    after = _task_counts(engine)

    assert after[0] == before[0] + 1, "an idle watcher gets exactly one Task row"
    assert after[1] == before[1] + 1
    assert len(manager.enqueued) == 1
    assert manager.enqueued[0]["source"] == "disk_watchdog"
    assert outcome.watchers_notified == 1
    assert outcome.watchers_skipped == 0
    receipt = outcome.watcher_receipts[0]
    assert receipt.delivered is True
    assert receipt.skipped_reason == ""


@pytest.mark.asyncio
async def test_a_skipped_notice_is_deferred_not_dropped(engine):
    """DEFER, never DROP: the skip is not counted as notified, and the
    next emission (the re-derived watcher census) delivers the notice
    once the instance is idle."""
    repo = _FakeInstanceRepo({"watcher-1": "running"})
    manager = _RecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    first = await _emit(alerter)
    assert first.watchers_notified == 0
    assert first.watchers_skipped == 1
    assert manager.enqueued == []

    # The instance falls idle — the next watchdog tick re-derives the
    # fan-out from the active-watcher census and the notice lands.
    repo._statuses["watcher-1"] = "idle"
    before = _task_counts(engine)
    second = await _emit(alerter)
    after = _task_counts(engine)

    assert second.watchers_notified == 1
    assert second.watchers_skipped == 0
    assert len(manager.enqueued) == 1
    assert after[0] == before[0] + 1


@pytest.mark.asyncio
async def test_fail_open_a_raising_status_read_still_delivers(engine):
    """FAIL-OPEN: a status read that raises is NOT "busy" — the notice is
    DELIVERED (an operator-safety signal is never silenced)."""
    repo = _FakeInstanceRepo({}, raise_on_call=1)
    manager = _RecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    before = _task_counts(engine)
    outcome = await _emit(alerter)
    after = _task_counts(engine)

    assert after[0] == before[0] + 1, "the notice must still be delivered"
    assert len(manager.enqueued) == 1
    assert outcome.watchers_notified == 1
    assert outcome.watchers_skipped == 0
    assert repo.reads == ["watcher-1"]


@pytest.mark.asyncio
async def test_the_alert_row_is_still_persisted_when_a_watcher_is_skipped(engine):
    """The alert path FAILS OPEN: the row is written even when the
    watcher leg deferred its notice."""
    from daemon.models.disk_watchdog import DiskWatchdogAlert

    repo = _FakeInstanceRepo({"watcher-1": "running"})
    manager = _RecordingManager(engine, repo)
    _watch(engine, "watcher-1")
    alerter = _alerter(engine, manager)

    outcome = await _emit(alerter)

    assert outcome.alert_row_id is not None
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, outcome.alert_row_id)
        assert row is not None


@pytest.mark.asyncio
async def test_the_guard_reads_the_real_instance_repository(engine):
    """The guard uses the HOUSE read (``manager._instance_repository.get``
    → ``row.status``) — this leg runs it against the REAL repository
    and a REAL instance row, so the read shape is proven end to end."""
    from datetime import datetime, timezone

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.instance.repository import SQLModelInstanceRepository

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as conn:
        conn.execute(
            Instance.__table__.insert().values(
                instance_id="watcher-1",
                agent_id="test-agent",
                agent_dir="/tmp/test-agent",
                agent_name="test",
                status="running",
                last_activity_at=now,
                created_at=now.isoformat(),
                updated_at=now.isoformat(),
            )
        )
    _watch(engine, "watcher-1")
    manager = _RecordingManager(engine, SQLModelInstanceRepository(engine=engine))
    alerter = _alerter(engine, manager)

    before = _task_counts(engine)
    outcome = await _emit(alerter)
    after = _task_counts(engine)

    assert after[0] == before[0], "the real repository's RUNNING row is BUSY"
    assert manager.enqueued == []
    assert outcome.watchers_notified == 0
    assert outcome.watchers_skipped == 1
    assert outcome.watcher_receipts[0].skipped_reason == "instance-busy"
