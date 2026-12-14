"""``disk_watchdog.liveness`` — the three published gauges.

* ``ensemble_disk_watchdog_up``                     — 1/0
* ``ensemble_disk_watchdog_last_sample_age_seconds`` — monotonic age
* ``ensemble_disk_watchdog_sustained_breach``       — 0/1 (the
  evaluator's TWO-SAMPLE verdict)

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
"""

from __future__ import annotations

import logging

from daemon import checkpoint_metrics as cm

logger = logging.getLogger(__name__)

GAUGE_UP = "ensemble_disk_watchdog_up"
GAUGE_LAST_AGE = "ensemble_disk_watchdog_last_sample_age_seconds"
GAUGE_SUSTAINED = "ensemble_disk_watchdog_sustained_breach"

#: The roster pin test reads this tuple (the liveness surface).
GAUGE_ROSTER: tuple[str, ...] = (GAUGE_UP, GAUGE_LAST_AGE, GAUGE_SUSTAINED)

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
    }
    return dict(_GAUGES)


_GAUGES: dict[str, cm.Metric] = {}


def publish(
    *,
    up: bool,
    last_sample_age_s: float | None,
    sustained: bool,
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
        if last_sample_age_s is not None:
            # A REAL sample age — the only case the age gauge is set.
            gauges[GAUGE_LAST_AGE].set(float(last_sample_age_s))
            gauges[GAUGE_LAST_AGE].publish(force=True)
        gauges[GAUGE_UP].publish(force=True)
        gauges[GAUGE_SUSTAINED].publish(force=True)
    except Exception:  # noqa: BLE001 — a metrics substrate failure
        # must never kill the watchdog (liveness is advisory here)
        logger.warning(
            "[disk-watchdog] gauge publish failed", exc_info=True
        )


def registered_roster() -> tuple[str, ...]:
    """The names actually registered (the pin test's read surface)."""
    gauges = register_gauges()
    return tuple(gauges.keys())
