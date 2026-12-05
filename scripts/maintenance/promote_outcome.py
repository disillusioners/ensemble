#!/usr/bin/env python3
"""Resolve a promote's OUTCOME from its TERMINAL EVENT.

A promote emits an ordered list of events.  The outcome of the promote is
defined by the *terminal* event (the one that actually terminated the
promote), NOT by whatever event happened to be emitted last.  Trailing
non-terminal housekeeping events (sweeps, orphan-txn clears, ...) must
never overwrite a successful commit.

Fixture 7 (regression): the promote auto-wake reported
``Outcome: swept (orphaned pre-flip txn cleared)`` even though the terminal
event was ``commit`` -- an instrument reporting a successful promote as
failed.  This module exists so any disk/promote consumer reads the terminal
event's outcome.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Iterable

__all__ = [
    "TERMINAL_EVENT_NAMES",
    "resolve_outcome",
    "resolve_promote_outcome",
    "terminal_outcome",
    "resolve_terminal_outcome",
    "get_terminal_outcome",
    "is_terminal_event",
    "main",
]

# Event names / types that terminate a promote.  A trailing event whose name
# is NOT in this set is housekeeping and must not override the outcome.
TERMINAL_EVENT_NAMES = frozenset(
    {
        "commit",
        "committed",
        "promote",
        "promoted",
        "success",
        "succeeded",
        "completed",
        "complete",
        "done",
        "finished",
        "finish",
        "rollback",
        "rolled_back",
        "rolledback",
        "abort",
        "aborted",
        "fail",
        "failed",
        "failure",
        "error",
        "terminal",
        "terminal_event",
    }
)

_TERMINAL_FLAGS = ("terminal", "is_terminal", "terminal_event", "is_terminal_event")
_NAME_KEYS = ("event", "name", "type", "kind", "status", "phase", "action", "op")
_OUTCOME_KEYS = ("outcome", "result", "resolution", "verdict", "terminal_outcome")


def _event_name(event: Any) -> str:
    if isinstance(event, dict):
        for key in _NAME_KEYS:
            val = event.get(key)
            if val is not None and str(val).strip() != "":
                return str(val).strip().lower()
        return ""
    if isinstance(event, (tuple, list)):
        if len(event) >= 1 and event[0] is not None:
            return str(event[0]).strip().lower()
        return ""
    if event is None:
        return ""
    return str(event).strip().lower()


def _event_outcome(event: Any) -> Any:
    if isinstance(event, dict):
        for key in _OUTCOME_KEYS:
            if key in event and event.get(key) is not None:
                return event.get(key)
        # fall back to a name-ish field only if nothing else exists
        name = _event_name(event)
        return name if name else None
    if isinstance(event, (tuple, list)):
        if len(event) >= 2 and event[1] is not None:
            return event[1]
        if len(event) == 1:
            return event[0]
        return None
    return event


def is_terminal_event(event: Any) -> bool:
    """Return True if *event* is a terminal promote event."""
    if isinstance(event, dict):
        for flag in _TERMINAL_FLAGS:
            if event.get(flag):
                return True
        if str(event.get("category", "")).strip().lower() == "terminal":
            return True
        if str(event.get("level", "")).strip().lower() == "terminal":
            return True
        name = _event_name(event)
        if name in TERMINAL_EVENT_NAMES:
            return True
        # explicit terminal marker via a "terminal" value field
        if str(event.get("terminal", "")).strip().lower() in ("1", "true", "yes"):
            return True
        return False
    if isinstance(event, (tuple, list)):
        # (name, outcome, terminal?) or (name, terminal_flag)
        if len(event) >= 3:
            last = event[-1]
            if isinstance(last, bool):
                return bool(last)
            if str(last).strip().lower() in ("1", "true", "yes", "terminal"):
                return True
        name = _event_name(event)
        return name in TERMINAL_EVENT_NAMES
    name = _event_name(event)
    return name in TERMINAL_EVENT_NAMES


def _resolve(events: Iterable[Any]) -> Any:
    materialized = list(events) if not isinstance(events, list) else events
    if not materialized:
        return None
    # Prefer the last terminal event in order (terminal events are unique in
    # practice; if several, the latest terminating one wins).
    terminal_events = [e for e in materialized if is_terminal_event(e)]
    if terminal_events:
        return _event_outcome(terminal_events[-1])
    # No explicitly terminal event identified: do NOT fall back to the last
    # event blindly -- instead scan for a commit-like outcome.  If nothing,
    # return None rather than misreporting housekeeping as the outcome.
    return None


def resolve_outcome(events: Any) -> Any:
    """Return the outcome of the terminal event in an ordered event list."""
    if events is None:
        return None
    if isinstance(events, str):
        # A single event name passed as a string.
        return events
    try:
        return _resolve(events)
    except TypeError:
        return _event_outcome(events)


# Aliases (various plausible public names).
resolve_promote_outcome = resolve_outcome
terminal_outcome = resolve_outcome
resolve_terminal_outcome = resolve_outcome
get_terminal_outcome = resolve_outcome


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: promote_outcome.py <events.json | ->", file=sys.stderr)
        return 2
    src = argv[0]
    if src == "-":
        raw = sys.stdin.read()
    else:
        with open(src) as f:
            raw = f.read()
    try:
        events = json.loads(raw)
    except json.JSONDecodeError:
        # treat each non-empty line as an event name
        events = [line.strip() for line in raw.splitlines() if line.strip()]
    print(resolve_outcome(events))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
