"""Unit tests for the ADVISORY-ONLY event-loop lag surface on readiness.

THE PROBLEM THIS ADDRESSES
--------------------------
The readiness budget is a hardcoded 1.0 s literal
(``daemon/services/readiness.py`` — ``CHECKPOINT_SAVER_PROBE_TIMEOUT_S``)
and every readiness probe is a 1 s-class budget. When the EVENT LOOP
stalls, those probes TIME OUT — and the daemon then reports the
COMPONENT as the fault ("database: SELECT 1 probe timed out",
"checkpoint_saver aget_tuple timed out after 1.0 s"). The 1 s probes
were STARVED, not broken. Live evidence: 11/18 captures showed
ready:true WITH stale:true (composite age 22–42.5 s against a 10 s
refresher) and readyz went red 3× FOR THE WRONG REASON.

THE SURFACE
-----------
``detail.loop_lag`` — an ADVISORY block that names the EVENT LOOP as
the subject of a stall. It NEVER touches status/components/reasons, and
it is NEVER ARMED: a readiness FAILURE armed here would hold readyz
red continuously and block every promote — INCLUDING the one that
carries the loop fix. The block says so (``fail_armed: false`` /
``arming: "deferred-separate-step"``).

THE BANDS
---------
* ADVISORY at p95 ≥ 1.0 s (``LOOP_ADVISORY_P95_S``).
* FAIL-CANDIDATE (REPORT ONLY — never armed) when the loop has been
  unresponsive for ≥ 5.0 s at the refresh instant, OR the histogram's
  max was ≥ 5.0 s in TWO CONSECUTIVE refreshes, OR the served
  composite's age reached 3× the refresh interval.

THE ABSENCE CONTRACT
--------------------
No probe ⇒ NO BLOCK. The advisory never publishes a fake healthy zero
and never guesses a band it cannot measure (no samples ⇒ "unknown").
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from daemon.services.readiness import (
    LOOP_ADVISORY_P95_S,
    LOOP_FAIL_COMPOSITE_AGE_FACTOR,
    LOOP_FAIL_HISTOGRAM_MAX_S,
    LOOP_FAIL_PERSISTENCE_REFRESHES,
    LOOP_FAIL_UNRESPONSIVE_S,
    LoopAdvisoryTracker,
    build_loop_lag_block,
    compute_readiness_composite,
    refresh_readiness_composite,
)

#: The refresh cadence the live daemon uses (10 s).
REFRESH_INTERVAL_S = 10.0


def _snapshot(
    *,
    samples: int = 10,
    p95: float | None = 0.5,
    max_s: float | None = 0.6,
    unresponsive: float | None = None,
) -> dict:
    """A wedge-capture lag histogram snapshot (the probe's own shape)."""
    return {
        "samples": samples,
        "max": max_s,
        "p95": p95,
        "p50": 0.4,
        "overflow_count": 0,
        "loop_unresponsive_s": unresponsive,
    }


def _build(
    snapshot: dict | None,
    *,
    composite_age_s: float | None = None,
    refresh_interval_s: float = REFRESH_INTERVAL_S,
    tracker: LoopAdvisoryTracker | None = None,
):
    """Build one advisory block (a fresh tracker unless one is given)."""
    return build_loop_lag_block(
        snapshot,
        composite_age_s=composite_age_s,
        refresh_interval_s=refresh_interval_s,
        tracker=tracker if tracker is not None else LoopAdvisoryTracker(),
    )


class TestBandMath:
    """The band arithmetic over injected snapshots."""

    def test_p95_below_the_threshold_is_ok(self):
        block = _build(_snapshot(samples=10, p95=0.9, max_s=0.95))
        assert block["band"] == "ok"
        assert block["fail_candidate"] is False
        assert block["fail_bands"] == []

    def test_p95_at_the_threshold_is_advisory(self):
        block = _build(_snapshot(samples=10, p95=LOOP_ADVISORY_P95_S, max_s=1.4))
        assert block["band"] == "advisory"
        assert block["advisory_p95_s"] == 1.0
        # The advisory band is NOT a fail candidate.
        assert block["fail_candidate"] is False

    def test_no_samples_is_unknown_never_a_guess(self):
        block = _build(_snapshot(samples=0, p95=None, max_s=None))
        assert block["band"] == "unknown"
        assert block["samples"] == 0

    def test_no_probe_publishes_no_block(self):
        """Absence = no probe — never a fake healthy zero."""
        tracker = LoopAdvisoryTracker()
        assert _build(None, tracker=tracker) is None
        # A missing observation BREAKS the persistence chain.
        assert tracker.fail_streak_refreshes == 0

    def test_unresponsive_at_the_threshold_is_a_fail_candidate(self):
        block = _build(
            _snapshot(samples=3, p95=2.0, max_s=2.0, unresponsive=5.0)
        )
        assert block["fail_candidate"] is True
        assert "loop_unresponsive" in block["fail_bands"]

    def test_unresponsive_below_the_threshold_is_not_a_fail_candidate(self):
        block = _build(
            _snapshot(samples=3, p95=2.0, max_s=2.0, unresponsive=4.9)
        )
        assert block["fail_candidate"] is False
        assert block["fail_bands"] == []

    def test_the_histogram_max_needs_two_consecutive_refreshes(self):
        """ONE refresh is a blip; TWO consecutive ones are a stall."""
        tracker = LoopAdvisoryTracker()
        first = _build(
            _snapshot(samples=10, p95=5.0, max_s=5.0), tracker=tracker
        )
        assert first["fail_streak_refreshes"] == 1
        assert first["fail_candidate"] is False
        assert first["fail_bands"] == []

        second = _build(
            _snapshot(samples=10, p95=5.0, max_s=5.0), tracker=tracker
        )
        assert second["fail_streak_refreshes"] == 2
        assert second["fail_candidate"] is True
        assert "histogram_max_persistent" in second["fail_bands"]

    def test_a_refresh_below_the_bar_breaks_the_streak(self):
        tracker = LoopAdvisoryTracker()
        _build(_snapshot(samples=10, p95=5.0, max_s=5.0), tracker=tracker)
        reset = _build(
            _snapshot(samples=10, p95=0.5, max_s=0.6), tracker=tracker
        )
        assert reset["fail_streak_refreshes"] == 0
        assert reset["fail_candidate"] is False

    def test_the_composite_age_band_is_three_refresh_intervals(self):
        """29.9 s against a 10 s refresher is NOT the band; 30 s IS."""
        threshold = LOOP_FAIL_COMPOSITE_AGE_FACTOR * REFRESH_INTERVAL_S
        assert threshold == 30.0

        below = _build(
            _snapshot(samples=10, p95=0.5, max_s=0.6),
            composite_age_s=threshold - 0.1,
        )
        assert below["fail_candidate"] is False
        assert below["fail_bands"] == []

        at = _build(
            _snapshot(samples=10, p95=0.5, max_s=0.6),
            composite_age_s=threshold,
        )
        assert at["fail_candidate"] is True
        assert "composite_age" in at["fail_bands"]

    def test_the_drift_is_the_excess_over_one_refresh_interval(self):
        block = _build(
            _snapshot(samples=10, p95=0.5, max_s=0.6),
            composite_age_s=42.5,
        )
        assert block["composite_age_s"] == 42.5
        assert block["drift_s"] == 32.5

        quiet = _build(
            _snapshot(samples=10, p95=0.5, max_s=0.6),
            composite_age_s=9.0,
        )
        assert quiet["drift_s"] == 0.0

    def test_an_unknown_composite_age_is_never_guessed(self):
        block = _build(
            _snapshot(samples=10, p95=0.5, max_s=0.6),
            composite_age_s=None,
        )
        assert block["composite_age_s"] is None
        assert block["drift_s"] is None
        # The composite-age band is simply not evaluable.
        assert "composite_age" not in block["fail_bands"]

    def test_the_block_shape_is_the_published_one(self):
        block = _build(_snapshot(samples=10, p95=1.2, max_s=1.3))
        assert set(block) == {
            "subject",
            "source",
            "samples",
            "max",
            "p95",
            "loop_unresponsive_s",
            "composite_age_s",
            "refresh_interval_s",
            "drift_s",
            "band",
            "advisory_p95_s",
            "fail_candidate",
            "fail_bands",
            "fail_streak_refreshes",
            "fail_armed",
            "arming",
        }
        assert block["subject"] == "event_loop"
        assert block["source"] == "wedge_capture.lag_probe"
        assert block["refresh_interval_s"] == REFRESH_INTERVAL_S

    def test_the_arming_posture_is_published_and_false(self):
        """The block SAYS that nothing is armed (arming is a later step)."""
        block = _build(
            _snapshot(samples=10, p95=5.0, max_s=5.0, unresponsive=6.0)
        )
        assert block["fail_candidate"] is True
        assert block["fail_armed"] is False
        assert block["arming"] == "deferred-separate-step"

    def test_the_thresholds_are_the_documented_ones(self):
        assert LOOP_ADVISORY_P95_S == 1.0
        assert LOOP_FAIL_UNRESPONSIVE_S == 5.0
        assert LOOP_FAIL_HISTOGRAM_MAX_S == 5.0
        assert LOOP_FAIL_PERSISTENCE_REFRESHES == 2
        assert LOOP_FAIL_COMPOSITE_AGE_FACTOR == 3.0


class TestTheVerdictIsUntouched:
    """The advisory is ADVISORY: it never touches the verdict."""

    def _healthy_composite(self, loop_lag):
        return compute_readiness_composite(
            database_ok=True,
            queue_fresh_ok=True,
            services_ok=True,
            queue_max_age_seconds=None,
            loop_lag=loop_lag,
        )

    def test_a_fail_candidate_never_degrades_the_verdict(self):
        block = _build(
            _snapshot(samples=10, p95=5.0, max_s=5.0, unresponsive=6.0),
            composite_age_s=45.0,
        )
        assert block["fail_candidate"] is True
        composite = self._healthy_composite(block)
        assert composite.ready is True
        assert composite.reasons == []
        payload = composite.to_payload()
        assert payload["status"] == "ready"
        assert payload["detail"]["reasons"] == []
        assert payload["components"] == {
            "database": True,
            "queue_freshness": True,
            "services": True,
            "checkpoint_saver": True,
        }

    def test_the_payload_omits_the_block_when_it_is_absent(self):
        composite = compute_readiness_composite(
            database_ok=True,
            queue_fresh_ok=True,
            services_ok=True,
            queue_max_age_seconds=None,
        )
        payload = composite.to_payload()
        assert "loop_lag" not in payload["detail"]

    def test_the_payload_publishes_the_block_verbatim(self):
        block = _build(_snapshot(samples=10, p95=1.2, max_s=1.3))
        payload = self._healthy_composite(block).to_payload()
        assert payload["detail"]["loop_lag"] == block

    def test_the_orchestrator_threads_the_block_verbatim(self):
        """The LIVE path (the orchestrator) — not just the constructor."""
        block = _build(_snapshot(samples=10, p95=1.2, max_s=1.3))

        async def _run():
            return await refresh_readiness_composite(
                db_probe=lambda: True,
                queue_probe=lambda: None,
                services_ok=True,
                queue_freshness_threshold_seconds=300.0,
                loop_lag=block,
            )

        composite = asyncio.run(_run())
        assert composite.to_payload()["detail"]["loop_lag"] == block
        assert composite.ready is True

    def test_the_drill_rebuild_carries_the_block(self):
        """The forced-degradation drill must not drop the advisory."""
        block = _build(_snapshot(samples=10, p95=1.2, max_s=1.3))
        composite = self._healthy_composite(block)
        from daemon.services.readiness import apply_forced_degradation

        degraded = apply_forced_degradation(
            composite, env_value="ENSEMBLE_READINESS_FORCE_DEGRADED=1"
        )
        assert degraded.to_payload()["detail"]["loop_lag"] == block


class TestTheProbeSeam:
    """The watchdog's public accessor (the readiness advisory's seam)."""

    def _watchdog(self, tmp_path):
        from daemon.services.wedge_capture.config import WedgeCaptureConfig
        from daemon.services.wedge_capture.watchdog import WedgeCaptureWatchdog

        config = WedgeCaptureConfig(
            enabled=False,
            capture_dir=tmp_path / "captures",
        )
        return WedgeCaptureWatchdog(config=config)

    def test_an_absent_probe_yields_no_snapshot(self, tmp_path):
        watchdog = self._watchdog(tmp_path)
        watchdog._lag_probe = None
        assert watchdog.loop_lag_snapshot() is None

    def test_a_never_fired_probe_yields_no_snapshot(self, tmp_path):
        """Never fired = no baseline — the honest answer is "no reading"."""
        watchdog = self._watchdog(tmp_path)
        assert watchdog.loop_lag_snapshot() is None

    def test_a_fired_probe_yields_the_histogram(self, tmp_path):
        from daemon.services.wedge_capture.lag_probe import LoopLagProbe

        watchdog = self._watchdog(tmp_path)
        loop = asyncio.new_event_loop()
        try:
            probe = LoopLagProbe(loop)
            watchdog._lag_probe = probe
            # The first tick posts the callback (no sample yet); the
            # callback runs on the loop; the SECOND tick records a
            # sample.
            probe.tick()
            loop.run_until_complete(asyncio.sleep(0))
            probe.tick()
            loop.run_until_complete(asyncio.sleep(0))
            snapshot = watchdog.loop_lag_snapshot()
        finally:
            loop.close()
        assert snapshot is not None
        assert snapshot["samples"] == 1
        assert snapshot["p95"] is not None


class _FakeWatchdog:
    """A watchdog stand-in carrying one histogram snapshot."""

    def __init__(self, snapshot) -> None:
        self._snapshot = snapshot

    def loop_lag_snapshot(self):
        return self._snapshot


class _FakeConn:
    def execute(self, stmt, params=None):
        class _R:
            def __init__(self, value):
                self._v = value

            def scalar(self):
                return self._v

        if "SELECT 1" in str(stmt):
            return _R(1)
        return _R(30.0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def rollback(self):
        return None


class _FakeEngine:
    dialect = type("D", (), {"name": "sqlite"})()

    def connect(self):
        return _FakeConn()


class _FakeManager:
    engine = _FakeEngine()


async def _drive_one_tick(state, *, interval_seconds: int = 3600):
    """Run the REAL refresher until it publishes one composite."""
    from daemon.api import _periodic_readiness_refresh_loop
    from daemon.services.readiness import ReadinessComposite

    task = asyncio.create_task(
        _periodic_readiness_refresh_loop(
            manager=_FakeManager(),
            app_state=state,
            interval_seconds=interval_seconds,
            queue_freshness_threshold_seconds=120,
        )
    )
    try:
        for _ in range(300):
            # The wait is on a REAL composite — a test may pre-seed a
            # stand-in (the "previous composite" the drift is measured
            # against), and that stand-in must not be mistaken for the
            # tick's own output.
            if isinstance(state.readiness_composite, ReadinessComposite):
                break
            await asyncio.sleep(0.01)
        assert isinstance(state.readiness_composite, ReadinessComposite), (
            "the refresher did not publish a composite in time"
        )
        return state.readiness_composite
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


class TestTheRefresherWiring:
    """api.py's refresher — the LIVE path that builds the block."""

    async def test_the_refresher_publishes_the_loop_lag_block(self):
        state = SimpleNamespace(
            job_processor=object(),
            live_hub=object(),
            readiness_composite=None,
            wedge_capture_watchdog=_FakeWatchdog(
                _snapshot(samples=10, p95=1.5, max_s=2.0)
            ),
        )
        composite = await _drive_one_tick(state)
        payload = composite.to_payload()
        block = payload["detail"]["loop_lag"]
        assert block["subject"] == "event_loop"
        assert block["band"] == "advisory"
        assert block["fail_armed"] is False
        # The advisory never flips the verdict.
        assert payload["status"] == "ready"

    async def test_the_refresher_without_a_watchdog_publishes_no_block(self):
        state = SimpleNamespace(
            job_processor=object(),
            live_hub=object(),
            readiness_composite=None,
            wedge_capture_watchdog=None,
        )
        composite = await _drive_one_tick(state)
        assert "loop_lag" not in composite.to_payload()["detail"]

    async def test_a_raising_watchdog_never_breaks_the_refresh(self):
        class _RaisingWatchdog:
            def loop_lag_snapshot(self):
                raise RuntimeError("probe exploded")

        state = SimpleNamespace(
            job_processor=object(),
            live_hub=object(),
            readiness_composite=None,
            wedge_capture_watchdog=_RaisingWatchdog(),
        )
        composite = await _drive_one_tick(state)
        payload = composite.to_payload()
        assert "loop_lag" not in payload["detail"]
        assert payload["status"] == "ready"

    async def test_a_stalled_loop_never_degrades_the_readiness_verdict(self):
        """The 1 s-class probes were STARVED — the loop is the subject."""
        state = SimpleNamespace(
            job_processor=object(),
            live_hub=object(),
            readiness_composite=None,
            wedge_capture_watchdog=_FakeWatchdog(
                _snapshot(samples=10, p95=9.0, max_s=12.0, unresponsive=9.5)
            ),
        )
        composite = await _drive_one_tick(state)
        payload = composite.to_payload()
        assert payload["detail"]["loop_lag"]["fail_candidate"] is True
        assert payload["status"] == "ready"
        assert payload["detail"]["reasons"] == []

    async def test_the_refresher_measures_the_previous_composite_age(self):
        """The drift is measured against the SERVED composite."""
        state = SimpleNamespace(
            job_processor=object(),
            live_hub=object(),
            readiness_composite=SimpleNamespace(
                checked_at=datetime.now(timezone.utc)
            ),
            wedge_capture_watchdog=_FakeWatchdog(
                _snapshot(samples=10, p95=0.5, max_s=0.6)
            ),
        )
        composite = await _drive_one_tick(state)
        block = composite.to_payload()["detail"]["loop_lag"]
        assert block["composite_age_s"] is not None
        assert block["composite_age_s"] >= 0.0
        assert block["refresh_interval_s"] == 3600.0
