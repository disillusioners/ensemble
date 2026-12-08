"""``budget`` — the fleet / lane RESERVATION ledger (D3).

Contract: the 2026-12-08 tool-level fix, decision D3 (leader-ratified
from the investigation + the Maintenancer's Dec-7 forensics).

**The defect this closes.**  The pre-fix guard had **no aggregate
budget at all**: every execution got its own ceiling (8.171 GiB on the
Dec-7 host) and the *sum* over concurrent executions was unbounded.  The
Dec-7 lane proved the consequence: after the tracked shell died, the
same instance started a SECOND execution (6 workers ≈ 2.9 GiB) 43 s
later — legal under the per-record predicate — while ~7.2 GiB of
orphans were still consuming the host.  A per-execution ceiling cannot
see the fleet.

**The ledger.**

    fleet_budget = clamp(RAM_GUARD_FLEET_FRACTION
                         × (MemAvailable_at_spawn
                            + Σ current RSS+swap of live guarded executions),
                         RAM_GUARD_FLEET_FLOOR_BYTES,
                         RAM_GUARD_FLEET_HARD_CAP_BYTES)

    lane_budget  = RAM_GUARD_LANE_FRACTION × fleet_budget

    admission (serialized):
        ceiling_i = min(per-exec ceiling, lane_remaining, fleet_remaining)
        if ceiling_i < floor:  REFUSE (reason "budget-exhausted")

**Why the fleet base is ``MemAvailable + Σ live consumption`` and not
``MemAvailable`` alone.**  The fleet's own executions consume the
available memory, so a budget sized on the *pre-consumption* figure
would shrink every time the fleet grew — a ratchet that eventually
refuses legitimate work.  Adding the fleet's own measured consumption
back makes the base **insensitive to the fleet's size by construction**:
the budget tracks what is genuinely free for NEW work.  (It is still
measured against AVAILABLE memory — never a fixed fraction of TOTAL
RAM.)

**Why STATIC reservations.**  A reservation is granted at admission and
is **equal to the execution's ceiling** (which is also its
``MemoryMax``): the fleet can therefore never grant more than
``fleet_budget`` in total, *by construction* — no runtime re-check, no
moving target, and the proof is arithmetic rather than a race.  A
growable (runtime-throttled) budget was rejected: it would move the
kill threshold under a running command and would collide with the
OVERCOUNTED re-arm's ratchet.  The *measured* consumption is still
REPORTED (in the envelope's ``budget`` block) so an operator can see
granted-vs-used; it is not a second gate.

**Fail-closed (D5).**  A ledger whose state is NULL/unknown — a lane
entry with an unknown reservation, or a fleet total that disagrees with
the sum of its lanes — **REFUSES** the admission and raises an ERROR
event.  It never guesses.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional

from .reasons import REASON_BUDGET_EXHAUSTED

logger = logging.getLogger(__name__)

#: The refusal reason when the ledger's own state is inconsistent.
REASON_BUDGET_INCONSISTENT = "budget-inconsistent"

#: The lane key used when an execution carries no instance id.
LANE_KEY_DAEMON = "daemon"


@dataclass(frozen=True)
class BudgetSnapshot:
    """The budget block — the numbers the envelope and the log carry."""

    fleet_limit_bytes: int
    fleet_reserved_bytes: int
    fleet_remaining_bytes: int
    lane_limit_bytes: int
    lane_reserved_bytes: int
    execution_ceiling_bytes: int

    def as_dict(self) -> Dict[str, int]:
        return {
            "fleet_limit_bytes": int(self.fleet_limit_bytes),
            "fleet_reserved_bytes": int(self.fleet_reserved_bytes),
            "fleet_remaining_bytes": int(self.fleet_remaining_bytes),
            "lane_limit_bytes": int(self.lane_limit_bytes),
            "lane_reserved_bytes": int(self.lane_reserved_bytes),
            "execution_ceiling_bytes": int(self.execution_ceiling_bytes),
        }


@dataclass(frozen=True)
class AdmissionResult:
    """The admission verdict."""

    admitted: bool
    ceiling_bytes: int
    reason: Optional[str]
    budget: BudgetSnapshot
    #: The bytes this admission reserved (0 when refused).
    reserved_bytes: int = 0
    #: The lane key the reservation was taken against.
    lane_key: str = LANE_KEY_DAEMON


@dataclass
class _LaneState:
    """One lane's reservations — a set of STATIC grants."""

    reserved_bytes: int = 0
    #: The number of live reservations in the lane (diagnostics only).
    grants: int = 0
    #: ``None`` ⇒ the lane's state is UNKNOWN (an inconsistent ledger).
    unknown: bool = False


class BudgetLedger:
    """The fleet / lane reservation ledger — lock-serialized.

    The ledger is **in-memory**: it dies with the daemon, exactly like
    the guard's registry.  The orphan-across-restart class is NOT this
    ledger's domain (the bash spawn reaper owns it); the boot sweep
    releases whatever the ledger still holds.
    """

    def __init__(
        self,
        *,
        fleet_fraction: float = 0.60,
        fleet_floor_bytes: int = 1073741824,
        fleet_hard_cap_bytes: int = 6442450944,
        lane_fraction: float = 0.75,
        ceiling_floor_bytes: int = 268435456,
    ) -> None:
        self._fleet_fraction = float(fleet_fraction)
        self._fleet_floor_bytes = int(fleet_floor_bytes)
        self._fleet_hard_cap_bytes = int(fleet_hard_cap_bytes)
        self._lane_fraction = float(lane_fraction)
        self._ceiling_floor_bytes = int(ceiling_floor_bytes)
        self._lock = threading.RLock()
        self._lanes: Dict[str, _LaneState] = {}
        #: The reservations this ledger has granted and not yet released.
        self._grants: Dict[str, int] = {}

    # ── Read surfaces ──────────────────────────────────────────────────────

    @property
    def ceiling_floor_bytes(self) -> int:
        return self._ceiling_floor_bytes

    def fleet_reserved_bytes(self) -> int:
        with self._lock:
            return sum(
                lane.reserved_bytes
                for lane in self._lanes.values()
                if not lane.unknown
            )

    def lane_reserved_bytes(self, lane_key: str) -> int:
        with self._lock:
            lane = self._lanes.get(lane_key)
            if lane is None or lane.unknown:
                return 0
            return lane.reserved_bytes

    def live_grants(self) -> int:
        with self._lock:
            return len(self._grants)

    # ── The derivation ─────────────────────────────────────────────────────

    def fleet_budget_bytes(
        self,
        *,
        mem_available_bytes: int,
        live_consumption_bytes: int = 0,
    ) -> int:
        """``clamp(fraction × (MemAvailable + Σ live consumption), floor, cap)``."""
        base = max(0, int(mem_available_bytes)) + max(0, int(live_consumption_bytes))
        raw = int(self._fleet_fraction * base)
        return min(self._fleet_hard_cap_bytes, max(self._fleet_floor_bytes, raw))

    def lane_budget_bytes(self, fleet_budget_bytes: int) -> int:
        """``lane_fraction × fleet_budget``."""
        return max(0, int(self._lane_fraction * int(fleet_budget_bytes)))

    # ── The admission ──────────────────────────────────────────────────────

    def admit(
        self,
        *,
        lane_key: Optional[str],
        requested_ceiling_bytes: int,
        mem_available_bytes: int,
        live_consumption_bytes: int = 0,
    ) -> AdmissionResult:
        """Admit ONE execution — the serialized admission of D3.

        ``ceiling_i = min(per-exec ceiling, lane_remaining, fleet_remaining)``.
        A ``ceiling_i`` below the floor ⇒ **REFUSED** (never a partial
        grant, never a silent admission).
        """
        key = lane_key or LANE_KEY_DAEMON
        fleet_limit = self.fleet_budget_bytes(
            mem_available_bytes=mem_available_bytes,
            live_consumption_bytes=live_consumption_bytes,
        )
        lane_limit = self.lane_budget_bytes(fleet_limit)
        requested = int(requested_ceiling_bytes)

        with self._lock:
            lane = self._lanes.setdefault(key, _LaneState())
            fleet_reserved = sum(
                other.reserved_bytes
                for other in self._lanes.values()
                if not other.unknown
            )
            inconsistent = lane.unknown or any(
                other.unknown for other in self._lanes.values()
            )
            if inconsistent:
                # FAIL-CLOSED (D5): an UNKNOWN lane state refuses.  The
                # fleet total that disagrees with the sum of its lanes is
                # the same class of defect.
                logger.error(
                    "ram-guard: budget ledger INCONSISTENT (lane=%s) — the "
                    "admission is REFUSED; a NULL/unknown reservation state "
                    "never guesses",
                    key,
                )
                snapshot = BudgetSnapshot(
                    fleet_limit_bytes=fleet_limit,
                    fleet_reserved_bytes=fleet_reserved,
                    fleet_remaining_bytes=max(0, fleet_limit - fleet_reserved),
                    lane_limit_bytes=lane_limit,
                    lane_reserved_bytes=0,
                    execution_ceiling_bytes=0,
                )
                return AdmissionResult(
                    admitted=False,
                    ceiling_bytes=0,
                    reason=REASON_BUDGET_INCONSISTENT,
                    budget=snapshot,
                    lane_key=key,
                )

            lane_remaining = max(0, lane_limit - lane.reserved_bytes)
            fleet_remaining = max(0, fleet_limit - fleet_reserved)
            ceiling_i = min(requested, lane_remaining, fleet_remaining)

            if ceiling_i < self._ceiling_floor_bytes:
                logger.warning(
                    "ram-guard: budget EXHAUSTED (lane=%s requested=%d "
                    "lane_remaining=%d fleet_remaining=%d floor=%d) — the "
                    "execution is REFUSED before spawn",
                    key,
                    requested,
                    lane_remaining,
                    fleet_remaining,
                    self._ceiling_floor_bytes,
                )
                snapshot = BudgetSnapshot(
                    fleet_limit_bytes=fleet_limit,
                    fleet_reserved_bytes=fleet_reserved,
                    fleet_remaining_bytes=fleet_remaining,
                    lane_limit_bytes=lane_limit,
                    lane_reserved_bytes=lane.reserved_bytes,
                    execution_ceiling_bytes=0,
                )
                return AdmissionResult(
                    admitted=False,
                    ceiling_bytes=0,
                    reason=REASON_BUDGET_EXHAUSTED,
                    budget=snapshot,
                    lane_key=key,
                )

            # ── GRANT — the reservation is STATIC and equals the ceiling.
            lane.reserved_bytes += ceiling_i
            lane.grants += 1
            fleet_reserved += ceiling_i
            snapshot = BudgetSnapshot(
                fleet_limit_bytes=fleet_limit,
                fleet_reserved_bytes=fleet_reserved,
                fleet_remaining_bytes=max(0, fleet_limit - fleet_reserved),
                lane_limit_bytes=lane_limit,
                lane_reserved_bytes=lane.reserved_bytes,
                execution_ceiling_bytes=ceiling_i,
            )
            return AdmissionResult(
                admitted=True,
                ceiling_bytes=ceiling_i,
                reason=None,
                budget=snapshot,
                reserved_bytes=ceiling_i,
                lane_key=key,
            )

    def release(self, *, lane_key: Optional[str], reserved_bytes: int) -> bool:
        """Release a reservation — on a confirmed exit/kill or the boot sweep."""
        key = lane_key or LANE_KEY_DAEMON
        with self._lock:
            lane = self._lanes.get(key)
            if lane is None:
                return False
            amount = max(0, int(reserved_bytes))
            lane.reserved_bytes = max(0, lane.reserved_bytes - amount)
            lane.grants = max(0, lane.grants - 1)
            return True

    def mark_inconsistent(self, lane_key: Optional[str]) -> None:
        """Mark a lane's state UNKNOWN — the next admission refuses."""
        key = lane_key or LANE_KEY_DAEMON
        with self._lock:
            lane = self._lanes.setdefault(key, _LaneState())
            lane.unknown = True

    def reset(self) -> None:
        """Drop every reservation — the boot sweep's release."""
        with self._lock:
            self._lanes.clear()
            self._grants.clear()


__all__ = [
    "LANE_KEY_DAEMON",
    "REASON_BUDGET_EXHAUSTED",
    "REASON_BUDGET_INCONSISTENT",
    "AdmissionResult",
    "BudgetLedger",
    "BudgetSnapshot",
]
