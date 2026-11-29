"""The stdlib-only liveness vocabulary leaf (liveness-instrument-truth lane, P1-1a).

# liveness-instrument-truth lane — P1-1a: stdlib-only vocabulary leaf; no daemon.* import (PIN-1 / VC-5).

This module owns the *neutral* class vocabulary, the frozen flavor tokens, the
reason tokens and the verdict record.  It imports NOTHING from ``daemon.*`` so a
future authority tier (``MissionCompletionAuthority``, Emperor-gated) may adopt
the vocabulary without importing a service — cycle-free by construction
(plan-overview §7.1a, constraint VC-5).

RENAME MAPPING — authoritative: plan-overview §1.  The former names below appear
ONLY on the left-hand side of this mapping; they are never enum members and
never emitted values (LTC-24):

    CLASS_1_RECONCILABLE_LIE        ≡ status_claim_refuted
    CLASS_2_CARRIER_MINTING_FAILURE ≡ delivery_carrier_absent

The vocabulary encodes NO consumer policy (VC-1): no gate polarity, no block
reason, no policy field on the enum or the flavor tokens.  ``policy_exempt`` is
a *derived* field of the verdict record (plan-overview §8.5), never a class
member (PIN-4).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

# liveness-instrument-truth lane — P1-1a: the frozen 7-value neutral vocabulary.
class LivenessClass(str, Enum):
    """The frozen 7-value liveness vocabulary (values are the contract)."""

    ALIVE_EXECUTING = "alive_executing"
    WAITING_LEGITIMATE = "waiting_legitimate"
    PAUSED = "paused"
    NEVER_DISPATCHED = "never_dispatched"
    STATUS_CLAIM_REFUTED = "status_claim_refuted"
    DELIVERY_CARRIER_ABSENT = "delivery_carrier_absent"
    UNKNOWN = "unknown"


# liveness-instrument-truth lane — P1-1a: exactly this frozen tuple, in this order (LTC-02).
LIVENESS_CLASS_VALUES: tuple[str, ...] = tuple(c.value for c in LivenessClass)

# liveness-instrument-truth lane — P1-1a: frozen flavor tokens (plan-overview §8.3).
FLAVOR_COMPLETED_LATEST = "completed_latest"
FLAVOR_FAILED_OR_CANCELLED_LATEST = "failed_or_cancelled_latest"
FLAVOR_NO_CARRIER_RUNNING = "no_carrier_running"
FLAVOR_GRAPH_TASK = "graph_task"
FLAVOR_LIVE_TASK_FRESH_HEARTBEAT = "live_task_fresh_heartbeat"
FLAVOR_LIVE_DESCENDANTS = "live_descendants"
FLAVOR_MISSION_COMMISSION = "mission_commission"
FLAVOR_BUS_OBLIGATION = "bus_obligation"
FLAVOR_REPORT_OBLIGATION = "report_obligation"

FROZEN_FLAVOR_TOKENS: tuple[str, ...] = (
    FLAVOR_COMPLETED_LATEST,
    FLAVOR_FAILED_OR_CANCELLED_LATEST,
    FLAVOR_NO_CARRIER_RUNNING,
    FLAVOR_GRAPH_TASK,
    FLAVOR_LIVE_TASK_FRESH_HEARTBEAT,
    FLAVOR_LIVE_DESCENDANTS,
    FLAVOR_MISSION_COMMISSION,
    FLAVOR_BUS_OBLIGATION,
    FLAVOR_REPORT_OBLIGATION,
)

# liveness-instrument-truth lane — P1-1a: reason tokens (judgement lives here, never in the class name).
REASON_COMPLETED_NOT_LANDED_CHILD = "completed_not_landed_child"

REASON_TOKENS: tuple[str, ...] = (
    REASON_COMPLETED_NOT_LANDED_CHILD,
)

# liveness-instrument-truth lane — P1-1a: UNKNOWN machine tokens (§8.4).
UNKNOWN_REASON_NO_WITNESS_ROWS = "no-witness-rows"
UNKNOWN_REASON_NO_CANDIDATE = "no-candidate-matched"
UNKNOWN_REASON_GRAPH_UNAVAILABLE = "graph-state-unavailable"

UNKNOWN_REASON_TOKENS: tuple[str, ...] = (
    UNKNOWN_REASON_NO_WITNESS_ROWS,
    UNKNOWN_REASON_NO_CANDIDATE,
    UNKNOWN_REASON_GRAPH_UNAVAILABLE,
)


# liveness-instrument-truth lane — P1-1a: exactly 7 frozen fields in this order (LTC-03).
@dataclass(frozen=True, eq=False)
class LivenessVerdict:
    """One liveness verdict.

    ``frozen=True, eq=False`` gives immutability without a ``__hash__`` that
    would choke on the mutable ``list`` / ``dict`` fields.
    """

    instance_id: str
    klass: LivenessClass
    flavor: str | None
    policy_exempt: bool
    reasons: list[str]
    witnesses: dict[str, Any]
    unknown_reason: str | None


__all__ = [
    "LivenessClass",
    "LIVENESS_CLASS_VALUES",
    "FROZEN_FLAVOR_TOKENS",
    "FLAVOR_COMPLETED_LATEST",
    "FLAVOR_FAILED_OR_CANCELLED_LATEST",
    "FLAVOR_NO_CARRIER_RUNNING",
    "FLAVOR_GRAPH_TASK",
    "FLAVOR_LIVE_TASK_FRESH_HEARTBEAT",
    "FLAVOR_LIVE_DESCENDANTS",
    "FLAVOR_MISSION_COMMISSION",
    "FLAVOR_BUS_OBLIGATION",
    "FLAVOR_REPORT_OBLIGATION",
    "REASON_TOKENS",
    "REASON_COMPLETED_NOT_LANDED_CHILD",
    "UNKNOWN_REASON_TOKENS",
    "UNKNOWN_REASON_NO_WITNESS_ROWS",
    "UNKNOWN_REASON_NO_CANDIDATE",
    "UNKNOWN_REASON_GRAPH_UNAVAILABLE",
    "LivenessVerdict",
]
