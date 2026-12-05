"""Tests for promote_outcome terminal-event resolution (Fixture 7)."""
import importlib.util
import os
import sys

MOD_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "scripts", "maintenance", "promote_outcome.py"
)
MOD_PATH = os.path.abspath(MOD_PATH)
spec = importlib.util.spec_from_file_location("promote_outcome", MOD_PATH)
po = importlib.util.module_from_spec(spec)
spec.loader.exec_module(po)


def test_fixture7_terminal_commit_not_last_sweep():
    # Terminal event is `commit`, but a trailing housekeeping event reports
    # "swept (orphaned pre-flip txn cleared)".  Outcome must be the terminal's.
    events = [
        {"event": "commit", "outcome": "committed"},
        {"event": "sweep", "outcome": "swept (orphaned pre-flip txn cleared)"},
    ]
    assert po.resolve_outcome(events) == "committed"


def test_terminal_event_by_flag():
    events = [
        {"event": "info", "outcome": "started"},
        {"event": "commit", "outcome": "committed", "terminal": True},
        {"event": "sweep", "outcome": "swept"},
    ]
    assert po.resolve_outcome(events) == "committed"


def test_string_events():
    events = ["commit", "swept (orphaned pre-flip txn cleared)"]
    assert po.resolve_outcome(events) == "commit"


def test_no_terminal_returns_none():
    events = [{"event": "sweep", "outcome": "swept"}, {"event": "cleanup", "outcome": "cleaned"}]
    assert po.resolve_outcome(events) is None


def test_aliases_exist():
    events = [{"event": "commit", "outcome": "committed"}, {"event": "sweep", "outcome": "swept"}]
    for name in ("resolve_promote_outcome", "terminal_outcome",
                 "resolve_terminal_outcome", "get_terminal_outcome"):
        assert getattr(po, name)(events) == "committed"


def test_empty():
    assert po.resolve_outcome([]) is None
    assert po.resolve_outcome(None) is None
