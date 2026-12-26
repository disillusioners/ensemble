"""C4 — the liveness surface is in the metrics ROSTER/SUBSTRATE.

The watchdog's metrics must be QUERYABLE: the metrics query door reads
``daemon.checkpoint_metrics.registered_metrics()``, so a metric that is
never registered is invisible to every operator surface.

This file pins:

* the WHOLE surface (three gauges + the sample counter) is registered
  in the substrate — and is registered EAGERLY at arm time (a metric
  that only registers on its first publish is invisible until the first
  tick);
* the samples counter counts REAL samples (one per successful tick);
* the last-sample-age gauge exists and is the staleness signal;
* the registration is idempotent (the substrate APPENDS — a second
  registration of the same name would leave a DUPLICATE metric object).

K4(a): in-process only — no DSN, no ``--allow-db``, no subprocess.
"""

from __future__ import annotations

import pytest

import daemon.checkpoint_metrics as cm
from daemon.services.disk_watchdog import liveness


@pytest.fixture()
def isolated_liveness():
    """Isolate the watchdog's metrics from the process registry.

    The substrate's ``_register`` APPENDS, so a leaked registration
    would leave a stale object behind for the rest of the session.
    """
    liveness._GAUGES.clear()
    liveness._COUNTERS.clear()
    with cm._METRICS_LOCK:
        cm._METRICS[:] = [
            m for m in cm._METRICS if m.name not in liveness.METRIC_ROSTER
        ]
    yield
    with cm._METRICS_LOCK:
        cm._METRICS[:] = [
            m for m in cm._METRICS if m.name not in liveness.METRIC_ROSTER
        ]
    liveness._GAUGES.clear()
    liveness._COUNTERS.clear()


def _metric(name):
    for metric in cm.registered_metrics():
        if metric.name == name:
            return metric
    pytest.fail(f"metric {name} is not registered in the substrate")


def test_the_whole_surface_is_in_the_substrate(isolated_liveness):
    """The three gauges AND the samples counter are registered."""
    liveness.register_metrics()
    names = {m.name for m in cm.registered_metrics()}
    for name in liveness.METRIC_ROSTER:
        assert name in names, name
    assert len(liveness.METRIC_ROSTER) == 6


def test_the_roster_carries_the_three_gauges_and_the_counter(
    isolated_liveness,
):
    """The roster is the published surface (the pin's read surface)."""
    assert set(liveness.GAUGE_ROSTER) == {
        "ensemble_disk_watchdog_up",
        "ensemble_disk_watchdog_last_sample_age_seconds",
        "ensemble_disk_watchdog_sustained_breach",
        "ensemble_disk_watchdog_aged_stage_trees",
        "ensemble_disk_watchdog_work_due",
    }
    assert liveness.COUNTER_SAMPLES == "ensemble_disk_watchdog_samples_total"
    assert liveness.METRIC_ROSTER == liveness.GAUGE_ROSTER + (
        liveness.COUNTER_SAMPLES,
    )


def test_every_metric_carries_help_and_the_family(isolated_liveness):
    """A metric without help is unreadable in the door."""
    liveness.register_metrics()
    for name in liveness.METRIC_ROSTER:
        metric = _metric(name)
        assert metric.help, name
        assert metric.family == liveness.FAMILY, name


def test_the_counter_is_a_counter_and_the_rest_are_gauges(
    isolated_liveness,
):
    liveness.register_metrics()
    assert _metric(liveness.COUNTER_SAMPLES).kind == "counter"
    for name in liveness.GAUGE_ROSTER:
        assert _metric(name).kind == "gauge", name


def test_the_registration_is_idempotent(isolated_liveness):
    """The substrate APPENDS — a second registration would leave a
    DUPLICATE metric object in the registry."""
    liveness.register_metrics()
    before = len(cm.registered_metrics())
    liveness.register_metrics()
    liveness.register_metrics()
    assert len(cm.registered_metrics()) == before
    names = [m.name for m in cm.registered_metrics()]
    for name in liveness.METRIC_ROSTER:
        assert names.count(name) == 1, name


def test_the_sample_counter_counts_real_samples(isolated_liveness):
    """One real sample = one increment."""
    liveness.record_sample()
    liveness.record_sample()
    assert _metric(liveness.COUNTER_SAMPLES).get() == 2.0


def test_the_counter_is_queryable_through_the_door_surface(
    isolated_liveness,
):
    """QUERYABLE = registered in the substrate the door reads."""
    from daemon.services.metrics_query.provider import (
        _default_metrics_provider,
    )

    liveness.register_metrics()
    names = {m.name for m in _default_metrics_provider()}
    for name in liveness.METRIC_ROSTER:
        assert name in names, name


def test_the_condition_reader_still_reads_the_breach_gauge(
    isolated_liveness,
):
    """The backstop's data path is intact (the reader walks the same
    substrate)."""
    from daemon.services.schedule_condition import default_reader

    liveness.publish(up=True, last_sample_age_s=2.0, sustained=True)
    value, age, reason = default_reader(liveness.GAUGE_SUSTAINED)
    assert reason is None
    assert value == pytest.approx(1.0)
    assert age is not None


def test_the_engine_spec_declares_the_whole_surface():
    """The engine JobSpec's metadata roster names every published
    metric (the spec is the operator-facing description)."""
    from daemon.services.disk_watchdog.engine_job import (
        build_disk_watchdog_spec,
    )

    spec = build_disk_watchdog_spec()
    declared = set(spec.meta.metadata["gauges"])
    assert declared == set(liveness.METRIC_ROSTER)


def test_the_arm_registers_the_surface_eagerly():
    """The arm registers the WHOLE surface (queryable from boot, not
    only after the first tick)."""
    import ast
    import pathlib

    source = pathlib.Path(
        "daemon/services/disk_watchdog/service.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(source)
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "register_metrics"
    ]
    assert calls, "the arm does not register the liveness surface"
