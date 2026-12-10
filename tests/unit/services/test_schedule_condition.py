"""Unit tests for daemon.services.schedule_condition."""

from __future__ import annotations

import asyncio
import subprocess
import time

import pytest

from daemon.services.schedule_condition import (
    ALLOWED_OPS,
    ConditionValidationError,
    DEFAULT_FRESHNESS_S,
    DEFAULT_TIMEOUT_S,
    DETAIL_SENTINEL,
    MAX_TIMEOUT_S,
    ScheduleCondition,
    bypass_detail,
    default_reader,
    detail_json,
    evaluate,
    parse_condition,
    parse_detail,
)

def _cond(**overrides):
    base = {"type": "metric", "metric": "m", "op": "lt", "threshold": 5}
    base.update(overrides)
    return parse_condition(base)


# ---------------- comparison matrix ----------------

@pytest.mark.parametrize(
    "op,obs,thr,expected",
    [
        ("lt", 5, 10, True),
        ("lt", 10, 10, False),
        ("lt", 15, 10, False),
        ("lte", 5, 10, True),
        ("lte", 10, 10, True),
        ("lte", 15, 10, False),
        ("gt", 5, 10, False),
        ("gt", 10, 10, False),
        ("gt", 15, 10, True),
        ("gte", 5, 10, False),
        ("gte", 10, 10, True),
        ("gte", 15, 10, True),
        ("eq", 10, 10, True),
        ("eq", 5, 10, False),
    ],
)
def test_comparison_matrix(op, obs, thr, expected):
    cond = _cond(op=op, threshold=thr)
    dec = evaluate(cond, reader=lambda name: (obs, 0.5, None), freshness_s=60.0)
    assert dec.decision == ("fire" if expected else "skip")
    assert dec.reason == ("comparison_true" if expected else "comparison_false")


# ---------------- metric-name typo ----------------

def test_metric_typo_is_error():
    cond = parse_condition({"type": "metric", "metric": "definitely_not_registered_xyz", "op": "lt", "threshold": 5})
    dec = evaluate(cond, reader=default_reader)
    assert dec.decision == "error"
    assert dec.reason == "metric_not_registered"


# ---------------- stale readings ----------------

def test_stale_reading():
    cond_open = _cond(on_no_data="open")
    cond_closed = _cond(on_no_data="closed")

    # stale open -> fire
    dec = evaluate(cond_open, reader=lambda name: (10.0, 100.0, None), freshness_s=60.0)
    assert dec.decision == "fire" and dec.reason == "no_data_open"
    # stale closed -> skip
    dec = evaluate(cond_closed, reader=lambda name: (10.0, 100.0, None), freshness_s=60.0)
    assert dec.decision == "skip" and dec.reason == "no_data_closed"

    # fresh reading -> normal comparison (10 < 5 false)
    dec = evaluate(cond_open, reader=lambda name: (10.0, 0.5, None), freshness_s=60.0)
    assert dec.decision == "skip" and dec.reason == "comparison_false"

    # freshness boundary: age == freshness -> fresh (not no_data)
    dec = evaluate(cond_open, reader=lambda name: (10.0, 60.0, None), freshness_s=60.0)
    assert dec.reason == "comparison_false"
    # age just over -> no_data
    dec = evaluate(cond_open, reader=lambda name: (10.0, 60.0001, None), freshness_s=60.0)
    assert dec.reason == "no_data_open"


# ---------------- hanging reader ----------------

def test_hanging_reader():
    import time

    def reader(name):
        time.sleep(5)
        return (1.0, 0.1, None)

    cond = _cond()
    t0 = time.monotonic()
    dec = evaluate(cond, reader=reader, timeout_s=0.2)
    elapsed = time.monotonic() - t0
    assert elapsed < 2.0
    assert dec.decision == "error"
    assert dec.reason == "evaluation_timeout"

    # second call still works (no poisoned state)
    dec2 = evaluate(cond, reader=lambda name: (1.0, 0.1, None), timeout_s=0.2)
    assert dec2.decision == "fire"


# ---------------- reader raises ----------------

def test_reader_raises():
    def reader(name):
        raise RuntimeError("boom")

    cond = _cond()
    dec = evaluate(cond, reader=reader)
    assert dec.decision == "error"
    assert dec.reason == "reader_error"


# ---------------- validation refusals + subprocess guard ----------------

def test_validation_refusals_and_no_subprocess(monkeypatch):
    calls = []

    def fake_popen(*a, **k):
        calls.append(("Popen", a, k))
        raise AssertionError("subprocess.Popen must not be called")

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    async def fake_exec(*a, **k):
        calls.append(("exec", a, k))
        raise AssertionError("create_subprocess_exec must not be called")

    async def fake_shell(*a, **k):
        calls.append(("shell", a, k))
        raise AssertionError("create_subprocess_shell must not be called")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", fake_shell)

    cases = [
        ({"type": "command", "metric": "m", "op": "lt", "threshold": 1}, "condition_type_refused"),
        ({"type": "metric", "metric": "m", "op": "lt", "threshold": 1, "argv": ["x"]}, "condition_command_forbidden"),
        ({"type": "metric", "metric": "m", "op": "lt", "threshold": 1, "shell_command": "x"}, "condition_command_forbidden"),
        ({"type": "metric", "metric": "m", "op": "bogus", "threshold": 1}, "condition_op_unknown"),
        ({"type": "metric", "metric": "m", "op": "lt", "threshold": "1"}, "condition_threshold_not_numeric"),
        ({"type": "metric", "metric": "m", "op": "lt", "threshold": 1, "on_no_data": "maybe"}, "condition_on_no_data_invalid"),
        ({"type": "metric", "metric": "m", "op": "lt", "threshold": 1, "sustained_for_s": 5}, "condition_sustained_unsupported"),
        ({"type": "metric", "metric": "m", "op": "lt", "threshold": 1, "foo": "bar"}, "condition_shape_invalid"),
        ("not a mapping", "condition_shape_invalid"),
    ]
    for raw, code in cases:
        with pytest.raises(ConditionValidationError) as excinfo:
            parse_condition(raw)
        assert excinfo.value.code == code
        assert code in str(excinfo.value)

    # forbidden key nested
    with pytest.raises(ConditionValidationError) as excinfo:
        parse_condition({"type": "metric", "metric": "m", "op": "lt", "threshold": 1, "nested": {"argv": ["x"]}})
    assert excinfo.value.code == "condition_command_forbidden"

    # non-numeric threshold variants
    for bad in (True, False, float("nan"), float("inf"), None, [1]):
        with pytest.raises(ConditionValidationError) as excinfo:
            parse_condition({"type": "metric", "metric": "m", "op": "lt", "threshold": bad})
        assert excinfo.value.code == "condition_threshold_not_numeric"

    # missing metric / empty
    for raw in (
        {"type": "metric", "op": "lt", "threshold": 1},
        {"type": "metric", "metric": "", "op": "lt", "threshold": 1},
        {"type": "metric", "metric": "   ", "op": "lt", "threshold": 1},
    ):
        with pytest.raises(ConditionValidationError) as excinfo:
            parse_condition(raw)
        assert excinfo.value.code == "condition_metric_missing"

    # missing type
    with pytest.raises(ConditionValidationError) as excinfo:
        parse_condition({"metric": "m", "op": "lt", "threshold": 1})
    assert excinfo.value.code == "condition_type_refused"

    assert calls == [], calls


# ---------------- detail roundtrip ----------------

def test_detail_roundtrip():
    cond = _cond()
    dec = evaluate(cond, reader=lambda name: (3.0, 0.5, None))
    s = detail_json(dec.detail)
    assert s.startswith(DETAIL_SENTINEL)
    assert len(s) <= 900
    assert parse_detail(s) == dec.detail

    # pathological error string bound
    big = "x" * 10000
    d = {
        "metric": "m",
        "op": "lt",
        "threshold": 5,
        "observed": None,
        "decision": "error",
        "reason": "r",
        "age_s": None,
        "on_no_data": "open",
        "resolution": "skipped",
        "error": big,
    }
    s2 = detail_json(d)
    assert s2.startswith(DETAIL_SENTINEL)
    assert len(s2) <= 900

    # parse_detail tolerance
    assert parse_detail("") is None
    assert parse_detail(None) is None
    assert parse_detail("garbage") is None
    assert parse_detail('{"foo": 1}') is None
    assert parse_detail('{"condition": "not-a-dict"}') is None


# ---------------- default_reader ----------------

def test_default_reader():
    import daemon.checkpoint_metrics as cm

    # unregistered
    assert default_reader("totally_unregistered_xyz_123") == (None, None, "metric_not_registered")

    # registered but never published
    g = cm.register_gauge("ensemble_test_gauge_never_pub", help="test")
    g.reset()
    assert g.last_publish_monotonic() == 0.0
    assert default_reader("ensemble_test_gauge_never_pub") == (None, None, "metric_never_published")

    # registered with monkeypatched monotonic publish time
    g.set(42.0)
    g.publish(force=True)
    import time as _t
    # monkeypatch the underlying publish time to "now" so the reading is fresh
    g._last_publish = _t.monotonic()
    val, age, reason = default_reader("ensemble_test_gauge_never_pub")
    assert reason is None
    assert val == 42.0
    assert age is not None and age >= 0

    # alias lookup
    g2 = cm.register_gauge("ensemble_test_gauge_alias_pub", help="test")
    g2.alias_names = ["alias_test_gauge_xyz"]
    g2.reset()
    g2.set(7.0)
    g2.publish(force=True)
    g2._last_publish = _t.monotonic()
    v, a, r = default_reader("alias_test_gauge_xyz")
    assert r is None
    assert v == 7.0


# ---------------- injection proof ----------------

def test_injection_reader_used():
    cond = _cond()
    calls = []

    def reader(name):
        calls.append(name)
        return (2.0, 0.1, None)

    dec = evaluate(cond, reader=reader)
    assert calls == ["m"]
    assert dec.decision == "fire"


# ---------------- bypass_detail ----------------

def test_bypass_detail():
    cond = _cond()
    d = bypass_detail(cond)
    assert d["decision"] == "fired"
    assert d["bypassed"] == "manual"
    assert d["metric"] == "m"


# ---------------- env freshness override ----------------

def test_env_freshness_override(monkeypatch):
    monkeypatch.setenv("ENSEMBLE_SCHEDULE_CONDITION_FRESHNESS_S", "10")
    cond = _cond(on_no_data="open")
    # age 15 > 10 -> no_data_open
    dec = evaluate(cond, reader=lambda name: (10.0, 15.0, None))
    assert dec.reason == "no_data_open"
    # age 5 <= 10 -> fresh comparison
    dec = evaluate(cond, reader=lambda name: (10.0, 5.0, None))
    assert dec.reason == "comparison_false"


# ---------------- timeout clamp ----------------

def test_timeout_clamp():
    import time

    def reader(name):
        time.sleep(0.5)
        return (1.0, 0.1, None)

    cond = _cond()
    # timeout_s below 0.1 clamped to 0.1 -> still times out fast
    t0 = time.monotonic()
    dec = evaluate(cond, reader=reader, timeout_s=0.0)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    assert dec.reason == "evaluation_timeout"
