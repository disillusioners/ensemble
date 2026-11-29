"""Commit 1 — C-followup: schedule re-drive REFUSES without a stamped
schedule key (no fabricated ``husk-{instance_id}`` execution id).
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest

from daemon.services.husk_recovery import (
    _perform_enqueue_act,
    classify,
    refusal_rule,
)

_ROOT = Path(__file__).resolve().parents[3]
_HUSK = _ROOT / "daemon/services/husk_recovery.py"


class _Loop:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


@pytest.fixture()
def loop_():
    lp = _Loop()
    try:
        yield lp
    finally:
        lp.stop()


def _keyless_candidate():
    return {
        "instance_id": "inst-keyless",
        "info": {"parent_id": "parent-x", "status": "idle", "metadata": {}},
        "source": "never-dispatched",
        "intent": "schedule-fire",
        "intent_kind": "schedule-fire",
        "identity_resolved": True,
        "identity_key": None,
        "mapping_key": None,
        "parent_id": "parent-x",
        "schedule_key": None,
    }


def _keyed_candidate():
    key = "scheduler:scheduler:slot:2026-11-28T01:00:00+00:00"
    return {
        "instance_id": "inst-keyed",
        "info": {"parent_id": None, "status": "idle", "metadata": {}},
        "source": "never-dispatched",
        "intent": "schedule-fire",
        "intent_kind": "schedule-fire",
        "identity_resolved": True,
        "identity_key": key,
        "mapping_key": None,
        "parent_id": None,
        "schedule_key": key,
    }


class _FakeScheduler:
    def __init__(self):
        self.redriven = []

    async def redrive_execution(self, execution_id):
        self.redriven.append(execution_id)
        return {"status": "redriven"}


class _Mgr:
    def __init__(self, sched=None):
        self.scheduler_adapter = sched
        self._scheduler_adapter = sched
        self.enqueues = []


def test_a_keyless_schedule_fire_is_identity_lost_and_refused():
    cand = _keyless_candidate()
    cls = classify(cand)
    assert cls == "UNRECOVERABLE_IDENTITY_LOST", cls
    rule = refusal_rule(cand, cls, "act", {}, re_read=True)
    assert rule == "identity-lost", rule


def test_b_keyed_schedule_fire_still_redispatchable():
    cand = _keyed_candidate()
    cls = classify(cand)
    assert cls == "RECOVERABLE_REDISPATCHABLE", cls


def test_c_source_pin_no_fabricated_id_literal():
    text = _HUSK.read_text()
    assert 'f"husk-{' not in text
    assert '"husk-" +' not in text
    assert "f'husk-{" not in text


def test_d_act_level_defense_keyless_refused_no_redrive(loop_):
    sched = _FakeScheduler()
    mgr = _Mgr(sched=sched)
    cand = _keyless_candidate()
    cand["classification"] = "RECOVERABLE_REDISPATCHABLE"
    ok = asyncio.run_coroutine_threadsafe(
        _perform_enqueue_act(mgr, cand, "key-x", None, loop_.loop),
        loop_.loop,
    ).result(timeout=5)
    assert ok is False
    assert sched.redriven == []


def test_b2_keyed_redrives_exactly_once(loop_):
    sched = _FakeScheduler()
    mgr = _Mgr(sched=sched)
    cand = _keyed_candidate()
    cand["classification"] = "RECOVERABLE_REDISPATCHABLE"
    ok = asyncio.run_coroutine_threadsafe(
        _perform_enqueue_act(mgr, cand, "key-y", None, loop_.loop),
        loop_.loop,
    ).result(timeout=5)
    assert ok is True
    assert len(sched.redriven) == 1
    assert sched.redriven[0] == cand["schedule_key"]
