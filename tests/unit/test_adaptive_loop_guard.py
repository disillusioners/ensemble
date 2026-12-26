"""Pins for the adaptive loop guard (daemon/services/adaptive_loop_guard.py)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _import_guard():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    return importlib.import_module("daemon.services.adaptive_loop_guard")


def test_guard_module_importable():
    m = _import_guard()
    assert m is not None
    assert hasattr(m, "evaluate")
    assert hasattr(m, "parse_recorded_state")


# ---- fixtures ----

def _green_state():
    return {
        "terminal_state": "DISPOSITIONED",
        "cycle": 2,
        "cap": 2,
        "objections": [
            {"id": "O1", "text": "rename foo", "disposition": "folded"},
            {"id": "O2", "text": "add test", "disposition": "accepted-as-is"},
            {"id": "O3", "text": "drop bar", "disposition": "rejected-with-a-reason", "reason": "out of scope"},
        ],
        "open_objection_count": 0,
        "proceeded": False,
        "shipped": False,
    }


def _red_open_state():
    return {
        "terminal_state": "DISPOSITIONED",
        "cycle": 2,
        "cap": 2,
        "objections": [
            {"id": "O1", "text": "rename foo", "disposition": "folded"},
            {"id": "O2", "text": "add test", "disposition": "open"},
        ],
        "open_objection_count": 1,
        "proceeded": True,
        "shipped": True,
    }


def test_green_all_dispositioned_accepted():
    m = _import_guard()
    d = m.evaluate(_green_state())
    assert d.well_formed is True
    assert d.may_proceed is True
    assert d.may_ship is True
    assert d.terminal_state in ("APPROVED", "DISPOSITIONED")
    assert d.open_objections == 0


def test_red_open_objection_at_cap_refused_escalated():
    m = _import_guard()
    d = m.evaluate(_red_open_state())
    assert d.terminal_state == "ESCALATED"
    assert d.may_proceed is False
    assert d.may_ship is False
    assert d.open_objections >= 1


def test_red_missing_open_count():
    m = _import_guard()
    st = _green_state()
    del st["open_objection_count"]
    d = m.evaluate(st)
    assert d.well_formed is False
    assert d.may_proceed is False


def test_red_nonnumeric_open_count():
    m = _import_guard()
    st = _green_state()
    st["open_objection_count"] = "abc"
    d = m.evaluate(st)
    assert d.well_formed is False
    assert d.may_proceed is False


def test_red_objection_no_disposition():
    m = _import_guard()
    st = _green_state()
    st["objections"][0].pop("disposition")
    d = m.evaluate(st)
    assert d.well_formed is False
    assert d.may_proceed is False


def test_red_approved_with_open_objections():
    m = _import_guard()
    st = {
        "terminal_state": "APPROVED",
        "cycle": 2,
        "cap": 2,
        "objections": [
            {"id": "O1", "text": "x", "disposition": "open"},
        ],
        "open_objection_count": 1,
    }
    d = m.evaluate(st)
    assert d.terminal_state == "ESCALATED"
    assert d.well_formed is False
    assert d.may_proceed is False


def test_parse_from_json_text():
    m = _import_guard()
    st = _green_state()
    text = json.dumps(st)
    d = m.evaluate(m.parse_recorded_state(text))
    assert d.may_proceed is True


def test_parse_from_fenced_block():
    m = _import_guard()
    st = _green_state()
    text = "some prose\n```json\n" + json.dumps(st) + "\n```\n"
    d = m.evaluate(m.parse_recorded_state(text))
    assert d.may_proceed is True


def test_approved_zero_open_accepted():
    m = _import_guard()
    st = _green_state()
    st["terminal_state"] = "APPROVED"
    st["objections"] = [
        {"id": "O1", "text": "x", "disposition": "folded"},
    ]
    st["open_objection_count"] = 0
    d = m.evaluate(st)
    assert d.well_formed is True
    assert d.may_proceed is True
    assert d.terminal_state == "APPROVED"


def test_escalated_never_proceeds():
    m = _import_guard()
    st = _green_state()
    st["terminal_state"] = "ESCALATED"
    st["objections"] = [{"id": "O1", "text": "x", "disposition": "open"}]
    st["open_objection_count"] = 1
    d = m.evaluate(st)
    assert d.terminal_state == "ESCALATED"
    assert d.may_proceed is False
    assert d.may_ship is False


def test_proceed_claim_refused_when_open():
    m = _import_guard()
    d = m.evaluate(_red_open_state())
    assert d.may_proceed is False


def _escalated_state():
    return {
        "terminal_state": "ESCALATED",
        "cycle": 2,
        "cap": 2,
        "objections": [
            {"id": "O1", "text": "rename foo", "disposition": "folded"},
            {"id": "O2", "text": "add test"},
        ],
        "open_objection_count": 1,
        "proceeded": False,
        "shipped": False,
    }


def test_escalated_open_objection_accepted_wellformed():
    m = _import_guard()
    d = m.evaluate(_escalated_state())
    assert d.terminal_state == "ESCALATED"
    assert d.well_formed is True
    assert d.escalated is True
    assert d.may_proceed is False
    assert d.may_ship is False
    assert d.open_objections == 1


def test_illegal_proceed_refused():
    m = _import_guard()
    d = m.evaluate(_red_open_state())
    assert d.well_formed is False
    assert d.may_proceed is False
    assert d.may_ship is False


# ---- bridge (report vs recorded state) pins ----

def _report(ts, n):
    return f"loop-terminal-state: {ts}\nopen-objections: {n}\n"


def test_bridge_agreement_green():
    m = _import_guard()
    st = _green_state()
    d = m.evaluate_report_against_state(_report("DISPOSITIONED", 0), st)
    assert d.well_formed is True
    assert d.may_proceed is True
    assert d.may_ship is True
    assert d.errors == []


def test_bridge_missing_report_line_fail_closed():
    m = _import_guard()
    st = _green_state()
    d = m.evaluate_report_against_state("open-objections: 0\n", st)
    assert d.well_formed is False
    assert d.may_proceed is False
    assert d.may_ship is False


def test_bridge_state_disagreement_fail_closed():
    m = _import_guard()
    st = _green_state()
    d = m.evaluate_report_against_state(_report("APPROVED", 0), st)
    assert d.well_formed is False
    assert d.may_proceed is False


def test_bridge_open_count_disagreement_fail_closed():
    m = _import_guard()
    st = _green_state()
    d = m.evaluate_report_against_state(_report("DISPOSITIONED", 1), st)
    assert d.well_formed is False
    assert d.may_proceed is False


def test_bridge_approved_with_open_objection_fail_closed():
    m = _import_guard()
    d = m.evaluate_report_against_state(_report("APPROVED", 0), _red_open_state())
    assert d.well_formed is False
    assert d.may_proceed is False
    assert d.may_ship is False
