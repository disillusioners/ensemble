"""The ALERT EVALUATION PULL ADAPTER (host-resource commission, part C /
module M3).

This is the LAST pull adapter in the sampler's stage A: it reads the
values THIS tick wrote (w6 runs earlier in stage A) and drives the
already-merged alert engine (M2) over them, submitting every returned
transition to the emission bridge.

THIN BY DESIGN (FENCE 1)
------------------------
NO new logic duplicating M2: the rules, the state machine and the
bridge already exist. This module only:

* registers the adapter under the family key ``"F25"``;
* lazily builds the engine ONCE (module singleton) from
  ``load_rules(valid_metric_names=...)``;
* builds the per-metric render context from the SAME readings;
* submits every transition returned by ``engine.evaluate`` to the
  bridge.

GATING POSTURE (stated explicitly, as commissioned)
----------------------------------------------------

* EXPOSITION is gated by ``ENSEMBLE_METRICS_ENABLED``.
* ALERT EVALUATION is gated by the sampler's boot success ALONE — no
  sampler ⇒ no evaluation ⇒ no alerts. The adapter adds NO gate of its
  own: it runs whenever the sampler ticks.
* The engine loads ONCE at first tick and is NEVER hot-reloaded — a
  live rule edit is a restart (the loaded rules are immutable for the
  life of the process).

REGISTERED LAST
---------------

``register_alert_adapter()`` is called AFTER ``register_w6_adapters()``
(see ``daemon/services/metrics_query/wiring/__init__.py``), so the
alert adapter is the LAST entry of ``pull_adapters()`` and reads the
values w6 wrote THIS tick.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional

from daemon.services.metrics_query.alerting.bridge import get_bridge
from daemon.services.metrics_query.alerting.engine import MetricAlertEngine
from daemon.services.metrics_query.alerting.rules import (
    MetricAlertConfigError,
    load_rules,
)

logger = logging.getLogger(__name__)

#: The module singleton engine (built lazily on the first tick).
_engine: Optional[MetricAlertEngine] = None

#: The most recent load failure (``None`` when the engine loaded OK).
_last_engine_error: Optional[BaseException] = None

_engine_lock = threading.Lock()


def reset_adapter_for_tests() -> None:
    """Reset the adapter's engine + error state (test-only)."""
    global _engine, _last_engine_error
    with _engine_lock:
        _engine = None
        _last_engine_error = None


def set_engine_for_tests(engine: MetricAlertEngine) -> None:
    """Inject an engine for tests (bypasses the lazy loader)."""
    global _engine, _last_engine_error
    with _engine_lock:
        _engine = engine
        _last_engine_error = None


def last_engine_error() -> Optional[BaseException]:
    """The load failure stored on the first failed tick (or ``None``)."""
    return _last_engine_error


def get_engine() -> Optional[MetricAlertEngine]:
    """The lazily-built engine (or ``None`` when disabled/errored)."""
    return _engine


def register_alert_adapter() -> None:
    """Register the alert evaluation pull adapter under family key
    ``"F25"``."""
    from daemon.services.metrics_query.wiring.registry import register_pull_adapter

    register_pull_adapter("F25", adapt_alert_evaluation)


def adapt_alert_evaluation(sampler: Any) -> None:
    """The F25 alert evaluation pull adapter — LAST in stage A.

    Reads ``w6.last_readings()``; if it is empty there is nothing to
    evaluate (w6 runs earlier in stage A). Lazily builds the engine
    ONCE; on a config failure the error is stored in
    :func:`last_engine_error` and logged at ERROR once, and evaluation
    stays disabled for the process (no raise into the tick).
    """
    global _engine, _last_engine_error

    try:
        import daemon.services.metrics_query.wiring.w6 as w6

        readings = w6.last_readings()
    except Exception as exc:  # noqa: BLE001 — never raise into the tick
        logger.warning("metric-alerts adapter: last_readings failed: %s", exc)
        return
    if not readings:
        return

    with _engine_lock:
        if _last_engine_error is not None:
            return
        if _engine is None:
            try:
                from daemon.services.metrics_query.wiring.registry import (
                    family_metric_names,
                )

                names = family_metric_names()
                rules = load_rules(valid_metric_names=names)
                _engine = MetricAlertEngine(rules=rules)
            except MetricAlertConfigError as exc:
                _last_engine_error = exc
                logger.error(
                    "metric-alerts: engine load FAILED — alert evaluation "
                    "disabled for this process: %s",
                    exc,
                )
                return
            except Exception as exc:  # noqa: BLE001
                _last_engine_error = exc
                logger.error(
                    "metric-alerts: engine load FAILED — alert evaluation "
                    "disabled for this process: %s",
                    exc,
                    exc_info=True,
                )
                return

        engine = _engine

    # Build the render context for ensemble_disk_used_ratio from the
    # SAME readings (bytes → GiB, only keys present).
    render_context: dict[str, dict[str, float]] = {}
    extra: dict[str, float] = {}
    size_bytes = readings.get("ensemble_disk_size_bytes")
    used_bytes = readings.get("ensemble_disk_used_bytes")
    avail_bytes = readings.get("ensemble_disk_avail_bytes")
    if size_bytes is not None:
        extra["size_gib"] = float(size_bytes) / (2 ** 30)
    if used_bytes is not None:
        extra["used_gib"] = float(used_bytes) / (2 ** 30)
    if avail_bytes is not None:
        extra["avail_gib"] = float(avail_bytes) / (2 ** 30)
    if extra:
        render_context["ensemble_disk_used_ratio"] = extra

    try:
        for transition in engine.evaluate(readings, render_context):
            get_bridge().submit(transition)
    except Exception as exc:  # noqa: BLE001 — never raise into the tick
        logger.warning("metric-alerts adapter: evaluate failed: %s", exc)


__all__ = [
    "adapt_alert_evaluation",
    "get_engine",
    "last_engine_error",
    "register_alert_adapter",
    "reset_adapter_for_tests",
    "set_engine_for_tests",
]
