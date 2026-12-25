"""D8 — the SCHEDULE-FIRE NOTICE must not be delivered to a BUSY creator.

``schedule_fire_notify`` is a system-originated notice
(``source="system:schedule_fire_notify"``).  Delivering it into a BUSY
creator (``running`` or ``waiting_children``) durable-enqueues and mints
a PENDING ``task`` row that can never dispatch — the D8 circular wait.
The notice is therefore SKIPPED (deferred, never dropped): the skip is
recorded on the module's own metrics/dropped channel with a NAMED
reason, the notice is NOT counted as sent, and NO Task row is minted.

The FAIL-OPEN leg is pinned here too: the busy guard's own status read
is fail-open — a read that raises leaves the creator NOT busy, so the
notice is DELIVERED (an operator-safety signal is never silenced by a
transient DB error).

The ``task`` census is a REAL one: the manager stand-in writes the same
rows the real ``InstanceMessagingService.enqueue_message_job`` writes (a
``message_queue`` row + a PENDING ``task`` row), so "no Task row was
minted" is measured, not asserted on a mock call count.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services import schedule_fire_notify as sfn
from daemon.services import schedule_fire_notify_metrics as m


@pytest.fixture(autouse=True)
def _reset_counters():
    m.reset_sent_total()
    m.reset_dropped_total()
    yield
    m.reset_sent_total()
    m.reset_dropped_total()


@pytest.fixture()
def engine():
    """One fresh in-memory SQLite engine (the durable-enqueue rows)."""
    from sqlalchemy.pool import StaticPool
    from sqlmodel import SQLModel, create_engine

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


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


class _FakeInstanceRepo:
    """The instance repository stand-in (status reads only).

    ``raise_on_call`` makes ONE read raise — the fail-open leg needs the
    busy guard's read (the FIRST status read of the worker) to fail
    while the DEC-1 fence's own read still works.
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


async def _drain() -> None:
    """Wait for the off-path worker task to finish."""
    for _ in range(300):
        pending = [t for t in sfn._TASKS if not t.done()]
        if not pending:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the schedule-fire worker did not finish")


async def _notify(manager, *, creator="creator", recipient="recipient") -> None:
    """Fire ONE schedule notice at ``creator``."""
    await sfn.notify_schedule_fire(
        manager,
        schedule_config={"creator_instance_id": creator},
        metadata={"scheduler": {"trigger_time": "2026-01-01T00:00:00"}},
        recipient_instance_id=recipient,
        label="lbl",
        target_agent="ari",
        instance_mode="new_instance",
        recurrence="once",
        job_id="job-1",
        message_id="msg-1",
        target_instance_id=recipient,
    )
    await _drain()


@pytest.mark.asyncio
async def test_a_running_creator_mints_no_task_row(engine):
    """D8: a RUNNING creator is BUSY — the notice is skipped, so NO
    durable enqueue runs and NO PENDING Task row is minted."""
    repo = _FakeInstanceRepo({"creator": "running"})
    manager = _RecordingManager(engine, repo)

    before = _task_counts(engine)
    await _notify(manager)
    after = _task_counts(engine)

    assert after[0] == before[0], "a busy creator must not mint a Task row"
    assert after[1] == before[1], "the pending Task count must be unchanged"
    assert manager.enqueued == []
    assert m.get_sent_total() == 0
    assert m.get_dropped_total() == 1


@pytest.mark.asyncio
async def test_a_waiting_children_creator_mints_no_task_row(engine):
    """D8: a WAITING_CHILDREN creator is BUSY too — same skipped shape."""
    repo = _FakeInstanceRepo({"creator": "waiting_children"})
    manager = _RecordingManager(engine, repo)

    before = _task_counts(engine)
    await _notify(manager)
    after = _task_counts(engine)

    assert after[0] == before[0]
    assert after[1] == before[1]
    assert manager.enqueued == []
    assert m.get_sent_total() == 0
    assert m.get_dropped_total() == 1


@pytest.mark.asyncio
async def test_an_idle_creator_receives_the_notice(engine):
    """The guard is NARROW: an IDLE creator is notified exactly as
    before (one durable enqueue, one PENDING Task row)."""
    repo = _FakeInstanceRepo({"creator": "idle"})
    manager = _RecordingManager(engine, repo)

    before = _task_counts(engine)
    await _notify(manager)
    after = _task_counts(engine)

    assert after[0] == before[0] + 1, "an idle creator gets exactly one Task row"
    assert after[1] == before[1] + 1
    assert len(manager.enqueued) == 1
    assert manager.enqueued[0]["source"] == "system:schedule_fire_notify"
    assert m.get_sent_total() == 1
    assert m.get_dropped_total() == 0


@pytest.mark.asyncio
async def test_the_skip_is_recorded_with_a_named_reason(engine):
    """The skip rides the module's own metrics channel with a NAMED
    reason that identifies the busy case (and it is NOT counted as
    sent — a skipped notice does not consume the sent ledger)."""
    seen: list[dict] = []

    def _sink(event: dict) -> None:
        seen.append(dict(event))

    repo = _FakeInstanceRepo({"creator": "running"})
    manager = _RecordingManager(engine, repo)

    m.attach_sink(_sink)
    try:
        await _notify(manager)
    finally:
        m.attach_sink(None)

    busy_reasons = [
        e["reason"]
        for e in seen
        if e["metric"] == m.SCHEDULE_FIRE_NOTIFY_DROPPED_TOTAL
        and (e["reason"] or "").startswith("creator_busy:")
    ]
    assert busy_reasons, "the busy skip must record a creator_busy:* reason"
    assert busy_reasons[0] == "creator_busy:running"
    assert m.get_sent_total() == 0


@pytest.mark.asyncio
async def test_fail_open_a_raising_status_read_still_delivers(engine):
    """FAIL-OPEN: the busy guard's status read raises -> the creator is
    NOT busy -> the notice is DELIVERED (the DEC-1 fence's own read,
    which is the second read, still resolves the creator)."""
    repo = _FakeInstanceRepo({"creator": "running"}, raise_on_call=1)
    manager = _RecordingManager(engine, repo)

    before = _task_counts(engine)
    await _notify(manager)
    after = _task_counts(engine)

    assert after[0] == before[0] + 1, "the notice must still be delivered"
    assert len(manager.enqueued) == 1
    assert m.get_sent_total() == 1
    assert repo.reads == ["creator", "creator"]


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
                instance_id="creator",
                agent_id="test-agent",
                agent_dir="/tmp/test-agent",
                agent_name="test",
                status="running",
                last_activity_at=now,
                created_at=now.isoformat(),
                updated_at=now.isoformat(),
            )
        )
    manager = _RecordingManager(engine, SQLModelInstanceRepository(engine=engine))

    before = _task_counts(engine)
    await _notify(manager)
    after = _task_counts(engine)

    assert after[0] == before[0], "the real repository's RUNNING row is BUSY"
    assert manager.enqueued == []
    assert m.get_sent_total() == 0
    assert m.get_dropped_total() == 1
