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


def _cfg() -> WatchdogConfig:
    return WatchdogConfig(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )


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
