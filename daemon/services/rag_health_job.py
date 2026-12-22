"""The in-daemon RAG health-probe ADAPTER (Leg A, §2.5/§9.1 order 4).

``build_rag_health_probe_executor`` produces the ``execute_fn`` that the
``rag_health_probe`` maintenance job runs on the fast-tick lane of
``MaintenanceService``. ONE cycle:

    lock → load → ONE request (health via ``to_thread`` — the thread
    carries HTTP only, A6; fidelity 1-in-3 awaited) → evaluate → save
    (+ ``pending_notice``/``pending_since`` on a transition edge) →
    heartbeat → unlock → deliver → re-lock → re-load → clear the pending
    ONLY IF it still matches the payload just delivered (N1a) → save +
    heartbeat.

Contracts honoured here:

- NEVER raises (a cycle failure is an ERROR log; the job's ``last_run``
  handling and the retry semantics belong to the maintenance service).
- The shared latch/lease contract lives in
  :mod:`daemon.rag.health_probe_ownership`; the receipt-reason
  vocabulary is ``owner_lease`` / ``lease_unreadable`` / ``lease_stale``
  / ``owner_dead`` / ``lease_degraded`` (the last one is OURS — a
  heartbeat-WRITE failure is LOUD, A11, and leaves the lease absent so
  Leg B probes fail-open) / ``pending_clear_deferred`` (the post-delivery
  re-lock failed, so the pending was NOT cleared — F-05) / ``busy`` (the
  peer holds the state lock) / ``lock_degraded`` (NP1 — the state lock
  FILE could not be opened, so the lock is DEGRADED: the deferred-clear
  is REFUSED and a pending can re-deliver on every cycle).  The tokens are
  DEFINED in the shared module (``ownership.REASON_*``) — one protocol,
  one spelling.
- Delivery REUSES the runner's transport:
  :func:`daemon.services.rag_health_delivery.deliver_rag_health_notice`
  with the daemon's sync ``engine`` (the module bridges its DB calls
  with ``to_thread`` itself).
- AT-LEAST-ONCE delivery of an EDGE (N1c): one ``alert_fired_at`` per
  outage; a failed delivery leaves the pending set (retry is intended),
  bounded by the grace window + the lease + the room-post cap.
- EVENTS (3) + METRICS (5) are a STAGE-3 SEAM: the call points are
  marked and the payloads documented, but the emitters are no-ops in
  this stage by explicit dispatch (the metric family is sequenced LAST
  per ruling E13; do NOT build it here).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Callable, Coroutine

from daemon.rag import health_probe
from daemon.rag import health_probe_ownership as ownership
from daemon.rag.config import RAGConfig
from daemon.services import rag_health_delivery
from daemon.services.event_registry import record as _event_registry_record

logger = logging.getLogger(__name__)

#: The 1-in-N fidelity cadence (2 health GETs + 1 fidelity POST per 3
#: cycles) — the runner's ``--fidelity-every`` default.
DEFAULT_FIDELITY_EVERY = 3

#: The grace window (N1b): while ``now - pending_since < grace`` the PEER
#: does not re-deliver a pending it did not create — this protects the
#: writer's delivery window and bounds duplicate deliveries.
#: Delegating wrappers over the shared ownership protocol (H1 hoist).
#: The canonical definitions live in ``daemon.rag.health_probe_ownership``;
#: these names are kept here so existing monkeypatch pins keep working.
PENDING_GRACE_SECONDS_DEFAULT = ownership.PENDING_GRACE_SECONDS_DEFAULT
CAPTURE_ONLY_ENV = ownership.CAPTURE_ONLY_ENV


def _strip_userinfo(url: str) -> str:
    """Strip ``user:pass@`` from a URL for logs/payloads (no credentials)."""
    try:
        from urllib.parse import urlsplit, urlunsplit  # noqa: PLC0415 — stdlib, lazy
        parts = urlsplit(url)
        if parts.username or parts.password:
            netloc = parts.hostname or ""
            if parts.port:
                netloc = f"{netloc}:{parts.port}"
            return urlunsplit(
                (parts.scheme, netloc, parts.path, parts.query, parts.fragment)
            )
    except ValueError:
        pass
    return url


def _now_epoch_seconds() -> int:
    """Delegating wrapper over the shared ownership protocol (H1 hoist)."""
    return ownership._now_epoch_seconds()


def _pending_since_int(state: Any) -> int:
    """Delegating wrapper over the shared ownership protocol (H1 hoist)."""
    return ownership._pending_since_int(state)


def _pending_grace_seconds() -> float:
    """Delegating wrapper over the shared ownership protocol (H1 hoist)."""
    return ownership._pending_grace_seconds()


def _surface_delivered(outcomes: Any, surface: str) -> bool:
    """Did ONE surface really carry the notice? (delivered OR captured).

    A captured payload has NOT arrived (the capture seam is the rig's
    evidence sink), so it counts as "the surface took the notice" — the
    same predicate the clearing write uses (N3).
    """
    for outcome in outcomes or ():
        if getattr(outcome, "surface", "") != surface:
            continue
        if bool(getattr(outcome, "delivered", False)) or bool(
            getattr(outcome, "captured", False)
        ):
            return True
    return False


def _outage_seconds(state: Any) -> int:
    """The outage's length in seconds (the latch's own timestamps).

    Computed from the state file's ``alert_fired_at`` → ``recovery_at``
    (both naive-UTC ISO stamps — the house's ``_now_iso`` posture), never
    from a wall clock: a malformed stamp yields 0 (the honest "unknown").
    """
    started = str(getattr(state, "alert_fired_at", "") or "")
    ended = str(getattr(state, "recovery_at", "") or "")
    if not started or not ended:
        return 0
    try:
        from datetime import datetime  # noqa: PLC0415 — stdlib, lazy

        delta = datetime.fromisoformat(ended) - datetime.fromisoformat(started)
    except ValueError:
        return 0
    return max(0, int(delta.total_seconds()))


# ── STAGE-3 SEAM (the events are WIRED; the METRIC family is DEFERRED) ──
#
# EVENTS (§2.4) — three kinds, recorded via the event registry
# (``daemon/services/event_registry/``, catalog-first, never affects the
# alert). The KindSpecs live in
# ``daemon/services/event_registry/catalog.py``:
#
#   rag_health_alert_fired      dims: host, check, health_streak,
#                               fidelity_streak, threshold, owner,
#                               seat_delivered, room_delivered, reason
#   rag_health_recovered        dims: host, outage_seconds, owner,
#                               seat_delivered, room_delivered
#   rag_health_notice_undelivered dims: transition, surface, owner, reason
#
# METRICS (§2.3, ruling E13: sequenced LAST) — the 5-metric family with
# ``service_tag="rag_health_probe"`` + ``category="dependency_health"``:
#
#   ensemble_rag_health_probe_cycles_total (counter; outcome, check)
#   ensemble_rag_health_failure_streak (gauge; check)
#   ensemble_rag_health_last_success_timestamp_seconds (gauge)
#   ensemble_rag_health_last_alert_timestamp_seconds (gauge)
#   ensemble_rag_health_last_recovery_timestamp_seconds (gauge)
#
# ⛔ THE METRIC FAMILY IS DEFERRED (ruling E13's defer-with-statement
# branch) — it is NOT built in this lane. THE BLOCKER: the shared-SSOT
# family-count pin (``tests/unit/metrics/test_metrics_family_adjudication.py``
# — ``len(CATALOG_FAMILY_VERDICTS) == 31``, the ``15 IN`` / ``6 PARTIAL``
# counts and the registered-vs-verdict set equality) is a file this lane
# does not own, and the design forbids editing it ("do NOT edit the
# ``== 31`` pin"). Building the family needs a new ``wiring/w8.py``, a
# ``CATALOG_FAMILY_VERDICTS`` row (F27), a ``REGISTERED_FAMILIES`` member,
# a ``FAMILY_SERIES_BANDS`` entry, the label vocabularies, and the four
# census-pin bumps in that adjudication file — ONE coupled ceremony in
# ONE commit. The deferral is SAFE because the ALERT path (the chat seat
# + the room post) is the load-bearing early warning, not the metric;
# the metric door is 503 ``AUTH_NOT_CONFIGURED`` whenever auth is off.


def _emit_event(kind_id: str, **dims: Any) -> None:
    """The EVENT seam — one record into the in-process event registry.

    ``record()`` is catalog-first and NEVER raises; its ``False`` return
    (an unregistered kind) must never affect the alert — the emission is
    best-effort observability BESIDE the delivery, never a gate.

    The kind ids are LITERALS at the call sites (the registry's bridge
    census reads the literal kind out of the source — a variable kind id
    would be invisible to it).
    """
    try:
        if kind_id == "rag_health_alert_fired":
            _event_registry_record("rag_health_alert_fired", **dims)
        elif kind_id == "rag_health_recovered":
            _event_registry_record("rag_health_recovered", **dims)
        elif kind_id == "rag_health_notice_undelivered":
            _event_registry_record("rag_health_notice_undelivered", **dims)
        else:
            logger.warning(
                "[rag-health] unknown event kind %r — not recorded", kind_id
            )
    except Exception as exc:  # noqa: BLE001 — the registry never breaks the alert
        logger.warning(
            "[rag-health] event %s could not be recorded (%s: %s)",
            kind_id,
            type(exc).__name__,
            exc,
        )


def _record_metrics(outcome: str, check: str, state: Any) -> None:
    """THE METRIC SEAM — DEFERRED (ruling E13's defer-with-statement).

    The 5-metric family is NOT registered in this lane: the shared-SSOT
    family-count pin (``len(CATALOG_FAMILY_VERDICTS) == 31`` in
    ``tests/unit/metrics/test_metrics_family_adjudication.py``) blocks
    it and that file is not this lane's to edit. Until the family lands,
    the probe's numbers are observable in the latch file itself
    (``cycles`` / the two streaks / ``alert_fired_at`` / ``recovery_at``)
    and in the service log — the seam stays a DOCUMENTED NO-OP.
    """
    logger.debug(
        "[rag-health] metric seam (DEFERRED — E13): outcome=%s check=%s "
        "cycles=%s",
        outcome,
        check,
        getattr(state, "cycles", None),
    )


def build_rag_health_probe_executor(
    manager_getter: Callable[[], Any],
    interval_s: float,
    *,
    threshold: int = health_probe.DEFAULT_FAILURE_THRESHOLD,
    fidelity_every: int = DEFAULT_FIDELITY_EVERY,
) -> Callable[[], Coroutine[Any, Any, None]]:
    """Build the maintenance job's ``execute_fn`` (one probe cycle).

    Args:
        manager_getter: Zero-arg callable returning the Manager (used
            for ``manager.engine`` — the delivery transport's DB handle).
        interval_s: The probe's own tick, in seconds (recorded for logs;
            the tick itself is enforced by the fast-tick lane).
        threshold: The failure threshold (the runner's default 3).
        fidelity_every: The 1-in-N fidelity cadence (default 3).

    Returns:
        An ``async def`` taking no arguments and returning ``None`` —
        the exact contract ``MaintenanceService`` awaits (:499/:580).
        NEVER raises.
    """
    if rag_health_delivery._truthy(os.environ.get(CAPTURE_ONLY_ENV)):
        # A silent dead alert on BOTH legs — the daemon would "deliver"
        # only into the capture file. The operator must see this at boot.
        logger.warning(
            "[rag-health] %s is set in the daemon env — Leg A will CAPTURE "
            "every notice instead of delivering it (no chat, no room post, "
            "no ledger row). Unset it to arm real delivery.",
            CAPTURE_ONLY_ENV,
            extra={"event": "rag_health_probe_capture_only"},
        )

    # Cross-cycle in-memory DEFERRED-CLEAR payload (F-05): the
    # ``(kind, pending_since)`` pair whose delivery succeeded but whose
    # clear could not be persisted (the re-lock failed). The next LOCKED
    # cycle stamps it into the state file and clears the pending if it
    # still matches. ``None`` = nothing deferred.
    deferred_clear: tuple[str, int] | None = None

    async def executor() -> None:
        """ONE probe cycle. Never raises; CancelledError propagates."""
        nonlocal deferred_clear
        try:
            await _run_cycle(
                manager_getter,
                interval_s,
                threshold=threshold,
                fidelity_every=fidelity_every,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the never-raises contract
            logger.error(
                "[rag-health] probe cycle failed (never-raises contract): "
                "%s: %s",
                type(exc).__name__,
                exc,
                exc_info=True,
            )

    async def _run_cycle(
        manager_getter: Callable[[], Any],
        interval_s: float,
        *,
        threshold: int,
        fidelity_every: int,
    ) -> None:
        nonlocal deferred_clear
        manager = manager_getter() if manager_getter is not None else None
        engine = getattr(manager, "engine", None) if manager is not None else None

        state_path = ownership.resolve_state_path()
        grace = _pending_grace_seconds()
        logger.debug(
            "[rag-health] cycle start (interval=%ss, threshold=%s, "
            "fidelity_every=%s, grace=%ss)",
            interval_s,
            threshold,
            fidelity_every,
            grace,
        )

        # ── LOCK → LOAD → ONE REQUEST → EVALUATE → SAVE → HEARTBEAT ──
        with ownership.state_lock(state_path) as acquired:
            if acquired is False:
                # The peer holds the lock — skip the cycle (§5.3 item 4).
                logger.info(
                    "[rag-health] state lock busy — cycle skipped (next tick)",
                    extra={"event": "rag_health_probe_lock_busy"},
                )
                return
            if acquired is None:
                # NP1 — the lock FILE could not be opened: the lock is
                # DEGRADED (there is NO cross-process protection at all).
                # The cycle still runs (the state write is atomic) and the
                # deferred-clear is REFUSED below — but the pending can then
                # NEVER clear, so the notice RE-DELIVERS on every cycle.
                # The cure is OBSERVABILITY, not a cleared marker: a distinct
                # ``lock_degraded`` reason plus a RATE-LIMITED WARNING, so a
                # sustained degradation is operator-visible without flooding
                # the journal.  NEVER clear unlocked: that would re-open the
                # lost-alert direction.
                if ownership.claim_lock_degraded_warning(state_path):
                    logger.warning(
                        "[rag-health] %s: the state lock is UNAVAILABLE — the "
                        "cycle runs WITHOUT the cross-process lock; the "
                        "deferred-clear is REFUSED, so a pending can "
                        "re-deliver on every cycle",
                        ownership.REASON_LOCK_DEGRADED,
                        extra={"event": "rag_health_probe_lock_degraded"},
                    )

            config = RAGConfig.from_env()
            state = health_probe.load_state(state_path)

            # ── F-05: the DEFERRED-CLEAR retry (the marker is the
            #    MECHANISM, shared by both legs) ──────────────────────
            # ``deferred_clear`` is the in-memory payload the delivering
            # leg could not persist (its re-lock failed). It is stamped
            # HERE, under the lock, in the SAME save that may clear the
            # pending: the marker is durable and peer-visible from this
            # save on.
            if deferred_clear is not None and acquired is True:
                ownership.mark_pending_delivered(
                    state, kind=deferred_clear[0], since=deferred_clear[1]
                )
            payload = ownership.pending_delivered_payload(state)
            if payload is not None and acquired is True:
                # The pending in the file was ALREADY DELIVERED: clear it
                # WITHOUT re-delivering, but ONLY if it still MATCHES the
                # delivered payload (the N1a predicate, shared with the
                # post-delivery clear). A peer's fresh pending is left
                # untouched and delivered normally.
                if ownership.clear_delivered_pending(state, payload):
                    health_probe.save_state_atomic(state_path, state)
                    await _write_heartbeat(state_path)
                    deferred_clear = None
                    logger.info(
                        "[rag-health] pending_clear_deferred RETRIED: cleared "
                        "the already-delivered pending '%s' WITHOUT "
                        "re-delivering it",
                        payload[0],
                    )
                    # The request below is this cycle's normal probe; the
                    # cleared pending is fully handled.
                else:
                    # The marker refers to a pending that is GONE (it was
                    # replaced by a new edge, or already cleared). The
                    # marker must not survive: it would suppress the
                    # fresh pending forever (F1). Clearing it here makes
                    # the file self-healing; the fresh pending is then
                    # delivered normally by the gate below.
                    stale_cleared = ownership.clear_stale_marker(state)
                    if stale_cleared:
                        health_probe.save_state_atomic(state_path, state)
                        await _write_heartbeat(state_path)
                    logger.info(
                        "[rag-health] pending_clear_deferred marker '%s:%s' "
                        "did not match the file's pending (%s:%s): stale "
                        "marker %s — the pending is delivered normally",
                        payload[0],
                        payload[1],
                        getattr(state, "pending_notice", ""),
                        _pending_since_int(state),
                        "CLEARED"
                        if stale_cleared
                        else "STILL PRESENT (clear refused; it still matches)",
                    )

            # ONE request per cycle: fidelity on 1 cycle in N (awaited
            # natively), health on the others (offloaded — its thread
            # carries HTTP ONLY, no DB handle, A6).
            check = health_probe.select_check(
                int(state.cycles or 0), fidelity_every
            )
            if check == "fidelity":
                outcome = await health_probe.probe_fidelity(config)
            else:
                outcome = await asyncio.to_thread(
                    health_probe.probe_health, config
                )

            new_state = health_probe.evaluate(
                state, [outcome], threshold=int(threshold)
            )
            transition = health_probe._detect_transition(state, new_state)
            host = _strip_userinfo(config.base_url)

            # STAGE-3 SEAM call points (§2.3/§2.4 above). The METRIC seam
            # is a documented no-op (the family is DEFERRED — E13); the
            # EVENT seam is emitted AFTER the delivery attempt (below), so
            # its per-surface dims carry the REAL delivery outcome.
            _record_metrics(
                "ok" if outcome.ok else "failed",
                check,
                new_state,
            )

            # E8 — the pending notice is set AT THE SAME SAVE that
            # records the transition edge (a daemon death between the
            # save and the delivery loses the CURRENT alert otherwise).
            delivered_pending_kind = ""
            delivered_pending_since = 0
            if transition in ("alert", "recovery"):
                new_state.pending_notice = transition
                new_state.pending_since = _now_epoch_seconds()
            # An inherited pending (set by a previous cycle/process) is
            # re-delivered only OUTSIDE the grace window (N1b) — inside
            # it, the writer's delivery window is protected.

            health_probe.save_state_atomic(state_path, new_state)
            await _write_heartbeat(state_path)

        # ── DELIVERY (outside the lock — §5.3 item 4) ─────────────────
        pending = getattr(new_state, "pending_notice", "") or ""
        pending_since = _pending_since_int(new_state)
        outcomes: list[Any] = []
        # int - int (R3): the clock and the field are the same type.
        pending_age = max(0, _now_epoch_seconds() - pending_since)
        # F-05/F23: a pending carrying the deferred-clear marker was
        # ALREADY DELIVERED (it awaits only its clear, performed by the
        # locked branch above on the next cycle). Neither this leg nor a
        # peer may re-deliver it.
        should_deliver = (
            bool(pending)
            and not ownership.pending_awaits_clear(new_state)
            and (
                transition in ("alert", "recovery") or pending_age >= grace
            )
        )
        if should_deliver:
            if pending == "alert":
                payload = health_probe.build_alert_payload(
                    new_state, host=host, threshold=int(threshold)
                )
            else:
                payload = health_probe.build_recovery_payload(
                    new_state, host=host
                )
            delivered_pending_kind = pending
            delivered_pending_since = int(new_state.pending_since or 0)

            outcomes = await rag_health_delivery.deliver_rag_health_notice(
                message=payload,
                notice_kind=pending,
                engine=engine,
                capture_only=False,
            )
            ok_to_clear = any(
                bool(getattr(o, "delivered", False))
                or bool(getattr(o, "captured", False))
                for o in outcomes or ()
            )  # N3 — capture is the evidence sink
            if not ok_to_clear:
                # A FAILED delivery leaves the pending set (retry is
                # intended behaviour, not a storm — N1c).
                logger.error(
                    "[rag-health] %s notice delivery FAILED on every surface "
                    "(%s) — pending_notice stays set; the next cycle retries",
                    pending,
                    ", ".join(
                        f"{getattr(o, 'surface', '?')}="
                        f"{getattr(o, 'detail', '')}"
                        for o in outcomes or ()
                    ),
                )
                _emit_event(
                    "rag_health_notice_undelivered",
                    transition=pending,
                    surface="all",
                    owner="daemon",
                    reason="delivery_failed",
                )
        else:
            ok_to_clear = False
            if pending and transition not in ("alert", "recovery"):
                logger.info(
                    "[rag-health] inherited pending '%s' is inside the grace "
                    "window (age %ss < %ss) — delivery deferred",
                    pending,
                    pending_age,
                    grace,
                )

        # ── the TRANSITION events (AFTER the delivery — §2.4) ──────────
        # The per-surface dims carry the REAL delivery outcome of the
        # notice (a dim that is always False would be a lie). The block is
        # wrapped: telemetry must NEVER skip the clearing write below.
        try:
            seat_delivered = _surface_delivered(
                outcomes, rag_health_delivery.SURFACE_ARI_SEAT
            )
            room_delivered = _surface_delivered(
                outcomes, rag_health_delivery.SURFACE_ARI_ROOM
            )
            if transition == "alert":
                _emit_event(
                    "rag_health_alert_fired",
                    host=host,
                    check=check,
                    health_streak=int(
                        new_state.health_consecutive_failures or 0
                    ),
                    fidelity_streak=int(
                        new_state.fidelity_consecutive_failures or 0
                    ),
                    threshold=int(threshold),
                    owner="daemon",
                    seat_delivered=seat_delivered,
                    room_delivered=room_delivered,
                    reason=str(new_state.last_failure_reason or ""),
                )
            elif transition == "recovery":
                _emit_event(
                    "rag_health_recovered",
                    host=host,
                    outage_seconds=_outage_seconds(new_state),
                    owner="daemon",
                    seat_delivered=seat_delivered,
                    room_delivered=room_delivered,
                )
        except Exception as exc:  # noqa: BLE001 — telemetry never breaks the cycle
            logger.warning(
                "[rag-health] the transition event could not be emitted "
                "(%s: %s)",
                type(exc).__name__,
                exc,
            )

        # ── RE-LOCK → RE-LOAD → CLEAR IF STILL OURS (N1a/F-05) ────────
        if delivered_pending_kind and ok_to_clear:
            with ownership.state_lock(state_path) as reacquired:
                if reacquired is not True:
                    # F-05 — DEFINED: do NOT clear (a clear without the
                    # lock would race the peer); keep the delivered
                    # payload in memory; the NEXT LOCKED cycle stamps it
                    # into the state file (durable, peer-visible) and
                    # clears the pending if it still matches. The
                    # WARNING + the ``pending_clear_deferred`` receipt
                    # reason record it; the delivery is NOT rolled back;
                    # the cycle is NOT an error.
                    deferred_clear = (
                        delivered_pending_kind,
                        delivered_pending_since,
                    )
                    if reacquired is None:
                        # NP1 — the lock FILE is UNAVAILABLE (DEGRADED), not
                        # merely busy: the clear can NEVER succeed while the
                        # degradation lasts, so the pending RE-DELIVERS on
                        # every cycle after the grace (an UNBOUNDED duplicate —
                        # the in-process room cap does not bind the peer leg).
                        # The cure is OBSERVABILITY, not a cleared marker: the
                        # distinct ``lock_degraded`` reason plus a RATE-LIMITED
                        # WARNING.  NEVER an unlocked write (that would
                        # re-open the lost-alert direction).
                        if ownership.claim_lock_degraded_warning(state_path):
                            logger.warning(
                                "[rag-health] %s: the post-delivery re-lock "
                                "could not take the UNAVAILABLE state lock "
                                "(%s stays set) — the clear is REFUSED and the "
                                "pending will re-deliver on every cycle",
                                ownership.REASON_LOCK_DEGRADED,
                                delivered_pending_kind,
                                extra={"event": "rag_health_probe_lock_degraded"},
                            )
                    else:
                        logger.warning(
                            "[rag-health] pending_clear_deferred: the post-delivery "
                            "re-lock failed (%s stays set) — the clear is retried "
                            "on the next cycle",
                            delivered_pending_kind,
                        )
                    return
                current = health_probe.load_state(state_path)
                if ownership.clear_delivered_pending(
                    current,
                    (delivered_pending_kind, delivered_pending_since),
                ):
                    deferred_clear = None
                    health_probe.save_state_atomic(state_path, current)
                    await _write_heartbeat(state_path)
                else:
                    # A peer already re-delivered and cleared it — do not
                    # resurrect a pending we did not win.
                    logger.info(
                        "[rag-health] pending '%s' already handled by the peer "
                        "— clear skipped",
                        delivered_pending_kind,
                    )

    async def _write_heartbeat(state_path: str) -> None:
        """Heartbeat after each state save (§5.3 item 2). LOUD on failure."""
        try:
            ownership.write_owner_heartbeat(state_path)
        except Exception as exc:  # noqa: BLE001 — lease_degraded (A11)
            logger.error(
                "[rag-health] lease_degraded: the owner heartbeat could not "
                "be written (%s: %s) — Leg B will read the lease as absent "
                "and probe fail-open",
                type(exc).__name__,
                exc,
                extra={"event": "rag_health_probe_lease_degraded"},
            )

    return executor
