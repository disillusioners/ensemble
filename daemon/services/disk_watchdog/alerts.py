"""``disk_watchdog.alerts`` — the alert path (anomaly ledger + room + watchers).

Every emission fans out to THREE surfaces and persists ONE
``disk_watchdog_alert`` row:

1. the anomaly ledger — REUSED house path
   ``emit_lane_anomaly`` (daemon/services/skill_capture_observability.py)
   with the anomaly service's ``accept_report`` as the explicit
   reporter (the metric-alerts bridge precedent, bridge.py:162→208);
2. a ROOM post — the global system room (the ONE ``ari_room`` keyed
   by ``SYSTEM_ROOM_KIND_ARI`` — the house system-room convention;
   resolved via the room repository's sentinel-kind lookup, never
   created here);
3. EVERY subscribed watcher — each ``active`` ``disk_watchdog_watcher``
   row receives the alert via the internal instance-delivery API
   ``manager.enqueue_message_job`` (the same delivery path scheduler
   fires use).  A watcher whose instance is BUSY (``running`` or
   ``waiting_children``) is DEFERRED, not delivered: the durable
   enqueue would mint a PENDING Task that can never dispatch (the D8
   circular wait).  The skip is recorded on the per-watcher receipt
   (``skipped_reason="instance-busy"``), the watcher is NOT counted as
   notified, and the fan-out is re-derived from the active-watcher
   census on the next watchdog tick, so the notice lands once the
   instance is idle.

THE ROOM RELAY IS THROTTLED TO STATE CHANGES (disk-watchdog v2.1
requirement C). Surfaces 1, 3 and the alert ROW run EXACTLY as before
on EVERY emission — nothing is lost. The room (the human-facing
surface) hears an emission only when its ``(room_key, room_state)``
is new or CHANGED, and a persistent unchanged state at most ONE
``[digest]`` line per ``ROOM_DIGEST_INTERVAL_S`` (one clock per
Alerter, global across keys). What the room did is recorded on the
row as ``payload["room_decision"]``.

The alert path FAILS OPEN: an alert is the thing that must survive
degradation — every surface failure is contained and logged, and the
``disk_watchdog_alert`` row is persisted regardless (best-effort; a
persist failure is logged, never raised into the caller).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable

from . import storage

if TYPE_CHECKING:  # type-only — never a runtime import cycle
    from .config import WatchdogConfig

logger = logging.getLogger(__name__)

#: The synthetic reporter identity for daemon-side rows (the bridge
#: precedent — daemon rows carry a synthetic instance id).
ALERT_AGENT_ID = "disk-watchdog"
ALERT_INSTANCE_ID = "00000000-0000-0000-0000-d1skwa7chd0g"

#: The anomaly-ledger category (folded into the closed vocabulary).
ANOMALY_CATEGORY = "resource-exhaustion"

#: Severity vocabulary (the alert row's service-owned enum).
SEVERITY_CAUTION = "caution"
SEVERITY_CRITICAL = "critical"
STATE_FIRING = "firing"
STATE_RESOLVED = "resolved"

#: The room-post author name (house convention: system posts name the lane).
ROOM_AUTHOR_NAME = "disk-watchdog"

#: ROOM_DIGEST_INTERVAL_S — the room relay's digest window (disk-watchdog
#: v2.1 requirement C). A ``(room_key, room_state)`` the room has ALREADY
#: heard is suppressed until this many seconds have passed since the last
#: room line (ANY key — one clock per Alerter); then it is said ONCE as a
#: ``[digest]`` line and suppressed again. A MODULE CONSTANT on purpose,
#: NOT a managed setting: the fourteen locked disk-watchdog settings are
#: untouched.
ROOM_DIGEST_INTERVAL_S = 1800.0

#: The per-key room-state map bound (the OLDEST entry drops first —
#: bounded memory; a dropped key simply re-posts on its next emission).
ROOM_STATE_CAP = 64

#: ``AlertOutcome.room_decision`` — the closed vocabulary of what the
#: room leg did with ONE emission.
ROOM_POSTED = "posted"  # a new / changed (key, state) — posted in full
ROOM_DIGEST = "digest"  # an unchanged state past the window — "[digest] " line
ROOM_SKIPPED = "skipped"  # unchanged inside the window — the room stayed quiet
ROOM_MUTED = "muted"  # the caller muted the room leg for this emission
ROOM_FAILED = "failed"  # the post RAISED (contained; the token is not recorded)
ROOM_UNAVAILABLE = "unavailable"  # no room service / no room id (not recorded)

#: The digest line's prefix on the room body.
ROOM_DIGEST_PREFIX = "[digest] "

#: The BUSY instance statuses — a target that is mid-turn (``running``)
#: or parked waiting for its children (``waiting_children``).  A
#: system-originated notice into a BUSY target would durable-enqueue and
#: mint a PENDING Task that can never dispatch (the D8 circular wait),
#: so the notice is DEFERRED, never dropped.  The vocabulary mirrors the
#: scheduler's "running or waiting -> skip" rule
#: (``daemon/sources/adapters/scheduler.py`` ``_is_instance_active``).
#: The twin copy lives in ``daemon/services/schedule_fire_notify.py``
#: (the two D8 notice guards share it; ``daemon/constants.py`` is
#: content-SHA256 sealed, so the set is NOT hoisted there).
BUSY_INSTANCE_STATUSES = frozenset({"running", "waiting_children"})

#: THE EXPLICIT NO-MEASUREMENT SENTINEL for the alert row's NOT NULL
#: columns: ``ratio=-1.0`` / ``avail=-1``.  Both sit OUTSIDE the legal
#: ratio domain [0, 1] and the legal byte domain [0, inf), so no query
#: can mistake the row for a reading.  A fake ``0.0``/``0`` pair would
#: read as a CLEAN volume — house rule: a zero sample is NO sample,
#: never a healthy zero.
NO_MEASUREMENT_RATIO = -1.0
NO_MEASUREMENT_AVAIL = -1

#: The observation line of a notice that carries NO disk reading (the
#: sampler's statvfs failed / no sample exists).  It contains NO digit
#: on purpose: "0.0000" is the SHAPE of a clean volume, so a blind
#: notice must never render one.
NO_MEASUREMENT_LINE = (
    "Observed: (no disk measurement — this notice carries no disk reading)."
)

#: STALE_GAP_FACTOR — the house's EXISTING staleness factor (the W7
#: tick-gap multiple: a gap above ``STALE_GAP_FACTOR × interval`` means
#: the watchdog was blind for that span).  It lives HERE now — this
#: module owns the measurement vocabulary — and the sibling modules
#: import it from here (the copy in ``service.py`` is moved to import
#: it by the module that owns ``service.py``; this module does NOT
#: touch ``service.py``).  It is REUSED, never re-invented: a second
#: threshold for the same notion of staleness would be a drift magnet.
STALE_GAP_FACTOR = 3.0

#: The measured-age fragments (the rendered vocabulary).  A reading's
#: AGE IS PART OF THE FACT: a bare number could be seconds old or
#: hours old, so the age ALWAYS travels with the reading — and an
#: unknown age is SAID, never read as current.
#:
#: ``(sampled 37s ago)`` — fresh (inside the staleness bound)
#: ``(STALE — sampled 4210s ago)`` — past the bound
#: ``(STALE — sampled age unknown)`` — the age cannot be derived
AGE_FRAGMENT_FRESH = "(sampled {age:.0f}s ago)"
AGE_FRAGMENT_STALE = "(STALE — sampled {age:.0f}s ago)"
AGE_FRAGMENT_UNKNOWN = "(STALE — sampled age unknown)"


def _sample_age_seconds(
    sampled_at: str | None, now_epoch: float
) -> float | None:
    """The reading's age in seconds, or ``None`` when it is UNKNOWN.

    The age = ``now`` − the stamp's UTC epoch.  The stamp is the
    sample's OWN naive-UTC ISO-8601 stamp, parsed EXACTLY like
    ``Sample.epoch`` does (``datetime.fromisoformat(stamp)`` with the
    timezone pinned to UTC — a naive ``.timestamp()`` would read it as
    LOCAL time, the DST hazard).  An UNPARSEABLE stamp yields ``None``
    (the age is UNKNOWN — never a guess).

    A NEGATIVE age (a stamp from the FUTURE — clock skew, a hand-made
    stamp) is also UNKNOWN: the reading's freshness cannot be
    certified, and "ago" with a negative number is not a fact anyone
    can read (fail-closed — never rendered as fresh).
    """
    if not sampled_at:
        return None
    try:
        from datetime import datetime, timezone

        stamp_epoch = (
            datetime.fromisoformat(str(sampled_at))
            .replace(tzinfo=timezone.utc)
            .timestamp()
        )
    except (TypeError, ValueError, OverflowError, OSError):
        # Unparseable ⇒ UNKNOWN (mirrors ``Sample.epoch``'s posture).
        return None
    try:
        age = float(now_epoch) - float(stamp_epoch)
    except (TypeError, ValueError):
        return None
    if age < 0.0:
        return None
    return age


def measurement_age_seconds(
    sampled_at: str | None, *, now_epoch: float
) -> float | None:
    """The reading's age in seconds — the PUBLIC form of the parse.

    The SAME number the private ``_sample_age_seconds`` derives: that
    helper is REUSED (never re-implemented — one parse, one answer, no
    drift between the two surfaces), so the age a consumer SHOWS and
    the age the alerter RENDERS are the same age.

    ``None`` means the age is UNKNOWN (no stamp, an unparseable stamp,
    a stamp from the future) — an unknown age is SAID, never read as
    current.

    A consumer that needs the STALENESS flag as well uses the
    vocabulary helper ``derive_measurement_age`` (the same bound, the
    same wording); this helper is the machine-readable NUMBER.
    """
    return _sample_age_seconds(sampled_at, now_epoch)


def _stale_bound_s(cfg: WatchdogConfig | None) -> float | None:
    """The staleness bound in seconds, or ``None`` when it is UNKNOWN.

    The bound is the house's ``STALE_GAP_FACTOR × sample_interval_s``:
    a reading older than that many sample intervals is STALE.  With NO
    config there is NO bound — and a reading whose freshness cannot be
    certified is STALE (fail-closed: never certify freshness without a
    bound).
    """
    if cfg is None:
        return None
    try:
        return STALE_GAP_FACTOR * float(cfg.sample_interval_s)
    except (TypeError, ValueError):
        return None


def derive_measurement_age(
    sampled_at: str | None,
    *,
    now_epoch: float,
    cfg: WatchdogConfig | None = None,
) -> tuple[str, bool]:
    """Derive a measured reading's AGE fragment + its staleness flag.

    THE PUBLIC VOCABULARY HELPER: the sibling renderers import it so
    every surface says the SAME thing about the SAME reading.  It takes
    the ABSOLUTE stamp of the reading (``sampled_at`` — never a
    pre-computed age) and the CURRENT epoch (``now_epoch`` — the age
    is derived at RENDER time, never snapshotted at sample time), and
    returns ``(fragment, stale)``:

    * ``("(sampled 37s ago)", False)`` — inside the bound;
    * ``("(STALE — sampled 4210s ago)", True)`` — past the bound;
    * ``("(STALE — sampled age unknown)", True)`` — the age cannot be
      derived (no stamp, an unparseable stamp, a stamp from the
      future) or the bound itself is unknown (no config) — fail-closed:
      an unknown age NEVER reads as current.

    The bound is ``STALE_GAP_FACTOR × cfg.sample_interval_s``.
    """
    age_s = _sample_age_seconds(sampled_at, now_epoch)
    if age_s is None:
        return AGE_FRAGMENT_UNKNOWN, True
    bound_s = _stale_bound_s(cfg)
    if bound_s is None:
        # NO BOUND ⇒ the freshness cannot be certified ⇒ STALE.
        return AGE_FRAGMENT_STALE.format(age=age_s), True
    if age_s > bound_s:
        return AGE_FRAGMENT_STALE.format(age=age_s), True
    return AGE_FRAGMENT_FRESH.format(age=age_s), False


@dataclass(frozen=True)
class WatcherReceipt:
    """The per-watcher delivery receipt (bounded, JSON-safe).

    ``delivered`` IS the notified accounting (the watcher was handed the
    notice); ``skipped_reason`` says WHY it was not (``"instance-busy"``
    — the D8 busy guard deferred the notice); ``error`` says what raised.
    A receipt is ALWAYS produced for a watcher that was reached, so a
    skip is never silent.
    """

    instance_id: str
    delivered: bool = False
    skipped_reason: str = ""
    error: str = ""


@dataclass(frozen=True)
class AlertOutcome:
    """The per-emission fan-out receipt (bounded, JSON-safe).

    The scalar fields are JSON-safe as they stand; ``watcher_receipts``
    holds ``WatcherReceipt`` dataclasses (``dataclasses.asdict`` for a
    JSON-safe view).
    """

    severity: str
    state: str
    text: str
    anomaly_ok: bool = False
    room_ok: bool = False
    room_id: str = ""
    #: What the room leg did (the ``ROOM_*`` vocabulary above). ``posted``
    #: is the default so a receipt built elsewhere reads as the
    #: pre-throttle behaviour.
    room_decision: str = ROOM_POSTED
    watchers_notified: int = 0
    #: The watchers whose notice was DEFERRED (the D8 busy guard — the
    #: target instance was busy).  A deferred watcher is NOT notified and
    #: is re-derived from the active-watcher census on the next tick.
    watchers_skipped: int = 0
    #: The per-watcher receipts (bounded, JSON-safe).
    watcher_receipts: tuple = field(default_factory=tuple)
    alert_row_id: int | None = None
    errors: tuple = field(default_factory=tuple)


def _instance_status(manager: Any, instance_id: str) -> str:
    """The target instance's status string ("" when it cannot be read).

    THE HOUSE READ (cf. ``daemon/services/disk_watchdog/owner_tap.py``'s
    ``_owner_is_dead``): ``manager._instance_repository.get(instance_id)``
    then ``getattr(row, "status", "")`` normalised through the enum's
    ``.value`` (the runtime vocabulary is the lowercase string).

    FAIL-OPEN: a read that raises returns "" — the caller then treats the
    target as NOT busy, because an operator-safety signal must never be
    silenced by a transient DB error.  An absent row is "" too (the
    notice keeps the pre-guard behaviour: only a BUSY target is
    deferred).
    """
    try:
        repo = getattr(manager, "_instance_repository", None)
        if repo is None:
            return ""
        row = repo.get(instance_id)
    except Exception as exc:  # noqa: BLE001 — an unreadable target is not busy
        logger.warning(
            "[disk-watchdog] watcher instance status read failed for %s: %s",
            instance_id,
            exc,
        )
        return ""
    if row is None:
        return ""
    status = getattr(row, "status", "")
    value = getattr(status, "value", status)
    return str(value or "").strip().lower()


class Alerter:
    """The alert fan-out (anomaly ledger + room + watchers + row)."""

    def __init__(
        self,
        engine: Any,
        *,
        manager: Any = None,
        room_message_provider: Callable[[], Any] | None = None,
        anomaly_reporter_provider: Callable[[], Any] | None = None,
        enqueue_message_provider: Callable[..., Any] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._engine = engine
        self._manager = manager
        self._room_message_provider = room_message_provider
        self._anomaly_reporter_provider = anomaly_reporter_provider
        self._enqueue_message_provider = enqueue_message_provider
        self._clock = clock
        # The ROOM RELAY's state map (v2.1 requirement C): room key →
        # (last token POSTED to the room, the epoch it was posted). The
        # digest clock is ONE per Alerter (global across keys).
        self._room_last: dict[str, tuple[str, float]] = {}
        self._room_digest_clock: float | None = None
        self._room_lock = threading.Lock()

    # ── the entry ───────────────────────────────────────────────────────

    async def emit(
        self,
        *,
        severity: str,
        state: str,
        text: str,
        used_ratio: float | None = None,
        avail_bytes: int | None = None,
        payload: dict | None = None,
        cfg: WatchdogConfig | None = None,
        room_key: str | None = None,
        room_state: str | None = None,
        room_mute: bool = False,
        sampled_at: str | None = None,
    ) -> AlertOutcome:
        """Emit ONE alert to all three surfaces + persist the row.

        FAILS OPEN: surface failures are contained into ``errors`` —
        the row is still written, the other surfaces still fire.

        ``sampled_at`` is the ABSOLUTE stamp (the sample's own naive-UTC
        ISO-8601 ``ts``) of the reading THIS NOTICE CARRIES.  It is
        what makes the rendered age honest: the age is derived AT RENDER
        TIME from the stamp, so a notice says how old its reading is
        instead of printing a bare number that could be minutes or hours
        old.  A measured notice WITHOUT a stamp renders the explicit
        unknown-age fragment (never a bare number).

        NO MEASUREMENT IS A FIRST-CLASS STATE: ``used_ratio=None`` (or
        ``avail_bytes=None``) means THIS NOTICE CARRIES NO DISK
        MEASUREMENT — the body then renders the explicit no-measurement
        line (no digit) and the row stores the -1.0/-1 sentinel plus the
        payload marker ``"measurement": "none"``.  A measured notice
        carries the real values (``"measurement": "ok"``) AND its age:
        the row's payload stores the ABSOLUTE stamp under
        ``"sampled_at"`` (never a snapshot age — that would be stale by
        definition).  NEVER a fake 0.0/0 pair: zero is the SHAPE of a
        clean volume, so a blind notice must never read as a healthy
        zero (house rule: a zero sample is NO sample).

        THE ROOM LEG IS STATE-CHANGE GATED (v2.1 requirement C). The
        surfaces 1 (anomaly), 3 (watchers) and 4 (the row) run on EVERY
        emission exactly as before. The room hears the body only when
        ``(room_key or "default", room_state or whitespace-collapsed
        text)`` is new or changed (``posted``); an unchanged state past
        ``ROOM_DIGEST_INTERVAL_S`` is said once as a ``[digest]`` line
        (``digest``), otherwise the room stays quiet (``skipped``);
        ``room_mute`` silences the room leg outright (``muted``). A post
        that raises or finds no room is ``failed`` / ``unavailable`` and
        the token is NOT recorded — the next identical emission retries.
        The decision rides the row as ``payload["room_decision"]``.
        """
        errors: list[str] = []
        body = self._render_body(
            text, used_ratio, avail_bytes, cfg, payload, sampled_at
        )

        # ── 1. the anomaly ledger (the REUSED house path) ──────────────────
        anomaly_ok = False
        try:
            anomaly_ok = await self._emit_anomaly(severity, body, payload or {})
        except Exception as exc:  # noqa: BLE001 — contained, fail-open
            errors.append(f"anomaly: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] anomaly-ledger emission failed: %s",
                exc,
                exc_info=True,
            )

        # ── 2. the room post (STATE-CHANGE GATED — v2.1 requirement C) ────
        # The decision + the slot reservation are SYNCHRONOUS (no await
        # between them), so two emissions of one (key, state) cannot both
        # decide "posted". A post that does not land UNDOES the reservation.
        room_ok = False
        room_id = ""
        room_decision, room_body, undo = self._reserve_room(
            room_key, room_state, text, room_mute, body
        )
        if room_decision in (ROOM_POSTED, ROOM_DIGEST):
            raised = False
            try:
                room_ok, room_id = await self._post_room(room_body)
            except Exception as exc:  # noqa: BLE001 — contained, fail-open
                raised = True
                errors.append(f"room: {type(exc).__name__}: {exc}")
                logger.warning(
                    "[disk-watchdog] room post failed: %s", exc, exc_info=True
                )
            if not room_ok:
                # The token is NOT recorded: the next identical emission
                # retries (a transient room failure never silences a state).
                self._undo_room(undo)
                room_decision = ROOM_FAILED if raised else ROOM_UNAVAILABLE

        # ── 3. every subscribed watcher ────────────────────────────────────
        watchers_notified = 0
        watcher_receipts: list[WatcherReceipt] = []
        try:
            (
                watchers_notified,
                watcher_receipts,
                watcher_errors,
            ) = await self._notify_watchers(body)
            errors.extend(watcher_errors)
        except Exception as exc:  # noqa: BLE001 — contained, fail-open
            errors.append(f"watchers: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] watcher fan-out failed: %s",
                exc,
                exc_info=True,
            )

        # ── 4. persist the row (best-effort, best-late-than-never) ─────────
        # The row says what the room did — on a COPY (the caller's payload
        # dict is never mutated; surfaces 1 and 3 read the original).
        row_payload = dict(payload or {})
        row_payload["room_decision"] = room_decision
        row_id = None
        try:
            row_id = self._persist_row(
                severity,
                state,
                used_ratio,
                avail_bytes,
                body,
                cfg,
                row_payload,
                sampled_at,
            )
        except Exception as exc:  # noqa: BLE001 — contained
            errors.append(f"alert_row: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] alert row persist failed: %s",
                exc,
                exc_info=True,
            )

        return AlertOutcome(
            severity=severity,
            state=state,
            text=body,
            anomaly_ok=anomaly_ok,
            room_ok=room_ok,
            room_id=room_id,
            room_decision=room_decision,
            watchers_notified=watchers_notified,
            watchers_skipped=sum(
                1 for receipt in watcher_receipts if receipt.skipped_reason
            ),
            watcher_receipts=tuple(watcher_receipts),
            alert_row_id=row_id,
            errors=tuple(errors),
        )

    # ── surface 1: the anomaly ledger ───────────────────────────────────

    async def _emit_anomaly(
        self, severity: str, body: str, payload: dict
    ) -> bool:
        """REUSED emit_lane_anomaly → AnomalyService.accept_report.

        The bridge precedent: emit_lane_anomaly takes a CALLABLE
        reporter (``accept_report``), never the service object.
        """
        from daemon.services.skill_capture_observability import (
            emit_lane_anomaly,
        )

        reporter = None
        if self._anomaly_reporter_provider is not None:
            reporter = self._anomaly_reporter_provider()
        else:
            service = self._resolve_anomaly_service()
            if service is not None and callable(
                getattr(service, "accept_report", None)
            ):
                reporter = service.accept_report

        suspected = str(payload.get("reason", ""))[:200] or None
        # The anomaly tiers are minor|major|critical: the watchdog's
        # caution band maps to major (a breach is never minor), the
        # relay band to critical.
        anomaly_severity = "critical" if severity == SEVERITY_CRITICAL else "major"
        result = await emit_lane_anomaly(
            category=ANOMALY_CATEGORY,
            description=body[:900],
            severity=anomaly_severity,
            suspected_cause=suspected,
            agent_id=ALERT_AGENT_ID,
            instance_id=ALERT_INSTANCE_ID,
            reporter=reporter,
        )
        return bool(result)

    def _resolve_anomaly_service(self) -> Any | None:
        """The late-bound anomaly service (the job-service walk)."""
        if self._manager is not None:
            job_service = getattr(self._manager, "_job_service", None)
            if job_service is not None:
                return job_service
        try:
            from daemon.services.anomaly_service import AnomalyService

            return AnomalyService(self._engine)
        except Exception:  # noqa: BLE001 — resolver degrades to None
            return None

    # ── surface 2: the room post (STATE-CHANGE GATED) ──────────────────

    def _reserve_room(
        self,
        room_key: str | None,
        room_state: str | None,
        text: str,
        room_mute: bool,
        body: str,
    ) -> tuple[str, str, tuple | None]:
        """Decide the room leg SYNCHRONOUSLY and reserve its slot.

        Returns ``(decision, room_body, undo)``:

        * ``ROOM_MUTED`` — the caller muted this emission (nothing is
          recorded; the mute never advances the digest clock);
        * ``ROOM_POSTED`` — the key was never posted OR its token
          changed: the full body, the slot is recorded and the digest
          clock reset;
        * ``ROOM_DIGEST`` — the token is unchanged and at least
          ``ROOM_DIGEST_INTERVAL_S`` passed since the last room line
          (ANY key): the body prefixed ``[digest] ``;
        * ``ROOM_SKIPPED`` — unchanged inside the window: no body.

        The token is ``room_state`` when the caller supplied one, else
        the whitespace-collapsed TEXT (the rendered body carries the
        per-tick observed line, which would never repeat). ``undo``
        restores the map and the clock when the post does not land —
        the token is then NOT recorded and the next identical emission
        retries.
        """
        key = str(room_key) if room_key else "default"
        if room_state is not None:
            token = str(room_state)
        else:
            token = " ".join(str(text).split())
        now = float(self._clock())
        with self._room_lock:
            previous = self._room_last.get(key)
            previous_clock = self._room_digest_clock
            if room_mute:
                return ROOM_MUTED, "", None
            if previous is None or previous[0] != token:
                decision = ROOM_POSTED
                room_body = body
            elif (
                previous_clock is None
                or (now - previous_clock) >= ROOM_DIGEST_INTERVAL_S
            ):
                decision = ROOM_DIGEST
                room_body = ROOM_DIGEST_PREFIX + body
            else:
                decision = ROOM_SKIPPED
                room_body = ""
            if decision == ROOM_SKIPPED:
                return decision, room_body, None
            self._room_last[key] = (token, now)
            self._room_digest_clock = now
            self._trim_room_map()
            return decision, room_body, (key, previous, previous_clock)

    def _undo_room(self, undo: tuple | None) -> None:
        """Roll back a reservation whose post did not land."""
        if undo is None:
            return
        key, previous, previous_clock = undo
        with self._room_lock:
            if previous is None:
                self._room_last.pop(key, None)
            else:
                self._room_last[key] = previous
            self._room_digest_clock = previous_clock

    def _trim_room_map(self) -> None:
        """Bound the per-key map at ``ROOM_STATE_CAP`` (oldest dropped)."""
        while len(self._room_last) > ROOM_STATE_CAP:
            oldest = min(
                self._room_last, key=lambda name: self._room_last[name][1]
            )
            self._room_last.pop(oldest, None)

    def _resolve_room_message_service(self) -> Any | None:
        """The room append service (manager-owned; test seam honored)."""
        if self._room_message_provider is not None:
            return self._room_message_provider()
        if self._manager is not None:
            service = getattr(self._manager, "_room_chat_service", None)
            if service is not None:
                return service
        return None

    def _resolve_alert_room_id(self, room_service: Any) -> str | None:
        """The TARGET ROOM — the global system room (house convention).

        The ONE ``ari_room`` keyed by ``SYSTEM_ROOM_KIND_ARI`` (the
        sentinel-scoped global system room). No room is CREATED here:
        an absent room degrades the room leg — the failure PROPAGATES
        to the emit handler so the receipt SAID it (fail-open, said).
        """
        from daemon.repositories.room.models import SYSTEM_ROOM_KIND_ARI

        repo = getattr(room_service, "_repo", None)
        if repo is None:
            return None
        room = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
        if not room:
            return None
        return str(room.get("room_id") or room.get("id") or "")

    async def _post_room(self, body: str) -> tuple[bool, str]:
        room_service = self._resolve_room_message_service()
        if room_service is None:
            return False, ""
        room_id = self._resolve_alert_room_id(room_service)
        if not room_id:
            return False, ""
        await room_service.append_message(
            room_id=room_id,
            author_instance_id=ALERT_INSTANCE_ID,
            author_name=ROOM_AUTHOR_NAME,
            text_body=body,
        )
        return True, room_id

    # ── surface 3: the watcher fan-out ──────────────────────────────────

    async def _instance_is_busy(self, instance_id: str) -> bool:
        """Is the target instance BUSY (mid-turn / parked on children)?

        THE D8 BUSY GUARD.  A durable enqueue into a busy instance mints
        a PENDING Task that can never dispatch (the D8 circular wait), so
        the notice is DEFERRED instead.

        The status read is a BLOCKING DB read — it runs on a worker
        thread so the event loop is never held (the house rule).  The
        read itself is FAIL-OPEN (see ``_instance_status``): a target
        whose status cannot be read is NOT busy, because an
        operator-safety signal must never be silenced by a transient DB
        error.
        """
        if self._manager is None:
            return False
        status = await asyncio.to_thread(
            _instance_status, self._manager, instance_id
        )
        return status in BUSY_INSTANCE_STATUSES

    async def _notify_watchers(
        self, body: str
    ) -> tuple[int, list[WatcherReceipt], list[str]]:
        """Deliver to EVERY active watcher via ``enqueue_message_job``.

        The internal instance-delivery API (the same delivery path the
        scheduler adapter and husk-recovery use — daemon/manager.py
        ``enqueue_message_job`` → InstanceMessagingService). Returns
        ``(delivered_count, receipts, per_watcher_errors)`` — a failed
        watcher is SAID (fail-open), never silent.

        THE D8 BUSY GUARD: a watcher whose instance is BUSY (``running``
        or ``waiting_children``) is SKIPPED — a durable enqueue into a
        busy instance mints a PENDING Task that can never dispatch (the
        D8 circular wait).  The skip is DEFERRED, never dropped: the
        receipt carries ``skipped_reason="instance-busy"``, the watcher
        is NOT counted as notified, and the fan-out is re-derived from
        the active-watcher census on the next watchdog tick, so the
        notice lands once the instance is idle.
        """
        rows = storage.active_watchers(self._engine)
        if not rows:
            return 0, [], []
        delivered = 0
        receipts: list[WatcherReceipt] = []
        failures: list[str] = []
        for row in rows:
            instance_id = getattr(row, "instance_id", None)
            if not instance_id:
                continue
            if await self._instance_is_busy(instance_id):
                receipts.append(
                    WatcherReceipt(
                        instance_id=instance_id,
                        delivered=False,
                        skipped_reason="instance-busy",
                    )
                )
                logger.info(
                    "[disk-watchdog] watcher %s is busy — notice deferred",
                    instance_id,
                )
                continue
            try:
                await self._enqueue_message(instance_id, body)
                delivered += 1
                receipts.append(
                    WatcherReceipt(instance_id=instance_id, delivered=True)
                )
            except Exception as exc:  # noqa: BLE001 — per-watcher contained
                failures.append(f"watcher {instance_id}: {type(exc).__name__}: {exc}")
                receipts.append(
                    WatcherReceipt(
                        instance_id=instance_id,
                        delivered=False,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
                logger.warning(
                    "[disk-watchdog] watcher delivery to %s failed: %s",
                    instance_id,
                    exc,
                )
        return delivered, receipts, failures

    async def _enqueue_message(self, instance_id: str, body: str) -> Any:
        if self._enqueue_message_provider is not None:
            return await self._enqueue_message_provider(instance_id, body)
        manager = self._manager
        if manager is None or not callable(
            getattr(manager, "enqueue_message_job", None)
        ):
            raise RuntimeError("manager.enqueue_message_job unavailable")
        return await manager.enqueue_message_job(
            instance_id=instance_id,
            message=body,
            source="disk_watchdog",
            priority=1,
        )

    # ── surface 4: the alert row ────────────────────────────────────────

    def _persist_row(
        self,
        severity: str,
        state: str,
        used_ratio: float | None,
        avail_bytes: int | None,
        body: str,
        cfg: WatchdogConfig | None,
        payload: dict | None,
        sampled_at: str | None = None,
    ) -> int | None:
        from daemon.models.disk_watchdog import DiskWatchdogAlert

        # THE NO-MEASUREMENT SENTINEL: a notice with NO reading stores
        # -1.0 / -1 (outside the legal ratio/byte domains) — NEVER a
        # fake 0.0/0 pair, which would read as a healthy volume.
        if used_ratio is None or avail_bytes is None:
            no_measurement = True
            ratio = NO_MEASUREMENT_RATIO
            avail = NO_MEASUREMENT_AVAIL
        else:
            no_measurement = False
            ratio = used_ratio
            avail = avail_bytes
        # THE ABSOLUTE STAMP of the reading this row carries — NEVER a
        # snapshot AGE: an age is stale by definition (it describes the
        # moment it was taken, not the moment the row is read).  The
        # durable truth is the stamp PLUS the row's own ``ts``.  A row
        # with no reading carries no stamp (None) — the stamp describes
        # a reading, and the row has none.
        row_sampled_at = None if no_measurement else sampled_at
        row = DiskWatchdogAlert(
            ts=storage.now_iso(),
            severity=severity,
            state=state,
            ratio=ratio,
            avail=avail,
            payload={
                "message": body[:2000],
                "cfg": (cfg.as_dict() if cfg is not None else {}),
                **(payload or {}),
                # The ABSOLUTE stamp rides with the measurement marker:
                # a reader of the row can say how old the reading is
                # (the stamp + the row's ts) without trusting a number
                # that was true only when the row was written.
                "sampled_at": row_sampled_at,
                # The measurement marker rides LAST: it states what the
                # row's OWN numbers mean ("none" = no reading), so no
                # caller payload can make a sentinel row claim "ok".
                "measurement": "none" if no_measurement else "ok",
            },
        )
        return storage.insert_alert(self._engine, row)

    # ── rendering ───────────────────────────────────────────────────────

    def _render_body(
        self,
        text: str,
        used_ratio: float | None,
        avail_bytes: int | None,
        cfg: WatchdogConfig | None,
        payload: dict | None,
        sampled_at: str | None = None,
    ) -> str:
        cfg_line = ""
        if cfg is not None and cfg.valid:
            cfg_line = (
                f"Thresholds: cap_ratio={cfg.cap_ratio} "
                f"relay_ratio={cfg.relay_ratio} "
                f"caution={cfg.caution_bytes}B "
                f"sustain={cfg.sustain_s}s; mount={cfg.mount}."
            )
        elif cfg is not None:
            cfg_line = (
                "CONFIG DEGRADED (fail-closed on dispatch, fail-open on "
                f"alert): {cfg.invalid_reason}"
            )
        if used_ratio is None or avail_bytes is None:
            # NO MEASUREMENT — the explicit, digit-free line.  Never a
            # "0.0000" reading (that is the SHAPE of a clean volume).
            observed_line = NO_MEASUREMENT_LINE
        else:
            # A MEASURED reading carries its AGE: the fragment is derived
            # AT RENDER TIME from the ABSOLUTE stamp (the Alerter's own
            # clock — a test can pin it), so a bare number that could be
            # minutes or hours old NEVER reaches the surface.  A
            # measured reading with NO stamp (or an unparseable one)
            # renders the explicit unknown-age fragment — never a bare
            # number.
            fragment, _stale = derive_measurement_age(
                sampled_at, now_epoch=self._clock(), cfg=cfg
            )
            observed_line = (
                f"Observed: used_ratio={used_ratio:.4f}, "
                f"avail={avail_bytes}B {fragment}."
            )
        lines = [
            f"[disk-watchdog] {text}",
            observed_line,
        ]
        if cfg_line:
            lines.append(cfg_line)
        return "\n".join(lines)
