"""B1/B2 + the lane-state module: the anti-runaway state machine.

Pins the doubling backoff (cap at 6 h), the productive reset to min
spacing, the idempotence per lane ref, the deadline shapes, the gate
text, the tolerant PD-4a parser, the outcome classifier, the storage
round-trip, and the dispatch-ledger anchor read (rule 6 R3).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlmodel import Session

#: A fixed naive-UTC now for deadline arithmetic.
NOW = datetime(2026, 12, 17, 12, 0, 0)


def _state(**overrides):
    from daemon.services.disk_watchdog.lane_state import LaneState

    base = dict(population="host:/")
    base.update(overrides)
    return LaneState(**base)


def _record(engine, outcome, reclaimed, *, lane_ref, now=NOW, **kw):
    from daemon.services.disk_watchdog.lane_state import record_outcome

    params = dict(
        noop_threshold_bytes=1073741824,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
    )
    params.update(kw)
    return record_outcome(
        engine,
        "host:/",
        lane_ref,
        outcome,
        reclaimed,
        now=now,
        **params,
    )


# ── B1: the doubling backoff, capped ───────────────────────────────────


def test_b1_noop_doubling_and_cap(engine):
    expected = {1: 3600, 2: 7200, 3: 14400, 4: 21600, 5: 21600}
    for n, seconds in expected.items():
        state = _record(engine, "no-op", 0, lane_ref=f"lane-{n}")
        assert state.consecutive_noop_lanes == n
        assert state.next_auto_dispatch_at == (
            NOW + timedelta(seconds=seconds)
        ).isoformat(), f"n={n}"


def test_b1_failed_and_unknown_also_double(engine):
    failed = _record(engine, "failed", 0, lane_ref="lane-f")
    assert failed.consecutive_noop_lanes == 1
    assert failed.next_auto_dispatch_at == (NOW + timedelta(seconds=3600)).isoformat()
    assert failed.last_outcome == "failed"

    unknown = _record(engine, "unknown", 0, lane_ref="lane-u")
    assert unknown.consecutive_noop_lanes == 2
    assert unknown.next_auto_dispatch_at == (NOW + timedelta(seconds=7200)).isoformat()
    assert unknown.last_outcome == "unknown"


# ── B2: productive resets the streak to min spacing ────────────────────


def test_b2_productive_resets_to_min_spacing(engine):
    _record(engine, "no-op", 0, lane_ref="lane-1")
    _record(engine, "no-op", 0, lane_ref="lane-2")
    state = _record(engine, "productive", 2 * 1073741824, lane_ref="lane-3")
    assert state.consecutive_noop_lanes == 0
    assert state.last_outcome == "productive"
    assert state.last_reclaimed_bytes == 2 * 1073741824
    assert state.next_auto_dispatch_at == (NOW + timedelta(seconds=900)).isoformat()


def test_productive_claim_below_threshold_stays_productive(engine):
    """v0.33.21: the productive DOWNGRADE is GONE — a productive claim is
    recorded as claimed (the classifier is the measured-fact gate)."""
    state = _record(engine, "productive", 10, lane_ref="lane-x")
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0


# ── idempotence via last_lane_ref ───────────────────────────────────────


def test_idempotent_on_the_same_lane_ref(engine):
    first = _record(engine, "no-op", 0, lane_ref="lane-1")
    again = _record(engine, "no-op", 0, lane_ref="lane-1")
    assert again == first  # no second increment, no new deadline
    assert again.consecutive_noop_lanes == 1


# ── effective_deadline + gate_reason ───────────────────────────────────


def test_effective_deadline_shapes():
    from daemon.services.disk_watchdog.lane_state import effective_deadline

    productive = _state(
        last_outcome="productive", next_auto_dispatch_at="2026-12-17T12:15:00"
    )
    assert effective_deadline(productive) == ("", "2026-12-17T12:15:00")
    noop = _state(last_outcome="no-op", next_auto_dispatch_at="2026-12-17T13:00:00")
    assert effective_deadline(noop) == ("2026-12-17T13:00:00", "")
    assert effective_deadline(_state()) == ("", "")


def test_gate_reason_text_before_deadline_and_none_after():
    from daemon.services.disk_watchdog.lane_state import gate_reason

    state = _state(
        consecutive_noop_lanes=2,
        last_outcome="no-op",
        next_auto_dispatch_at=(NOW + timedelta(seconds=3600)).isoformat(),
    )
    reason = gate_reason(state, now=NOW)
    assert reason is not None
    assert reason.startswith("anti-runaway spacing: next automatic dispatch not before ")
    assert "(consecutive no-op lanes: 2)" in reason
    assert gate_reason(state, now=NOW + timedelta(seconds=3601)) is None
    # No deadline → open.
    assert gate_reason(_state(), now=NOW) is None
    # Unparseable deadline → open (never bars forever).
    assert gate_reason(_state(next_auto_dispatch_at="garbage"), now=NOW) is None


# ── parse_reclaimed_bytes: every tier ──────────────────────────────────


def test_parse_full_envelope_with_json_content():
    import json

    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    content = json.dumps(
        {
            "success": True,
            "message_id": "m-1",
            "content": json.dumps(
                {"metrics": {"bytes_reclaimed": 2048}, "actions_taken": ["archive"]}
            ),
        }
    )
    assert parse_reclaimed_bytes(content) == (2048, ["archive"])


def test_parse_embedded_json_object():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    text = (
        "Sweep finished. PD-4a: {\"metrics\": {\"bytes_reclaimed\": 99}, "
        "\"actions_taken\": [\"prune\"]} — done."
    )
    assert parse_reclaimed_bytes(text) == (99, ["prune"])


def test_parse_fenced_json_block():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    text = (
        "Report:\n```json\n"
        '{"metrics": {"bytes_reclaimed": 5}, "actions_taken": ["a"]}\n'
        "```\n"
    )
    assert parse_reclaimed_bytes(text) == (5, ["a"])


def test_parse_bare_regex_tiers():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    assert parse_reclaimed_bytes("bytes_reclaimed: 42") == (42, [])
    assert parse_reclaimed_bytes("bytes_reclaimed = 7") == (7, [])
    assert parse_reclaimed_bytes("bytes_reclaimed: 42; actions_taken: [\"x\", \"y\"]") == (
        42,
        ["x", "y"],
    )


def test_parse_missing_returns_none():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    assert parse_reclaimed_bytes("nothing to see here") == (None, [])
    assert parse_reclaimed_bytes("") == (None, [])
    assert parse_reclaimed_bytes(None) == (None, [])


# ── PD-4a split: only deleted bytes are credited ──────────────────────


def test_parse_bytes_deleted_credited():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    # JSON envelope
    import json

    content = json.dumps(
        {"metrics": {"bytes_deleted": 1234}, "actions_taken": ["delete"]}
    )
    assert parse_reclaimed_bytes(content) == (1234, ["delete"])
    # bare regex
    assert parse_reclaimed_bytes("bytes_deleted: 99") == (99, [])


def test_parse_reclaimed_minus_archived_credited():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    import json

    content = json.dumps(
        {
            "metrics": {
                "bytes_reclaimed": 1000,
                "bytes_archived": 400,
            },
            "actions_taken": ["archive"],
        }
    )
    assert parse_reclaimed_bytes(content) == (600, ["archive"])
    # floor at 0
    assert parse_reclaimed_bytes(
        "bytes_reclaimed: 10; bytes_archived: 50"
    ) == (0, [])


def test_parse_bytes_deleted_ignores_archived():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    import json

    content = json.dumps(
        {
            "metrics": {"bytes_deleted": 7, "bytes_archived": 999},
            "actions_taken": ["delete"],
        }
    )
    assert parse_reclaimed_bytes(content) == (7, ["delete"])


def test_parse_legacy_only_bytes_reclaimed_unchanged():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    # legacy-only reports credit the legacy figure verbatim
    assert parse_reclaimed_bytes("bytes_reclaimed: 42") == (42, [])
    assert parse_reclaimed_bytes("bytes_reclaimed = 7") == (7, [])


def test_parse_archived_only_is_never_credited():
    """F5: archived bytes ALONE are NEVER a reclaim — the credit is 0.

    Mutant-proven: with ``_credit_from_values``'s archived-only branch
    changed from ``return 0`` to ``return int(archived)`` this node goes
    RED (the rest of the scoped suite is blind to that mutation).
    """
    import json

    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    # JSON form — the PD-4a metrics block.
    assert parse_reclaimed_bytes(
        json.dumps({"metrics": {"bytes_archived": 500}})
    ) == (0, [])
    # Prose form — the bare-regex tier reads the same key.
    assert parse_reclaimed_bytes("bytes_archived: 500") == (0, [])


# ── classify_outcome ───────────────────────────────────────────────────


def test_classify_outcome():
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    threshold = 1073741824
    assert (
        classify_outcome(threshold, ["archive"], noop_threshold_bytes=threshold)
        == "productive"
    )
    assert (
        classify_outcome(threshold, ["none"], noop_threshold_bytes=threshold)
        == "no-op"
    )
    assert (
        classify_outcome(threshold, [], noop_threshold_bytes=threshold)
        == "no-op"
    )
    assert (
        classify_outcome(threshold - 1, ["archive"], noop_threshold_bytes=threshold)
        == "productive"
    )
    assert (
        classify_outcome(0, ["archive"], noop_threshold_bytes=threshold) == "no-op"
    )
    assert classify_outcome(None, ["archive"], noop_threshold_bytes=threshold) == "no-op"


# ── storage round-trip ────────────────────────────────────────────────


def test_storage_lane_state_roundtrip(engine):
    from daemon.models.disk_watchdog import DiskWatchdogLaneState
    from daemon.services.disk_watchdog import storage

    row = DiskWatchdogLaneState(
        population="host:/",
        consecutive_noop_lanes=3,
        last_lane_ref="lane-9",
        last_outcome="no-op",
        last_reclaimed_bytes=123,
        next_auto_dispatch_at="2026-12-17T15:00:00",
        updated_at="2026-12-17T12:00:00",
    )
    storage.write_lane_state(engine, row)
    read = storage.read_lane_state(engine, "host:/")
    assert read is not None
    assert read.consecutive_noop_lanes == 3
    assert read.last_lane_ref == "lane-9"
    # Upsert, not a second row.
    row.next_auto_dispatch_at = "2026-12-17T16:00:00"
    storage.write_lane_state(engine, row)
    assert storage.read_lane_state(engine, "host:/").next_auto_dispatch_at == (
        "2026-12-17T16:00:00"
    )
    assert storage.read_lane_state(engine, "host:/other") is None


# ── latest_reclaim_lane_anchor (the dispatch-ledger anchor, R3) ───────


def _insert_job(engine, *, message, created_at, admission_state="done", deleted_at=None):
    from daemon.repositories.job_queue.models import JobItem

    row = JobItem(
        agent_id="maintenancer",
        agent_dir="agents/maintenancer",
        message=message,
        admission_state=admission_state,
        created_at=created_at,
        deleted_at=deleted_at,
    )
    with Session(engine) as session:
        session.add(row)
        session.commit()
        session.refresh(row)
    return row


def _stamp(seconds_ago: int) -> str:
    from daemon.services.disk_watchdog import storage

    return (
        datetime.fromisoformat(storage.now_iso())
        - timedelta(seconds=seconds_ago)
    ).isoformat()


def test_ledger_anchor_finds_fresh_terminal_kind_row(engine):
    from daemon.services.disk_watchdog import storage

    row = _insert_job(
        engine, message="sweep the disk\nkind=disk-cleanup", created_at=_stamp(60)
    )
    found = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind="disk-cleanup", window_s=24 * 3600
    )
    assert found is not None
    assert found.job_id == row.job_id
    assert found.created_at == row.created_at


def test_ledger_anchor_ignores_live_rows(engine):
    from daemon.services.disk_watchdog import storage

    _insert_job(
        engine,
        message="sweep the disk\nkind=disk-cleanup",
        created_at=_stamp(60),
        admission_state="active",
    )
    assert (
        storage.latest_reclaim_lane_anchor(
            engine, "host:/", kind="disk-cleanup", window_s=24 * 3600
        )
        is None
    )


def test_ledger_anchor_ignores_expired_and_other_kind(engine):
    from daemon.services.disk_watchdog import storage

    _insert_job(
        engine,
        message="old sweep\nkind=disk-cleanup",
        created_at=_stamp(25 * 3600),
    )
    _insert_job(
        engine, message="wt reclaim\nkind=worktree-reclaim", created_at=_stamp(60)
    )
    assert (
        storage.latest_reclaim_lane_anchor(
            engine, "host:/", kind="disk-cleanup", window_s=24 * 3600
        )
        is None
    )


def test_ledger_anchor_newest_wins(engine):
    from daemon.services.disk_watchdog import storage

    _insert_job(
        engine, message="older\nkind=disk-cleanup", created_at=_stamp(3600)
    )
    newer = _insert_job(
        engine, message="newer\nkind=disk-cleanup", created_at=_stamp(60)
    )
    found = storage.latest_reclaim_lane_anchor(
        engine, "host:/", kind="disk-cleanup", window_s=24 * 3600
    )
    assert found is not None
    assert found.job_id == newer.job_id


def test_ledger_anchor_no_row_is_none(engine):
    from daemon.services.disk_watchdog import storage

    assert (
        storage.latest_reclaim_lane_anchor(
            engine, "host:/", kind="disk-cleanup", window_s=24 * 3600
        )
        is None
    )


# ── notices ────────────────────────────────────────────────────────────


def test_notice_insert_and_latest(engine):
    from daemon.models.disk_watchdog import DiskWatchdogNotice
    from daemon.services.disk_watchdog import storage

    assert (
        storage.latest_notice(engine, kind="critical_human", population="host:/")
        is None
    )
    older = DiskWatchdogNotice(
        kind="critical_human",
        population="host:/",
        notified_at="2026-12-17T00:00:00",
        outcome="sent",
    )
    newer = DiskWatchdogNotice(
        kind="critical_human",
        population="host:/",
        notified_at="2026-12-17T06:00:00",
        outcome="sent",
    )
    owner = DiskWatchdogNotice(
        kind="owner_tap",
        population="host:/",
        subject="inst-1",
        path="/tmp/big",
        size_bytes=500,
        notified_at="2026-12-17T07:00:00",
        outcome="sent",
    )
    assert storage.insert_notice(engine, older) is not None
    assert storage.insert_notice(engine, newer) is not None
    assert storage.insert_notice(engine, owner) is not None

    latest = storage.latest_notice(engine, kind="critical_human", population="host:/")
    assert latest is not None
    assert latest.notified_at == "2026-12-17T06:00:00"
    # Non-empty subject filter applies; empty filters do not.
    assert (
        storage.latest_notice(
            engine, kind="owner_tap", subject="inst-1"
        ).path
        == "/tmp/big"
    )
    assert (
        storage.latest_notice(engine, kind="owner_tap", subject="inst-2")
        is None
    )


import pytest


def test_ledger_anchor_read_failure_raises(engine, monkeypatch):
    """FIX 1: a read failure propagates (no swallow) — re-pinned from
    the old 'returns None' posture."""
    import sqlmodel

    def boom(*_a, **_k):
        raise RuntimeError("ledger unreadable")

    monkeypatch.setattr(sqlmodel, "Session", boom)
    from daemon.services.disk_watchdog import storage

    with pytest.raises(RuntimeError):
        storage.latest_reclaim_lane_anchor(
            engine, "host:/", kind="disk-cleanup", window_s=24 * 3600
        )


def test_fences_barred_on_ledger_read_failure(engine, monkeypatch):
    """FIX 1b: an engine whose read raises makes check_lane_window fail
    closed with 'anchor read failed'."""
    import sqlmodel

    def boom(*_a, **_k):
        raise RuntimeError("ledger unreadable")

    monkeypatch.setattr(sqlmodel, "Session", boom)
    from daemon.services.disk_watchdog.fences import Fences
    from .conftest import watchdog_config

    fences = Fences(engine, watchdog_config())
    ok, next_allowed, view = fences.check_lane_window("disk-cleanup")
    assert ok is False
    assert next_allowed is None
    assert isinstance(view, dict)
    assert isinstance(view.get("error"), str)
    assert view["error"].startswith("anchor read failed")
