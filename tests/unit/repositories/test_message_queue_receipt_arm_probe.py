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
  3. W1 pins (fix/boot-wipe-test-hardening): the FAIL-CLOSED branch —
     a probe ERROR must retain BOTH arms (the legacy ``return ("", "")``
     degrade silently collapsed the MQ keep-set below the task keep-set
     and deleted committed enqueues whose receipt had survived), proven
     both at the SQL-shape level and at the row level through the REAL
     boot-path pair (capture_doomed_ids_and_audit -> delete_doomed_ids).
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


def test_pending_with_receipt_survives_sync_clear_all_wipe(sqlite_engine: Engine):
    """PENDING task with a surviving message_received Event keeps BOTH
    its task row and its message row; terminal/no-receipt is wiped.

    Drives the SYNC ``clear_all`` coordinator — the test-only path with
    ZERO production callers (the same predicate shape as the boot pair,
    in a single Session). The boot path itself is pinned by
    ``test_boot_path_pair_capture_then_delete_preserves_pending_receipt``
    below.
    """
    _seed_pending_with_receipt(sqlite_engine, "msg-keep", "task-keep", "inst-keep")
    _seed_terminal_no_receipt(sqlite_engine, "msg-drop", "task-drop", "inst-drop")

    repo = SQLModelMessageQueueRepository(engine=sqlite_engine)
    # Sync coordinator: capture + DELETE in one Session (task table intact).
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


def test_boot_path_pair_capture_then_delete_preserves_pending_receipt(
    sqlite_engine: Engine,
):
    """W2 pin: the ACTUAL boot-path pair preserves the receipt-armed row.

    The production boot wipe is NOT ``clear_all`` (zero production
    callers) — it is the capture/DELETE split: ``capture_doomed_ids_and_audit``
    (manager-side CAPTURE_PHASE, pre-pool) then ``delete_doomed_ids``
    (the deferred DELETE_PHASE from ``daemon/api.py`` post-readyz, with
    the predicate RE-APPLIED per chunk). This drives that exact pair on
    SQLite and proves a PENDING message whose ``message_received`` Event
    survived is NOT captured as doomed (and therefore never deleted),
    while the terminal/no-receipt message is wiped exactly once.
    """
    _seed_pending_with_receipt(sqlite_engine, "msg-keep", "task-keep", "inst-keep")
    _seed_terminal_no_receipt(sqlite_engine, "msg-drop", "task-drop", "inst-drop")

    repo = SQLModelMessageQueueRepository(engine=sqlite_engine)

    # CAPTURE_PHASE (manager-side): stashes the doomed-id list.
    doomed = repo.capture_doomed_ids_and_audit(preserve_in_flight=True)
    assert set(doomed) == {"msg-drop"}, (
        f"CAPTURE_PHASE must doom only the terminal/no-receipt message; "
        f"doomed={sorted(doomed)}"
    )

    # DELETE_PHASE (api-side, deferred post-readyz): bounded chunked
    # DELETE with the preserve predicate re-applied per chunk.
    deleted = repo.delete_doomed_ids(doomed, preserve_in_flight=True)
    assert deleted == 1, f"DELETE_PHASE must remove exactly the doomed row, got {deleted}"

    surviving = _surviving_messages(sqlite_engine)
    assert "msg-keep" in surviving, (
        "pending+receipt message was deleted by the boot-path pair — "
        "the receipt arm does not hold across capture->delete"
    )
    assert "msg-drop" not in surviving, "terminal/no-receipt message survived the DELETE_PHASE"
    # The receipt-armed row's task backing is intact too.
    assert len(_surviving_tasks(sqlite_engine)) == 2


# ---------------------------------------------------------------------------
# 3. W1 pins — the FAIL-CLOSED branch (probe ERROR -> both arms retained)
# ---------------------------------------------------------------------------


class _ProbeRaisingConn:
    """Connection whose SQLAlchemy-compiled execute() RAISES.

    Simulates the LIVE psycopg3 failure mode at the table-existence
    probe: the driver cannot parse the ``:tname`` named bind and the
    probe errors out (SQLSTATE 42601) — the shape that, on the legacy
    ``return ("", "")`` degrade, silently dropped BOTH receipt arms and
    collapsed the message_queue preservation keep-set.
    """

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        raise _PsycopgSyntaxError("syntax error at or near \":\"")

    def exec_driver_sql(self, sql, params=None):
        raise _PsycopgSyntaxError("syntax error at or near \":\"")


class _ProbeRaisingEngine:
    class dialect:
        name = "postgresql"

    def connect(self):
        return _ProbeRaisingConn()


def test_receipt_arm_probe_fail_closed_on_probe_error():
    """W1: a probe ERROR is an UNKNOWN, not a verified absence — the
    helper must FAIL CLOSED and keep BOTH receipt arms.

    This pins the fallthrough itself: reverting it to the legacy
    ``return ("", "")`` (while keeping the ``text()`` probe) silently
    made the MQ keep-set weaker than the task keep-set — the live
    data-loss signature (2262 rows at 2026-12-07 06:54:30Z; the same
    collapse across 8 boot-wipes = 7644 rows).
    """
    arms = _receipt_preserve_arms_sql(_ProbeRaisingEngine())
    assert arms != ("", ""), (
        "probe ERROR degraded to the legacy running/paused predicate "
        "(both receipt arms dropped) — the fail-closed fallthrough is "
        "gone; the MQ keep-set is no longer a superset of the task "
        "keep-set"
    )
    fp1_arm, event_arm = arms
    assert "job_queue_items" in fp1_arm, f"FP1 arm missing: {fp1_arm!r}"
    assert "message_received" in event_arm, f"event arm missing: {event_arm!r}"


def test_probe_error_fail_closed_preserves_pending_receipt_across_boot_pair(
    sqlite_engine: Engine, monkeypatch
):
    """W1 row-level consequence, driven through the REAL boot-path pair.

    With the table probe ERRORING (the live psycopg3 failure mode), the
    PENDING message whose ``message_received`` Event survived must NOT
    land in the doomed set (it is preserved across the wipe), while the
    terminal/no-receipt message is still wiped. On the legacy
    ``return ("", "")`` degrade the keep-set collapses and the
    receipt-surviving PENDING message is doomed and deleted.
    """
    _seed_pending_with_receipt(sqlite_engine, "msg-keep", "task-keep", "inst-keep")
    _seed_terminal_no_receipt(sqlite_engine, "msg-drop", "task-drop", "inst-drop")

    def _raising_text(*args, **kwargs):
        raise _PsycopgSyntaxError("syntax error at or near \":\"")

    # The probe's lazy ``from sqlalchemy import text as _text`` resolves
    # the package attribute AT CALL TIME, so this patch intercepts ONLY
    # the probe. The doom query and the DELETE use this test module's
    # import-time ``text`` binding (and the repository module's own), so
    # they are unaffected and the rest of the pair runs for real.
    monkeypatch.setattr("sqlalchemy.text", _raising_text)

    repo = SQLModelMessageQueueRepository(engine=sqlite_engine)
    doomed = repo.capture_doomed_ids_and_audit(preserve_in_flight=True)
    monkeypatch.undo()

    assert set(doomed) == {"msg-drop"}, (
        "probe ERROR must NOT doom the receipt-surviving PENDING message "
        f"(fail-closed keep-set violated); doomed={sorted(doomed)}"
    )

    deleted = repo.delete_doomed_ids(doomed, preserve_in_flight=True)
    assert deleted == 1, f"expected exactly the terminal row deleted, got {deleted}"
    surviving = _surviving_messages(sqlite_engine)
    assert "msg-keep" in surviving, (
        "pending+receipt message was wiped under a probe ERROR — the "
        "fail-closed keep-set is not holding at the row level"
    )
    assert "msg-drop" not in surviving, "terminal/no-receipt message survived"
