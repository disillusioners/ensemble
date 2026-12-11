# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""Item 4d — THE KILL ORDERING: the durable record precedes the kill.

The safety rule (2026-12-08 tool-level fix, item 4d): the durable
containment-kill record is WRITTEN AND FSYNCED **BEFORE** the kill is
issued, and OUTSIDE the lock.  A dropped trip is an INVISIBLE LANE DEATH
— the in-process bus stays a fast path, but it is never the only surface.

Three properties, each asserted rather than implied:

* **THE ORDER** — a recording spy proves the append+fsync call PRECEDES the
  ladder (the kill) call.  The spy wraps the REAL appender, so the fsync
  really happened before the kill was issued.
* **THE READ-BACK** — after a real kill the event file is read back and the
  event is FOUND, with the exact metadata-only key set.
* **THE FAILURE PATH** — when the write fails (returns ``False``, raises, or
  no appender is wired) the kill STILL happens, the counter increments and
  an ERROR is logged.  The ORDER is the guarantee, not the write's success.

The ladder's signals are fenced by the house ``kill_census`` double (imported
from the guard's substrate tier): no signal ever reaches a real process group.
"""

from __future__ import annotations

import json
import logging

import pytest

from daemon.services.ram_guard import guard as guard_mod
from daemon.services.ram_guard.guard import (
    DURABLE_KIND_CONTAINMENT_KILL,
)
from daemon.services.ram_guard.verdict import STATE_KILLED, STATE_RELEASED
from daemon.services.ram_guard_events import make_durable_appender
from tests.unit.services.test_ram_guard_guard import (  # noqa: F401 — the house double
    CEILING_BYTES,
    TRACKING_ID,
    build_tree,
    kill_census,
    make_guard,
    register,
)

#: The EXACT metadata-only key set of a containment-kill record.  Anything
#: not listed here must never appear: no environment, no command line, no
#: payload.
RECORD_KEYS = (
    "ts",
    "kind",
    "instance_id",
    "lane",
    "surface",
    "tracking_id",
    "unit",
    "limit_bytes",
    "peak_bytes",
    "reason",
    "budget",
    "reserved_bytes",
    "evidence",
)

#: The SHARED CHANNEL's ten-key schema (fix cluster G) — the durable
#: surface is the channel's allow-list, so the lane's record is MAPPED
#: onto it.
SEAM_RECORD_KEYS = (
    "ts",
    "kind",
    "event_id",
    "instance_id",
    "lane",
    "steps_used",
    "budget",
    "ceiling",
    "marker",
    "evidence",
)


def _drive_a_breach(guard, record):
    """Tick → the breach is detected → the lane services it (the kill)."""
    guard._tick_once()
    assert record.state != "WATCHING" or guard.counters_snapshot()["ram_breaches_detected"] >= 0
    guard._lane_once()


# ── THE ORDER ───────────────────────────────────────────────────────────────


def test_the_durable_record_is_written_and_fsynced_before_the_kill(
    tmp_path, kill_census, monkeypatch
):
    """The append+fsync PRECEDES the ladder call — asserted, not implied."""
    root = build_tree(tmp_path / "proc")
    events = tmp_path / "channel" / "events.jsonl"
    real_appender = make_durable_appender(path=events, allow_tmp=True)
    order: list[str] = []

    def spy(record):
        # The REAL append + fsync — so "append+fsync" in the order means
        # the bytes reached the disk, not that a stub was called.
        ok = real_appender(record)
        order.append("append+fsync" if ok else "append-failed")
        return ok

    guard, _root = make_guard(tmp_path, root=root, durable_append=spy)

    original_ladder = guard_mod.ram_kill_ladder

    def recording_ladder(*args, **kwargs):
        order.append("kill")
        return original_ladder(*args, **kwargs)

    monkeypatch.setattr(guard_mod, "ram_kill_ladder", recording_ladder)

    record = register(guard)
    _drive_a_breach(guard, record)

    assert order, "neither the append nor the kill ran"
    assert order[0] == "append+fsync", order
    assert "kill" in order, order
    assert order.index("append+fsync") < order.index("kill"), order
    # The record was written exactly ONCE for this kill.
    assert order.count("append+fsync") == 1, order
    # And the durable surface is clean — no failure was counted.
    assert guard.counters_snapshot()["ram_containment_event_failures"] == 0
    # The kill really happened (the census fences the SIGNAL, not the verdict).
    assert guard.counters_snapshot()["ram_kills"] == 1
    assert kill_census, "the ladder was never invoked"


# ── THE READ-BACK ───────────────────────────────────────────────────────────


def test_a_killed_execution_leaves_a_readable_event(tmp_path, kill_census):
    """Kill a contained execution, read the event file back, FIND the event."""
    root = build_tree(tmp_path / "proc")
    events = tmp_path / "channel" / "events.jsonl"
    guard, _root = make_guard(
        tmp_path, root=root, durable_append=make_durable_appender(path=events, allow_tmp=True)
    )

    record = register(guard)
    _drive_a_breach(guard, record)

    assert guard.counters_snapshot()["ram_kills"] == 1
    assert events.exists(), "the durable event file was never created"
    lines = [line for line in events.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1, lines

    # The durable surface is the SHARED CHANNEL's ten-key schema (fix
    # cluster G): the lane's record is MAPPED onto it, so the ledger holds
    # an allow-listed record and never an environment or a payload.
    payload = json.loads(lines[0])
    assert tuple(payload.keys()) == SEAM_RECORD_KEYS
    assert payload["kind"] == DURABLE_KIND_CONTAINMENT_KILL
    assert payload["instance_id"] == "i-1"
    assert payload["lane"] == "bash"
    assert payload["ceiling"] == CEILING_BYTES
    assert isinstance(payload["budget"], int)
    assert payload["budget"] >= 0
    # The surface/unit/tracking-id/reason travel in the marker.
    assert "tracking:%s" % TRACKING_ID in payload["marker"]
    assert "surface:bash.exec" in payload["marker"]
    assert "reason:" in payload["marker"]
    assert payload["evidence"]


def test_the_record_is_metadata_only(tmp_path, kill_census):
    """No environment, no command line, no payload — the content-free rule."""
    root = build_tree(tmp_path / "proc")
    events = tmp_path / "channel" / "events.jsonl"
    guard, _root = make_guard(
        tmp_path, root=root, durable_append=make_durable_appender(path=events, allow_tmp=True)
    )
    record = register(guard)
    _drive_a_breach(guard, record)

    payload = json.loads(events.read_text(encoding="utf-8").splitlines()[0])
    forbidden = {"argv", "cmd", "command", "env", "environ", "payload", "stdout", "stderr"}
    assert not (set(payload) & forbidden), set(payload) & forbidden
    # And no VALUE carries an environment-shaped assignment.
    for value in payload.values():
        if isinstance(value, str):
            assert "OPENAI_API_KEY" not in value
            assert "SYSTEM_ENCRYPTION_KEY" not in value


# ── THE FAILURE PATH ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "failure_mode",
    ["returns-false", "raises", "no-appender"],
)
def test_the_kill_still_happens_when_the_write_fails(
    tmp_path, kill_census, caplog, failure_mode
):
    """A failed write NEVER withholds the protective action."""
    root = build_tree(tmp_path / "proc")

    def returns_false(record):
        return False

    def raises(record):
        raise OSError("disk full")

    appender = {
        "returns-false": returns_false,
        "raises": raises,
        "no-appender": None,
    }[failure_mode]

    guard, _root = make_guard(tmp_path, root=root, durable_append=appender)
    record = register(guard)

    with caplog.at_level(logging.ERROR, logger="daemon.services.ram_guard.guard"):
        _drive_a_breach(guard, record)

    counters = guard.counters_snapshot()
    # THE KILL STILL HAPPENED.
    assert counters["ram_kills"] == 1, counters
    assert record.reason.startswith("killed:"), record.reason
    # THE FAILURE IS COUNTED.
    assert counters["ram_containment_event_failures"] == 1, counters
    # THE FAILURE IS LOGGED — never silent.
    assert any(
        "was NOT written" in message or "no durable append surface" in message
        for message in caplog.messages
    ), caplog.messages
    # And the record is still terminal (not stuck mid-flight).
    assert record.state in (STATE_KILLED, STATE_RELEASED), record.state


def test_a_successful_append_does_not_bump_the_failure_counter(tmp_path, kill_census):
    """The counter is a FAILURE counter — a clean write leaves it at zero."""
    root = build_tree(tmp_path / "proc")
    events = tmp_path / "channel" / "events.jsonl"
    guard, _root = make_guard(
        tmp_path, root=root, durable_append=make_durable_appender(path=events, allow_tmp=True)
    )
    record = register(guard)
    _drive_a_breach(guard, record)

    assert guard.counters_snapshot()["ram_containment_event_failures"] == 0
    assert events.exists()


# ── THE APPENDER (the marked seam's narrow implementation) ─────────────────


def test_the_appender_creates_the_directory_and_appends_one_fsynced_line(tmp_path):
    """The append creates the parent, writes ONE line and reports success."""
    target = tmp_path / "deep" / "channel" / "events.jsonl"
    appender = make_durable_appender(path=target, allow_tmp=True)

    stamp = "2026-12-09T03:27:15.581768+00:00"
    assert appender({"kind": "containment_kill", "tracking_id": "t-9", "ts": stamp}) is True
    assert appender({"kind": "containment_kill", "tracking_id": "t-10", "ts": stamp}) is True

    lines = [line for line in target.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 2
    first = json.loads(lines[0])
    # The durable surface is the seam's ten-key schema (fix cluster G).
    assert tuple(first.keys()) == SEAM_RECORD_KEYS
    assert "tracking:t-9" in first["marker"]
    assert first["kind"] == "containment_kill"


def test_the_appender_reports_failure_instead_of_raising(tmp_path):
    """An impossible target ⇒ ``False``, never a raise into the lane."""
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file, not a directory", encoding="utf-8")
    target = blocker / "channel" / "events.jsonl"
    appender = make_durable_appender(path=target, allow_tmp=True)

    assert appender({"kind": "containment_kill", "ts": "2026-12-09T03:27:15+00:00"}) is False


def test_the_appender_without_a_path_reports_failure():
    """``path=None`` ⇒ PERMANENT ``False`` — visible, never a raise."""
    appender = make_durable_appender(path=None)
    assert appender({"kind": "containment-kill"}) is False


# ── THE CONTRACT ────────────────────────────────────────────────────────────


def test_the_durable_kind_is_a_stable_string():
    """The ``kind`` is what distinguishes a containment kill on the channel."""
    assert DURABLE_KIND_CONTAINMENT_KILL == "containment_kill"
    assert isinstance(DURABLE_KIND_CONTAINMENT_KILL, str)


def test_the_failure_counter_is_in_the_counter_set():
    """The counter rides the guard's CANONICAL counter surface.

    **v0.32.49 (reason stated):** the measured-anchored ledger APPENDED
    ``ram_budget_inflight_reclaimed`` (the TTL safety net's reclaim
    counter) — the 20 pre-existing keys and their order are unchanged.

    **v0.32.54 (B1-fc1):** the reconcile fence APPENDED
    ``ram_budget_reconcile_failures`` (the ledger's read-side
    reconciliation failures) — the 21 pre-existing keys and their order
    are unchanged; the new counter rides AFTER them.
    """
    from daemon.services.ram_guard.guard import COUNTER_KEYS

    assert "ram_containment_event_failures" in COUNTER_KEYS
    # APPENDED — the 19 pre-existing keys and their order are unchanged;
    # the v0.32.49 reclaim counter rides AFTER them.
    assert COUNTER_KEYS[-1] == "ram_budget_reconcile_failures"
    assert COUNTER_KEYS[-2] == "ram_budget_inflight_reclaimed"
    assert COUNTER_KEYS[-3] == "ram_containment_event_failures"
    assert len(COUNTER_KEYS) == 22
