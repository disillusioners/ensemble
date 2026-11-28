"""0b — the scheduler mint stamp uses the REAL per-fire execution id.

Finding (reported to the leader): ``self._run_at`` is legitimately None
for cron / interval schedules (it is set only for one-time fires and
chain re-arms — scheduler.py:694-706 / :1183), and the adapter has NO
``self.execution_id`` attribute (``execution_id`` is the argument of
``_route_via_job_queue``). The old getattr chain therefore minted the
degenerate literal ``scheduler:{sid}:slot:slot`` for every recurring
fire. Per the follow-up ruling, the stamp keys on the concrete
``execution_id`` argument — no silent literal fallback.

Drives the REAL ``_route_via_job_queue`` code with a fake mapper/manager.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from daemon.services.dispatch_intent import key_for_schedule


class _FakeRegistry:
    def resolve_to_id(self, agent_id):
        return None


class _FakeManager:
    def __init__(self):
        self.mission_record_service = None
        self.enqueue_calls = []

    async def enqueue_message_job(self, **kwargs):
        self.enqueue_calls.append(kwargs)
        return type(
            "Result", (), {"job_id": "job-1", "message_id": "msg-1"}
        )()


def _adapter(monkeypatch):
    from daemon.models import SchedulerInstanceMode
    from daemon.sources.adapters import scheduler as sched_mod
    from daemon.sources.mapper import InstanceMapper

    monkeypatch.setattr(sched_mod, "get_registry", lambda: _FakeRegistry())
    monkeypatch.setattr(sched_mod, "_scheduler_mint_armed", lambda: False)

    captured = {}

    async def _get_or_create(self, **kwargs):
        captured.update(kwargs)
        return "inst-1"

    monkeypatch.setattr(InstanceMapper, "get_or_create_instance", _get_or_create)

    from daemon.sources.adapters.scheduler import SchedulerAdapter

    adapter = SchedulerAdapter.__new__(SchedulerAdapter)
    adapter._agent = "ari"
    adapter._manager = _FakeManager()
    adapter._source_repo = object()
    adapter._instance_mode = SchedulerInstanceMode.NEW_INSTANCE
    # ``source_id`` is a read-only base property → ``self.config.source_id``.
    adapter.config = type("Config", (), {"source_id": "sched-key"})()
    adapter._schedule_type = "cron"
    # The None case that used to collapse to the literal "slot".
    adapter._run_at = None
    adapter._priority = 1
    adapter._notify_fire_notice = AsyncMock()
    adapter._write_receipt_dispatched = AsyncMock()
    return adapter, captured


@pytest.mark.asyncio
async def test_stamp_key_is_the_concrete_execution_id(monkeypatch):
    adapter, captured = _adapter(monkeypatch)
    await adapter._route_via_job_queue("exec-A", "hello", {})
    intent = captured["dispatch_intent"]
    assert intent["kind"] == "schedule-fire"
    assert intent["reason"] == "scheduler-new-instance"
    assert intent["key"] == key_for_schedule("sched-key", "exec-A")
    assert intent["key"] == "scheduler:sched-key:slot:exec-A"
    # The old degenerate literal is gone.
    assert not intent["key"].endswith(":slot")


@pytest.mark.asyncio
async def test_two_executions_yield_different_keys(monkeypatch):
    adapter, captured = _adapter(monkeypatch)
    await adapter._route_via_job_queue("exec-A", "hello", {})
    key_a = captured["dispatch_intent"]["key"]
    await adapter._route_via_job_queue("exec-B", "hello", {})
    key_b = captured["dispatch_intent"]["key"]
    assert key_a != key_b
    assert key_b == "scheduler:sched-key:slot:exec-B"


def test_no_getattr_shape_guess_remains_at_the_mint():
    source = (
        __import__("pathlib")
        .Path(__import__("daemon.sources.adapters.scheduler", fromlist=["x"]).__file__)
        .read_text(encoding="utf-8")
    )
    assert 'getattr(self, "execution_id", "slot")' not in source
    assert "key_for_schedule(self.source_id, execution_id)" in source
