"""Tests for :mod:`daemon.services.peak_hours`."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from daemon import constants
from daemon.services import peak_hours as ph


SYSTEM_DEFAULT_PID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"


@pytest.fixture(autouse=True)
def _reset():
    original = constants.SYSTEM_DEFAULT_PROJECT_ID
    constants.SYSTEM_DEFAULT_PROJECT_ID = SYSTEM_DEFAULT_PID
    ph.reset_for_tests()
    yield
    ph.reset_for_tests()
    constants.SYSTEM_DEFAULT_PROJECT_ID = original


def _make_provider(mapping):
    """Return a provider callable whose repo.get_metadata reads from mapping."""
    repo = MagicMock()

    def get_metadata(pid, key):
        return mapping.get(key, None)

    repo.get_metadata = MagicMock(side_effect=get_metadata)
    return lambda: repo, repo


# ── PeakWindow / is_within_peak_window ─────────────────────────────────────


def test_edges_inside_outside():
    w = ph.PeakWindow(start=12, end=20, tz_offset=7, source="metadata")
    tz = timezone(timedelta(hours=7))
    # start edge: 12:00 in, 11:59 out
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 12, 0, tzinfo=tz)) is True
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 11, 59, tzinfo=tz)) is False
    # end edge: 19:59 in, 20:00 out
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 19, 59, tzinfo=tz)) is True
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 20, 0, tzinfo=tz)) is False


def test_tz_honoured():
    # Same UTC instant inside in GMT+7 window, outside as UTC wall-clock window.
    instant = datetime(2026, 1, 1, 5, 0, tzinfo=timezone.utc)  # 12:00 GMT+7
    w7 = ph.PeakWindow(start=12, end=20, tz_offset=7, source="metadata")
    assert ph.is_within_peak_window(w7, instant) is True
    w0 = ph.PeakWindow(start=12, end=20, tz_offset=0, source="metadata")
    assert ph.is_within_peak_window(w0, instant) is False  # 05:00 UTC not in 12-20
    # reverse
    instant2 = datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)  # 15:00 UTC, 22:00 GMT+7
    assert ph.is_within_peak_window(w0, instant2) is True
    assert ph.is_within_peak_window(w7, instant2) is False


def test_midnight_wrap():
    w = ph.PeakWindow(start=22, end=6, tz_offset=0, source="metadata")
    tz = timezone.utc
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 23, 59, tzinfo=tz)) is True
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 5, 59, tzinfo=tz)) is True
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 6, 0, tzinfo=tz)) is False
    assert ph.is_within_peak_window(w, datetime(2026, 1, 1, 21, 59, tzinfo=tz)) is False


def test_start_eq_end_never_peak():
    w = ph.PeakWindow(start=12, end=12, tz_offset=0, source="metadata")
    for h in range(24):
        assert ph.is_within_peak_window(w, datetime(2026, 1, 1, h, 0, tzinfo=timezone.utc)) is False


# ── resolve_peak_window ───────────────────────────────────────────────────


def test_absent_returns_none():
    provider, repo = _make_provider({})
    ph.configure(project_repository_provider=provider)
    assert ph.resolve_peak_window() is None


def test_partial_returns_none():
    provider, repo = _make_provider({ph.PEAK_HOURS_START_KEY: 12})
    ph.configure(project_repository_provider=provider)
    assert ph.resolve_peak_window() is None


def test_unparsable_returns_none():
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: "x",
        ph.PEAK_HOURS_END_KEY: 20,
        ph.PEAK_HOURS_TZ_KEY: 7,
    })
    ph.configure(project_repository_provider=provider)
    assert ph.resolve_peak_window() is None


def test_provider_raises_returns_none_no_exc():
    def provider():
        raise RuntimeError("boom")

    ph.configure(project_repository_provider=provider)
    assert ph.resolve_peak_window() is None


def test_provider_unconfigured_returns_none():
    ph.reset_for_tests()
    assert ph.resolve_peak_window() is None


def test_provider_returns_all_three():
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 9,
        ph.PEAK_HOURS_END_KEY: 17,
        ph.PEAK_HOURS_TZ_KEY: 3,
    })
    ph.configure(project_repository_provider=provider)
    w = ph.resolve_peak_window()
    assert w is not None
    assert (w.start, w.end, w.tz_offset, w.source) == (9, 17, 3, "metadata")


def test_ttl_cache_provider_called_once():
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 9,
        ph.PEAK_HOURS_END_KEY: 17,
        ph.PEAK_HOURS_TZ_KEY: 3,
    })
    call_count = {"n": 0}

    def counting_provider():
        call_count["n"] += 1
        return provider()

    ph.configure(project_repository_provider=counting_provider)
    ph.resolve_peak_window()
    ph.resolve_peak_window()
    assert call_count["n"] == 1
    ph.invalidate()
    ph.resolve_peak_window()
    assert call_count["n"] == 2


# ── evaluate_peak_admission ────────────────────────────────────────────────


def test_absent_window_admit():
    provider, repo = _make_provider({})
    ph.configure(project_repository_provider=provider)
    v = ph.evaluate_peak_admission()
    assert v.hold is False
    assert v.decision == "admit"
    assert v.reason == "none"
    assert v.window is None
    assert v.local_hour is None
    assert v.hold_streak_seconds == 0


def test_peak_hold():
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 0,
        ph.PEAK_HOURS_END_KEY: 24 if False else 23,
        ph.PEAK_HOURS_TZ_KEY: 0,
    })
    # end 23 means peak 0..22; use 0-24 impossible; make window 0-23 covers 0..22. Use 0-23.
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 0,
        ph.PEAK_HOURS_END_KEY: 23,
        ph.PEAK_HOURS_TZ_KEY: 0,
    })
    ph.configure(project_repository_provider=provider)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    v = ph.evaluate_peak_admission(now)
    assert v.hold is True
    assert v.decision == "hold"
    assert v.reason == "peak_hours"


def test_streak_override_injected_clock():
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 0,
        ph.PEAK_HOURS_END_KEY: 23,
        ph.PEAK_HOURS_TZ_KEY: 0,
    })
    base = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    clock_calls = {"i": 0}
    times = [base, base + timedelta(seconds=ph.MAX_CONTINUOUS_HOLD_SECONDS)]

    def clock():
        i = clock_calls["i"]
        clock_calls["i"] = min(i + 1, len(times) - 1)
        return times[i]

    ph.configure(project_repository_provider=provider, clock=clock)
    # first eval starts streak
    v1 = ph.evaluate_peak_admission()
    assert v1.reason == "peak_hours"
    # second eval spans >=86400 -> override
    v2 = ph.evaluate_peak_admission()
    assert v2.reason == "peak_hold_overridden"
    assert v2.decision == "admit"
    assert v2.hold is False


def test_streak_resets_on_out_of_peak():
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 12,
        ph.PEAK_HOURS_END_KEY: 13,
        ph.PEAK_HOURS_TZ_KEY: 0,
    })
    in_peak = datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc)
    out_peak = datetime(2026, 1, 1, 14, 0, tzinfo=timezone.utc)
    ph.configure(project_repository_provider=provider)
    ph.evaluate_peak_admission(in_peak)
    # out-of-peak resets
    v = ph.evaluate_peak_admission(out_peak)
    assert v.reason == "none"
    # streak reset -> hold_streak 0
    assert v.hold_streak_seconds == 0


# ── is_peak_gated_queue ───────────────────────────────────────────────────


class _Q:
    def __init__(self, name):
        self.queue_name = name


def test_is_peak_gated_queue():
    assert ph.is_peak_gated_queue("system_background_queue") is True
    assert ph.is_peak_gated_queue("other") is False
    assert ph.is_peak_gated_queue(_Q("system_background_queue")) is True
    assert ph.is_peak_gated_queue(_Q("x")) is False
    assert ph.is_peak_gated_queue(None) is False
    assert ph.is_peak_gated_queue(123) is False


# ── emit_peak_receipt ─────────────────────────────────────────────────────


def test_receipt_hold_and_admit(caplog):
    provider, repo = _make_provider({
        ph.PEAK_HOURS_START_KEY: 12,
        ph.PEAK_HOURS_END_KEY: 13,
        ph.PEAK_HOURS_TZ_KEY: 7,
    })
    ph.configure(project_repository_provider=provider)
    now = datetime(2026, 1, 1, 12, 30, tzinfo=timezone(timedelta(hours=7)))
    v_hold = ph.evaluate_peak_admission(now)
    # force an admit verdict with window none by absent mapping
    provider2, _ = _make_provider({})
    ph.configure(project_repository_provider=provider2)
    v_admit = ph.evaluate_peak_admission(now)

    caplog.set_level(logging.INFO)
    ph.emit_peak_receipt(logging.getLogger("t"), verdict=v_hold, gate="queue_a", job_id="j1", project_id="p1")
    ph.emit_peak_receipt(logging.getLogger("t"), verdict=v_admit, gate="claim")
    # find lines
    lines = [r.getMessage() for r in caplog.records if "peak_admission_decided" in r.getMessage()]
    assert len(lines) >= 2
    assert "gate=queue_a" in lines[0]
    assert "job_id=j1" in lines[0]
    assert "project_id=p1" in lines[0]
    # field order check
    assert lines[0].index("gate=") < lines[0].index("decision=") < lines[0].index("reason=") < lines[0].index("window=") < lines[0].index("tz_offset=") < lines[0].index("local_hour=") < lines[0].index("job_id=") < lines[0].index("project_id=")
    # admit without identity renders "-"
    assert "job_id=-" in lines[1]
    assert "project_id=-" in lines[1]


# ── coherence pins ────────────────────────────────────────────────────────


def test_coherence_pins():
    import re
    # blueprint_scan_service
    bss = open("daemon/services/blueprint_scan_service.py").read()
    assert 'blueprint_peak_hours_start' in bss
    # settings
    st = open("daemon/routers/settings.py").read()
    assert ph.PEAK_HOURS_START_KEY in st
    assert ph.PEAK_HOURS_END_KEY in st
    assert ph.PEAK_HOURS_TZ_KEY in st
    # RESERVED
    from daemon.services.job_queue_mgmt_service import RESERVED_QUEUE_NAMES
    assert ph.PEAK_GATED_QUEUE_NAME in RESERVED_QUEUE_NAMES
    # key equality with literals
    import re as _re
    for path in ("daemon/services/blueprint_scan_service.py", "daemon/routers/settings.py"):
        txt = open(path).read()
        assert '"%s"' % ph.PEAK_HOURS_START_KEY in txt
        assert '"%s"' % ph.PEAK_HOURS_END_KEY in txt
        assert '"%s"' % ph.PEAK_HOURS_TZ_KEY in txt
