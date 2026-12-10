"""Unit tests for the VELOCITY trigger.

Two artifacts are under test:

* ``scripts/maintenance/disk_velocity.py`` — the VELOCITY / BAND math (pure
  functions, no I/O).  The math is where the three laws live: a BAND and
  never a point, NO RATE FROM ONE INTERVAL, and the action selects on BYTES.
* ``scripts/maintenance/disk_inflight_detector.py`` — the WIRING: the
  free-bytes sample, the state-file history, the event-input surface, and
  the emitted verdict.

THE TWO FIXTURES THIS FILE OWNS
-------------------------------
**FIXTURE 1 — the single-sample runway.**  A rate quoted off ONE interval at
09:16Z is the shape the defect had: the detector must compute a rate from
``>= N`` samples over a stated window and report the BAND.  The fixture
constructs the single-sample case and asserts the band is ``None``
(UNKNOWN — never a point estimate), constructs the multi-sample case and
asserts the band is populated and spans the expected spread, and asserts the
emitted output STATES the window and the sample count.

**FIXTURE 8 — the df sawtooth / delete-lag gap.**  The same event read over
one window looks like 7.63 GiB/h and read over another looks like 1.26 GiB/h
net, and one 209-second window moved -143 KB net.  The fixture builds that
series and asserts the band (NOT a point), that the fastest SINGLE-INTERVAL
quote is NOT what the band reports (the discriminating assertion: an
implementation that allowed a one-interval rate would report 7.63 GiB/h and
this test goes RED), and that the window and the sample count are present in
the output.

No test touches a database: the adapter seam is injected with a fake, and
the state file always lives under ``tmp_path``.  The ambient ``DATABASE_URL``
/ ``POSTGRES_*`` env is scrubbed per-variable (bash does not glob env names,
so ``env -u POSTGRES_*`` is a silent NO-OP).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
VELOCITY_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_velocity.py"
DETECTOR_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_inflight_detector.py"

MIB = 1024 ** 2
GIB = 1024 ** 3


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # register BEFORE exec: the dataclass decorator resolves cls.__module__
    # through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


velocity = _load(VELOCITY_PATH, "disk_velocity_under_test")
detector = _load(DETECTOR_PATH, "disk_inflight_detector_velocity_under_test")

#: The instant the fixtures are anchored at (2026-12-05, 09:16Z).
BASE = datetime(2026, 12, 5, 9, 16, tzinfo=timezone.utc)


# ─────────────────────────────────────────────────────────────────────────────
# The sawtooth series (FIXTURE 8's data)
# ─────────────────────────────────────────────────────────────────────────────

def _sawtooth_samples() -> list[Any]:
    """THE df SAWTOOTH — the 2026-12-05 shape, in bytes.

    Six samples over 4 h:

    * a fast 1-hour fall whose SINGLE-INTERVAL rate reads 7.63 GiB/h (the
      quote the defect would have published);
    * a slow second half-hour;
    * a 209-second window that moved -143 KiB net (the delete-lag gap);
    * a slow decline;
    * a recovery, so the NET over the whole 4 h reads 1.26 GiB/h.

    The same event, two honest rates.  That spread IS the band.
    """
    base = 72_000 * MIB
    rows = [
        (0, base),
        (3600, base - 7812 * MIB),                       # 7.63 GiB/h over ONE interval
        (5400, base - 9812 * MIB),
        (5609, base - 9812 * MIB - 143 * 1024),           # the 209-second gap: -143 KiB net
        (9009, base - 10312 * MIB),
        (14400, base - 5161 * MIB),                      # the NET over 4 h: 1.26 GiB/h
    ]
    return [
        velocity.Sample(BASE + timedelta(seconds=offset), free_bytes=value)
        for offset, value in rows
    ]


def _sawtooth_rows() -> list[dict[str, Any]]:
    """The same series as STATE ROWS (what the state file carries)."""
    return [
        {"sampled_at": sample.sampled_at.isoformat(), "free_bytes": sample.free_bytes}
        for sample in _sawtooth_samples()
    ]


def _apparent_single_interval_rate() -> float:
    """The rate a ONE-INTERVAL implementation would have published (7.63 GiB/h)."""
    series = _sawtooth_samples()
    drop = series[0].free_bytes - series[1].free_bytes
    span_s = (series[1].sampled_at - series[0].sampled_at).total_seconds()
    return drop / span_s * 3600.0


def _delete_lag_interval_rate() -> float:
    """The rate of the 209-second delete-lag window (-143 KiB net)."""
    series = _sawtooth_samples()
    drop = series[2].free_bytes - series[3].free_bytes
    span_s = (series[3].sampled_at - series[2].sampled_at).total_seconds()
    return drop / span_s * 3600.0


def _burst_samples() -> list[Any]:
    """A SUSTAINED burst: the peak holds across TWO intervals (7.6 GiB/h)."""
    base = 72_000 * MIB
    rows = [
        (0, base),
        (1800, base - int(3.8 * GIB)),
        (3600, base - int(7.6 * GIB)),
        (5400, base - int(7.6 * GIB)),
    ]
    return [
        velocity.Sample(BASE + timedelta(seconds=offset), free_bytes=value)
        for offset, value in rows
    ]


# ─────────────────────────────────────────────────────────────────────────────
# The detector harness
# ─────────────────────────────────────────────────────────────────────────────

class _EmptyAdapter:
    """An adapter with NO rows: the detector's verdict is the velocity block."""

    def __enter__(self) -> "_EmptyAdapter":
        return self

    def __exit__(self, *exc_info) -> None:
        return None

    def verify_database_name(self) -> str:
        return "fixture_db"

    def list_rows(self, scope) -> list[Any]:
        return []

    def fetch_messages(self, row) -> list[Any]:
        return []


def _sampler(free_bytes: int, used_bytes: int, pct: float = 50.0):
    """A patched ONE-sampler that carries bytes (the real seam does too)."""

    def sampler(path: str):
        return detector.DiskUsagePct(
            pct,
            free_bytes=free_bytes,
            used_bytes=used_bytes,
            total_bytes=free_bytes + used_bytes,
            avail_bytes=free_bytes,
        )

    return sampler


def _run_detector(
    tmp_path: Path,
    monkeypatch,
    capsys,
    *,
    samples: list[dict[str, Any]] | None = None,
    events: Any = None,
    free_bytes: int = 40 * GIB,
    used_bytes: int = 60 * GIB,
    now: str = "2026-12-05T13:20:00+00:00",
    extra_args: tuple[str, ...] = (),
    state_seed: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], Path]:
    """Run the detector CLI with a fake adapter; return (payload, state path)."""
    for key in ("DATABASE_URL", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))

    state = tmp_path / "state.json"
    if state_seed is not None:
        detector.write_state(str(state), state_seed)
    elif samples is not None:
        detector.write_state(str(state), {
            "sampled_at": samples[-1]["sampled_at"],
            "disk_pct": 50.0,
            "samples": samples,
        })

    events_path = tmp_path / "events.json"
    if events is not None:
        events_path.write_text(json.dumps(events), encoding="utf-8")

    monkeypatch.setattr(detector, "disk_usage_pct", _sampler(free_bytes, used_bytes))

    argv = [
        "--db-url", "postgresql://u:p@localhost:5432/fixture_db",
        "--allow-db", "fixture_db",
        "--state-file", str(state),
        "--events-file", str(events_path),
        "--now", now,
        *extra_args,
    ]
    code = detector.main(argv, adapter_factory=lambda dsn: _EmptyAdapter())
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    return payload, state


# ─────────────────────────────────────────────────────────────────────────────
# The constants (an unstated constant is a number somebody will "fix")
# ─────────────────────────────────────────────────────────────────────────────

def test_the_velocity_constants_are_pinned():
    assert velocity.VELOCITY_CONTRACT_VERSION == "disk-velocity/v1"
    assert velocity.VELOCITY_WINDOW_S == 6 * 3600
    assert velocity.VELOCITY_MIN_SAMPLES == 4
    assert velocity.VELOCITY_MIN_SUSTAINED_INTERVALS == 2
    assert velocity.VELOCITY_SAMPLING_CADENCE_S == 3600
    assert velocity.VELOCITY_REFERENCE_PEAK_GIB_PER_H == 13.9
    assert velocity.VELOCITY_TRIGGER_HEADROOM_FACTOR == 0.5
    assert velocity.VELOCITY_TRIGGER_RATE_GIB_PER_H == pytest.approx(6.95)
    assert velocity.VELOCITY_TRIGGER_BYTES == int(6.95 * GIB)
    assert velocity.VELOCITY_TRIGGER_HORIZON_S == 6 * 3600


def test_the_trigger_rate_is_derived_from_the_measured_peak():
    """The trigger threshold is DERIVED from the reference peak + headroom."""
    assert velocity.VELOCITY_TRIGGER_RATE_GIB_PER_H == pytest.approx(
        velocity.VELOCITY_REFERENCE_PEAK_GIB_PER_H * velocity.VELOCITY_TRIGGER_HEADROOM_FACTOR
    )


def test_the_window_holds_several_cadences():
    """The window must hold MORE THAN the sample floor at the cadence."""
    samples_at_cadence = velocity.VELOCITY_WINDOW_S // velocity.VELOCITY_SAMPLING_CADENCE_S + 1
    assert samples_at_cadence >= velocity.VELOCITY_MIN_SAMPLES + 1


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURE 1 — the single-sample runway
# ─────────────────────────────────────────────────────────────────────────────

def test_fix1_one_sample_yields_no_rate_at_all():
    """FIXTURE 1: a rate off ONE sample is UNKNOWN, never a point."""
    assert velocity.compute_rate_band([velocity.Sample(BASE, 72_000 * MIB)]) is None


def test_fix1_one_interval_yields_no_rate_at_all():
    """FIXTURE 1: a rate computed from ONE interval is FORBIDDEN."""
    series = _sawtooth_samples()[:2]
    assert velocity.compute_rate_band(series) is None


def test_fix1_three_samples_are_still_below_the_floor():
    """FIXTURE 1: below the sample floor the rate stays unknown."""
    assert velocity.compute_rate_band(_sawtooth_samples()[:3]) is None


def test_fix1_the_multi_sample_case_yields_a_band_with_its_evidence():
    """FIXTURE 1: the multi-sample case yields a POPULATED band that spans
    the expected spread, and it carries the window and the sample count."""
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None, "the multi-sample case must produce a band"
    assert band.low_bytes_per_hour < band.high_bytes_per_hour, "a band, not a point"
    assert band.is_point is False
    assert band.sample_count == 6
    assert band.window_s == velocity.VELOCITY_WINDOW_S
    payload = band.as_dict()
    assert payload["window_s"] == velocity.VELOCITY_WINDOW_S
    assert payload["sample_count"] == 6
    assert payload["interval_count"] == 5


def test_fix1_the_emitted_output_states_the_window_and_the_sample_count(
    tmp_path, monkeypatch, capsys
):
    """FIXTURE 1: the OUTPUT states the window and the sample count."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=_sawtooth_rows(),
        free_bytes=72_000 * MIB - 5161 * MIB,
        used_bytes=60 * GIB,
    )
    block = payload["velocity"]
    assert block["status"] == "measured"
    assert block["window_s"] == velocity.VELOCITY_WINDOW_S
    assert block["window_hours"] == 6.0
    assert block["min_samples_required"] == velocity.VELOCITY_MIN_SAMPLES
    # the history (6) PLUS the current sample: the window ends at NOW.
    assert block["sample_count"] == 7
    assert block["band"] is not None
    assert block["band"]["window_s"] == velocity.VELOCITY_WINDOW_S
    assert block["band"]["sample_count"] == 7


def test_fix1_a_single_sample_runway_leaves_the_band_unknown(
    tmp_path, monkeypatch, capsys
):
    """FIXTURE 1: the detector with a ONE-sample runway says UNKNOWN."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=[{"sampled_at": BASE.isoformat(), "free_bytes": 72_000 * MIB}],
        now="2026-12-05T09:20:00+00:00",
    )
    block = payload["velocity"]
    assert block["status"] == "insufficient_samples"
    assert block["band"] is None
    assert block["sample_count"] == 2
    assert block["window_s"] == velocity.VELOCITY_WINDOW_S
    # the level trigger is untouched by the unknown velocity
    assert payload["action_needed"] is False
    assert payload["suppression_reason"] != "velocity_trigger"


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURE 8 — the df sawtooth / delete-lag gap
# ─────────────────────────────────────────────────────────────────────────────

def test_fix8_the_sawtooth_yields_a_band_not_a_point():
    """FIXTURE 8: the band spans the spread; it is NOT a point."""
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None
    # the NET end: 5161 MiB over 4 h = 1.26 GiB/h
    assert band.low_bytes_per_hour == pytest.approx(1.26 * GIB, rel=0.01)
    # the PEAK SUSTAINED end: 9812 MiB over 1.5 h = 6.39 GiB/h
    assert band.high_bytes_per_hour == pytest.approx(6.389 * GIB, rel=0.01)
    assert band.high_bytes_per_hour > band.low_bytes_per_hour
    assert band.is_point is False


def test_fix8_the_single_interval_quote_is_not_the_band():
    """FIXTURE 8: the DISCRIMINATING assertion.

    An implementation that allowed a ONE-INTERVAL rate would publish
    7.63 GiB/h.  The band must NOT: the peak leg spans at least two
    adjacent intervals, so the reported high is strictly BELOW the
    single-interval quote.  This is the assertion that goes RED when the
    floor is weakened.
    """
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None
    apparent = _apparent_single_interval_rate()
    assert apparent == pytest.approx(7.63 * GIB, rel=0.01)
    assert band.high_bytes_per_hour < apparent, (
        "the band published a one-interval rate — the floor was weakened"
    )


def test_fix8_the_delete_lag_window_is_not_the_band_either():
    """FIXTURE 8: the 209-second window moved -143 KiB net; it is NOT the rate."""
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None
    lag_rate = _delete_lag_interval_rate()
    assert lag_rate < 0.01 * GIB
    assert band.low_bytes_per_hour > lag_rate
    assert band.high_bytes_per_hour > lag_rate


def test_fix8_the_rate_claim_states_its_window_and_sample_count():
    """FIXTURE 8: a rate claim states its WINDOW and its SAMPLE COUNT."""
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None
    payload = band.as_dict()
    assert payload["window_s"] == 21600
    assert payload["sample_count"] == 6
    assert payload["interval_count"] == 5
    # both ends are present — a band, never a point
    assert payload["low_gib_per_hour"] > 0
    assert payload["high_gib_per_hour"] > payload["low_gib_per_hour"]


def test_fix8_the_emitted_output_states_the_window_and_the_sample_count(
    tmp_path, monkeypatch, capsys
):
    """FIXTURE 8: the emitted output carries the window and the sample count."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=_sawtooth_rows(),
        free_bytes=72_000 * MIB - 5161 * MIB,
    )
    block = payload["velocity"]
    assert block["band"] is not None
    assert block["band"]["window_s"] == velocity.VELOCITY_WINDOW_S
    assert block["band"]["sample_count"] == 7
    assert block["band"]["low_gib_per_hour"] > 0
    assert block["band"]["high_gib_per_hour"] > block["band"]["low_gib_per_hour"]
    assert block["band"]["is_point"] is False


def test_fix8_the_samples_outside_the_window_are_not_evidence():
    """A sample older than the window is not evidence for the band."""
    old = velocity.Sample(BASE - timedelta(hours=48), 90_000 * MIB)
    band = velocity.compute_rate_band([old] + _sawtooth_samples())
    assert band is not None
    assert band.sample_count == 6, "the 48-hour-old sample must not count"


# ─────────────────────────────────────────────────────────────────────────────
# The projection (a band, too)
# ─────────────────────────────────────────────────────────────────────────────

def test_bytes_to_threshold_selects_on_bytes():
    """The selection is made in BYTES; the percentage is only the ceiling."""
    used = 900 * GIB
    free = 100 * GIB
    remaining = velocity.bytes_to_threshold(used, free, 90.0)
    # at 90% the available bytes are used/9 = 100 GiB -> nothing left to give
    assert remaining == 0
    remaining = velocity.bytes_to_threshold(used, 150 * GIB, 90.0)
    assert remaining == pytest.approx(50 * GIB, rel=0.01)
    assert velocity.bytes_to_threshold(used, free, 0.0) is None
    assert velocity.bytes_to_threshold(None, free, 90.0) is None


def test_the_projection_is_a_band_not_an_instant():
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None
    projection = velocity.project_to_threshold(
        band, bytes_to_threshold_bytes=50 * GIB, threshold_pct=90.0
    )
    assert projection is not None
    assert projection.low_s is not None and projection.high_s is not None
    assert projection.high_s > projection.low_s, "a band, not an instant"
    payload = projection.as_dict()
    assert payload["bytes_to_threshold"] == 50 * GIB
    assert payload["threshold_pct"] == 90.0


def test_the_projection_is_unknown_without_a_band():
    assert velocity.project_to_threshold(
        None, bytes_to_threshold_bytes=50 * GIB, threshold_pct=90.0
    ) is None


# ─────────────────────────────────────────────────────────────────────────────
# The event inputs (consumed, not merely documented)
# ─────────────────────────────────────────────────────────────────────────────

def test_the_four_event_inputs_are_recognised():
    assert set(velocity.KNOWN_EVENT_KINDS) == {
        "stage-tree-cut",
        "run-residue",
        "test-leak",
        "stage-tree-superseded",
    }


@pytest.mark.parametrize(
    "kind,expect_bytes,expect_rate",
    [
        ("stage-tree-cut", 1.16 * GIB, 0.0),
        ("run-residue", 10.0 * GIB, 0.0),
        ("test-leak", 0.0, 0.4 * GIB),
        ("stage-tree-superseded", -1.16 * GIB, 0.0),
    ],
)
def test_each_event_kind_carries_its_default_cost(kind, expect_bytes, expect_rate):
    event, warning = velocity.parse_event({"kind": kind})
    assert warning is None
    assert event is not None
    assert event.bytes_total == pytest.approx(expect_bytes, rel=0.01)
    assert event.bytes_per_hour == pytest.approx(expect_rate, rel=0.01)


def test_an_unknown_event_kind_is_excluded_never_coerced():
    event, warning = velocity.parse_event({"kind": "disk-cleanup"})
    assert event is None
    assert warning is not None and "EXCLUDED" in warning


def test_a_stage_tree_cut_contributes_its_bytes():
    events, warnings = velocity.parse_events([
        {"kind": "stage-tree-cut", "observed_at": BASE.isoformat()},
    ])
    assert warnings == []
    assert len(events) == 1
    contribution = velocity.event_contribution(events, after=None)
    assert contribution.consumed_bytes == pytest.approx(1.16 * GIB, rel=0.01)
    assert contribution.net_bytes == pytest.approx(1.16 * GIB, rel=0.01)


def test_a_run_residue_contributes_its_bytes():
    events, _ = velocity.parse_events([{"kind": "run-residue"}])
    contribution = velocity.event_contribution(events, after=None)
    assert contribution.consumed_bytes == pytest.approx(10.0 * GIB, rel=0.01)


def test_a_test_leak_contributes_a_rate_not_a_step():
    """The leak is CONTINUOUS: the 48 h recency floor outruns it, so it never
    clears.  It must arrive as a RATE."""
    events, _ = velocity.parse_events([{"kind": "test-leak"}])
    contribution = velocity.event_contribution(events, after=None)
    assert contribution.rate_bytes_per_hour == pytest.approx(0.4 * GIB, rel=0.01)
    assert contribution.consumed_bytes == 0


def test_a_superseded_stage_tree_returns_bytes():
    events, _ = velocity.parse_events([{"kind": "stage-tree-superseded"}])
    contribution = velocity.event_contribution(events, after=None)
    assert contribution.reclaimed_bytes == pytest.approx(1.16 * GIB, rel=0.01)
    assert contribution.net_bytes < 0


def test_an_event_the_sample_already_carries_is_not_counted_twice():
    """An event observed at or before the newest sample is SUPERSEDED."""
    events, _ = velocity.parse_events([
        {"kind": "run-residue", "observed_at": BASE.isoformat()},
    ])
    contribution = velocity.event_contribution(events, after=BASE)
    assert contribution.consumed_bytes == 0
    assert len(contribution.superseded) == 1
    assert "SUPERSEDED" in contribution.superseded[0]["reason"]


def test_the_event_rate_rides_on_top_of_the_measured_band():
    """A leak that started AFTER the newest sample cannot be inside the band:
    the effective band is the measured band PLUS the continuous contribution."""
    band = velocity.compute_rate_band(_sawtooth_samples())
    assert band is not None
    events, _ = velocity.parse_events([
        {"kind": "test-leak", "observed_at": (BASE + timedelta(hours=5)).isoformat()},
    ])
    verdict = velocity.evaluate_velocity(samples=_sawtooth_samples(), events=events)
    assert verdict.band is not None
    assert verdict.band.high_bytes_per_hour == pytest.approx(
        band.high_bytes_per_hour + 0.4 * GIB, rel=0.01
    )
    assert verdict.band.low_bytes_per_hour == pytest.approx(
        band.low_bytes_per_hour + 0.4 * GIB, rel=0.01
    )


def test_the_event_byte_floor_fires_the_trigger():
    """A run that left 10 GiB of residue fires the trigger on its own."""
    events, _ = velocity.parse_events([{"kind": "run-residue"}])
    verdict = velocity.evaluate_velocity(samples=[], events=events)
    assert verdict.trigger_fired is True
    assert "event_bytes_floor" in verdict.trigger_reasons


def test_a_stage_tree_cut_alone_does_not_fire_the_trigger():
    """One promote's stage tree (~1.16 GiB) is NOT an emergency."""
    events, _ = velocity.parse_events([{"kind": "stage-tree-cut"}])
    verdict = velocity.evaluate_velocity(samples=[], events=events)
    assert verdict.trigger_fired is False
    assert verdict.trigger_reasons == ()


def test_the_rate_floor_fires_on_a_sustained_burst():
    """A sustained burst at the trigger rate fires the rate leg."""
    verdict = velocity.evaluate_velocity(samples=_burst_samples())
    assert verdict.band is not None
    assert verdict.band.high_bytes_per_hour >= velocity.VELOCITY_TRIGGER_RATE_GIB_PER_H * GIB
    assert verdict.trigger_fired is True
    assert "rate_floor" in verdict.trigger_reasons


def test_the_projection_horizon_leg_fires_when_the_threshold_is_close():
    band = velocity.compute_rate_band(_burst_samples())
    assert band is not None
    projection = velocity.project_to_threshold(
        band, bytes_to_threshold_bytes=1 * GIB, threshold_pct=90.0
    )
    assert projection is not None and projection.low_s is not None
    # 60 GiB used -> the 90% ceiling leaves 6.67 GiB available; 10 GiB free
    # means 3.33 GiB of runway, which the burst covers in well under 6 h.
    verdict = velocity.evaluate_velocity(
        samples=_burst_samples(), used_bytes=60 * GIB, free_bytes=10 * GIB
    )
    assert verdict.projection is not None
    assert verdict.projection.bytes_to_threshold == pytest.approx(3.33 * GIB, rel=0.02)
    assert verdict.projection.low_s is not None
    assert verdict.projection.low_s < velocity.VELOCITY_TRIGGER_HORIZON_S
    assert verdict.trigger_fired is True
    assert "projection_horizon" in verdict.trigger_reasons


def test_the_projection_horizon_does_not_fire_when_the_runway_is_long():
    verdict = velocity.evaluate_velocity(
        samples=_burst_samples(), used_bytes=60 * GIB, free_bytes=500 * GIB
    )
    assert verdict.trigger_fired is True  # the RATE leg still fires
    assert "projection_horizon" not in verdict.trigger_reasons


def test_the_verdict_states_the_window_and_the_sample_count():
    verdict = velocity.evaluate_velocity(samples=_sawtooth_samples())
    payload = verdict.as_dict()
    assert payload["window_s"] == velocity.VELOCITY_WINDOW_S
    assert payload["sample_count"] == 6
    assert payload["min_samples_required"] == velocity.VELOCITY_MIN_SAMPLES
    assert payload["sampling_cadence_s"] == velocity.VELOCITY_SAMPLING_CADENCE_S
    assert payload["human_watch_required"] is False
    assert "IMPROVE" in payload["cadence_contract"]


# ─────────────────────────────────────────────────────────────────────────────
# The detector wiring
# ─────────────────────────────────────────────────────────────────────────────

def test_the_detector_state_carries_the_free_bytes_and_the_history(
    tmp_path, monkeypatch, capsys
):
    """The sample record carries the FREE BYTES with the sample's OWN timestamp."""
    payload, state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=_sawtooth_rows(),
        free_bytes=72_000 * MIB - 5161 * MIB,
    )
    assert payload["free_bytes"] == 72_000 * MIB - 5161 * MIB
    stored = json.loads(state.read_text(encoding="utf-8"))
    assert stored["free_bytes"] == 72_000 * MIB - 5161 * MIB
    assert stored["sampled_at"] == payload["sampled_at"]
    rows = stored["samples"]
    assert len(rows) == 7
    for row in rows:
        assert "sampled_at" in row and "free_bytes" in row
    # the history is PRUNED to the window: the rows carry their own timestamp
    assert rows[-1]["sampled_at"] == payload["sampled_at"]


def test_the_detector_appends_the_current_sample_to_the_history(
    tmp_path, monkeypatch, capsys
):
    payload, state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=_sawtooth_rows(),
        free_bytes=72_000 * MIB - 5161 * MIB,
    )
    stored = json.loads(state.read_text(encoding="utf-8"))
    assert stored["samples"][-1]["free_bytes"] == 72_000 * MIB - 5161 * MIB


def test_the_velocity_trigger_ors_into_action_needed(
    tmp_path, monkeypatch, capsys
):
    """A sustained burst fires the ACTION even though the LEVEL is low."""
    rows = [
        {"sampled_at": (BASE + timedelta(seconds=offset)).isoformat(), "free_bytes": value}
        for offset, value in [
            (0, 72_000 * MIB),
            (1800, 72_000 * MIB - int(3.8 * GIB)),
            (3600, 72_000 * MIB - int(7.6 * GIB)),
            (5400, 72_000 * MIB - int(7.6 * GIB)),
        ]
    ]
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=rows,
        free_bytes=72_000 * MIB - int(7.6 * GIB),
        now="2026-12-05T10:06:00+00:00",
    )
    assert payload["disk_pct"] < 90.0, "the LEVEL trigger must stay silent"
    assert payload["velocity"]["trigger"]["fired"] is True
    assert payload["action_needed"] is True
    assert payload["suppression_reason"] == "velocity_trigger"


def test_the_in_flight_conjunct_still_suppresses_the_velocity_trigger(
    tmp_path, monkeypatch, capsys
):
    """Two destructive passes never overlap: the in_flight conjunct is KEPT."""
    monkeypatch.setattr(
        detector,
        "detect",
        lambda *args, **kwargs: (
            [detector.Detection("work-1", detector.KIND_DISK, True, "synthetic", "maintenancer")],
            [],
            {},
            [],
        ),
    )
    rows = [
        {"sampled_at": (BASE + timedelta(seconds=offset)).isoformat(), "free_bytes": value}
        for offset, value in [
            (0, 72_000 * MIB),
            (1800, 72_000 * MIB - int(3.8 * GIB)),
            (3600, 72_000 * MIB - int(7.6 * GIB)),
            (5400, 72_000 * MIB - int(7.6 * GIB)),
        ]
    ]
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=rows,
        free_bytes=72_000 * MIB - int(7.6 * GIB),
        now="2026-12-05T10:06:00+00:00",
    )
    assert payload["velocity"]["trigger"]["fired"] is True
    assert payload["in_flight"] == [{"work_id": "work-1", "kind": "disk"}]
    assert payload["action_needed"] is False
    assert payload["suppression_reason"] == "cleanup_in_flight"


def test_the_detector_consumes_the_event_input_file(tmp_path, monkeypatch, capsys):
    """The event surface is CONSUMED, not merely documented."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        events={"events": [
            {"kind": "run-residue", "observed_at": "2026-12-05T13:10:00+00:00"},
        ]},
        now="2026-12-05T13:20:00+00:00",
    )
    block = payload["velocity"]
    assert block["events"]["count"] == 1
    assert block["events"]["consumed_bytes"] == pytest.approx(10.0 * GIB, rel=0.01)
    assert block["trigger"]["fired"] is True
    assert "event_bytes_floor" in block["trigger"]["reasons"]


def test_an_event_after_the_previous_run_is_counted(tmp_path, monkeypatch, capsys):
    """THE EVENT LINE: an event reported AFTER the previous run's sample has
    not been counted yet, so it counts."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=_sawtooth_rows(),
        events={"events": [
            {"kind": "run-residue", "observed_at": "2026-12-05T13:18:00+00:00"},
        ]},
        free_bytes=72_000 * MIB - 5161 * MIB,
        now="2026-12-05T13:20:00+00:00",
    )
    block = payload["velocity"]
    assert block["events"]["applied_count"] == 1
    assert block["events"]["superseded_count"] == 0
    assert block["trigger"]["fired"] is True


def test_an_event_the_previous_run_already_counted_is_superseded(
    tmp_path, monkeypatch, capsys
):
    """THE EVENT LINE (the other side): an event at or before the previous
    run's sample has been counted already.  Counting it again would make
    the trigger fire on the same report for ever."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=_sawtooth_rows(),
        events={"events": [
            {"kind": "run-residue", "observed_at": BASE.isoformat()},
        ]},
        free_bytes=72_000 * MIB - 5161 * MIB,
        now="2026-12-05T13:20:00+00:00",
    )
    block = payload["velocity"]
    assert block["events"]["applied_count"] == 0
    assert block["events"]["superseded_count"] == 1
    assert "SUPERSEDED" in block["events"]["superseded"][0]["reason"]
    assert block["trigger"]["fired"] is False


def test_an_event_outside_the_analysis_window_is_superseded(
    tmp_path, monkeypatch, capsys
):
    """An event file that accumulates for ever must not keep a stale report
    alive: an event older than the analysis window is SUPERSEDED."""
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        events={"events": [
            {"kind": "run-residue", "observed_at": "2026-12-05T01:10:00+00:00"},
        ]},
        now="2026-12-05T13:20:00+00:00",
    )
    block = payload["velocity"]
    assert block["events"]["applied_count"] == 0
    assert block["events"]["superseded_count"] == 1
    assert "window" in block["events"]["superseded"][0]["reason"]
    assert block["trigger"]["fired"] is False


def test_an_absent_event_file_is_not_a_warning(tmp_path, monkeypatch, capsys):
    """No events is the NORMAL case — it must not cry wolf."""
    payload, _state = _run_detector(tmp_path, monkeypatch, capsys)
    assert payload["velocity"]["events"]["count"] == 0
    assert not any("event" in warning.lower() for warning in payload["warnings"])


def test_a_corrupt_event_file_is_loud(tmp_path, monkeypatch, capsys):
    """A corrupt event file is a LOUD warning, never a silent absent."""
    for key in ("DATABASE_URL", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    state = tmp_path / "state.json"
    events = tmp_path / "events.json"
    events.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(detector, "disk_usage_pct", _sampler(40 * GIB, 60 * GIB))
    code = detector.main([
        "--db-url", "postgresql://u:p@localhost:5432/fixture_db",
        "--allow-db", "fixture_db",
        "--state-file", str(state),
        "--events-file", str(events),
    ], adapter_factory=lambda dsn: _EmptyAdapter())
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert any("CORRUPT" in warning for warning in payload["warnings"])


def test_the_velocity_block_names_its_module_source(tmp_path, monkeypatch, capsys):
    """The source of the sibling module is REPORTED: a skew is visible."""
    payload, _state = _run_detector(tmp_path, monkeypatch, capsys)
    assert payload["velocity"]["module_source"].endswith("disk_velocity.py")


def test_a_missing_velocity_module_degrades_safely(
    tmp_path, monkeypatch, capsys
):
    """A sibling that cannot be found leaves the LEVEL trigger untouched and
    says so out loud — silence would read as "no burst"."""
    monkeypatch.setattr(detector, "_velocity_candidate_paths", lambda override=None: [])
    payload, _state = _run_detector(tmp_path, monkeypatch, capsys)
    block = payload["velocity"]
    assert block["status"] == "module_unavailable"
    assert block["band"] is None
    assert block["trigger"]["fired"] is False
    assert any("velocity module" in warning for warning in payload["warnings"])
    assert payload["action_needed"] is False


def test_the_level_trigger_semantics_are_unchanged(tmp_path, monkeypatch, capsys):
    """Without any free-bytes history the LEVEL rule behaves exactly as before."""
    now = "2026-12-05T13:20:00+00:00"
    state = tmp_path / "state.json"
    detector.write_state(str(state), {
        "sampled_at": "2026-12-05T13:10:00+00:00",
        "disk_pct": 96.0,
    })
    for key in ("DATABASE_URL", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(detector, "disk_usage_pct", _sampler(4 * GIB, 96 * GIB, pct=96.0))
    code = detector.main([
        "--db-url", "postgresql://u:p@localhost:5432/fixture_db",
        "--allow-db", "fixture_db",
        "--state-file", str(state),
        "--now", now,
    ], adapter_factory=lambda dsn: _EmptyAdapter())
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["sustained_pct"] == 96.0
    assert payload["action_needed"] is True
    assert payload["suppression_reason"] == "none"
    assert payload["relay_needed"] is True


def test_the_relay_gate_is_not_touched_by_the_velocity_trigger(
    tmp_path, monkeypatch, capsys
):
    """The relay stays the human-facing LEVEL gate at >= 95%."""
    rows = [
        {"sampled_at": (BASE + timedelta(seconds=offset)).isoformat(), "free_bytes": value}
        for offset, value in [
            (0, 72_000 * MIB),
            (1800, 72_000 * MIB - int(3.8 * GIB)),
            (3600, 72_000 * MIB - int(7.6 * GIB)),
            (5400, 72_000 * MIB - int(7.6 * GIB)),
        ]
    ]
    payload, _state = _run_detector(
        tmp_path, monkeypatch, capsys,
        samples=rows,
        free_bytes=72_000 * MIB - int(7.6 * GIB),
        now="2026-12-05T10:06:00+00:00",
    )
    assert payload["velocity"]["trigger"]["fired"] is True
    assert payload["relay_needed"] is False


# ─────────────────────────────────────────────────────────────────────────────
# The fences
# ─────────────────────────────────────────────────────────────────────────────

def test_the_velocity_module_is_pure_no_io():
    """The math module performs NO I/O: it measures nothing, it deletes nothing."""
    source = VELOCITY_PATH.read_text(encoding="utf-8")
    for forbidden in (
        "open(",
        "os.statvfs",
        "os.remove",
        "os.unlink",
        "os.rmdir",
        "shutil",
        "subprocess",
        "socket",
        "urllib",
        "requests",
    ):
        assert forbidden not in source, f"the velocity module must not use {forbidden}"


def test_the_velocity_module_never_deletes():
    """The math module DELETES nothing — checked on the CODE, not on prose
    (the prose names the tools it refuses to use)."""
    tree = ast.parse(VELOCITY_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("rmtree", "unlink", "remove", "rmdir", "removedirs", "system"):
                assert forbidden not in called, (
                    f"the velocity module calls {called!r} — it must delete nothing"
                )


def test_the_velocity_module_does_not_import_the_detector():
    """The math module is STANDALONE: it imports neither the detector nor
    the daemon package."""
    tree = ast.parse(VELOCITY_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "disk_inflight_detector" not in alias.name
                assert not alias.name.startswith("daemon")
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            assert "disk_inflight_detector" not in module
            assert not module.startswith("daemon")


def test_the_db_fence_is_not_weakened():
    """The two-leg DB fence is untouched by this lane."""
    target = detector.DbTarget(
        name="ensemble_prod",
        dsn="postgresql://u:secret@db.example:5432/ensemble_prod",
        origin="test",
    )
    with pytest.raises(detector.FenceRefused):
        detector.check_fence(target, ["some_other_db"])
    detector.check_fence(target, ["ensemble_prod"])


def test_the_cadence_contract_copies_are_equal():
    """The sentence lives in both files (the math module may not import the
    detector) — so a test pins the two copies EQUAL."""
    assert detector.CADENCE_CONTRACT == velocity.CADENCE_CONTRACT


def test_the_detector_docstring_states_the_cadence_contract():
    source = DETECTOR_PATH.read_text(encoding="utf-8")
    assert "POLLING CADENCE CONTRACT" in source
    assert "HUMAN WATCH" in source
    assert "it is NOT the mechanism" in source


def test_the_velocity_module_docstring_states_the_cadence_contract():
    source = VELOCITY_PATH.read_text(encoding="utf-8")
    assert "POLLING CADENCE CONTRACT" in source
    assert "HUMAN WATCH" in source
    assert "it is NOT the mechanism" in source


def test_the_detector_reads_the_environment_no_more_than_before():
    """The env-read budget is unchanged: the velocity lane adds NO env read."""
    source = DETECTOR_PATH.read_text(encoding="utf-8")
    assert source.count("os.environ") <= 4


def test_the_velocity_module_declares_the_contract_version():
    assert velocity.VELOCITY_CONTRACT_VERSION == "disk-velocity/v1"
    assert detector.VELOCITY_CONTRACT_VERSION == velocity.VELOCITY_CONTRACT_VERSION
