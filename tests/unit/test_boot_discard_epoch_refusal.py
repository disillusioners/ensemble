"""Unit tests for the boot-epoch/heartbeat-gated discard refusal (g8-discard).

Covers occ#8 root fix: ``TaskRepository.clear_all`` and
``MessageQueueRepository.capture_doomed_ids_and_audit`` refuse the
boot-recovery discard when the DB carries a heartbeat at/after this
boot's epoch (a foreign/live writer owns the DB), or when the boot
epoch is unavailable (unverified destructive action).

Negative controls (both directions) are pinned here.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.repositories.task.models  # noqa: F401 — register tables
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401

from daemon.repositories.message_queue.repository import SQLModelMessageQueueRepository
from daemon.repositories.task.models import TaskStatus, TaskType
from daemon.repositories.task.repository import TaskRepository
from daemon.services.timestamps import now_utc_naive


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


EPOCH = datetime(2025, 6, 1, 12, 0, 0)  # naive UTC boot epoch


def _insert_task(engine, *, message_id: str, status: str, last_heartbeat_at=None, instance_id="inst-1"):
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO task (task_type, instance_id, message_id, status,
                                  retry_count, created_at, cancel_requested,
                                  retry_scheduled, work_id, is_deferred,
                                  last_heartbeat_at)
                VALUES (:task_type, :instance_id, :message_id, :status,
                        :retry_count, :created_at, :cancel_requested,
                        :retry_scheduled, :work_id, :is_deferred,
                        :last_heartbeat_at)
                """
            ),
            {
                "task_type": TaskType.PROCESS_MESSAGE.value,
                "instance_id": instance_id,
                "message_id": message_id,
                "status": status,
                "retry_count": 0,
                "created_at": datetime.now(timezone.utc),
                "cancel_requested": False,
                "retry_scheduled": False,
                "work_id": str(uuid.uuid4()),
                "is_deferred": False,
                "last_heartbeat_at": last_heartbeat_at,
            },
        )


def _insert_message(engine, *, message_id: str, instance_id="inst-1"):
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO message_queue (message_id, instance_id, content, type,
                                           status, priority, retry_count, max_retries,
                                           enqueued_at)
                VALUES (:message_id, :instance_id, :content, :type,
                        :status, :priority, :retry_count, :max_retries, :enqueued_at)
                """
            ),
            {
                "message_id": message_id,
                "instance_id": instance_id,
                "content": "hello",
                "type": "human",
                "status": "ready",
                "priority": 1,
                "retry_count": 0,
                "max_retries": 5,
                "enqueued_at": datetime.now(timezone.utc),
            },
        )


# ---------------------------------------------------------------------------
# Task side
# ---------------------------------------------------------------------------


class TestTaskClearAllRefusal:
    def test_positive_live_heartbeat_refuses(self, engine, caplog):
        repo = TaskRepository(engine)
        live_hb = EPOCH + timedelta(minutes=1)
        _insert_task(engine, message_id="m-live", status=TaskStatus.COMPLETED.value, last_heartbeat_at=live_hb)

        with caplog.at_level(logging.WARNING):
            deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)

        assert deleted == 0
        # row survives
        rows = engine.connect().execute(text("SELECT count(*) FROM task")).scalar()
        assert rows == 1
        # journal carries reason
        assert any("discard_refused:live_heartbeat_at_or_after_boot_epoch" in r.getMessage() for r in caplog.records)

    def test_negative_stale_row_proceeds(self, engine):
        repo = TaskRepository(engine)
        stale_hb = EPOCH - timedelta(hours=1)
        _insert_task(engine, message_id="m-stale", status=TaskStatus.COMPLETED.value, last_heartbeat_at=stale_hb)

        deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)

        assert deleted == 1
        rows = engine.connect().execute(text("SELECT count(*) FROM task")).scalar()
        assert rows == 0

    def test_negative_null_heartbeat_proceeds(self, engine):
        repo = TaskRepository(engine)
        _insert_task(engine, message_id="m-null", status=TaskStatus.COMPLETED.value, last_heartbeat_at=None)

        deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)

        assert deleted == 1
        rows = engine.connect().execute(text("SELECT count(*) FROM task")).scalar()
        assert rows == 0

    def test_boot_epoch_none_refuses(self, engine, caplog):
        repo = TaskRepository(engine)
        _insert_task(engine, message_id="m-stale", status=TaskStatus.COMPLETED.value, last_heartbeat_at=None)

        with caplog.at_level(logging.WARNING):
            deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=None)

        assert deleted == 0
        rows = engine.connect().execute(text("SELECT count(*) FROM task")).scalar()
        assert rows == 1
        assert any("discard_refused:boot_epoch_unavailable" in r.getMessage() for r in caplog.records)

    def test_at_boundary_refuses(self, engine):
        # heartbeat == boot_epoch (at) -> refused
        repo = TaskRepository(engine)
        _insert_task(engine, message_id="m-boundary", status=TaskStatus.COMPLETED.value, last_heartbeat_at=EPOCH)

        deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)

        assert deleted == 0
        rows = engine.connect().execute(text("SELECT count(*) FROM task")).scalar()
        assert rows == 1

    def test_nuclear_wipe_not_gated(self, engine):
        repo = TaskRepository(engine)
        live_hb = EPOCH + timedelta(minutes=1)
        _insert_task(engine, message_id="m-live", status=TaskStatus.COMPLETED.value, last_heartbeat_at=live_hb)

        deleted = repo.clear_all(preserve_in_flight=False, boot_epoch=EPOCH)

        assert deleted == 1
        rows = engine.connect().execute(text("SELECT count(*) FROM task")).scalar()
        assert rows == 0


# ---------------------------------------------------------------------------
# Queue side
# ---------------------------------------------------------------------------


class TestQueueCaptureRefusal:
    def test_live_heartbeat_returns_empty(self, engine, caplog):
        repo = SQLModelMessageQueueRepository(engine)
        live_hb = EPOCH + timedelta(minutes=1)
        _insert_task(engine, message_id="m-live", status=TaskStatus.COMPLETED.value, last_heartbeat_at=live_hb)
        _insert_message(engine, message_id="m-live")

        with caplog.at_level(logging.WARNING):
            doomed = repo.capture_doomed_ids_and_audit(preserve_in_flight=True, boot_epoch=EPOCH)

        assert doomed == []
        assert any("discard_refused:live_heartbeat_at_or_after_boot_epoch" in r.getMessage() for r in caplog.records)

    def test_stale_returns_doomed(self, engine):
        repo = SQLModelMessageQueueRepository(engine)
        stale_hb = EPOCH - timedelta(hours=1)
        _insert_task(engine, message_id="m-stale", status=TaskStatus.COMPLETED.value, last_heartbeat_at=stale_hb)
        _insert_message(engine, message_id="m-stale")

        doomed = repo.capture_doomed_ids_and_audit(preserve_in_flight=True, boot_epoch=EPOCH)

        assert doomed == ["m-stale"]

    def test_boot_epoch_none_returns_empty(self, engine, caplog):
        repo = SQLModelMessageQueueRepository(engine)
        _insert_task(engine, message_id="m-stale", status=TaskStatus.COMPLETED.value, last_heartbeat_at=None)
        _insert_message(engine, message_id="m-stale")

        with caplog.at_level(logging.WARNING):
            doomed = repo.capture_doomed_ids_and_audit(preserve_in_flight=True, boot_epoch=None)

        assert doomed == []
        assert any("discard_refused:boot_epoch_unavailable" in r.getMessage() for r in caplog.records)

    def test_null_heartbeat_stale_returns_doomed(self, engine):
        repo = SQLModelMessageQueueRepository(engine)
        _insert_task(engine, message_id="m-null", status=TaskStatus.COMPLETED.value, last_heartbeat_at=None)
        _insert_message(engine, message_id="m-null")

        doomed = repo.capture_doomed_ids_and_audit(preserve_in_flight=True, boot_epoch=EPOCH)

        assert doomed == ["m-null"]


class TestQueueClearAllRefusal:
    def test_live_heartbeat_refuses(self, engine, caplog):
        repo = SQLModelMessageQueueRepository(engine)
        live_hb = EPOCH + timedelta(minutes=1)
        _insert_task(engine, message_id="m-live", status=TaskStatus.COMPLETED.value, last_heartbeat_at=live_hb)
        _insert_message(engine, message_id="m-live")

        with caplog.at_level(logging.WARNING):
            deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)

        assert deleted == 0
        msgs = engine.connect().execute(text("SELECT count(*) FROM message_queue")).scalar()
        assert msgs == 1

    def test_stale_proceeds(self, engine):
        repo = SQLModelMessageQueueRepository(engine)
        stale_hb = EPOCH - timedelta(hours=1)
        _insert_task(engine, message_id="m-stale", status=TaskStatus.COMPLETED.value, last_heartbeat_at=stale_hb)
        _insert_message(engine, message_id="m-stale")

        deleted = repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)

        assert deleted == 1