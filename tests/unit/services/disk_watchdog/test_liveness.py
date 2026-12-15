"""Liveness acceptance: the three gauges publish unconditionally.

``ENSEMBLE_METRICS_ENABLED`` independence is pinned here: the gauges
publish with the flag explicitly OFF (the schedule condition's reader
walks the same registry).
"""

from __future__ import annotations

import pytest

import daemon.checkpoint_metrics as cm

from daemon.services.disk_watchdog import liveness


def _gauge(name):
    for metric in cm.registered_metrics():
        if metric.name == name:
            return metric
    pytest.fail(f"gauge {name} not registered")


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_up_gauge_publishes_1_when_running():
    liveness.publish(up=True, last_sample_age_s=5.0, sustained=False)
    assert _gauge(liveness.GAUGE_UP).get() == 1.0


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_up_gauge_publishes_0_when_stopped():
    liveness.publish(up=False, last_sample_age_s=None, sustained=False)
    assert _gauge(liveness.GAUGE_UP).get() == 0.0


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_last_sample_age_publishes_and_grows():
    liveness.publish(up=True, last_sample_age_s=10.0, sustained=False)
    assert _gauge(liveness.GAUGE_LAST_AGE).get() == pytest.approx(10.0)
    liveness.publish(up=True, last_sample_age_s=75.0, sustained=False)
    assert _gauge(liveness.GAUGE_LAST_AGE).get() == pytest.approx(75.0)


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_sustained_breach_reflects_two_sample_verdict():
    liveness.publish(up=True, last_sample_age_s=1.0, sustained=False)
    assert _gauge(liveness.GAUGE_SUSTAINED).get() == 0.0
    liveness.publish(up=True, last_sample_age_s=1.0, sustained=True)
    assert _gauge(liveness.GAUGE_SUSTAINED).get() == 1.0


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_publishes_independent_of_metrics_enabled_flag(monkeypatch):
    """The gauges publish with ENSEMBLE_METRICS_ENABLED explicitly OFF.

    The flag gates the metrics QUERY service — the checkpoint-metrics
    substrate has no gate on this path, so the watchdog's gauges (the
    backstop schedule's data source) emit regardless.
    """
    monkeypatch.setenv("ENSEMBLE_METRICS_ENABLED", "0")
    liveness.publish(up=True, last_sample_age_s=3.0, sustained=True)
    assert _gauge(liveness.GAUGE_UP).get() == 1.0
    assert _gauge(liveness.GAUGE_SUSTAINED).get() == 1.0


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_roster_registered_and_helpful():
    """All three names register through the sanctioned path with help
    text (the roster pin)."""
    roster = liveness.registered_roster()
    assert set(liveness.GAUGE_ROSTER) <= set(roster)
    for name in liveness.GAUGE_ROSTER:
        metric = _gauge(name)
        assert metric.help, name
        assert metric.kind == "gauge"


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_condition_reader_can_read_the_breach_gauge():
    """The schedule condition's default reader resolves the breach
    gauge by name — the backstop schedule's data path works."""
    from daemon.services.schedule_condition import default_reader

    liveness.publish(up=True, last_sample_age_s=2.0, sustained=True)
    value, age, reason = default_reader(liveness.GAUGE_SUSTAINED)
    assert reason is None
    assert value == pytest.approx(1.0)
    assert age is not None and age < 5.0
