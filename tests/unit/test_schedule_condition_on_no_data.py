"""Unit tests for the on_no_data default declaration (g8-on-no-data).

Proves the declaration change: an ABSENT metric never authorises the action by
default (default is now "closed"), while an EXPLICIT "open" still fires.
"""
from __future__ import annotations

import pytest

from daemon.services.schedule_condition import (
    ConditionValidationError,
    ScheduleCondition,
    evaluate,
    parse_condition,
)


def _cond(**overrides):
    base = {"type": "metric", "metric": "m", "op": "lt", "threshold": 5}
    base.update(overrides)
    return parse_condition(base)


def test_absent_on_no_data_parses_to_closed():
    cond = _cond()
    assert isinstance(cond, ScheduleCondition)
    assert cond.on_no_data == "closed"


def test_absent_on_no_data_does_not_authorise_on_absent_metric():
    # (a) stored WITHOUT on_no_data -> "closed" -> gate does NOT fire on no data.
    cond = _cond()
    dec = evaluate(cond, reader=lambda name: (None, None, None), freshness_s=60.0)
    # no data path: closed -> skip
    assert dec.decision == "skip"
    assert dec.reason == "no_data_closed"


def test_explicit_open_still_fires_on_absent_metric():
    # (b) negative control: capability preserved.
    cond = _cond(on_no_data="open")
    assert cond.on_no_data == "open"
    dec = evaluate(cond, reader=lambda name: (None, None, None), freshness_s=60.0)
    assert dec.decision == "fire"
    assert dec.reason == "no_data_open"


def test_explicit_closed_does_not_fire():
    # (c)
    cond = _cond(on_no_data="closed")
    dec = evaluate(cond, reader=lambda name: (None, None, None), freshness_s=60.0)
    assert dec.decision == "skip"
    assert dec.reason == "no_data_closed"


def test_invalid_on_no_data_maps_to_condition_on_no_data_invalid():
    # (d)
    with pytest.raises(ConditionValidationError) as excinfo:
        _cond(on_no_data="explode")
    assert excinfo.value.code == "condition_on_no_data_invalid"


def test_parse_condition_stores_raw_verbatim_no_default_injection():
    # (e) evaluator side: no write-time injection of the default into raw.
    minimal = {"type": "metric", "metric": "m", "op": "lt", "threshold": 5}
    cond = parse_condition(minimal)
    assert cond.raw == minimal
    assert "on_no_data" not in cond.raw


def test_dataclass_default_is_closed():
    # direct default check
    c = ScheduleCondition(metric="m", op="lt", threshold=5.0)
    assert c.on_no_data == "closed"
