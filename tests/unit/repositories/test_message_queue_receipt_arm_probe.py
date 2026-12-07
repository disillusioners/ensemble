"""Regression pin for the boot-wipe MQ receipt-arm probe defect.

The helper ``_receipt_preserve_arms_sql`` probed for the
``job_queue_items`` / ``event`` tables via ``exec_driver_sql`` with a
``:tname`` named bind. Under psycopg3 that bind is NOT substituted, so
the probe raised and the helper returned ``("", "")`` — silently dropping
BOTH receipt arms and making the MQ wipe weaker than the task wipe.

This file carries:
  1. A hermetic mock reproducing the live PostgreSQL/psycopg3 binding
     failure (RED on unfixed code, GREEN on fixed).
  2. A behavioural end-to-end pin on SQLite proving the invariant:
     a PENDING task with a surviving ``message_received`` Event keeps
     BOTH its task row and its message row across the boot wipe, while a
     terminal/no-receipt task is still wiped.
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401
import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401

from daemon.constants import TERMINAL_INSTANCE_STATUSES
from daemon.repositories.event.models import Event, EventKind
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.message_queue.models import MessageQueue, MessageStatus
from daemon.repositories.message_queue.repository import (
    SQLModelMessageQueueRepository,
    _receipt_preserve_arms_sql,
)
from daemon.repositories.task.models import Task, TaskStatus, TaskType


# ---------------------------------------------------------------------------
# 1. Hermetic PostgreSQL/psycopg3 binding-failure reproduction
# ---------------------------------------------------------------------------


class _PsycopgSyntaxError(Exception):
    """Stand-in for psycopg.errors.SyntaxError (named-bind unsupported)."""


class _FakeResult:
    def first(self):
        return (1,)


class _FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        # SQLAlchemy-compiled path: dialect handles the named bind.
        return _FakeResult()

    def exec_driver_sql(self, sql, params=None):
        # psycopg3 does NOT understand ``:name`` named placeholders.
        raise _PsycopgSyntaxError("syntax error at or near \":\"")


class _FakeEngine:
    class dialect:
        name = "postgresql"

    def connect(self):
        return _FakeConn()


def test_receipt_arm_probe_does_not_degrade_on_postgres():
    """The probe must not drop both arms when the binding form is wrong
    for psycopg3. On unfixed code exec_driver_sql raises and the helper
    returns (\"\", \"\") (degraded). On fixed code the SQLAlchemy
    text() path succeeds and both arms survive."""
    arms = _receipt_preserve_arms_sql(_FakeEngine())
    assert arms != ("", ""), (
        "probe degraded to the legacy running/paused predicate "
        "(both receipt arms dropped) — the psycopg binding defect is back"
    )
    fp1_arm, event_arm = arms
    assert "job_queue_items" in fp1_arm, f"FP1 arm missing: {fp1_arm!r}"
    assert "message_received" in event_arm, f"event arm missing: {event_arm!r}"


# ---------------------------------------------------------------------------
# 2. Behavioural end-to-end invariant on SQLite
# ---------------------------------------------------------------------------


@pytest.fixture
def sqlite_engine() -> Engine:
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _cr):
        c = dbapi_conn.cursor()
        c.execute("PRAGMA foreign_keys=ON")
        c.close()

    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


def _seed_pending_with_receipt(engine: Engine, msg: str, task: str, instance: str):
    now = datetime.now(timezone.utc)
    with Session(engine) as s:
        inst = Instance(instance_id=instance, agent_id="ari", agent_dir="/agents/ari", status=InstanceStatus.RUNNING.value)
        s.add(inst)
        t = Task(
            work_id=f"work-{task}",
            task_type=TaskType.PROCESS_MESSAGE.value,
            instance_id=instance,
            message_id=msg,
            status=TaskStatus.PENDING.value,
            created_at=now,
        )
        s.add(t)
        m = MessageQueue(
            message_id=msg,
            instance_id=instance,
            content="x",
            source="test",
            status=MessageStatus.READY.value,
            enqueued_at=now,
            last_activity_at=now,
        )
        s.add(m)
        ev = Event(
            instance_id=instance,
            message_id=msg,
            kind=EventKind.MESSAGE_RECEIVED.value,
        )
        s.add(ev)
        s.commit()


def _seed_terminal_no_receipt(engine: Engine, msg: str, task: str, instance: str):
    now = datetime.now(timezone.utc)
    with Session(engine) as s:
        inst = Instance(instance_id=instance, agent_id="ari", agent_dir="/agents/ari", status=InstanceStatus.RUNNING.value)
        s.add(inst)
        t = Task(
            work_id=f"work-{task}",
            task_type=TaskType.PROCESS_MESSAGE.value,
            instance_id=instance,
            message_id=msg,
            status=TaskStatus.COMPLETED.value,
            created_at=now,
        )
        s.add(t)
        m = MessageQueue(
            message_id=msg,
            instance_id=instance,
            content="x",
            source="test",
            status=MessageStatus.READY.value,
            enqueued_at=now,
            last_activity_at=now,
        )
        s.add(m)
        s.commit()


def _surviving_messages(engine: Engine) -> set[str]:
    with Session(engine) as s:
        rows = s.exec(text("SELECT message_id FROM message_queue")).all()
    return {r[0] for r in rows}


def _surviving_tasks(engine: Engine) -> set[str]:
    with Session(engine) as s:
        rows = s.exec(text("SELECT id FROM task")).all()
    return {r[0] for r in rows}


def test_pending_with_receipt_survives_boot_wipe(sqlite_engine: Engine):
    """PENDING task with a surviving message_received Event keeps BOTH
    its task row and its message row; terminal/no-receipt is wiped."""
    _seed_pending_with_receipt(sqlite_engine, "msg-keep", "task-keep", "inst-keep")
    _seed_terminal_no_receipt(sqlite_engine, "msg-drop", "task-drop", "inst-drop")

    repo = SQLModelMessageQueueRepository(engine=sqlite_engine)
    # Boot path: MQ wipe runs while task table is still intact.
    repo.clear_all(preserve_in_flight=True)
    # Then task wipe.
    from daemon.repositories.task.repository import TaskRepository

    task_repo = TaskRepository(engine=sqlite_engine)
    task_repo.clear_all(preserve_in_flight=True)

    assert "msg-keep" in _surviving_messages(sqlite_engine), "pending+receipt message was wiped"
    assert "msg-drop" not in _surviving_messages(sqlite_engine), "terminal message survived"
    # Exactly one task survives (the pending+receipt one); the terminal one is wiped.
    assert len(_surviving_tasks(sqlite_engine)) == 1, (
        f"expected exactly 1 surviving task, got {len(_surviving_tasks(sqlite_engine))}"
    )
