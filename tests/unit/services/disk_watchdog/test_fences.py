"""Fence acceptance: rule 6 (24h/population) + rule 3 (typed census)."""

from __future__ import annotations

import pytest
from sqlmodel import Session

from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor
from daemon.repositories.job_queue.models import AdmissionState, JobItem
from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.fences import (
    Fences,
    extract_kind_token,
)

from .conftest import make_sample


def _cfg():
    from .conftest import watchdog_config

    return watchdog_config()


# ── the typed token grammar (the detector anchor, mirrored) ────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("do the thing\nkind=disk-cleanup", "disk-cleanup"),
        ("line1\nline2\nkind=worktree-reclaim", "worktree-reclaim"),
        ("x\n\n\nkind=relay-sweep\n\n", "relay-sweep"),  # trailing blanks
        ("kind=disk-cleanup", "disk-cleanup"),  # single line
        ("do the thing kind=disk-cleanup", None),  # not the final line alone
        ("x\nkind=Disk-Cleanup", None),  # uppercase refused
        ("x\n kind=disk-cleanup", None),  # NO lstrip — leading space
        ("x\nkind=disk_cleanup", None),  # underscore refused
        ("x\nkind=9lane", None),  # digit-first refused
        ("x\nkind=", None),  # empty refused
        ("x\nsome other line", None),
        ("", None),
        (None, None),
    ],
)
def test_extract_kind_token_grammar(text, expected):
    assert extract_kind_token(text) == expected


# ── rule 6: the 24h/population anchor window ───────────────────────────────


def test_no_anchor_admissible(engine):
    fences = Fences(engine, _cfg())
    ok, next_allowed, view = fences.check_lane_window("disk-cleanup")
    assert ok is True
    assert next_allowed is None


def test_second_lane_inside_24h_refused(engine):
    """Rule 6: a lane dispatched for the population inside 24h bars a
    second lane — outright."""
    fences = Fences(engine, _cfg())
    anchor_id = fences.record_anchor("disk-cleanup", "job-0001")
    assert anchor_id is not None
    ok, next_allowed, view = fences.check_lane_window("disk-cleanup")
    assert ok is False
    assert next_allowed is not None
    assert view["lane_ref"] == "job-0001"
    decision = fences.pre_dispatch("disk-cleanup")
    assert decision.admissible is False
    assert "rule 6" in decision.reason_text


def test_different_population_admissible(engine):
    """A DIFFERENT population (a different mount) is admissible."""
    fences = Fences(engine, _cfg())
    fences.record_anchor("disk-cleanup", "job-0001", population="host:/data")
    ok, _, _ = fences.check_lane_window("disk-cleanup")  # population host:/
    assert ok is True


def test_two_kinds_share_the_24h_population_window(engine):
    """FIX-ROUND 1 (minor 1): the 24h window is KIND-AGNOSTIC.

    Rule 6 is "AT MOST ONE reclaim lane per 24h per population" — a
    live ``disk-cleanup`` anchor bars a ``worktree-reclaim`` dispatch
    on the SAME population; a DIFFERENT population stays admissible.
    The anchor row still CARRIES kind (the record)."""
    fences = Fences(engine, _cfg())
    fences.record_anchor("disk-cleanup", "job-0001")  # population host:/
    # Same population, DIFFERENT kind ⇒ barred outright.
    ok, next_allowed, view = fences.check_lane_window("worktree-reclaim")
    assert ok is False
    assert next_allowed is not None
    assert view["kind"] == "disk-cleanup"  # the anchor's ACTUAL kind
    assert view["lane_ref"] == "job-0001"
    # ...and via the composite (rule 3 census is clear here, so rule 6
    # is the sole refusal — the reason names the anchor's kind).
    decision = fences.pre_dispatch("worktree-reclaim")
    assert decision.admissible is False
    assert "rule 6" in decision.reason_text
    assert "disk-cleanup lane" in decision.reason_text
    # A different population remains admissible (kind-agnostic read).
    ok2, _, view2 = fences.check_lane_window(
        "worktree-reclaim", population="host:/data"
    )
    assert ok2 is True
    # And the reverse direction: a worktree-reclaim anchor bars a
    # disk-cleanup dispatch on the same population.
    fences2 = Fences(engine, _cfg())
    fences2.record_anchor("worktree-reclaim", "job-0002")
    ok3, _, view3 = fences2.check_lane_window("disk-cleanup")
    assert ok3 is False
    assert view3["kind"] == "worktree-reclaim"


def test_expired_window_admissible(engine):
    """An anchor older than 24h opens the window again."""
    fences = Fences(engine, _cfg())
    with Session(engine) as session:
        session.add(
            DiskWatchdogLaneAnchor(
                kind="disk-cleanup",
                population="host:/",
                dispatched_at="2026-12-01T00:00:00",  # 12 days old
                lane_ref="job-old",
            )
        )
        session.commit()
    ok, next_allowed, view = fences.check_lane_window("disk-cleanup")
    assert ok is True
    assert view.get("expired") is True


def test_unparseable_anchor_stamp_fails_closed(engine):
    """An anchor whose stamp cannot be parsed is BARRED (fail-closed)."""
    fences = Fences(engine, _cfg())
    with Session(engine) as session:
        session.add(
            DiskWatchdogLaneAnchor(
                kind="disk-cleanup",
                population="host:/",
                dispatched_at="not-a-timestamp",
                lane_ref="job-bad",
            )
        )
        session.commit()
    ok, _, view = fences.check_lane_window("disk-cleanup")
    assert ok is False


def test_anchor_read_failure_fails_closed(engine):
    """An unreadable anchor ledger is BARRED (fail-closed), with the
    error surfaced in the view."""
    fences = Fences(engine, _cfg())

    class _Boom:
        def latest_anchor(self, *_a, **_k):
            raise RuntimeError("ledger unreadable")

        def latest_reclaim_lane_anchor(self, *_a, **_k):
            raise RuntimeError("ledger unreadable")

    monkey = pytest.MonkeyPatch()
    monkey.setattr(
        "daemon.services.disk_watchdog.fences.storage",
        _Boom(),
    )
    try:
        ok, _, view = fences.check_lane_window("disk-cleanup")
    finally:
        monkey.undo()
    assert ok is False
    assert "error" in view


def test_void_anchor_after_failed_dispatch(engine):
    """A dispatch failure must not leave a live anchor (void deletes)."""
    fences = Fences(engine, _cfg())
    anchor_id = fences.record_anchor("disk-cleanup", "job-ghost")
    fences.void_anchor(anchor_id)
    ok, _, _ = fences.check_lane_window("disk-cleanup")
    assert ok is True


# ── rule 3: the typed in-flight census (K4(a), in-process) ─────────────────


def _insert_live_job(engine, message: str, state="queued", job_id=None):
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="worker",
                agent_dir="/agents/worker",
                message=message,
                admission_state=state,
            )
        )
        session.commit()


def test_census_counts_live_kind_rows(engine):
    _insert_live_job(engine, "work\nkind=disk-cleanup", job_id="j1")
    _insert_live_job(engine, "work\nkind=worktree-reclaim", job_id="j2")
    _insert_live_job(engine, "no token here", job_id="j3")
    fences = Fences(engine, _cfg())
    counts, error = fences.census_live_by_kind()
    assert error is None
    assert counts == {"disk-cleanup": 1, "worktree-reclaim": 1}


def test_census_ignores_terminal_rows(engine):
    _insert_live_job(engine, "work\nkind=disk-cleanup", state="done", job_id="j1")
    fences = Fences(engine, _cfg())
    counts, error = fences.census_live_by_kind()
    assert error is None
    assert counts == {}  # a done row is not in-flight


def test_census_silence_is_unknown_never_none(engine):
    """A census that CANNOT be read is UNKNOWN — never "none" — and the
    caller REFUSES."""
    fences = Fences(engine, _cfg())

    class _Boom:
        def census_live_kind_rows(self, *_a, **_k):
            raise RuntimeError("ledger silence")

    monkey = pytest.MonkeyPatch()
    monkey.setattr(
        "daemon.services.disk_watchdog.fences.storage",
        _Boom(),
    )
    try:
        counts, error = fences.census_live_by_kind()
        assert counts == {}
        assert error is not None
        assert "unknown" in error.lower() or "failed" in error.lower()
        ok, view = fences.check_census("disk-cleanup")
        assert ok is False
        assert view["census"] == "unknown"
    finally:
        monkey.undo()


def test_kind_filter_prevents_cross_kind_suppression(engine):
    """A live worktree-reclaim lane does NOT suppress disk-cleanup —
    and vice versa (the kind-filter the project-scoped census lacks)."""
    _insert_live_job(engine, "work\nkind=worktree-reclaim", job_id="j1")
    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is True  # the other kind does not suppress
    assert view["same_kind_live"] == 0
    ok2, view2 = fences.check_census("worktree-reclaim")
    assert ok2 is False  # the same kind DOES suppress
    assert view2["same_kind_live"] == 1


def test_same_kind_live_suppresses_via_pre_dispatch(engine):
    _insert_live_job(engine, "work\nkind=disk-cleanup", job_id="j1")
    fences = Fences(engine, _cfg())
    decision = fences.pre_dispatch("disk-cleanup")
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text


def test_pre_dispatch_refuses_unknown_census_end_to_end(engine):
    """The REAL pre_dispatch (no test-double fences) refuses when the
    census read fails — the K4(a) UNKNOWN⇒REFUSE path end-to-end."""

    def _boom():
        raise RuntimeError("census ledger unreadable")

    fences = Fences(engine, _cfg())
    decision = fences.pre_dispatch("disk-cleanup", live_probe=_boom)
    assert decision.admissible is False
    assert "UNKNOWN" in decision.reason_text
    assert decision.census["census"] == "unknown"


# ── W8 (disk-cleanup-v2): mode gating, anchor source, spacing ─────────────


def _insert_terminal_lane(
    engine,
    *,
    job_id,
    message,
    state="done",
    created_at=None,
):
    """A TERMINAL job row carrying a typed token (the ledger anchor)."""
    from datetime import datetime, timezone

    stamp = created_at or datetime.now(timezone.utc).replace(
        tzinfo=None
    ).isoformat()
    with Session(engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="maintenancer",
                agent_dir="/agents/maintenancer",
                message=message,
                admission_state=state,
                created_at=stamp,
            )
        )
        session.commit()


def _set_backoff(engine, fences, minutes=10):
    from datetime import datetime, timedelta, timezone

    until = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(minutes=minutes)
    ).isoformat()
    storage.set_backoff(engine, fences.population(), until)
    return until


def _record_noop_lane(engine, fences, lane_ref="lane-prev"):
    """Settle a no-op lane → a future anti-runaway deadline."""
    from daemon.services.disk_watchdog import lane_state

    return lane_state.record_outcome(
        engine,
        fences.population(),
        lane_ref,
        "no-op",
        0,
        noop_threshold_bytes=1024,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
    )


def test_manual_skips_rule6(engine):
    """Leader ruling 2: manual bypasses rule 6 at any level."""
    fences = Fences(engine, _cfg())
    fences.record_anchor("disk-cleanup", "job-0001")
    auto = fences.pre_dispatch("disk-cleanup")
    assert auto.admissible is False
    assert "rule 6" in auto.reason_text
    manual = fences.pre_dispatch("disk-cleanup", mode="manual")
    assert manual.admissible is True, manual.reasons
    assert manual.mode == "manual"


def test_manual_skips_spacing_and_post_void_backoff(engine):
    """Manual bypasses BOTH the post-void backoff and the anti-runaway
    spacing deadline (leader ruling 2)."""
    fences = Fences(engine, _cfg())
    _set_backoff(engine, fences)
    _record_noop_lane(engine, fences)
    auto = fences.pre_dispatch("disk-cleanup")
    assert auto.admissible is False
    assert "backoff" in auto.reason_text
    assert "anti-runaway spacing" in auto.reason_text
    manual = fences.pre_dispatch("disk-cleanup", mode="manual")
    assert manual.admissible is True, manual.reasons


def test_manual_still_refused_by_rule3(engine):
    """The one-lane census binds in EVERY mode, manual included."""
    _insert_live_job(engine, "work\nkind=disk-cleanup", job_id="j-live")
    fences = Fences(engine, _cfg())
    manual = fences.pre_dispatch("disk-cleanup", mode="manual")
    assert manual.admissible is False
    assert "rule 3" in manual.reason_text
    assert "in flight" in manual.reason_text or "in-flight" in manual.reason_text


def test_auto_critical_skips_rule6_only(engine):
    """C-modes: auto-critical bypasses rule 6; spacing, post-void backoff
    and rule 3 still apply."""
    fences = Fences(engine, _cfg())
    fences.record_anchor("disk-cleanup", "job-0001")
    critical = fences.pre_dispatch("disk-cleanup", mode="auto-critical")
    assert critical.admissible is True, critical.reasons
    # backoff still applies
    _set_backoff(engine, fences)
    with_backoff = fences.pre_dispatch("disk-cleanup", mode="auto-critical")
    assert with_backoff.admissible is False
    assert "backoff" in with_backoff.reason_text


def test_auto_critical_spacing_still_applies(engine):
    fences = Fences(engine, _cfg())
    _record_noop_lane(engine, fences)
    decision = fences.pre_dispatch("disk-cleanup", mode="auto-critical")
    assert decision.admissible is False
    assert "anti-runaway spacing" in decision.reason_text


def test_timer_and_auto_apply_all_four_gates(engine):
    """Timer and auto are identical at the fence layer: anchor, spacing,
    backoff and census all apply."""
    for mode in ("timer", "auto"):
        fences = Fences(engine, _cfg())
        fences.record_anchor("disk-cleanup", f"job-{mode}")
        decision = fences.pre_dispatch("disk-cleanup", mode=mode)
        assert decision.admissible is False, mode
        assert "rule 6" in decision.reason_text, mode
        assert decision.mode == mode


def test_unknown_mode_refused_fail_closed(engine):
    fences = Fences(engine, _cfg())
    decision = fences.pre_dispatch("disk-cleanup", mode="bogus-mode")
    assert decision.admissible is False
    assert "unknown dispatch mode" in decision.reason_text
    assert "fail-closed" in decision.reason_text


def test_anchor_source_in_the_view(engine):
    fences = Fences(engine, _cfg())
    fences.record_anchor("disk-cleanup", "job-0001")
    ok, _, view = fences.check_lane_window("disk-cleanup")
    assert ok is False
    assert view["anchor_source"] == "anchor-row"
    decision = fences.pre_dispatch("disk-cleanup")
    assert decision.anchor_source == "anchor-row"


def test_newest_of_two_ledger_wins(engine):
    """A ledger lane NEWER than the anchor row is the effective anchor."""
    from datetime import datetime, timedelta, timezone

    fences = Fences(engine, _cfg())
    anchor_id = fences.record_anchor("disk-cleanup", "job-own")
    old = (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5)
    ).isoformat()
    with Session(engine) as session:
        row = session.get(DiskWatchdogLaneAnchor, anchor_id)
        row.dispatched_at = old
        session.add(row)
        session.commit()
    _insert_terminal_lane(
        engine,
        job_id="job-front-door",
        message="reclaim\nkind=disk-cleanup",
    )
    ok, _, view = fences.check_lane_window("disk-cleanup")
    assert ok is False
    assert view["anchor_source"] == "dispatch-ledger"
    assert view["lane_ref"] == "job-front-door"


def test_newest_of_two_anchor_row_wins(engine):
    """A ledger lane OLDER than the anchor row: the anchor row wins."""
    from datetime import datetime, timedelta, timezone

    fences = Fences(engine, _cfg())
    fences.record_anchor("disk-cleanup", "job-own")
    old = (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5)
    ).isoformat()
    _insert_terminal_lane(
        engine,
        job_id="job-old-ledger",
        message="reclaim\nkind=disk-cleanup",
        created_at=old,
    )
    ok, _, view = fences.check_lane_window("disk-cleanup")
    assert ok is False
    assert view["anchor_source"] == "anchor-row"
    assert view["lane_ref"] == "job-own"


def test_unreadable_anchor_refuses_in_every_mode(engine):
    """Design §3: an UNREADABLE anchor ledger is a fail-closed posture, not
    the positive rule-6 gate — it refuses even in manual/auto-critical."""

    class _Boom:
        def latest_anchor(self, *_a, **_k):
            raise RuntimeError("ledger unreadable")

        def latest_reclaim_lane_anchor(self, *_a, **_k):
            raise RuntimeError("ledger unreadable")

    fences = Fences(engine, _cfg())
    monkey = pytest.MonkeyPatch()
    monkey.setattr(
        "daemon.services.disk_watchdog.fences.storage",
        _Boom(),
    )
    try:
        for mode in ("auto", "timer", "auto-critical", "manual"):
            decision = fences.pre_dispatch(
                "disk-cleanup", mode=mode, live_probe=lambda: []
            )
            assert decision.admissible is False, mode
            assert "fail-closed" in decision.reason_text, mode
    finally:
        monkey.undo()


def test_ledger_read_failure_fails_closed(engine):
    """A ledger read failure never reads as "no lane" — BARRED."""

    class _Boom:
        def latest_anchor(self, *_a, **_k):
            return None

        def latest_reclaim_lane_anchor(self, *_a, **_k):
            raise RuntimeError("ledger unreadable")

    fences = Fences(engine, _cfg())
    monkey = pytest.MonkeyPatch()
    monkey.setattr(
        "daemon.services.disk_watchdog.fences.storage",
        _Boom(),
    )
    try:
        ok, _, view = fences.check_lane_window("disk-cleanup")
    finally:
        monkey.undo()
    assert ok is False
    assert "error" in view


def test_ledger_rule_is_kind_filtered(engine):
    """Design §6 asymmetry: the LEDGER anchor is kind-filtered (a
    worktree-reclaim ledger lane does not bar a disk-cleanup request)
    while the anchor ROW stays kind-agnostic."""
    fences = Fences(engine, _cfg())
    _insert_terminal_lane(
        engine,
        job_id="job-wt",
        message="reclaim\nkind=worktree-reclaim",
    )
    # Ledger kind-filtered: a disk-cleanup request is NOT barred by it.
    ok, _, view = fences.check_lane_window("disk-cleanup")
    assert ok is True
    assert view == {} or view.get("expired")
    # The anchor ROW remains kind-agnostic: a worktree-reclaim anchor row
    # DOES bar a disk-cleanup request.
    fences.record_anchor("worktree-reclaim", "job-anchor-wt")
    ok2, _, view2 = fences.check_lane_window("disk-cleanup")
    assert ok2 is False
    assert view2["kind"] == "worktree-reclaim"
    assert view2["anchor_source"] == "anchor-row"
