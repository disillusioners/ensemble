"""The TRIGGER MATRIX at the fence layer (disk-cleanup-v2 design §0/§2/§14).

The matrix, implemented exactly as the Emperor stated it:

| Trigger | mode | rule 6 | backoff/spacing | rule 3 |
|---|---|---|---|---|
| Manual run-now | ``manual`` | BYPASS | BYPASS | APPLIES |
| Hourly timer | ``timer`` | APPLIES | APPLIES | APPLIES |
| Metric event >= 95% | ``auto-critical`` | BYPASS | APPLIES | APPLIES |
| Cap-level tick | ``auto`` | APPLIES | APPLIES | APPLIES |

Cases M1–M6 (manual), T1–T6 (timer), C1–C3 (auto-critical), A1–A3
(auto). C4 (a single sample at >= critical does NOT fire) is an
evaluator-level case living in ``test_evaluator.py``
(``test_critical_single_sample_does_not_fire``).

Ground truth per test: a real in-memory SQLite engine (the package
conftest), anchors written via ``storage.insert_anchor``, live carriers
via the ``live_probe`` census seam, and the spacing deadline via
``lane_state.record_outcome``.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session

from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor
from daemon.services.disk_watchdog import lane_state, storage
from daemon.services.disk_watchdog.fences import Fences

from .conftest import watchdog_config

KIND = "disk-cleanup"


def _cfg():
    return watchdog_config()


def _fences(engine):
    return Fences(engine, _cfg())


def _insert_anchor(engine, *, kind=KIND, lane_ref="job-anchor-1", hours_ago=0):
    from datetime import datetime, timedelta, timezone

    stamp = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(hours=hours_ago)
    ).isoformat()
    storage.insert_anchor(
        engine,
        DiskWatchdogLaneAnchor(
            kind=kind,
            population="host:/",
            dispatched_at=stamp,
            lane_ref=lane_ref,
        ),
    )


def _live_probe(*, kind=KIND, message=None):
    """The census seam: one live carrier of ``kind``."""

    def _probe():
        return [
            storage.CensusCarrier(
                carrier_id=f"job:live-{kind}",
                source_table="job_queue_items",
                instance_id="inst-live",
                message=message if message is not None else f"lane\nkind={kind}",
            )
        ]

    return _probe


def _no_live_probe():
    return []


def _set_spacing(engine, fences, *, minutes_ahead=60, lane_ref="lane-prev"):
    """Record a no-op lane → a future anti-runaway deadline."""
    lane_state.record_outcome(
        engine,
        fences.population(),
        lane_ref,
        "no-op",
        0,
        noop_threshold_bytes=1024,
        base_s=minutes_ahead * 60,
        cap_s=6 * 3600,
        min_spacing_s=900,
    )


def _set_backoff(engine, fences, *, minutes=10):
    from datetime import datetime, timedelta, timezone

    until = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(minutes=minutes)
    ).isoformat()
    storage.set_backoff(engine, fences.population(), until)


# ── M1–M6: the manual trigger (mode="manual") ─────────────────────────────


def test_m1_manual_fresh_anchor_and_spacing_do_not_bar(engine):
    """M1: manual dispatches at any level; a fresh anchor AND an active
    spacing deadline do NOT bar it."""
    fences = _fences(engine)
    _insert_anchor(engine)
    _set_spacing(engine, fences)
    decision = fences.pre_dispatch(KIND, mode="manual", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons
    assert decision.mode == "manual"


def test_m2_manual_live_same_kind_lane_refused(engine):
    """M2: the one-lane census binds even for manual."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text
    assert "in-flight" in decision.reason_text


def test_m3_manual_ignores_post_void_backoff(engine):
    """M3: manual bypasses the post-void backoff too (leader ruling 2)."""
    fences = _fences(engine)
    _set_backoff(engine, fences)
    auto = fences.pre_dispatch(KIND, mode="auto", live_probe=_no_live_probe)
    assert auto.admissible is False
    assert "backoff" in auto.reason_text
    manual = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_no_live_probe
    )
    assert manual.admissible is True, manual.reasons


def test_m4_manual_live_lane_with_other_kind_is_not_suppressed(engine):
    """M4: a live DIFFERENT-kind lane never suppresses (the census is
    kind-filtered) — manual dispatches."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_live_probe(kind="worktree-reclaim")
    )
    assert decision.admissible is True, decision.reasons


def test_m5_manual_no_anchor_no_spacing_admissible(engine):
    """M5: the plain manual request over an empty fence state."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="manual", live_probe=_no_live_probe)
    assert decision.admissible is True
    assert decision.anchor_source == ""


def test_m6_manual_live_lane_refused_even_with_fresh_anchor(engine):
    """M6: in-flight always wins in manual mode (one lane in flight)."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text
    # rule 6 (the anchor) is NOT among the reasons for manual
    assert "rule 6" not in decision.reason_text


# ── T1–T6: the timer trigger (mode="timer") ────────────────────────────────


def test_t1_timer_clean_state_admissible(engine):
    """T1: timer, below cap, no lane, no anchor → dispatch."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons
    assert decision.mode == "timer"


def test_t2_timer_fresh_anchor_refused(engine):
    """T2: the 24 h rule applies unchanged to the timer."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "rule 6" in decision.reason_text


def test_t3_timer_live_lane_refused(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="timer", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text


def test_t4_timer_spacing_deadline_refused(engine):
    """T4: the anti-runaway spacing deadline bars the timer too."""
    fences = _fences(engine)
    _set_spacing(engine, fences)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "anti-runaway spacing" in decision.reason_text


def test_t5_timer_post_void_backoff_refused(engine):
    """T5: the post-void backoff bars the timer too."""
    fences = _fences(engine)
    _set_backoff(engine, fences)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "backoff" in decision.reason_text


def test_t6_timer_expired_deadlines_admissible(engine):
    """T6: an EXPIRED spacing deadline and an EXPIRED backoff do not bar."""
    from datetime import datetime, timedelta, timezone

    fences = _fences(engine)
    past = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(minutes=5)
    ).isoformat()
    storage.set_backoff(engine, fences.population(), past)
    lane_state.record_outcome(
        engine,
        fences.population(),
        "lane-old",
        "no-op",
        0,
        noop_threshold_bytes=1024,
        base_s=60,
        cap_s=60,
        min_spacing_s=60,
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(minutes=30),
    )
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons


# ── C1–C3: the metric event (mode="auto-critical") ────────────────────────


def test_c1_auto_critical_fresh_anchor_admissible(engine):
    """C1: the metric path bypasses rule 6 (a fresh anchor does not bar)."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(
        KIND, mode="auto-critical", live_probe=_no_live_probe
    )
    assert decision.admissible is True, decision.reasons
    # The view is still honest about the anchor it saw.
    assert decision.anchor_source == "anchor-row"


def test_c2_auto_critical_no_anchor_admissible(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="auto-critical", live_probe=_no_live_probe
    )
    assert decision.admissible is True, decision.reasons


def test_c3_auto_critical_live_lane_refused(engine):
    """C3: the census still binds on the metric path."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="auto-critical", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text


# ── A1–A3: the cap-level evaluator trigger (mode="auto") ──────────────────


def test_a1_auto_no_anchor_admissible(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons


def test_a2_auto_fresh_anchor_refused(engine):
    """A2: rule 6 as today on the cap-level path."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "rule 6" in decision.reason_text


def test_a3_auto_live_lane_refused(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=_live_probe())
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text
