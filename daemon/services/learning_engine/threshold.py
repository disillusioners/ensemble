"""The per-batch token threshold — key, gate, tracker, live reader (P3 T3.4).

DORMANT, PURE DATA MODULE. The predicate, the gate and the tracker are
PURE (no DB, no engine, no job); the live reader is the ONE function
that touches a DB, and only through an engine the CALLER hands it
(``read_gate_switches``' shape, ``daemon/tools/pok.py``). Nothing here
attaches a job, flips a setting or blocks a queue: the FIFO and the
queue are P5's consumer — the gate returns a DECISION (D3.6/D3.7).

THE KEY (D3.6)
--------------
``limits.learning_engine_token_budget_per_batch`` — int tokens,
default ``0`` = UNARMED, ``requires_restart=False``, read LIVE at every
consumer gate, written by ``settings:write``.

THE PREDICATE — ONE pure function (D3.6)
----------------------------------------
``ESCALATE iff (threshold > 0) AND (batch_tokens >= threshold)``. The
``threshold > 0`` conjunct is what keeps an UNARMED knob from escalating
on ``0 >= 0``; an ``OR`` arm would escalate while unarmed (rejected).

THE FIVE BRANCHES, ONE TOKEN PATH (D3.7 / G3.5)
-----------------------------------------------
(i)   B == 0                      ⇒ implements, never asks;
(ii)  B > 0 and predicted < B     ⇒ implements, never asks;
(iii) B > 0 and predicted >= B    ⇒ ESCALATES the whole batch (delivered
                                    un-throttled; leaves the FIFO; the
                                    queue is NOT blocked);
(iv)  overrun: actual >= B while predicted < B ⇒ the batch COMPLETES,
                                    the overrun is PUBLISHED and the NEXT
                                    gate uses the ACTUAL;
(v)   a group over the <=40-action cap ⇒ ESCALATES with reason
      ``group_exceeds_batch_cap`` — NEVER through the token path, and
      the two escalation reasons stay distinguishable.

The oversized-group check runs FIRST: the cap is structural and binds
even when the token knob is UNARMED, so its reason names the cap.

CG-11 — THE ESCALATION PATH'S OWN TOKENS ARE EXCLUDED
------------------------------------------------------
A batch that escalates (case iii or v) is work the gate did NOT
auto-implement; the tokens its escalation path consumes are NEVER
charged to the following batch's predicted value. THE RULE CHOSEN HERE
(the plan says "the next gate uses the ACTUAL" for an IMPLEMENTED batch
and leaves the escalated case at "implement"): the carry-over is the
last IMPLEMENTED batch's ACTUAL only — ``record_escalated`` adds the
escalation tokens to an OBSERVABLE ``excluded_tokens`` tally and leaves
the carry-over UNCHANGED. So after an escalated batch the next gate
evaluates either the last implemented batch's actual (if any) or the
consumer's fresh prediction — never A's escalation tokens.

THE LIVE READER (R3.4)
----------------------
:func:`read_threshold` performs a per-call ``get_overrides()`` read and
NEVER caches: a DB override takes effect at the very next gate with no
re-construction. A raising read DEGRADES to the registry default (0 ⇒
unarmed) and says so (``source="degraded"`` + a WARNING) — the
``read_gate_switches`` posture (degraded ⇒ the build default). The
direction is a LABELLED choice: a degraded read leaves the throttle
unarmed; P5 may read ``ThresholdReading.degraded`` and escalate instead
if it prefers throttling autonomy over asking.

THE TOKEN-PATH REASON NAME is NOT given by the plan (only
``group_exceeds_batch_cap`` is) — ``predicted_tokens_at_or_over_budget``
is this module's PROPOSAL.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

#: The managed key (D3.6).
THRESHOLD_KEY = "limits.learning_engine_token_budget_per_batch"

#: The token-path escalation reason — a PROPOSAL (the plan names only
#: the cap-path reason).
REASON_TOKEN_BUDGET = "predicted_tokens_at_or_over_budget"

#: The oversized-group escalation reason (D3.7 case v — verbatim).
REASON_GROUP_CAP = "group_exceeds_batch_cap"

#: The per-batch action cap (brief C5 — "FIFO under the caps").
BATCH_ACTION_CAP = 40

#: The gate NEVER blocks the queue — pinned on every decision so the
#: claim is a field a test can read, not a docstring promise. The queue
#: semantics are P5's consumer.
QUEUE_BLOCKED = False


def escalates(*, threshold: int, batch_tokens: int) -> bool:
    """THE predicate (D3.6): ``ESCALATE iff (threshold > 0) AND (batch_tokens >= threshold)``.

    Pure. A negative input is a caller bug and raises — a negative
    prediction would silently pass every ``>=`` comparison.
    """
    threshold = int(threshold)
    batch_tokens = int(batch_tokens)
    if threshold < 0 or batch_tokens < 0:
        raise ValueError(
            "threshold and batch_tokens must be non-negative; got "
            "threshold=%d batch_tokens=%d" % (threshold, batch_tokens)
        )
    return (threshold > 0) and (batch_tokens >= threshold)


@dataclass(frozen=True)
class GateDecision:
    """What ONE gate evaluation decided.

    ``escalate`` / ``reason`` are the decision; ``queue_blocked`` is
    PINNED ``False`` (the queue is P5's consumer — the gate only
    decides); ``leaves_fifo`` mirrors ``escalate`` (an escalated batch
    leaves the FIFO instead of being auto-implemented).
    """

    escalate: bool
    reason: str | None
    threshold: int
    predicted_tokens: int
    group_action_count: int | None
    batch_action_cap: int
    queue_blocked: bool = QUEUE_BLOCKED

    @property
    def implements(self) -> bool:
        """The batch is auto-implemented (never asked)."""
        return not self.escalate

    @property
    def leaves_fifo(self) -> bool:
        """An escalated batch leaves the FIFO (D3.7 case iii)."""
        return self.escalate

    @property
    def armed(self) -> bool:
        """Whether the token knob is armed (B > 0)."""
        return self.threshold > 0


def evaluate_gate(
    *,
    threshold: int,
    predicted_tokens: int,
    group_action_count: int | None = None,
    batch_action_cap: int = BATCH_ACTION_CAP,
) -> GateDecision:
    """Evaluate ONE batch gate — the FIVE branches, ONE token path.

    The oversized-group check is FIRST (the cap binds even unarmed);
    then the token predicate. ``group_action_count=None`` means the
    caller has no group (no cap check).
    """
    threshold = int(threshold)
    predicted_tokens = int(predicted_tokens)
    batch_action_cap = int(batch_action_cap)
    if batch_action_cap <= 0:
        raise ValueError("batch_action_cap must be positive; got %d" % batch_action_cap)
    common: dict[str, Any] = {
        "threshold": threshold,
        "predicted_tokens": predicted_tokens,
        "group_action_count": group_action_count,
        "batch_action_cap": batch_action_cap,
    }
    if group_action_count is not None and int(group_action_count) > batch_action_cap:
        return GateDecision(escalate=True, reason=REASON_GROUP_CAP, **common)
    if escalates(threshold=threshold, batch_tokens=predicted_tokens):
        return GateDecision(escalate=True, reason=REASON_TOKEN_BUDGET, **common)
    return GateDecision(escalate=False, reason=None, **common)


@dataclass(frozen=True)
class OverrunFact:
    """A PUBLISHED overrun (D3.7 case iv): the batch COMPLETED, and its
    ACTUAL reached the budget although its PREDICTION did not."""

    batch_id: str
    threshold: int
    predicted_tokens: int
    actual_tokens: int

    @property
    def over_by_tokens(self) -> int:
        return max(0, self.actual_tokens - self.threshold)


class BatchGateTracker:
    """Carries the ACTUAL forward and excludes escalated tokens (CG-11).

    PURE in-memory state — one tracker per consumer lane.
    """

    def __init__(self) -> None:
        self._carry_over: int | None = None
        self._excluded_tokens = 0
        self._escalated_batches: tuple[str, ...] = ()
        self._overruns: tuple[OverrunFact, ...] = ()

    def predicted_for_next_gate(self, fresh_prediction: int) -> int:
        """The value the NEXT gate evaluates.

        The last IMPLEMENTED batch's ACTUAL when one exists (D3.7 —
        "the actual at the next gate"), else the consumer's fresh
        prediction. An escalated batch NEVER sets the carry-over.
        """
        if self._carry_over is not None:
            return self._carry_over
        return int(fresh_prediction)

    def record_implemented(
        self,
        *,
        batch_id: str,
        predicted_tokens: int,
        actual_tokens: int,
        threshold: int,
    ) -> OverrunFact | None:
        """Record a batch the gate AUTO-IMPLEMENTED and that RAN.

        The actual becomes the next gate's predicted value. When the
        actual reached the budget while the prediction did not, the
        OVERRUN is published as an :class:`OverrunFact` (case iv) — the
        batch still COMPLETED; nothing is refused here.
        """
        predicted = int(predicted_tokens)
        actual = int(actual_tokens)
        budget = int(threshold)
        self._carry_over = actual
        if escalates(threshold=budget, batch_tokens=actual) and not escalates(
            threshold=budget, batch_tokens=predicted
        ):
            fact = OverrunFact(
                batch_id=batch_id,
                threshold=budget,
                predicted_tokens=predicted,
                actual_tokens=actual,
            )
            self._overruns = self._overruns + (fact,)
            return fact
        return None

    def record_escalated(self, *, batch_id: str, escalation_tokens: int) -> None:
        """Record a batch the gate ESCALATED (case iii or v) — CG-11.

        The tokens its escalation path consumed are counted in
        ``excluded_tokens`` and are NEVER charged to the next batch: the
        carry-over is deliberately left UNCHANGED.
        """
        tokens = int(escalation_tokens)
        if tokens < 0:
            raise ValueError("escalation_tokens must be non-negative; got %d" % tokens)
        self._excluded_tokens += tokens
        self._escalated_batches = self._escalated_batches + (batch_id,)

    @property
    def excluded_tokens(self) -> int:
        """The CG-11 tally — escalated tokens NOT charged to any batch."""
        return self._excluded_tokens

    @property
    def escalated_batches(self) -> tuple[str, ...]:
        return self._escalated_batches

    @property
    def overruns(self) -> tuple[OverrunFact, ...]:
        """Every published overrun, in order."""
        return self._overruns

    @property
    def carry_over(self) -> int | None:
        """The raw carry-over (the last IMPLEMENTED batch's actual)."""
        return self._carry_over


# ── the live reader ──────────────────────────────────────────────────────

#: ``ThresholdReading.source`` — the value came from a DB override row.
SOURCE_OVERRIDE = "override"
#: … from the registry default (no override row / no engine handed in).
SOURCE_DEFAULT = "default"
#: … from the registry default because the read RAISED (a WARNING said so).
SOURCE_DEGRADED = "degraded"


@dataclass(frozen=True)
class ThresholdReading:
    """One live read of the threshold key."""

    value: int
    source: str

    @property
    def armed(self) -> bool:
        """B > 0 — the token path can escalate."""
        return self.value > 0

    @property
    def degraded(self) -> bool:
        return self.source == SOURCE_DEGRADED


def _registry_default() -> int:
    """The registry default — the ONE truth (mirrors the Field default)."""
    from ..settings_service import MANAGED_KEYS  # lazy: the package stays import-light

    return int(MANAGED_KEYS[THRESHOLD_KEY].default)


def read_threshold(engine: Any) -> ThresholdReading:
    """Read the threshold LIVE — a per-call ``get_overrides()`` read.

    Shaped on ``read_gate_switches`` (``daemon/tools/pok.py``): the DB
    tier is read on EVERY call (never cached — a ``settings:write``
    override is seen at the next gate, R3.4); ``engine is None`` reads
    the default; a raising read DEGRADES to the default and is logged
    (the value is the default either way — the difference is that a
    degraded read SAID so).
    """
    try:
        default = _registry_default()
    except Exception:  # pragma: no cover — a registry without the key is a bug
        logger.warning(
            "learning-engine threshold: the managed key %s is not registered; "
            "reading 0 (UNARMED)",
            THRESHOLD_KEY,
        )
        return ThresholdReading(0, SOURCE_DEGRADED)
    if engine is None:
        return ThresholdReading(default, SOURCE_DEFAULT)
    try:
        from ..settings_service import SettingsService  # lazy (the precedent's shape)

        overrides = SettingsService(engine=engine).get_overrides()
    except Exception as exc:  # noqa: BLE001 — a degraded read ⇒ the default
        logger.warning(
            "[learning-engine] threshold read failed (%s) — reading the "
            "registry default %d (%s)",
            type(exc).__name__,
            default,
            SOURCE_DEGRADED,
        )
        return ThresholdReading(default, SOURCE_DEGRADED)
    if THRESHOLD_KEY not in overrides:
        return ThresholdReading(default, SOURCE_DEFAULT)
    raw = overrides[THRESHOLD_KEY]
    try:
        value = int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "[learning-engine] threshold override for %s is not an int (%s) — "
            "reading the registry default %d (%s)",
            THRESHOLD_KEY,
            type(raw).__name__,
            default,
            SOURCE_DEGRADED,
        )
        return ThresholdReading(default, SOURCE_DEGRADED)
    return ThresholdReading(value, SOURCE_OVERRIDE)


__all__ = [
    "BATCH_ACTION_CAP",
    "QUEUE_BLOCKED",
    "REASON_GROUP_CAP",
    "REASON_TOKEN_BUDGET",
    "SOURCE_DEGRADED",
    "SOURCE_DEFAULT",
    "SOURCE_OVERRIDE",
    "THRESHOLD_KEY",
    "BatchGateTracker",
    "GateDecision",
    "OverrunFact",
    "ThresholdReading",
    "escalates",
    "evaluate_gate",
    "read_threshold",
]
