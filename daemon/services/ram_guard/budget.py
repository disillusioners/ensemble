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

**The ledger — the CORRECTED fleet algebra (2026-12-08, spec correction).**

    A = MemAvailable at spawn                   (the host's REAL headroom)
    D = the daemon's own ANONYMOUS footprint    (the seam's answer)
    R = the safety reserve   (RAM_GUARD_FLEET_RESERVE_BYTES, 512 MiB)

    fleet_budget_now = max(0, min( RAM_GUARD_FLEET_FRACTION × A ,
                                   A − D − R ,
                                   RAM_GUARD_FLEET_HARD_CAP_BYTES ))

    lane_budget      = RAM_GUARD_LANE_FRACTION × fleet_budget_now

    admission (serialized):
        per_exec_ceiling = clamp(RAM_GUARD_CEILING_FRACTION × A,
                                  PER_EXEC_FLOOR, PER_EXEC_HARD_CAP)
        ceiling_i = min(per_exec_ceiling, lane_remaining, fleet_remaining)
        if ceiling_i < PER_EXEC_FLOOR:  REFUSE (reason "budget-exhausted")

**Why the "+ Σ live fleet usage" term is GONE.**  The earlier formula
added the fleet's OWN consumption back to the base, which treated the
fleet's usage as SPENDABLE headroom.  Worked counter-example: at
``A = 2 GiB`` with a 2.8 GiB baseline it computed ~2.9 GiB — MORE
memory than the host has free.  **A budget that hands out memory the
host does not have is worse than no budget.**  The static reservation
ledger already accounts for the fleet's own consumption (a reservation
is held until the execution is confirmed gone), so adding usage back
would DOUBLE-SPEND it.

**D is ANONYMOUS-only.**  ``D`` is the daemon's own ``anon`` footprint
(the cgroup ``memory.stat`` ``anon`` line, or the ``/proc`` ``RssAnon``
sum) — NEVER ``memory.current`` / ``MemoryCurrent``, which includes
RECLAIMABLE page cache: a budget that grows as the daemon's cache grows
is not a budget.

**The algebra (D = 2.8 GiB, R = 0.5 GiB).**

* ``A = 2 GiB`` → ``A − D − R = −1.3 GiB`` → fleet = 0 → EVERY spawn
  refused (``budget-exhausted``).  The 6 GiB hard cap is NOT the binding
  constraint — the HEADROOM term is.
* ``A = 4 GiB`` → headroom = 0.7 GiB; ``0.6 × A`` = 2.4 GiB; hard cap
  6 GiB → fleet = 0.7 GiB → exactly ONE concurrent execution (per-exec
  = ``min(clamp(2 GiB), 0.7)`` = 0.7 GiB, above the floor ✔); a second
  → remaining 0 → refused.
* ``A = 10 GiB`` → headroom = 6.7 GiB; ``0.6 × A`` = 6.0 GiB; hard cap
  6.0 GiB → fleet = 6.0 GiB (the HARD CAP binds) → per-exec =
  ``min(clamp(5 GiB → 4 GiB cap), 6.0)`` = 4 GiB → exec A 4 GiB, exec B
  2.0 GiB, exec C refused (0 < floor).

⇒ In all three: ``fleet_budget ≤ A − D − R`` AND ``≤ 6 GiB``.

**SATURATION.**  As the fleet consumes memory, ``A`` falls, so
``fleet_budget_now`` falls and ``Σ reserved`` can EXCEED it ⇒
``fleet_remaining < 0`` ⇒ new spawns are refused while the EXISTING
executions continue (each is kernel-capped by its own ``MemoryMax``).
The hard cap (6 GiB) is the absolute ceiling on the fleet's concurrent
grant regardless of ``A``.

**The FLOOR is an ADMISSION floor, never a grant.**  If
``fleet_remaining`` (or the headroom term) is below the floor the spawn
is REFUSED — the floor is NEVER granted anyway.  On a starved host
(``A − D − R < 256 MiB``) every guarded spawn is refused: that is the
intended fail-closed behaviour, and it is what makes "a 6 GiB ceiling
at 2 GiB available" not fiction.

**Why the fleet base is ``MemAvailable`` ALONE — the "+ Σ live
consumption" term is GONE.**  The base is the host's REAL headroom at
spawn (``A``); it is deliberately NOT grown by the fleet's own
consumption.  The earlier ``MemAvailable + Σ live consumption`` form
treated the fleet's usage as SPENDABLE headroom and handed out memory
the host does not have (see the counter-example above) — a budget that
hands out memory the host does not have is worse than no budget.  A
budget that shrinks as the fleet grows is the INTENDED behaviour, not a
defect: the fleet's own consumption is already accounted for by the
STATIC reservation ledger (a reservation is held until the execution is
confirmed gone), so adding usage back would DOUBLE-SPEND it.  (``A`` is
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
from typing import Callable, Dict, List, Optional

from .reasons import REASON_BUDGET_EXHAUSTED

logger = logging.getLogger(__name__)

#: The refusal reason when the ledger's own state is inconsistent.
REASON_BUDGET_INCONSISTENT = "budget-inconsistent"

#: The default safety reserve (R) — the kernel, the other units and
#: the page-cache working set.
DEFAULT_FLEET_RESERVE_BYTES = 536870912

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
    the guard's registry, so a fresh process ALWAYS starts empty — there
    is no boot-time release to perform and :meth:`reset` has NO
    boot-time caller (it exists for a composition root / a test that
    needs a clean slate).  The orphan-across-restart class is NOT this
    ledger's domain (the bash spawn reaper owns it).

    **Fix cycle C2 (2026-12-08):** an earlier revision of this
    docstring claimed "the boot sweep releases whatever the ledger still
    holds".  That was FALSE — nothing called ``reset()`` — and it masked
    the real defect: the ledger leaked monotonically because most exit
    paths popped the record WITHOUT returning the grant.  Every exit
    path now funnels through the guard's idempotent retire.
    """

    def __init__(
        self,
        *,
        fleet_fraction: float = 0.60,
        fleet_reserve_bytes: int = 536870912,
        fleet_hard_cap_bytes: int = 6442450944,
        lane_fraction: float = 0.75,
        ceiling_floor_bytes: int = 268435456,
    ) -> None:
        self._fleet_fraction = float(fleet_fraction)
        self._fleet_reserve_bytes = int(fleet_reserve_bytes)
        self._fleet_hard_cap_bytes = int(fleet_hard_cap_bytes)
        self._lane_fraction = float(lane_fraction)
        self._ceiling_floor_bytes = int(ceiling_floor_bytes)
        self._lock = threading.RLock()
        self._lanes: Dict[str, _LaneState] = {}
        #: The reservations this ledger has granted and not yet released,
        #: keyed by lane → the list of granted amounts (the release pops
        #: the newest one).
        self._grants: Dict[str, List[int]] = {}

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
        """The number of live reservations (the grants not yet released)."""
        with self._lock:
            return sum(len(amounts) for amounts in self._grants.values())

    # ── The derivation ─────────────────────────────────────────────────────

    def fleet_budget_bytes(
        self,
        *,
        mem_available_bytes: int,
        daemon_anon_bytes: Optional[int] = None,
        reserve_bytes: Optional[int] = None,
    ) -> int:
        """``max(0, min(fraction × A, A − D − R, hard cap))``.

        ``daemon_anon_bytes`` is the daemon's own ANONYMOUS footprint
        (``D``).  ``None`` ⇒ **UNKNOWN** ⇒ the HEADROOM term is unknown
        ⇒ it is treated as **ZERO** ⇒ the fleet budget is **0** ⇒ every
        admission is **REFUSED** (``budget-exhausted``).

        **This is the fail-closed direction (fix cluster C2).**  The
        earlier shape treated an unknown ``D`` as ``D = 0`` — the MOST
        PERMISSIVE reading: it enlarged the headroom term by the
        daemon's own footprint.  An unknown footprint must never ENLARGE
        a budget; the operator sees the refusal and the footprint
        provider's ERROR, and the daemon's own memory is not handed out
        as if it were free.  ``reserve_bytes`` overrides ``R`` when
        given.
        """
        available = max(0, int(mem_available_bytes))
        known_footprint = daemon_anon_bytes is not None
        footprint = 0 if not known_footprint else max(0, int(daemon_anon_bytes))
        reserve = (
            self._fleet_reserve_bytes
            if reserve_bytes is None
            else max(0, int(reserve_bytes))
        )
        fraction_term = int(self._fleet_fraction * available)
        # D UNKNOWN ⇒ the headroom is UNKNOWN ⇒ ZERO ⇒ the budget is 0.
        headroom_term = (
            0 if not known_footprint else available - footprint - reserve
        )
        return max(
            0,
            min(fraction_term, headroom_term, self._fleet_hard_cap_bytes),
        )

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
        daemon_anon_bytes: Optional[int] = None,
        reserve_bytes: Optional[int] = None,
        floor_bytes: Optional[int] = None,
    ) -> AdmissionResult:
        """Admit ONE execution — the serialized admission of D3.

        ``ceiling_i = min(per-exec ceiling, lane_remaining, fleet_remaining)``.
        A ``ceiling_i`` below the floor ⇒ **REFUSED** (never a partial
        grant, never a silent admission).
        """
        key = lane_key or LANE_KEY_DAEMON
        fleet_limit = self.fleet_budget_bytes(
            mem_available_bytes=mem_available_bytes,
            daemon_anon_bytes=daemon_anon_bytes,
            reserve_bytes=reserve_bytes,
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
                    fleet_remaining_bytes=fleet_limit - fleet_reserved,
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

            # The remaining values are TRUE (a NEGATIVE remaining is the
            # SATURATION signal: the fleet is over its own budget ⇒ the
            # new spawn is refused while the live ones continue).
            lane_remaining = lane_limit - lane.reserved_bytes
            fleet_remaining = fleet_limit - fleet_reserved
            ceiling_i = min(requested, lane_remaining, fleet_remaining)

            floor = (
                self._ceiling_floor_bytes if floor_bytes is None else int(floor_bytes)
            )
            if ceiling_i < floor:
                logger.warning(
                    "ram-guard: budget EXHAUSTED (lane=%s requested=%d "
                    "lane_remaining=%d fleet_remaining=%d floor=%d) — the "
                    "execution is REFUSED before spawn",
                    key,
                    requested,
                    lane_remaining,
                    fleet_remaining,
                    floor,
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
            self._grants.setdefault(key, []).append(ceiling_i)
            fleet_reserved += ceiling_i
            snapshot = BudgetSnapshot(
                fleet_limit_bytes=fleet_limit,
                fleet_reserved_bytes=fleet_reserved,
                fleet_remaining_bytes=fleet_limit - fleet_reserved,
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
            granted = self._grants.get(key)
            if granted:
                # Release the NEWEST matching grant (the reservations are
                # static and equal to their ceiling).
                for index in range(len(granted) - 1, -1, -1):
                    if granted[index] == amount:
                        granted.pop(index)
                        break
                if not granted:
                    self._grants.pop(key, None)
            return True

    def mark_inconsistent(self, lane_key: Optional[str]) -> None:
        """Mark a lane's state UNKNOWN — the next admission refuses."""
        key = lane_key or LANE_KEY_DAEMON
        with self._lock:
            lane = self._lanes.setdefault(key, _LaneState())
            lane.unknown = True

    def snapshot_state(self) -> dict:
        """The ledger's state for the OBSERVER's snapshot.

        ``{"fleet_reserved_bytes", "lanes": {lane: {"reserved_bytes",
        "unknown"}}}`` — numbers and booleans only.
        """
        with self._lock:
            fleet_reserved = sum(
                lane.reserved_bytes
                for lane in self._lanes.values()
                if not lane.unknown
            )
            lanes = {
                key: {
                    "reserved_bytes": int(lane.reserved_bytes),
                    "unknown": bool(lane.unknown),
                }
                for key, lane in self._lanes.items()
            }
        return {
            "fleet_reserved_bytes": int(fleet_reserved),
            "lanes": lanes,
        }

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
    "DEFAULT_FLEET_RESERVE_BYTES",
]
