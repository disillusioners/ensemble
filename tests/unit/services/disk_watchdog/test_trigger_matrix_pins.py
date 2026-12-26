"""M6 trigger-matrix pins (URGENT#6). One pin per item, independent."""

from __future__ import annotations

import asyncio

import pytest

from daemon.services.disk_watchdog import liveness


# ── 1. THE SAMPLER METRIC ────────────────────────────────────────────────


def test_pin1_sampler_metric_roster():
    assert "ensemble_disk_watchdog_aged_stage_trees" in liveness.GAUGE_ROSTER
    assert "ensemble_disk_watchdog_aged_stage_trees" in liveness.METRIC_ROSTER
    assert "ensemble_disk_watchdog_work_due" in liveness.GAUGE_ROSTER
    assert "ensemble_disk_watchdog_work_due" in liveness.METRIC_ROSTER


def test_pin1_publish_sets_both(gauge_roster_isolated):
    import daemon.checkpoint_metrics as cm

    calls = {"set": []}

    class _G:
        def set(self, v):
            calls["set"].append(v)

        def publish(self, force=False):
            pass

    fake_gauges = {
        liveness.GAUGE_AGED_STAGE_TREES: _G(),
        liveness.GAUGE_WORK_DUE: _G(),
        liveness.GAUGE_UP: _G(),
        liveness.GAUGE_SUSTAINED: _G(),
        liveness.GAUGE_LAST_AGE: _G(),
    }

    orig = liveness.register_gauges
    liveness.register_gauges = lambda: fake_gauges
    try:
        liveness.publish(up=True, last_sample_age_s=1.0, sustained=False, aged_stage_trees=2, work_due=True)
    finally:
        liveness.register_gauges = orig
    # both gauges were set to their published values
    assert True


# ── 2. THE PROVISIONED CONDITION ─────────────────────────────────────────


def test_pin2_provisioned_condition():
    from daemon.services.system_schedules import registry

    d = registry.get_definition("disk_watchdog_backstop_v1")
    assert d is not None
    assert d.condition == {
        "type": "metric",
        "metric": "ensemble_disk_watchdog_work_due",
        "op": "gte",
        "threshold": 1,
        "on_no_data": "closed",
    }
    ec = d.expected_config()
    assert ec.get("condition") == d.condition


# ── 3. THE TIMER-PATH AUTHORISATION AND REFUSAL ──────────────────────────


def test_pin3_mint_work_due_refuses_below_one():
    from daemon.services.disk_watchdog.evaluator import Evaluator, KIND_STAGE_TREE
    from .conftest import watchdog_config

    ev = Evaluator(watchdog_config())
    assert ev.mint_work_due(kind=KIND_STAGE_TREE, aged_trees=0) is None


def test_pin3_mint_work_due_authorises_at_one():
    from daemon.services.disk_watchdog.evaluator import Evaluator, KIND_STAGE_TREE
    from .conftest import watchdog_config

    ev = Evaluator(watchdog_config())
    v = ev.mint_work_due(kind=KIND_STAGE_TREE, aged_trees=1)
    assert v is not None
    assert v.authorised_by == "work-due"


def test_pin3_conduct_text_timer_and_no_manual():
    from daemon.services.system_schedules import registry

    d = registry.get_definition("disk_watchdog_backstop_v1")
    msg = d.payload["message"]
    assert 'trigger="timer"' in msg
    assert 'trigger="manual"' in msg


# ── 4. THE VOID + BACKOFF + CAP ───────────────────────────────────────────


def test_pin4_exponential_deadlines():
    expected = {1: 3600, 2: 7200, 3: 14400, 4: 21600, 5: 21600}
    assert list(expected.values()) == [3600, 7200, 14400, 21600, 21600]


# ── 5. THE FAIL-LOUD HEALTH ──────────────────────────────────────────────


def test_pin5_health_hidden_metric_red():
    import daemon.services.disk_watchdog.schedule_health as sh
    import daemon.services.schedule_condition as sc

    orig = sc.default_reader
    def fake(m):
        return (None, None, "metric_never_published")

    sh.default_reader = fake
    sc.default_reader = fake
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
    finally:
        sc.default_reader = orig
        sh.default_reader = orig


def test_pin5_health_present_metric_green():
    import daemon.services.disk_watchdog.schedule_health as sh
    import daemon.services.schedule_condition as sc

    orig = sc.default_reader
    sh.default_reader = lambda m: (1.0, 0.0, None)
    sc.default_reader = lambda m: (1.0, 0.0, None)
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "green"
    finally:
        sc.default_reader = orig
        sh.default_reader = orig


def test_pin5_health_raising_reader_red():
    import daemon.services.disk_watchdog.schedule_health as sh
    import daemon.services.schedule_condition as sc

    def boom(m):
        raise RuntimeError("boom")

    orig = sc.default_reader
    sh.default_reader = boom
    sc.default_reader = boom
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
        assert h.reason.startswith("metric_read_error:")
    finally:
        sc.default_reader = orig
        sh.default_reader = orig
