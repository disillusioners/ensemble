"""The thread→asyncio emission BRIDGE — alert transitions reach the
daemon's REAL anomaly announce path (host-resource commission, part B /
module M2).

WHAT LIVES HERE
---------------

* :class:`AlertEmissionBridge` — the sampler-thread → event-loop
  handoff (submit NEVER blocks, NEVER raises);
* :func:`get_bridge` / :func:`reset_bridge_for_tests` — the module
  singleton pair.

THE REAL PATH (the naming correction, on the record)
----------------------------------------------------

The commission text named ``report_anomaly_from_daemon`` — that name
does NOT exist on latest.  The daemon-side anomaly announce IS
:func:`daemon.services.skill_capture_observability.emit_lane_anomaly`
(async) with :func:`daemon.services.skill_capture_observability.resolve_anomaly_service`
as the late-bound service resolver.  THIS bridge reuses that REAL path
verbatim — it does not fork a second writer: ``_emit`` resolves the
anomaly service through the bound resolver and calls
``emit_lane_anomaly`` with the rule's category/severity and the
transition's rendered description.

NAMING CORRECTION: the brief's ``report_anomaly_from_daemon`` does not
exist on latest — ``emit_lane_anomaly`` IS the daemon-side announce
(the same conclusion the package ``__init__`` docstring records).

THE HANDOFF
-----------

``submit`` runs on the SAMPLER thread (the engine's caller).  It:

1. dedupes by ``(rule_id, kind, at)`` against the bounded in-RAM queue
   (``deque(maxlen=64)`` — a repeated submit of the SAME transition is
   dropped, never double-announced);
2. hands the emission off with
   ``asyncio.run_coroutine_threadsafe(self._emit(t), loop)`` and
   attaches a done-callback that logs exceptions — the sampler thread
   never awaits, never blocks, never sees the loop's failures;
3. degrades cleanly: loop absent/closed/not-running ⇒ log ONCE (a
   flag, not per call) then DROP — the alert is lost, the tick is not.

``_emit`` resolves the anomaly service LATE (every emission): the
service appears only after boot wiring, so the resolver may return
``None`` early — those emissions are logged once and dropped.  When
the bound resolver hands back an object that already exposes
``accept_report`` (a direct anomaly service), it is passed as the
explicit ``reporter``; anything else is passed as the holder for
``resolve_anomaly_service``'s transitive walk.  Every failure inside
``_emit`` is swallowed and logged — the bridge must never raise into
the loop, and a failed announcement must not break the lane (the
same posture ``emit_lane_anomaly`` itself keeps).

THE PAYLOAD (the accept-path contract)
--------------------------------------

``emit_lane_anomaly`` is called with:

* ``agent_id="host-metric-alerts"`` and
  ``instance_id="daemon:host-metric-alerts"`` (synthetic daemon rows —
  the same convention as the observability lane's
  ``daemon:skill-capture-observability``);
* ``category=rule.category`` (a CLOSED-vocabulary category, validated
  at load);
* ``severity=rule.severity`` — FORCED to ``minor`` for RESOLVED
  transitions (an all-clear must never page as critical);
* ``description=transition.description`` — clamped to
  :data:`_DESCRIPTION_MAX_CHARS` (999 < 1000): the anomaly accept path
  caps the description at 1000 chars
  (``daemon.config`` ``description_max_chars``), so the bridge keeps
  its payload strictly under the cap instead of shipping a truncation
  surprise downstream;
* ``suspected_cause`` naming the metric / op / threshold — the
  detector's hypothesis, machine-greppable.

GATING POSTURE
--------------

EXPOSITION is gated by ``ENSEMBLE_METRICS_ENABLED``; ALERT EVALUATION
is gated by the sampler's boot success ALONE — no sampler ⇒ no
evaluation ⇒ no alerts (M3 prints that posture in the boot log; the
full statement lives in the package ``__init__`` docstring).  This
bridge adds NO gate of its own: it emits what the engine returns.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections import deque
from typing import Any, Callable

from daemon.services.metrics_query.alerting.engine import (
    KIND_RESOLVED,
    AlertTransition,
)

logger = logging.getLogger(__name__)

#: The reporting agent TYPE id (the synthetic daemon reporter).
BRIDGE_AGENT_ID = "host-metric-alerts"

#: The reporting instance id (synthetic daemon rows — the observability
#: lane's ``daemon:...`` convention).
BRIDGE_INSTANCE_ID = "daemon:host-metric-alerts"

#: The description clamp — STRICTLY under the accept path's
#: ``description_max_chars`` (1000): the bridge never ships a payload
#: the accept path has to truncate.
_DESCRIPTION_MAX_CHARS = 999

#: The emission queue's bound (transitions) — drop-oldest.
QUEUE_MAXLEN = 64


class AlertEmissionBridge:
    """The sampler-thread → event-loop handoff to the anomaly path.

    Bind the loop and the service resolver ONCE at wiring time (M3),
    then ``submit`` every engine emission from the sampler thread.
    Unbound, the bridge drops submissions with a ONE-TIME log — an
    alert that cannot be announced must not wedge the sampler.
    """

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._service_resolver: Callable[[], Any | None] | None = None
        self._queue: deque[AlertTransition] = deque(maxlen=QUEUE_MAXLEN)
        self._lock = threading.Lock()
        self._loop_warned = False
        self._resolver_empty_warned = False

    # ── binding (wiring-time, M3) ─────────────────────────────────────────

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        """Bind the event loop the emissions are handed off to.

        Called once at wiring time from the thread that owns the loop.
        ``None`` unbinds (the bridge then drops with the one-time log).
        """
        self._loop = loop

    def bind_service_resolver(
        self, resolver: Callable[[], Any | None]
    ) -> None:
        """Bind the late-bound anomaly-service resolver.

        ``resolver`` is a zero-arg callable returning a holder for
        :func:`resolve_anomaly_service` (e.g. the job service — the
        walk reaches the anomaly service through it), the anomaly
        service ITSELF (detected via its ``accept_report`` attribute
        and passed as the explicit reporter), or ``None`` (not yet
        wired — the emission is logged once and dropped).
        """
        self._service_resolver = resolver

    # ── submit (the sampler-thread entry) ─────────────────────────────────

    def submit(self, transition: AlertTransition) -> bool:
        """Hand ONE transition to the loop — NEVER blocks, NEVER raises.

        Returns ``True`` when the transition was queued and handed off,
        ``False`` when it was dropped (unbound/closed/not-running loop,
        duplicate).
        The boolean is a telemetry convenience — a caller may ignore it;
        the bridge never propagates a failure to the caller.

        The loop check runs BEFORE the dedupe record: a submission that
        could not be handed off is not recorded in the dedupe memory
        (a later retry of the same transition stays possible).
        """
        try:
            loop = self._loop
            if (
                loop is None
                or loop.is_closed()
                or not loop.is_running()
            ):
                self._warn_loop_gone()
                return False
            dedupe_key = (transition.rule.rule_id, transition.kind, transition.at)
            with self._lock:
                for queued in self._queue:
                    qkey = (
                        queued.rule.rule_id,
                        queued.kind,
                        queued.at,
                    )
                    if qkey == dedupe_key:
                        return False  # duplicate — never double-announce
                self._queue.append(transition)
            future = asyncio.run_coroutine_threadsafe(
                self._emit(transition), loop
            )
            future.add_done_callback(self._on_emit_done)
            return True
        except Exception:  # noqa: BLE001 — submit must NEVER raise
            logger.exception(
                "metric-alerts bridge: submission failed — dropped"
            )
            return False

    # ── the loop-side emission ────────────────────────────────────────────

    async def _emit(self, transition: AlertTransition) -> None:
        """Announce ONE transition through the REAL daemon path.

        Reuses :func:`emit_lane_anomaly` (THE daemon-side announce —
        see the module docstring for the naming correction) with the
        late-bound anomaly service.  Every failure is swallowed and
        logged: a failed announcement must not break the lane.
        """
        rule = transition.rule
        try:
            from daemon.services.skill_capture_observability import (
                emit_lane_anomaly,
            )

            resolved = None
            if self._service_resolver is not None:
                resolved = self._service_resolver()
            if resolved is None:
                self._warn_resolver_empty(rule.rule_id)
                return
            severity = (
                "minor" if transition.kind == KIND_RESOLVED else rule.severity
            )
            description = transition.description[
                :_DESCRIPTION_MAX_CHARS
            ]
            kwargs: dict[str, Any] = {
                "category": rule.category,
                "description": description,
                "severity": severity,
                "suspected_cause": self._suspected_cause(transition),
                "agent_id": BRIDGE_AGENT_ID,
                "instance_id": BRIDGE_INSTANCE_ID,
            }
            if callable(getattr(resolved, "accept_report", None)):
                # emit_lane_anomaly's reporter protocol is a CALLABLE
                # (``await target(...)``) — pass the bound accept_report
                # method, never the service object itself.
                kwargs["reporter"] = resolved.accept_report
            else:
                kwargs["job_service"] = resolved
            await emit_lane_anomaly(**kwargs)
        except Exception:  # noqa: BLE001 — the lane must not break
            logger.exception(
                "metric-alerts bridge: emission of %s/%s failed — "
                "swallowed",
                rule.rule_id,
                transition.kind,
            )

    @staticmethod
    def _suspected_cause(transition: AlertTransition) -> str:
        """The detector's hypothesis — names metric / op / threshold."""
        rule = transition.rule
        if transition.kind == "resolved":
            return (
                f"metric {rule.metric} fell back under {rule.op} "
                f"{rule.threshold} (resolved)"
            )
        if transition.kind == "unknown":
            return (
                f"metric {rule.metric} published no reading "
                f"(absent/None) for >= for_s {rule.for_s:g}s"
            )
        return (
            f"metric {rule.metric} {rule.op} {rule.threshold} held for "
            f"for_s {rule.for_s:g}s"
        )

    # ── degradation paths ─────────────────────────────────────────────────

    def _on_emit_done(self, future: "asyncio.Future[Any]") -> None:
        """The handoff's done-callback — log the loop-side outcome."""
        try:
            exc = future.exception()
        except asyncio.CancelledError:
            return
        except Exception:  # noqa: BLE001 — a broken future is logged
            logger.exception(
                "metric-alerts bridge: emission future failed"
            )
            return
        if exc is not None:
            logger.error(
                "metric-alerts bridge: emission raised %s: %s",
                type(exc).__name__,
                exc,
            )

    def _warn_loop_gone(self) -> None:
        """Loop absent/closed/not-running — log ONCE, then drop silently."""
        if self._loop_warned:
            return
        self._loop_warned = True
        logger.warning(
            "metric-alerts bridge: no bound (or closed / not-running) "
            "event loop — "
            "alert emissions are DROPPED until bind_loop() (this warning "
            "logs once)"
        )

    def _warn_resolver_empty(self, rule_id: str) -> None:
        """The resolver returned nothing — log ONCE, then drop silently."""
        if self._resolver_empty_warned:
            return
        self._resolver_empty_warned = True
        logger.warning(
            "metric-alerts bridge: the anomaly-service resolver returned "
            "nothing (first seen for rule %r) — emissions are DROPPED "
            "until the daemon wiring is up (this warning logs once)",
            rule_id,
        )

    def queued_count(self) -> int:
        """The live queue depth (telemetry; bounded by
        :data:`QUEUE_MAXLEN`)."""
        with self._lock:
            return len(self._queue)


#: The module singleton (created lazily; bound by M3 at wiring time).
_BRIDGE: AlertEmissionBridge | None = None
_BRIDGE_LOCK = threading.Lock()


def get_bridge() -> AlertEmissionBridge:
    """The module singleton bridge (created on first call).

    M3 binds the loop + resolver once at wiring time and submits every
    engine emission afterwards.  Tests reset it with
    :func:`reset_bridge_for_tests`.
    """
    global _BRIDGE
    with _BRIDGE_LOCK:
        if _BRIDGE is None:
            _BRIDGE = AlertEmissionBridge()
        return _BRIDGE


def reset_bridge_for_tests() -> None:
    """Drop the singleton (test-only — the next ``get_bridge`` is fresh)."""
    global _BRIDGE
    with _BRIDGE_LOCK:
        _BRIDGE = None
