"""The metric-threshold ALERT ENGINE package — declarative rules, an
OK/FIRING/UNKNOWN state machine, and the thread→asyncio bridge into the
daemon's REAL anomaly announce path (host-resource commission, part B /
module M2).

SURFACE
-------

* :mod:`~daemon.services.metrics_query.alerting.rules` —
  :class:`~daemon.services.metrics_query.alerting.rules.AlertRule`,
  :data:`~daemon.services.metrics_query.alerting.rules.DEFAULT_RULES`,
  :func:`~daemon.services.metrics_query.alerting.rules.load_rules`
  (loud, REPLACE-semantics config loading) and
  :class:`~daemon.services.metrics_query.alerting.rules.MetricAlertConfigError`;
* :mod:`~daemon.services.metrics_query.alerting.engine` —
  :class:`~daemon.services.metrics_query.alerting.engine.MetricAlertEngine`
  (the state machine + the bounded transition journal) and
  :class:`~daemon.services.metrics_query.alerting.engine.AlertTransition`;
* :mod:`~daemon.services.metrics_query.alerting.bridge` —
  :class:`~daemon.services.metrics_query.alerting.bridge.AlertEmissionBridge`
  (the sampler-thread → event-loop handoff into
  ``emit_lane_anomaly``) with
  :func:`~daemon.services.metrics_query.alerting.bridge.get_bridge` /
  :func:`~daemon.services.metrics_query.alerting.bridge.reset_bridge_for_tests`.

THE GATING POSTURE (stated explicitly, as commissioned)
-------------------------------------------------------

**EXPOSITION is gated by** ``ENSEMBLE_METRICS_ENABLED`` (the metrics
kill-switch — ``daemon/services/metrics_gate.py``).  **ALERT
EVALUATION is gated by the sampler's boot success ALONE** — no sampler
⇒ no evaluation ⇒ no alerts.  The alert engine is NOT an exposition
surface and adds NO gate of its own: when the host-resource sampler
(module M1) boots, M3 (the wiring module) drives
``MetricAlertEngine.evaluate`` per sampler tick and prints THIS posture
in the boot log; when the sampler is absent, nothing evaluates and
nothing announces.

THE NAMING CORRECTION (on the record)
-------------------------------------

The commission text named ``report_anomaly_from_daemon`` — that name
does NOT exist on latest.  The daemon-side anomaly announce IS
:func:`daemon.services.skill_capture_observability.emit_lane_anomaly`
(async), late-bound through
:func:`daemon.services.skill_capture_observability.resolve_anomaly_service`.
The bridge reuses that REAL path verbatim (see
:mod:`~daemon.services.metrics_query.alerting.bridge`).

IMPORT PURITY + THE REGISTRATION FENCE
--------------------------------------

IMPORT-SIDE-EFFECT-FREE: importing this package starts NO thread, opens
NO connection, and registers NO metric.  Fence: NO metric registration
anywhere in this module — no ``register_family_metric``, no new
exposition surface.  The commission's optional alert counters were
DECLINED (they would break the pinned series arithmetic): the alert
engine is a CONSUMER of published readings, never a producer.  The
closed anomaly vocabulary is resolved at the POINT OF USE (inside
``load_rules``) — importing the wiring package would register the W1–W5
families, so the import is deferred exactly as
:mod:`daemon.services.anomaly_vocab` defers it.

M3 WIRING NOTE
--------------

M3 wires this package into the sampler + ``daemon/api.py``: it calls
``load_rules`` at boot (after the sampler boots successfully), builds
the engine, evaluates per tick, and submits every returned transition
to the bridge singleton.  It does NOT exist yet — this module ships the
LIBRARY ONLY.
"""

from __future__ import annotations

from daemon.services.metrics_query.alerting.bridge import (
    BRIDGE_AGENT_ID,
    BRIDGE_INSTANCE_ID,
    QUEUE_MAXLEN,
    AlertEmissionBridge,
    get_bridge,
    reset_bridge_for_tests,
)
from daemon.services.metrics_query.alerting.engine import (
    JOURNAL_MAXLEN,
    KIND_FIRING,
    KIND_RESOLVED,
    KIND_UNKNOWN,
    KIND_UNKNOWN_RECOVERED,
    METRIC_ALERT_STATES,
    VALID_KINDS,
    AlertTransition,
    MetricAlertEngine,
)
from daemon.services.metrics_query.alerting.rules import (
    ALERTS_FILE_ENV_VAR,
    ALLOWED_PLACEHOLDERS,
    DEFAULT_RULES,
    OPS,
    SEVERITIES,
    AlertRule,
    MetricAlertConfigError,
    load_rules,
    plain_message,
    render_message,
)

__all__ = [
    "ALERTS_FILE_ENV_VAR",
    "ALLOWED_PLACEHOLDERS",
    "BRIDGE_AGENT_ID",
    "BRIDGE_INSTANCE_ID",
    "DEFAULT_RULES",
    "JOURNAL_MAXLEN",
    "KIND_FIRING",
    "KIND_RESOLVED",
    "KIND_UNKNOWN",
    "KIND_UNKNOWN_RECOVERED",
    "METRIC_ALERT_STATES",
    "OPS",
    "QUEUE_MAXLEN",
    "SEVERITIES",
    "VALID_KINDS",
    "AlertEmissionBridge",
    "AlertRule",
    "AlertTransition",
    "MetricAlertConfigError",
    "MetricAlertEngine",
    "get_bridge",
    "load_rules",
    "plain_message",
    "render_message",
    "reset_bridge_for_tests",
]
