"""The metric-threshold alert ENGINE — the OK/FIRING/UNKNOWN state
machine over published readings (host-resource commission, part B /
module M2).

WHAT LIVES HERE
---------------

* :class:`AlertTransition` — the FROZEN transition record (the engine's
  one output shape, also the journal's and the bridge's payload);
* :class:`MetricAlertEngine` — the state machine
  (:meth:`MetricAlertEngine.evaluate` consumes one readings snapshot
  per tick and returns the EMISSIONS);
* :class:`MetricAlertEngine.journal_snapshot` — the bounded in-RAM
  transition journal (modelled on
  ``daemon/services/resource_anomaly.py`` ``FindingJournal``: a
  ``deque(maxlen)`` + drop-oldest + a lock; this journal carries only
  the ``maxlen`` bound — the finding journal's byte budget is a
  finding-shape concern, not a transition-shape one).

THE STATE MACHINE (per rule — the acceptance contract)
------------------------------------------------------

States: ``OK`` | ``FIRING`` | ``UNKNOWN`` (see
:data:`METRIC_ALERT_STATES`).

* **for_s DEBOUNCE** — the predicate must hold CONTINUOUSLY for
  ``for_s`` before FIRING.  A single spike never fires; a missing
  reading BREAKS the streak.  Recovery after any exit requires a FRESH
  full ``for_s`` streak.
* **MISSING (key absent or value ``None``) = UNKNOWN, never OK.**
  The engine enters UNKNOWN explicitly, journals the entry ONCE per
  entry (kind ``unknown``), and NEVER treats a missing reading as
  health.  UNKNOWN held ``>= for_s`` emits ONE ``metric unreadable``
  anomaly (kind ``unknown``), cooldown-bounded: the emission is
  attempted on each tick once the hold time is reached, and it lands
  on the first tick where the rule's cooldown window has expired.
* **MISSING while FIRING ⇒ UNKNOWN (journaled), NEVER a false
  RESOLVED** — a vanished metric is not an all-clear.
* **Recovery** — reading back, predicate false ⇒ OK (the UNKNOWN exit
  is journalled as ``unknown_recovered``; NO anomaly is emitted).
  Reading back, predicate true ⇒ a FRESH full ``for_s`` streak before
  FIRING again — never an immediate re-fire.
* **FIRING + predicate false ⇒ RESOLVED** (journalled) with
  ``duration_s = now - fired_at``; the RESOLVED emission is forced
  severity ``minor`` (bridge-side) and BYPASSES the cooldown.
* **cooldown_s** — a per-rule ``last_emit_at`` gates (re-)FIRING and
  UNKNOWN-anomaly emissions: inside the window the rule does not
  fire (the streak keeps holding, no transition is emitted, no
  journal record is written); once the window expires with the
  condition still holding, it fires.  ``last_emit_at`` is advanced by
  FIRING and UNKNOWN-anomaly emissions only — a RESOLVED emission
  bypasses the window and does not re-arm it.

JOURNAL vs EMISSIONS (the two output surfaces)
----------------------------------------------

* the JOURNAL is the state-transition audit trail — kinds ``firing``,
  ``resolved``, ``unknown`` (entry) and ``unknown_recovered`` (exit),
  exactly one record per state change (the entry is journalled ONCE
  per UNKNOWN entry, never once per tick);
* :meth:`MetricAlertEngine.evaluate` RETURNS the EMISSIONS — the
  transitions the caller (M3) submits to the emission bridge:
  ``firing`` (post-cooldown), ``resolved`` (always) and the
  ``unknown`` anomaly emission at the for_s mark.  The UNKNOWN entry
  and the ``unknown_recovered`` exit are journalled but NEVER emitted
  (a recovery must not announce an anomaly).

RENDER CONTRACT
---------------

The rule template is rendered at TRANSITION time with
``{value}`` / ``{threshold}`` / ``{metric}`` merged with the
per-metric extras from ``render_context`` (keyed by METRIC name).  A
missing extras key raises ``KeyError`` inside
:func:`daemon.services.metrics_query.alerting.rules.render_message`;
the engine catches it, logs ONCE per (rule, key) and falls back to the
plain message — a template can never crash the tick.

THREAD MODEL
------------

``evaluate`` is called from the sampler thread (one tick at a time);
the journal and the engine state each carry their own lock so a
``journal_snapshot`` reader (a request thread) never sees a torn
state.  The clock is injected (:data:`time.monotonic` by default) so
tests drive the debounce deterministically.

GATING POSTURE
--------------

This engine is a PURE library: it starts no thread and gates nothing.
EXPOSITION is gated by ``ENSEMBLE_METRICS_ENABLED``; ALERT EVALUATION
is gated by the sampler's boot success ALONE — no sampler ⇒ no
evaluation ⇒ no alerts (see the package ``__init__`` docstring; M3
prints that posture in the boot log).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

from daemon.services.metrics_query.alerting.rules import (
    AlertRule,
    plain_message,
    render_message,
)

logger = logging.getLogger(__name__)

#: The closed transition kinds.  ``firing`` / ``resolved`` / ``unknown``
#: reach the anomaly path (through the bridge); ``unknown_recovered``
#: is the journal-only UNKNOWN exit (a recovery emits NO anomaly).
KIND_FIRING = "firing"
KIND_RESOLVED = "resolved"
KIND_UNKNOWN = "unknown"
KIND_UNKNOWN_RECOVERED = "unknown_recovered"
VALID_KINDS: frozenset[str] = frozenset(
    {KIND_FIRING, KIND_RESOLVED, KIND_UNKNOWN, KIND_UNKNOWN_RECOVERED}
)

#: The closed engine states (the brief's OK|FIRING|UNKNOWN).
STATE_OK = "OK"
STATE_FIRING = "FIRING"
STATE_UNKNOWN = "UNKNOWN"
METRIC_ALERT_STATES: tuple[str, ...] = (
    STATE_OK,
    STATE_FIRING,
    STATE_UNKNOWN,
)

#: The transition journal's hard bound (entries) — drop-oldest on
#: append.  Fixed by the commission: 256, the FindingJournal default.
JOURNAL_MAXLEN = 256

#: The UNKNOWN anomaly's description prefix (the acceptance wording).
_UNREADABLE_PREFIX = "metric unreadable"


@dataclass(frozen=True)
class AlertTransition:
    """ONE state-machine transition (the engine's output record).

    Attributes:
        rule: The :class:`AlertRule` the transition belongs to.
        kind: One of :data:`VALID_KINDS`.
        value: The reading that drove the transition (``None`` when
            the metric was missing — the UNKNOWN transitions).
        at: The engine clock at the transition.
        duration_s: ``now - fired_at`` for RESOLVED transitions;
            ``None`` for every other kind.
        description: The RENDERED message (the anomaly description).
    """

    rule: AlertRule
    kind: str
    value: float | None
    at: float
    duration_s: float | None
    description: str


class _TransitionJournal:
    """Bounded append-only transition journal — ``deque(maxlen)`` +
    drop-oldest + a lock (the FindingJournal model, transitions-only).

    A small lock guards append-against-snapshot: the engine appends on
    the sampler thread; a reader (a request thread, a test) may
    snapshot concurrently.
    """

    def __init__(self, maxlen: int = JOURNAL_MAXLEN) -> None:
        self.maxlen = max(1, int(maxlen))
        self._buf: deque[AlertTransition] = deque(maxlen=self.maxlen)
        self._lock = threading.Lock()

    def record(self, transition: AlertTransition) -> None:
        """Append ONE transition (drop-oldest at ``maxlen``)."""
        with self._lock:
            self._buf.append(transition)

    def snapshot(self) -> list[AlertTransition]:
        """A copy of the live journal (oldest first)."""
        with self._lock:
            return list(self._buf)

    def __len__(self) -> int:
        with self._lock:
            return len(self._buf)


@dataclass
class _RuleRuntime:
    """The PER-RULE mutable state (engine-internal).

    ``phase`` is one of :data:`METRIC_ALERT_STATES`; ``streak_since``
    anchors the CONTINUOUS predicate streak; ``fired_at`` anchors the
    RESOLVED duration; ``unknown_since`` anchors the UNKNOWN hold;
    ``unknown_emitted`` marks that THIS entry already emitted its one
    ``metric unreadable`` anomaly.
    """

    phase: str = STATE_OK
    streak_since: float | None = None
    fired_at: float | None = None
    unknown_since: float | None = None
    unknown_emitted: bool = False


class MetricAlertEngine:
    """The OK/FIRING/UNKNOWN state machine over published readings.

    Args:
        rules: The validated :class:`AlertRule` tuple (from
            :func:`daemon.services.metrics_query.alerting.rules.load_rules`).
            Disabled rules are skipped by every tick.
        clock: The monotonic clock (injected; tests drive it).

    The engine holds NO reference to the sampler, the registry or the
    daemon: it consumes a readings mapping per tick and returns
    transitions.  M3 owns the wiring.
    """

    def __init__(
        self,
        rules: Iterable[AlertRule] = (),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._rules: tuple[AlertRule, ...] = tuple(rules)
        self._clock = clock
        self._journal = _TransitionJournal()
        self._runtime: dict[str, _RuleRuntime] = {
            rule.rule_id: _RuleRuntime() for rule in self._rules
        }
        self._last_emit_at: dict[str, float | None] = {
            rule.rule_id: None for rule in self._rules
        }
        self._render_fallback_logged: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    # ── public surface ────────────────────────────────────────────────────

    def evaluate(
        self,
        readings: Mapping[str, float | None],
        render_context: Mapping[str, Mapping[str, float]] | None = None,
    ) -> list[AlertTransition]:
        """Run ONE tick over the readings snapshot.

        Args:
            readings: The published readings snapshot — metric name →
                value.  MISSING = the key is absent, the value is
                ``None``, or the value is non-numeric (a bool or a
                string is not a reading) ⇒ UNKNOWN, never OK.  A
                present-but-``NaN`` float is a numeric reading by this
                contract (the sampler owns value hygiene); the
                comparison reads it as not-breached.
            render_context: Per-metric EXTRAS for the message
                templates, keyed by METRIC name (e.g.
                ``{"ensemble_disk_used_ratio": {"avail_gib": 12.5}}``).

        Returns:
            The EMISSIONS of this tick, in rule order: ``firing``
            (post-cooldown), ``resolved`` (always) and the one
            ``unknown`` anomaly emission per UNKNOWN entry (at the
            ``for_s`` mark, cooldown-bounded).  The UNKNOWN entry and
            the ``unknown_recovered`` exit are journalled only — the
            caller must not (and needs not) emit them.
        """
        emissions: list[AlertTransition] = []
        context = render_context or {}
        with self._lock:
            now = self._clock()
            for rule in self._rules:
                if not rule.enabled:
                    continue
                state = self._runtime[rule.rule_id]
                raw = readings.get(rule.metric)
                missing = raw is None or not isinstance(raw, (int, float)) or isinstance(raw, bool)
                value = float(raw) if not missing else None
                extras = context.get(rule.metric)
                if missing:
                    emissions.extend(
                        self._tick_missing(rule, state, now)
                    )
                else:
                    emissions.extend(
                        self._tick_present(
                            rule, state, now, value, extras
                        )
                    )
        return emissions

    def journal_snapshot(self) -> list[AlertTransition]:
        """A copy of the bounded transition journal (oldest first)."""
        return self._journal.snapshot()

    def state_for(self, rule_id: str) -> str:
        """The rule's current state — one of
        :data:`METRIC_ALERT_STATES` (``""`` for an unknown rule_id)."""
        with self._lock:
            state = self._runtime.get(rule_id)
            return state.phase if state is not None else ""

    @property
    def rules(self) -> tuple[AlertRule, ...]:
        """The engine's rule tuple (construction-frozen)."""
        return self._rules

    # ── the tick paths ────────────────────────────────────────────────────

    def _tick_missing(
        self,
        rule: AlertRule,
        state: _RuleRuntime,
        now: float,
    ) -> list[AlertTransition]:
        """The MISSING-reading path — ``UNKNOWN`` from every state.

        A missing reading BREAKS any predicate streak and never
        resolves a FIRING rule (never a false RESOLVED).  The entry is
        journalled ONCE per entry; the ONE ``metric unreadable`` anomaly
        is emitted only after the UNKNOWN hold reaches ``for_s`` (and
        the cooldown window allows it).
        """
        if state.phase == STATE_UNKNOWN:
            # Already unknown — the streak is already broken and the
            # entry is already journalled.  Only the for_s-marked
            # anomaly emission can still happen.
            return self._maybe_emit_unknown_anomaly(rule, state, now)
        # OK | FIRING → UNKNOWN.  The FIRING episode ends here: no
        # RESOLVED is emitted (a vanished metric is not an all-clear),
        # and ``fired_at`` is cleared (a later re-fire re-anchors it).
        state.phase = STATE_UNKNOWN
        state.streak_since = None
        state.fired_at = None
        state.unknown_since = now
        state.unknown_emitted = False
        self._journal.record(
            AlertTransition(
                rule=rule,
                kind=KIND_UNKNOWN,
                value=None,
                at=now,
                duration_s=None,
                description=(
                    f"{_UNREADABLE_PREFIX}: {rule.metric} published no "
                    f"reading (unknown entry)"
                ),
            )
        )
        return self._maybe_emit_unknown_anomaly(rule, state, now)

    def _maybe_emit_unknown_anomaly(
        self,
        rule: AlertRule,
        state: _RuleRuntime,
        now: float,
    ) -> list[AlertTransition]:
        """The ONE-per-entry ``metric unreadable`` emission.

        The hold must have reached ``for_s``; the rule's cooldown
        window must have expired (``last_emit_at`` gates this emission
        like a firing).  Once emitted for THIS entry, never again.
        """
        if state.unknown_emitted or state.unknown_since is None:
            return []
        held = now - state.unknown_since
        if held < rule.for_s:
            return []
        if not self._cooldown_expired(rule, now):
            return []
        state.unknown_emitted = True
        self._last_emit_at[rule.rule_id] = now
        held_text = f"{held:.0f}s"
        return [
            AlertTransition(
                rule=rule,
                kind=KIND_UNKNOWN,
                value=None,
                at=now,
                duration_s=None,
                description=(
                    f"{_UNREADABLE_PREFIX}: {rule.metric} published no "
                    f"reading for {held_text} (>= for_s {rule.for_s:.0f}s)"
                ),
            )
        ]

    def _tick_present(
        self,
        rule: AlertRule,
        state: _RuleRuntime,
        now: float,
        value: float,
        extras: Mapping[str, float] | None,
    ) -> list[AlertTransition]:
        """The PRESENT-reading path — the predicate drives the machine."""
        emissions: list[AlertTransition] = []
        breached = rule.applies(value)

        if state.phase == STATE_UNKNOWN:
            # Exit UNKNOWN — journalled, never emitted (no anomaly).
            state.phase = STATE_OK
            state.unknown_since = None
            state.unknown_emitted = False
            self._journal.record(
                AlertTransition(
                    rule=rule,
                    kind=KIND_UNKNOWN_RECOVERED,
                    value=value,
                    at=now,
                    duration_s=None,
                    description=(
                        f"metric readable again: {rule.metric}={value}"
                    ),
                )
            )
            if not breached:
                state.streak_since = None
                return emissions
            # A FRESH full for_s streak — never an immediate re-fire
            # (with for_s == 0 the fresh streak is complete on this
            # very tick, which is the same contract, not a shortcut).
            state.streak_since = now
            return self._maybe_fire(rule, state, now, value, extras)

        if state.phase == STATE_FIRING:
            if breached:
                return emissions  # already firing — no re-fire
            return self._resolve(rule, state, now, value, extras)

        # phase == OK
        if not breached:
            state.streak_since = None
            return emissions
        if state.streak_since is None:
            state.streak_since = now
        return self._maybe_fire(rule, state, now, value, extras)

    def _maybe_fire(
        self,
        rule: AlertRule,
        state: _RuleRuntime,
        now: float,
        value: float,
        extras: Mapping[str, float] | None,
    ) -> list[AlertTransition]:
        """The debounce + cooldown gate before a fire: the CONTINUOUS
        hold must have reached ``for_s`` (same tick counts — the hold
        is measured from the streak anchor), and the rule's cooldown
        window must have expired."""
        held = now - state.streak_since
        if held < rule.for_s:
            return []  # debounce still holding
        if not self._cooldown_expired(rule, now):
            return []  # inside the window: the rule does not fire
        return self._fire(rule, state, now, value, extras)

    def _fire(
        self,
        rule: AlertRule,
        state: _RuleRuntime,
        now: float,
        value: float,
        extras: Mapping[str, float] | None,
    ) -> list[AlertTransition]:
        """Enter FIRING — journalled + emitted, ``last_emit_at`` armed."""
        state.phase = STATE_FIRING
        state.fired_at = now
        state.unknown_since = None
        state.unknown_emitted = False
        self._last_emit_at[rule.rule_id] = now
        transition = AlertTransition(
            rule=rule,
            kind=KIND_FIRING,
            value=value,
            at=now,
            duration_s=None,
            description=self._render(rule, value, extras),
        )
        self._journal.record(transition)
        return [transition]

    def _resolve(
        self,
        rule: AlertRule,
        state: _RuleRuntime,
        now: float,
        value: float,
        extras: Mapping[str, float] | None,
    ) -> list[AlertTransition]:
        """Exit FIRING — RESOLVED, journalled + emitted, BYPASSES the
        cooldown (and does not re-arm it).

        The description is the PURE rendered message (the template
        rendered with the RESOLVING reading) — the transition kind and
        the bridge-side forced ``minor`` severity carry the resolved
        semantics; the description reports the metric's current state.
        """
        fired_at = state.fired_at
        duration = (now - fired_at) if fired_at is not None else None
        state.phase = STATE_OK
        state.fired_at = None
        state.streak_since = None
        transition = AlertTransition(
            rule=rule,
            kind=KIND_RESOLVED,
            value=value,
            at=now,
            duration_s=duration,
            description=self._render(rule, value, extras),
        )
        self._journal.record(transition)
        return [transition]

    # ── render + cooldown helpers ─────────────────────────────────────────

    def _cooldown_expired(self, rule: AlertRule, now: float) -> bool:
        """``last_emit_at`` gates (re-)firing + unknown emissions."""
        last = self._last_emit_at.get(rule.rule_id)
        if last is None:
            return True
        return (now - last) >= rule.cooldown_s

    def _render(
        self,
        rule: AlertRule,
        value: float,
        extras: Mapping[str, float] | None,
    ) -> str:
        """Render the transition description — a missing extras key
        falls back to the plain message (logged ONCE per rule+key);
        the tick never dies on a template."""
        try:
            return render_message(rule, value, extras)
        except KeyError as err:
            missing = str(err.args[0]) if err.args else "?"
            marker = (rule.rule_id, missing)
            if marker not in self._render_fallback_logged:
                self._render_fallback_logged.add(marker)
                logger.warning(
                    "metric-alerts: rule %r template needs %r but the "
                    "render context does not supply it — falling back to "
                    "the plain message (logged once per rule+key)",
                    rule.rule_id,
                    missing,
                )
            return plain_message(rule, value)
