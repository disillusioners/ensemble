"""``disk_watchdog.liveness`` — the published liveness surface.

* ``ensemble_disk_watchdog_up``                     — 1/0
* ``ensemble_disk_watchdog_last_sample_age_seconds`` — monotonic age
* ``ensemble_disk_watchdog_sustained_breach``       — 0/1 (the
  evaluator's TWO-SAMPLE verdict)
* ``ensemble_disk_watchdog_samples_total``           — the sample counter

Registration goes through the SANCTIONED path —
``daemon.checkpoint_metrics.register_gauge`` (the same substrate the
w6 disk family uses; ``register_family_metric`` is the wiring-lane
adjudicated catalog surface and is deliberately NOT used here: this
family is the watchdog's own, not a catalog family — the adjudication
pack's "families not in the catalog must be absent from the registry"
is about the wiring FAMILY_METRICS roster, which we do not touch).

PUBLISHED UNCONDITIONALLY: the backstop schedule's condition reads
``ensemble_disk_watchdog_sustained_breach`` through
``daemon/services/schedule_condition.py``, whose reader walks
``checkpoint_metrics.registered_metrics()`` — a registry read that is
INDEPENDENT of ``ENSEMBLE_METRICS_ENABLED`` (that flag gates the
metrics QUERY service's HTTP surface, not the checkpoint-metrics
substrate). The gauges are therefore set + published on every sampler
tick and at every evaluation regardless of that flag; no gate exists
in this module. (Verified: ``register_gauge`` has no flag gate; the
reader path has none either.)

QUERYABLE FROM BOOT: the whole surface (three gauges + the counter) is
REGISTERED EAGERLY — ``register_metrics()`` is called at arm time, so
the metrics query door (``RegistryMetricsQueryProvider`` reads
``checkpoint_metrics.registered_metrics()``) can list the watchdog's
metrics from the first boot, not only after the first sample tick. The
registration is idempotent per process (the handles are cached in the
module globals; the substrate's ``_register`` APPENDS, so a second
registration would create a DUPLICATE metric object — hence the cache).
"""

from __future__ import annotations

import logging

from daemon import checkpoint_metrics as cm

logger = logging.getLogger(__name__)

GAUGE_UP = "ensemble_disk_watchdog_up"
GAUGE_LAST_AGE = "ensemble_disk_watchdog_last_sample_age_seconds"
GAUGE_SUSTAINED = "ensemble_disk_watchdog_sustained_breach"
GAUGE_AGED_STAGE_TREES = "ensemble_disk_watchdog_aged_stage_trees"
GAUGE_WORK_DUE = "ensemble_disk_watchdog_work_due"

#: The sample COUNTER — how many REAL samples the sampler has taken.
#: It answers "is the watchdog actually sampling?" without reading the
#: age gauge (a fresh-but-idle watchdog and a sampling watchdog differ
#: exactly here).
COUNTER_SAMPLES = "ensemble_disk_watchdog_samples_total"

#: The roster pin test reads this tuple (the liveness surface).
GAUGE_ROSTER: tuple[str, ...] = (
    GAUGE_UP,
    GAUGE_LAST_AGE,
    GAUGE_SUSTAINED,
    GAUGE_AGED_STAGE_TREES,
    GAUGE_WORK_DUE,
)

#: The WHOLE published surface (the three gauges + the counter) — the
#: "is it queryable?" roster.
METRIC_ROSTER: tuple[str, ...] = GAUGE_ROSTER + (COUNTER_SAMPLES,)

FAMILY = "disk_watchdog"


def register_gauges() -> dict[str, cm.Metric]:
    """Register the three gauges ONCE (idempotent per process).

    ``cm.register_gauge`` returns the registered handle; calling it
    twice for the same name re-registers the same object (the
    substrate's registry is keyed by name). The handles are kept in a
    module-global for ``publish()``.
    """
    global _GAUGES
    if _GAUGES:
        return dict(_GAUGES)
    _GAUGES = {
        GAUGE_UP: cm.register_gauge(
            GAUGE_UP,
            help=(
                "Disk-watchdog service liveness: 1 = sampler thread "
                "running, 0 = not running (set by the service, "
                "independent of ENSEMBLE_METRICS_ENABLED)."
            ),
            family=FAMILY,
        ),
        GAUGE_LAST_AGE: cm.register_gauge(
            GAUGE_LAST_AGE,
            help=(
                "Seconds since the disk-watchdog's last sample tick "
                "(monotonic; grows between ticks — the staleness "
                "signal)."
            ),
            family=FAMILY,
        ),
        GAUGE_SUSTAINED: cm.register_gauge(
            GAUGE_SUSTAINED,
            help=(
                "The disk-watchdog evaluator's TWO-SAMPLE sustained-"
                "breach verdict: 1 = sustained breach (ratio or avail "
                "leg, both two-sample-proven), 0 = clear. The hourly "
                "backstop schedule's condition reads THIS gauge."
            ),
            family=FAMILY,
        ),
        GAUGE_AGED_STAGE_TREES: cm.register_gauge(
            GAUGE_AGED_STAGE_TREES,
            help=(
                "Count of stage worktrees past the 24 h floor by "
                "HEAD-commit age (0 when nothing is due)."
            ),
            family=FAMILY,
        ),
        GAUGE_WORK_DUE: cm.register_gauge(
            GAUGE_WORK_DUE,
            help=(
                "Combined work-due metric: 1.0 when a sustained breach "
                "OR at least one aged stage tree is present, else 0.0. "
                "The hourly backstop schedule's condition reads THIS "
                "gauge."
            ),
            family=FAMILY,
        ),
    }
    return dict(_GAUGES)


def register_counters() -> dict[str, cm.Metric]:
    """Register the sample COUNTER ONCE (idempotent per process).

    Same caching contract as ``register_gauges`` — the substrate's
    ``_register`` APPENDS, so a second registration of the same name
    would leave a DUPLICATE metric object in the registry.
    """
    global _COUNTERS
    if _COUNTERS:
        return dict(_COUNTERS)
    _COUNTERS = {
        COUNTER_SAMPLES: cm.register_counter(
            COUNTER_SAMPLES,
            help=(
                "The number of REAL disk samples the watchdog's sampler "
                "has taken (one per successful statvfs tick, including "
                "the manual run_now tick). A rising counter with a "
                "growing last-sample age means the sampler is "
                "STALLED, not idle."
            ),
            family=FAMILY,
        ),
    }
    return dict(_COUNTERS)


def register_metrics() -> dict[str, cm.Metric]:
    """Register the WHOLE surface (three gauges + the counter).

    Called at ARM time so the metrics query door can list the
    watchdog's metrics from the first boot (queryable = registered in
    the substrate, not "published once a sample lands").
    """
    metrics = dict(register_gauges())
    metrics.update(register_counters())
    return metrics


def record_sample(count: int = 1) -> None:
    """Count ONE real sample (the sampler's per-tick increment).

    Fail-soft: a metrics failure must never kill the sampler thread.
    """
    try:
        counters = register_counters()
        counters[COUNTER_SAMPLES].inc(count)
    except Exception:  # noqa: BLE001 — metrics are advisory here
        logger.warning(
            "[disk-watchdog] sample counter increment failed", exc_info=True
        )


_GAUGES: dict[str, cm.Metric] = {}
_COUNTERS: dict[str, cm.Metric] = {}


def publish(
    *,
    up: bool,
    last_sample_age_s: float | None,
    sustained: bool,
    aged_stage_trees: int = 0,
    work_due: bool = False,
) -> None:
    """Set + publish all three gauges (unconditional — no flag gate).

    ``last_sample_age_s`` None (never sampled) publishes NOTHING for
    the age gauge — a false 0.0 would read as "fresh/healthy" (the
    liveness lie). The series stays absent until a REAL sample lands;
    the backstop reader then reports ``metric_never_published`` — an
    HONEST skip, not a lie.
    """
    gauges = register_gauges()
    try:
        gauges[GAUGE_UP].set(1.0 if up else 0.0)
        gauges[GAUGE_SUSTAINED].set(1.0 if sustained else 0.0)
        gauges[GAUGE_AGED_STAGE_TREES].set(float(aged_stage_trees))
        gauges[GAUGE_WORK_DUE].set(1.0 if work_due else 0.0)
        if last_sample_age_s is not None:
            # A REAL sample age — the only case the age gauge is set.
            gauges[GAUGE_LAST_AGE].set(float(last_sample_age_s))
            gauges[GAUGE_LAST_AGE].publish(force=True)
        gauges[GAUGE_UP].publish(force=True)
        gauges[GAUGE_SUSTAINED].publish(force=True)
        gauges[GAUGE_AGED_STAGE_TREES].publish(force=True)
        gauges[GAUGE_WORK_DUE].publish(force=True)
    except Exception:  # noqa: BLE001 — a metrics substrate failure
        # must never kill the watchdog (liveness is advisory here)
        logger.warning(
            "[disk-watchdog] gauge publish failed", exc_info=True
        )


def registered_roster() -> tuple[str, ...]:
    """The names actually registered (the pin test's read surface)."""
    gauges = register_gauges()
    return tuple(gauges.keys())


def registered_metric_roster() -> tuple[str, ...]:
    """The WHOLE registered surface (the three gauges + the counter)."""
    metrics = register_metrics()
    return tuple(metrics.keys())
