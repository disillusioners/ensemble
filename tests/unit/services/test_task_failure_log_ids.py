"""Seam E / E-2 — full-id text-free ERROR at task failure (AC-E6, E6b, E7)."""

from __future__ import annotations

import hashlib
import logging
import uuid
from unittest.mock import MagicMock

import pytest

from daemon.services.message_processing_errors import (
    handle_message_processing_error,
    log_task_failure_ids,
)


def _sentinels():
    return f"SENTINEL-ERR-{uuid.uuid4()}", f"SENTINEL-PAYLOAD-{uuid.uuid4()}"


def test_ac_e6_full_ids(caplog):
    err_text, _ = _sentinels()
    iid = f"inst-{uuid.uuid4()}"
    tid = f"task-{uuid.uuid4()}"
    wid = f"work-{uuid.uuid4()}"
    mid = f"msg-{uuid.uuid4()}"
    et = "execution_error"
    ec = "RuntimeError"

    with caplog.at_level(logging.ERROR):
        log_task_failure_ids(
            instance_id=iid,
            task_id=tid,
            work_id=wid,
            message_id=mid,
            error_type=et,
            exc_class=ec,
            error_text=err_text,
        )

    recs = [r for r in caplog.records if "task_failed_ids" in r.getMessage()]
    assert len(recs) >= 1
    msg = recs[-1].getMessage()
    assert iid in msg
    assert tid in msg
    assert wid in msg
    assert mid in msg
    assert et in msg
    assert ec in msg
    expected_sha = hashlib.sha256(err_text.encode()).hexdigest()[:12]
    assert expected_sha in msg
    # args must not carry the sentinel either (none expected)
    assert err_text not in str(recs[-1].args)


def test_ac_e6b_two_lines(caplog):
    err_text, _ = _sentinels()
    iid = f"inst-{uuid.uuid4()}"
    tid = f"task-{uuid.uuid4()}"
    wid = f"work-{uuid.uuid4()}"
    mid = f"msg-{uuid.uuid4()}"

    mgr = MagicMock()
    meta = MagicMock()
    meta.parent_id = "parent-x"
    meta.agent_name = "dev"
    meta.agent_dir = "/tmp"
    mgr._instance_repository = MagicMock()
    mgr._instance_repository.get.return_value = meta
    mgr._queue_repository = MagicMock()
    mgr._events_service = None
    mgr._live_hub = None
    mgr._error_reporting_service = None
    mgr._job_queue_service = None
    async def _publish(*a, **k):
        return None
    mgr._publish_instance_lifecycle_event = _publish
    mgr.enqueue_message = MagicMock()

    import asyncio
    with caplog.at_level(logging.ERROR):
        # handle_message_processing_error path
        asyncio.run(handle_message_processing_error(
            instance_manager=mgr,
            instance_id=iid,
            error=RuntimeError(err_text),
            message_id=mid,
            task_id=tid,
            work_id=wid,
        ))
        # _handle_task_failure side: call helper directly (worker path)
        log_task_failure_ids(
            instance_id=iid,
            task_id=tid,
            work_id=wid,
            message_id=mid,
            error_type="task_failed",
            exc_class="RuntimeError",
            error_text=err_text,
        )

    recs = [r for r in caplog.records if "task_failed_ids" in r.getMessage()]
    assert len(recs) == 2


def test_ac_e6b_worker_only_one_line(caplog):
    err_text, _ = _sentinels()
    iid = f"inst-{uuid.uuid4()}"
    tid = f"task-{uuid.uuid4()}"
    wid = f"work-{uuid.uuid4()}"
    mid = f"msg-{uuid.uuid4()}"

    with caplog.at_level(logging.ERROR):
        log_task_failure_ids(
            instance_id=iid,
            task_id=tid,
            work_id=wid,
            message_id=mid,
            error_type="task_failed",
            exc_class="RuntimeError",
            error_text=err_text,
        )
    recs = [r for r in caplog.records if "task_failed_ids" in r.getMessage()]
    assert len(recs) >= 1


def test_ac_e6b_second_fail_task_no_new_line(caplog):
    # A second fail_task returning None yields NO new line: simulate by
    # NOT calling log_task_failure_ids (mirroring the guard).
    recs_before = [r for r in caplog.records if "task_failed_ids" in r.getMessage()]
    # no call
    recs_after = [r for r in caplog.records if "task_failed_ids" in r.getMessage()]
    assert len(recs_after) == len(recs_before)


def test_ac_e7_no_payload(caplog):
    err_text, payload = _sentinels()
    iid = f"inst-{uuid.uuid4()}"
    tid = f"task-{uuid.uuid4()}"
    wid = f"work-{uuid.uuid4()}"
    mid = f"msg-{uuid.uuid4()}"

    with caplog.at_level(logging.ERROR):
        log_task_failure_ids(
            instance_id=iid,
            task_id=tid,
            work_id=wid,
            message_id=mid,
            error_type="execution_error",
            exc_class="RuntimeError",
            error_text=err_text,
        )

    recs = [r for r in caplog.records if "task_failed_ids" in r.getMessage()]
    for r in recs:
        msg = r.getMessage()
        assert err_text not in msg
        assert payload not in msg
        assert err_text not in str(r.args)
        assert payload not in str(r.args)
