"""``budget`` — the fleet / lane RESERVATION ledger (D3, measured-anchored).

Contract: the 2026-12-08 tool-level fix, decision D3 (leader-ratified
from the investigation + the Maintenancer's Dec-7 forensics), AMENDED by
the ram-gate-reservation design (v0.32.49, architecture-recommendation.md
§3 — the APPROVED "Option C corrected": measured-anchored,
registry-derived reservations).

**The defect this closes.**  The pre-fix guard had **no aggregate
budget at all**: every execution got its own ceiling (8.171 GiB on the
Dec-7 host) and the *sum* over concurrent executions was unbounded.  The
Dec-7 lane proved the consequence: after the tracked shell died, the
same instance started a SECOND execution (6 workers ≈ 2.9 GiB) 43 s
later — legal under the per-record predicate — while ~7.2 GiB of
orphans were still consuming the host.  A per-execution ceiling cannot
see the fleet.

**The fleet limit — UNCHANGED (no re-base).**

    A = MemAvailable at spawn                   (the host's REAL headroom)
    D = the daemon's own ANONYMOUS footprint    (the seam's answer)
    R = the safety reserve   (RAM_GUARD_FLEET_RESERVE_BYTES, 512 MiB)

    fleet_budget_now = max(0, min( RAM_GUARD_FLEET_FRACTION × A ,
                                   A − D − R ,
                                   RAM_GUARD_FLEET_HARD_CAP_BYTES ))

    lane_budget      = RAM_GUARD_LANE_FRACTION × fleet_budget_now

**Why the "+ Σ live fleet usage" term is GONE.**  The earlier formula
added the fleet's OWN consumption back to the base, which treated the
fleet's usage as SPENDABLE headroom.  Worked counter-example: at
``A = 2 GiB`` with a 2.8 GiB baseline it computed ~2.9 GiB — MORE
memory than the host has free.  **A budget that hands out memory the
host does not have is worse than no budget.**  The reservation ledger
already accounts for the fleet's own consumption, so adding usage back
would DOUBLE-SPEND it.

**D is ANONYMOUS-only.**  ``D`` is the daemon's own ``anon`` footprint
(the cgroup ``memory.stat`` ``anon`` line, or the ``/proc`` ``RssAnon``
sum) — NEVER ``memory.current`` / ``MemoryCurrent``, which includes
RECLAIMABLE page cache: a budget that grows as the daemon's cache grows
is not a budget.

**THE RESERVATION IS NOT THE CEILING (v0.32.49 — the measured-anchored
algebra).**  The static reservation EQUALLED the ceiling, so with a
4 GiB ``MemoryMax`` two grants (8 GiB of paper) could never fit a 6 GiB
fleet: the fleet was saturated BY CONSTRUCTION and the third execution
was refused ``budget-exhausted`` on a healthy host, and the second
same-lane execution was starved to the lane's 0.4 GiB remainder (the
kernel then OOM-killed it).  The corrected rule:

    ceiling_i = min(requested, lane_remaining, fleet_remaining)   # FIXED at admission
    reservation_i = clamp(measured_i + M, F, min(ceiling_i, RC))  # re-derived per tick

* a FRESH execution (no sample yet) holds only ``F`` (the admission
  floor, 256 MiB) until its first sample lands;
* a SAMPLED execution holds its measured usage PLUS the growth margin
  ``M``, clamped into ``[F, min(ceiling, RC)]``;
* the ledger is DERIVED from the registry (records ∪ in-flight) every
  tick — never accumulated, so no accounting drift survives a tick;
* the per-execution ceiling never moves: nothing that feeds a kill
  threshold changes (the ``budget.py`` no-moving-threshold ruling is
  preserved — the ledger is an ADMISSION input only).

The **unmeasured-exposure cap** ``U`` bounds the burst window: the sum
of provisional paper (in-flight + registered-unsampled) may never
exceed ``min(U, L − F)``.  A refusal it produces is typed
``budget-reservation-saturated`` (PROJECTION), never
``budget-exhausted`` — that code is reserved for the genuine measured
shortage (``measured + F > L``).

**Why STATIC reservations were replaced, and what ruling is honoured.**
A growable (runtime-throttled) *budget* was rejected: it would move the
kill threshold under a running command and would collide with the
OVERCOUNTED re-arm's ratchet.  The *measured* consumption is still
REPORTED (in the envelope's ``budget`` block); this design turns that
report into a bounded ADMISSION input without touching any threshold —
no kill-path code reads the ledger.

**Fail-closed (D5).**  A ledger whose state is NULL/unknown — a lane
entry with an unknown reservation, or a fleet total that disagrees with
the sum of its lanes — **REFUSES** the admission and raises an ERROR
event.  It never guesses.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from .errors import BUDGET_KIND_PROJECTION
from .reasons import (
    REASON_BUDGET_EXHAUSTED,
    REASON_BUDGET_RESERVATION_SATURATED,
)

logger = logging.getLogger(__name__)

#: The refusal reason when the ledger's own state is inconsistent.
REASON_BUDGET_INCONSISTENT = "budget-inconsistent"

#: The default safety reserve (R) — the kernel, the other units and
#: the page-cache working set.
DEFAULT_FLEET_RESERVE_BYTES = 536870912

#: The lane key used when an execution carries no instance id.
LANE_KEY_DAEMON = "daemon"

# ── The measured-anchored constants (v0.32.49, §3.1) ────────────────────────

#: ``M`` — the growth margin a SAMPLED execution carries (covers
#: inter-sample growth paper).  Default 256 MiB.
DEFAULT_RESERVE_MARGIN_BYTES = 268435456

#: ``RC`` — the per-execution LEDGER cap (never ``MemoryMax``).
#: Default 2 GiB.
DEFAULT_RESERVE_CAP_BYTES = 2147483648

#: ``U`` — the cap on the total PROVISIONAL paper (in-flight +
#: registered-unsampled).  Default 2 GiB.
DEFAULT_UNMEASURED_BUDGET_BYTES = 2147483648

#: The PAPER floor's CAP — the per-execution paper an UNMEASURED
#: execution holds.  The effective paper floor is DERIVED from F (the
#: admission floor) at the ledger's construction (``min(F, this)``), so it
#: stays correct under any operator-chosen F and needs NO composition-root
#: change.  NOT a knob (the DQ7 house rule) and NOT a managed key.
PAPER_FLOOR_CAP_BYTES = 67108864

#: ``TTL`` — the safety net for an admitted entry that NEVER registers
#: (leak shapes: register-returns-None / register-raises /
#: register-never-called, when the lane's own release also never ran).
#: A module constant, deliberately NOT a knob (DQ7 house rule).
INFLIGHT_TTL_S = 5.0


@dataclass(frozen=True)
class BudgetSnapshot:
    """The budget block — the numbers the envelope and the log carry."""

    fleet_limit_bytes: int
    fleet_reserved_bytes: int
    fleet_remaining_bytes: int
    lane_limit_bytes: int
    lane_reserved_bytes: int
    execution_ceiling_bytes: int
    # ── The measured-anchored truth (v0.32.49, additive) ──
    #: Σ ``last_total_bytes`` over SAMPLED live records.
    fleet_measured_bytes: int = 0
    #: Σ provisional paper (in-flight + registered-unsampled).
    fleet_unmeasured_bytes: int = 0
    #: The admission floor this decision used (``F``; 0 when the caller
    #: exempted the ceiling from the floor).
    admission_floor_bytes: int = 0
    #: Which term produced THIS decision: ``measured`` | ``projection``
    #: | ``inconsistent`` | ``""``.
    #:
    #: **THE ``""`` SENTINEL HAS EXACTLY ONE MEANING (v0.32.54): NO
    #: BUDGET TERM WAS INVOLVED IN THIS DECISION.**  It is NOT "admitted
    #: and therefore unknown": an ADMITTED, gate-ON decision is a
    #: PROJECTION (the paper behind the grant is ``min(F, ceiling)``
    #: with ``samples == 0`` — the UNSAMPLED case of
    #: ``clamp(measured + M, F, min(ceiling, RC))``, the ledger's own
    #: definition of a projection, ``_paper_of``), so it reads
    #: ``projection``.  (``M`` — the MARGIN, the ADDITIVE term of a
    #: SAMPLED execution — is NOT ``F``: ``M`` is added above the
    #: measured usage, ``F`` is the floor / clamp lower bound; they
    #: merely default to the same 256 MiB.)  ``""``
    #: covers (a) the gate-OFF / disabled admission — NO ledger decision
    #: was taken at all (the guard's OFF short-circuit) — and (b) a
    #: refusal produced by a NON-BUDGET reason (the tripwire, the
    #: enforcer-absent refusal): the budget was never the cause.
    #:
    #: The vocabulary is CLOSED (``BUDGET_KINDS`` — three values); a
    #: kind outside it is never published (it is clamped to ``""``).
    budget_kind: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "fleet_limit_bytes": int(self.fleet_limit_bytes),
            "fleet_reserved_bytes": int(self.fleet_reserved_bytes),
            "fleet_remaining_bytes": int(self.fleet_remaining_bytes),
            "lane_limit_bytes": int(self.lane_limit_bytes),
            "lane_reserved_bytes": int(self.lane_reserved_bytes),
            "execution_ceiling_bytes": int(self.execution_ceiling_bytes),
            "fleet_measured_bytes": int(self.fleet_measured_bytes),
            "fleet_unmeasured_bytes": int(self.fleet_unmeasured_bytes),
            "admission_floor_bytes": int(self.admission_floor_bytes),
            "budget_kind": str(self.budget_kind),
        }


@dataclass(frozen=True)
class AdmissionResult:
    """The admission verdict."""

    admitted: bool
    ceiling_bytes: int
    reason: Optional[str]
    budget: BudgetSnapshot
    #: The bytes this admission reserved (the PROVISIONAL paper —
    #: ``min(F, ceiling)`` — 0 when refused).  The ceiling itself is the
    #: kernel's ``MemoryMax``, never the ledger's paper.
    reserved_bytes: int = 0
    #: The lane key the reservation was taken against.
    lane_key: str = LANE_KEY_DAEMON
    #: The id the in-flight entry is keyed by (the caller's
    #: ``tracking_id`` when non-empty, else a minted uuid4) — the id the
    #: lane's release and the registration hand-off both use.
    reservation_id: str = ""


@dataclass
class _InflightEntry:
    """ONE admitted execution that has not registered yet.

    Its paper is PROVISIONAL: ``min(F, ceiling)`` — the execution has
    nothing measured until its first sample (which lands on the
    registry RECORD after the registration hand-off).
    """

    reservation_id: str
    lane_key: str
    ceiling_bytes: int
    admitted_at: float


@dataclass
class _LaneState:
    """One lane's reservation view — derived, reconcile-authoritative.

    ``reconcile()`` is the authoritative writer of ``reserved_bytes``:
    it re-derives the lane's value as the Σ of the derived papers of
    that lane's records and in-flight entries every tick.  Between
    ticks, ``release_grant`` applies a best-effort read-side decrement
    (``reserved_bytes -= paper``) so the lane view stays roughly
    accurate without waiting for the next tick.  ``grants`` is the
    live-count decrement (diagnostics only).
    """

    reserved_bytes: int = 0
    #: The number of live reservations in the lane (diagnostics only).
    grants: int = 0
    #: ``None`` ⇒ the lane's state is UNKNOWN (an inconsistent ledger).
    unknown: bool = False


def _paper_of(
    *,
    ceiling_bytes: int,
    last_total_bytes: int,
    samples: int,
    floor_bytes: int,
    margin_bytes: int,
    reserve_cap_bytes: int,
) -> int:
    """The derived reservation paper of ONE execution (§3.2, pure).

    Fresh/unsampled ⇒ ``min(paper_floor, ceiling)``; sampled ⇒
    ``clamp(measured + M, paper_floor, min(ceiling, RC))``.  This is the ONLY
    place the per-execution paper arithmetic lives.
    """
    ceiling = max(0, int(ceiling_bytes))
    if int(samples) <= 0:
        return min(int(floor_bytes), ceiling)
    measured = max(0, int(last_total_bytes))
    low = int(floor_bytes)
    high = min(ceiling, int(reserve_cap_bytes))
    if high < low:
        # The clamp's cap wins (the same direction as ``clamp``): the
        # operator's absolute ledger cap is the failure mode that
        # matters.
        low = high
    return min(high, max(low, measured + int(margin_bytes)))


def _view_fields(item: Any) -> tuple[str, str, int, int, int]:
    """The duck-typed view read: ``(id, lane_key, ceiling, measured, samples)``.

    Works for registry records (``SpawnRecord``) and in-flight entries
    alike — the entries project ``last_total_bytes = 0`` and
    ``samples = 0`` by construction.

    **The TRI-STATE ledger anchor (the fleet-reservation lane).**  A
    service-contained record's measurement comes from the unit's cgroup,
    not from the client's ``/proc`` tree, so the record carries an
    explicit anchor:

    * ``""`` — NO cgroup basis (tracked containment, or the enforcer is
      not the cgroup enforcer) ⇒ the view is the EXISTING ``/proc`` view,
      byte-identical to the pre-fix behaviour;
    * ``"measured"`` — the unit's cgroup was read ⇒ the view is
      ``(ledger_measured_bytes, 1)``;
    * ``"vanished"`` — the unit's cgroup is GONE ⇒ the view is UNSAMPLED
      ⇒ the paper is the SMALL floor (the execution is over).

    An in-flight entry carries no anchor ⇒ the ``/proc`` branch ⇒ fresh.
    """
    item_id = str(getattr(item, "tracking_id", "") or getattr(item, "reservation_id", "") or "")
    lane_key = str(getattr(item, "lane_key", "") or LANE_KEY_DAEMON)
    ceiling = int(getattr(item, "ceiling_bytes", 0) or 0)
    anchor_state = str(getattr(item, "ledger_anchor_state", "") or "")
    if anchor_state == "measured":
        measured = max(0, int(getattr(item, "ledger_measured_bytes", 0) or 0))
        samples = 1
    elif anchor_state == "vanished":
        measured = 0
        samples = 0
    else:
        measured = int(getattr(item, "last_total_bytes", 0) or 0)
        samples = int(getattr(item, "samples", 0) or 0)
    return item_id, lane_key, ceiling, measured, samples


def item_measured_bytes(item: Any) -> int:
    """The MEASURED bytes the LEDGER reads for ``item``.

    The ONE reader of the tri-state anchor (``measured`` / ``vanished``
    / the ``/proc`` view).  The guard's holder view (C2) uses it so the
    refusal's diagnostic can NEVER disagree with the pricing that
    saturated the fleet.
    """
    _item_id, _lane_key, _ceiling, measured, _samples = _view_fields(item)
    return int(measured)


class BudgetLedger:
    """The fleet / lane reservation ledger — lock-serialized, DERIVED.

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

    **v0.32.49 (measured-anchored):** the per-lane AMOUNT STACKS are
    gone.  An admission mints an in-flight entry keyed by
    ``reservation_id``; the registration hands it off to the registry
    record; ``release_grant`` pops it by id (no amount matching); and
    :meth:`reconcile` re-derives every lane's ``reserved_bytes`` from
    the registry view — the leak shapes (register-None / register-
    raises / register-never-called) can no longer strand a grant, and a
    never-released entry is reclaimed by the TTL safety net.
    """

    def __init__(
        self,
        *,
        fleet_fraction: float = 0.60,
        fleet_reserve_bytes: int = 536870912,
        fleet_hard_cap_bytes: int = 6442450944,
        lane_fraction: float = 0.75,
        ceiling_floor_bytes: int = 268435456,
        reserve_margin_bytes: int = DEFAULT_RESERVE_MARGIN_BYTES,
        reserve_cap_bytes: int = DEFAULT_RESERVE_CAP_BYTES,
        unmeasured_budget_bytes: int = DEFAULT_UNMEASURED_BUDGET_BYTES,
        inflight_ttl_seconds: float = INFLIGHT_TTL_S,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._fleet_fraction = float(fleet_fraction)
        self._fleet_reserve_bytes = int(fleet_reserve_bytes)
        self._fleet_hard_cap_bytes = int(fleet_hard_cap_bytes)
        self._lane_fraction = float(lane_fraction)
        self._ceiling_floor_bytes = int(ceiling_floor_bytes)
        #: The PAPER floor — DERIVED from F (the admission floor), never a
        #: knob: the ledger's per-execution paper for an UNMEASURED
        #: execution is the SMALL floor, not the admission floor.
        self._paper_floor_bytes = max(
            0, min(self._ceiling_floor_bytes, PAPER_FLOOR_CAP_BYTES)
        )
        self._reserve_margin_bytes = max(0, int(reserve_margin_bytes))
        self._reserve_cap_bytes = max(0, int(reserve_cap_bytes))
        self._unmeasured_budget_bytes = max(0, int(unmeasured_budget_bytes))
        self._inflight_ttl_seconds = max(0.0, float(inflight_ttl_seconds))
        self._clock = clock
        self._lock = threading.RLock()
        self._lanes: Dict[str, _LaneState] = {}
        #: The admitted-but-not-registered executions, keyed by
        #: ``reservation_id``.  The registration hands each entry off to
        #: its registry record; the lane release pops it; the TTL net
        #: reclaims whatever neither touched.
        self._inflight: Dict[str, _InflightEntry] = {}
        #: The admissions this ledger has granted that were never
        #: released NOR registered — reclaimed by the TTL net (the
        #: leak-counter's source of truth).
        self._reclaimed_total = 0
        #: Reclaims not yet surfaced by the guard's counter (flushed by
        #: ``take_pending_reclaims``).
        self._pending_reclaims = 0

    # ── Read surfaces ──────────────────────────────────────────────────────

    @property
    def ceiling_floor_bytes(self) -> int:
        return self._ceiling_floor_bytes

    @property
    def reserve_margin_bytes(self) -> int:
        return self._reserve_margin_bytes

    @property
    def reserve_cap_bytes(self) -> int:
        return self._reserve_cap_bytes

    @property
    def unmeasured_budget_bytes(self) -> int:
        return self._unmeasured_budget_bytes

    @property
    def inflight_ttl_seconds(self) -> float:
        return self._inflight_ttl_seconds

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
        """The number of live reservations the ledger's own view holds.

        The per-lane ``grants`` counters are RE-DERIVED (records ∪
        in-flight, per lane) by :meth:`reconcile` and the admit path, so
        this is the records + in-flight total — each execution counted
        exactly once.
        """
        with self._lock:
            return sum(
                lane.grants for lane in self._lanes.values() if not lane.unknown
            )

    def inflight_entries(self) -> List[_InflightEntry]:
        """The in-flight entries (a COPY — the caller may not mutate)."""
        with self._lock:
            return list(self._inflight.values())

    def take_pending_reclaims(self) -> int:
        """The TTL net's reclaims since the last flush (the guard's counter)."""
        with self._lock:
            pending = int(self._pending_reclaims)
            self._pending_reclaims = 0
            return pending

    @property
    def reclaimed_total(self) -> int:
        with self._lock:
            return int(self._reclaimed_total)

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

    def reservation_papers(self, registry_view) -> Dict[str, int]:
        """The derived paper of every view item, keyed by its id.

        PURE: no mutation, no clock.  The guard copies each record's
        paper onto the record (the observer's ``reservation_bytes``) and
        the tests read it directly.
        """
        with self._lock:
            return {
                item_id: _paper_of(
                    ceiling_bytes=ceiling,
                    last_total_bytes=measured,
                    samples=samples,
                    floor_bytes=self._paper_floor_bytes,
                    margin_bytes=self._reserve_margin_bytes,
                    reserve_cap_bytes=self._reserve_cap_bytes,
                )
                for item_id, lane_key, ceiling, measured, samples in (
                    _view_fields(item) for item in registry_view
                )
                if item_id
            }

    # ── The admission ──────────────────────────────────────────────────────

    def _derived_ceiling(
        self,
        *,
        requested: int,
        lane_remaining: int,
        fleet_remaining: int,
    ) -> int:
        """``min(requested, lane_remaining, fleet_remaining)`` — the D3 shape.

        The ONE function the per-execution ceiling bound lives in: an
        aggregate Σ-ceiling amendment (if the operator's pending
        ruling adds one) is a change to THIS expression only.
        """
        return min(int(requested), int(lane_remaining), int(fleet_remaining))

    def admit(
        self,
        *,
        lane_key: Optional[str],
        requested_ceiling_bytes: int,
        mem_available_bytes: int,
        daemon_anon_bytes: Optional[int] = None,
        reserve_bytes: Optional[int] = None,
        floor_bytes: Optional[int] = None,
        registry_view=None,
        reservation_id: str = "",
        now: Optional[float] = None,
    ) -> AdmissionResult:
        """Admit ONE execution — the serialized admission of D3, amended.

        ``ceiling_i = min(per-exec ceiling, lane_remaining,
        fleet_remaining)`` is computed ONCE and never moves (the
        kernel's ``MemoryMax``); the LEDGER entry the admission mints
        holds only the provisional paper ``min(F, ceiling_i)`` until the
        execution's first sample lands.  The fleet/lane limits are
        derived INSIDE the lock.  A ``ceiling_i`` below the floor ⇒
        **REFUSED** (never a partial grant, never a silent admission) —
        with the reason split: ``budget-exhausted`` only for the
        genuine measured shortage, ``budget-reservation-saturated`` for
        the projection-bound refusal.
        """
        key = lane_key or LANE_KEY_DAEMON
        requested = int(requested_ceiling_bytes)
        view = list(registry_view) if registry_view is not None else []
        stamp = self._clock() if now is None and self._clock is not None else now
        if stamp is None:
            import time

            stamp = time.time()

        with self._lock:
            # ── The limits are derived INSIDE the lock (the limit-value
            # TOCTOU is bounded to the value itself) ──
            fleet_limit = self.fleet_budget_bytes(
                mem_available_bytes=mem_available_bytes,
                daemon_anon_bytes=daemon_anon_bytes,
                reserve_bytes=reserve_bytes,
            )
            lane_limit = self.lane_budget_bytes(fleet_limit)

            lane = self._lanes.setdefault(key, _LaneState())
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
                self._rederive_lanes(view)
                fleet_reserved = self.fleet_reserved_bytes()
                snapshot = BudgetSnapshot(
                    fleet_limit_bytes=fleet_limit,
                    fleet_reserved_bytes=fleet_reserved,
                    fleet_remaining_bytes=fleet_limit - fleet_reserved,
                    lane_limit_bytes=lane_limit,
                    lane_reserved_bytes=0,
                    execution_ceiling_bytes=0,
                    admission_floor_bytes=0,
                    budget_kind="inconsistent",
                )
                return AdmissionResult(
                    admitted=False,
                    ceiling_bytes=0,
                    reason=REASON_BUDGET_INCONSISTENT,
                    budget=snapshot,
                    lane_key=key,
                    reservation_id=str(reservation_id or ""),
                )

            # The TTL safety net: an entry that never registered AND was
            # never released cannot hold paper forever.  The view's ids
            # are HANDED OFF, never reclaimed (M4): an entry whose record
            # already exists is a LIVE execution — popping it here is the
            # hand-off the registration's own release already performed,
            # not a reclaim.
            self._expire_inflight(
                stamp,
                known_ids=frozenset(
                    item_id
                    for item_id, _lane, _ceiling, _measured, _samples in (
                        _view_fields(item) for item in view
                    )
                    if item_id
                ),
            )

            # ── The ledger's DERIVED view: records ∪ in-flight ──
            inflight_items = list(self._inflight.values())
            everything = view + inflight_items
            r_lane = 0
            r_fleet = 0
            provisional = 0
            measured = 0
            for item_id, item_lane, ceiling, item_measured, samples in (
                _view_fields(item) for item in everything
            ):
                paper = _paper_of(
                    ceiling_bytes=ceiling,
                    last_total_bytes=item_measured,
                    samples=samples,
                    floor_bytes=self._paper_floor_bytes,
                    margin_bytes=self._reserve_margin_bytes,
                    reserve_cap_bytes=self._reserve_cap_bytes,
                )
                r_fleet += paper
                if item_lane == key:
                    r_lane += paper
                if samples <= 0:
                    provisional += paper
                else:
                    measured += item_measured

            floor = (
                self._ceiling_floor_bytes if floor_bytes is None else int(floor_bytes)
            )
            lane_remaining = lane_limit - r_lane
            fleet_remaining = fleet_limit - r_fleet
            ceiling_i = self._derived_ceiling(
                requested=requested,
                lane_remaining=lane_remaining,
                fleet_remaining=fleet_remaining,
            )

            def _refuse(reason: str, kind: str) -> AdmissionResult:
                logger.warning(
                    "ram-guard: budget REFUSED (lane=%s requested=%d "
                    "lane_remaining=%d fleet_remaining=%d floor=%d "
                    "reason=%s measured=%d unmeasured=%d) — the execution "
                    "is REFUSED before spawn",
                    key,
                    requested,
                    lane_remaining,
                    fleet_remaining,
                    floor,
                    reason,
                    measured,
                    provisional,
                )
                snapshot = BudgetSnapshot(
                    fleet_limit_bytes=fleet_limit,
                    fleet_reserved_bytes=r_fleet,
                    fleet_remaining_bytes=fleet_remaining,
                    lane_limit_bytes=lane_limit,
                    lane_reserved_bytes=r_lane,
                    execution_ceiling_bytes=0,
                    fleet_measured_bytes=measured,
                    fleet_unmeasured_bytes=provisional,
                    admission_floor_bytes=floor,
                    budget_kind=kind,
                )
                return AdmissionResult(
                    admitted=False,
                    ceiling_bytes=0,
                    reason=reason,
                    budget=snapshot,
                    lane_key=key,
                    reservation_id=str(reservation_id or ""),
                )

            # The remaining values are TRUE (a NEGATIVE remaining is the
            # SATURATION signal: the fleet is over its own budget ⇒ the
            # new spawn is refused while the live ones continue).
            # F10 (Phase 3): ``ceiling_i <= 0`` is a refusal TOO — the
            # floor-EXEMPT path (an explicit per-call ceiling,
            # ``floor_bytes = 0``) used to ADMIT a zero/negative ceiling
            # on a starved host: ``0 < 0`` is false, so the floor
            # refusal never fired and a ``MemoryMax = 0`` execution was
            # granted.  A non-positive ceiling is never a grant; the
            # reason split still applies (the production floor F is
            # unchanged — this tightens ONLY the exempt path).
            if ceiling_i < floor or ceiling_i <= 0:
                # THE REASON SPLIT (§5.2): the MEASURED term alone
                # refuses ⇒ the genuine shortage code; the PROJECTION
                # paper (margins + provisional) ⇒ the saturated code.
                genuinely_short = measured + floor > fleet_limit
                if genuinely_short:
                    return _refuse(REASON_BUDGET_EXHAUSTED, "measured")
                return _refuse(REASON_BUDGET_RESERVATION_SATURATED, "projection")

            # ── The unmeasured-exposure cap (§3.2) — a projection can
            # never push the provisional paper past min(U, L − F) ──
            unmeasured_cap = min(
                self._unmeasured_budget_bytes, max(0, fleet_limit - floor)
            )
            if provisional + floor > unmeasured_cap:
                return _refuse(REASON_BUDGET_RESERVATION_SATURATED, "projection")

            # ── GRANT — the CEILING is fixed; the LEDGER entry is
            # provisional (the record re-derives it per tick) ──
            # The id: the caller's reservation_id when given (the
            # guard's = the lane's tracking id), else a MINTED uuid4 —
            # never a ``""`` key collision (each admission owns its own
            # entry; the release and the hand-off both pop by id).
            rid = str(reservation_id or "") or ("ram-res-%s" % uuid4().hex)
            self._inflight[rid] = _InflightEntry(
                reservation_id=rid,
                lane_key=key,
                ceiling_bytes=ceiling_i,
                admitted_at=float(stamp),
            )
            self._rederive_lanes(view)
            paper = _paper_of(
                ceiling_bytes=ceiling_i,
                last_total_bytes=0,
                samples=0,
                floor_bytes=self._paper_floor_bytes,
                margin_bytes=self._reserve_margin_bytes,
                reserve_cap_bytes=self._reserve_cap_bytes,
            )
            snapshot = BudgetSnapshot(
                fleet_limit_bytes=fleet_limit,
                fleet_reserved_bytes=r_fleet + paper,
                fleet_remaining_bytes=fleet_limit - r_fleet - paper,
                lane_limit_bytes=lane_limit,
                lane_reserved_bytes=r_lane + paper,
                execution_ceiling_bytes=ceiling_i,
                fleet_measured_bytes=measured,
                fleet_unmeasured_bytes=provisional + paper,
                admission_floor_bytes=floor,
                # ── v0.32.54 — the ADMITTED path is TRUTHFUL ──
                # The grant's paper is ``min(F, ceiling)`` with
                # ``samples == 0``: nothing is MEASURED yet, so the
                # decision is a PROJECTION by the ledger's own
                # definition (``_paper_of``).  (``min(F, ceiling)`` is
                # the UNSAMPLED case of
                # ``clamp(measured + M, F, min(ceiling, RC))`` — ``M``
                # is the ADDITIVE margin of a SAMPLED execution, ``F``
                # the floor / clamp lower bound; two distinct knobs with
                # the same 256 MiB default.)  ``measured`` would be a
                # lie (nothing was measured), ``inconsistent`` would be
                # a lie, and ``""`` said nothing at all.  The vocabulary
                # stays CLOSED — no fourth value.
                budget_kind=BUDGET_KIND_PROJECTION,
            )
            return AdmissionResult(
                admitted=True,
                ceiling_bytes=ceiling_i,
                reason=None,
                budget=snapshot,
                reserved_bytes=paper,
                lane_key=key,
                reservation_id=rid,
            )

    def release_grant(self, reservation_id: str) -> bool:
        """Release an admission's in-flight entry — by ID, idempotent.

        The ledger-first release: the lane's finally, the registration
        hand-off and the spawn-failure paths all call this.  Amounts
        are NEVER matched (the amount-matching defect is structurally
        gone — the entry is popped by its id).
        """
        rid = str(reservation_id or "")
        if not rid:
            return False
        with self._lock:
            entry = self._inflight.pop(rid, None)
            if entry is None:
                return False
            paper = _paper_of(
                ceiling_bytes=entry.ceiling_bytes,
                last_total_bytes=0,
                samples=0,
                floor_bytes=self._paper_floor_bytes,
                margin_bytes=self._reserve_margin_bytes,
                reserve_cap_bytes=self._reserve_cap_bytes,
            )
            lane = self._lanes.get(entry.lane_key)
            if lane is not None and not lane.unknown:
                lane.reserved_bytes = max(0, lane.reserved_bytes - paper)
                lane.grants = max(0, lane.grants - 1)
            return True

    def reconcile(self, registry_view, *, now: Optional[float] = None) -> int:
        """The per-tick reconciliation (§3.2) — the ONE lane writer.

        * in-flight entries whose id is now a registry RECORD are
          handed off (the record owns the derived paper);
        * in-flight entries older than the TTL with NO record are
          RECLAIMED (the leak safety net) — counted, returned;
        * every lane's ``reserved_bytes`` is RE-DERIVED from
          (records ∪ in-flight) — never accumulated.

        Returns the number of reclaimed entries.
        """
        stamp = self._clock() if now is None and self._clock is not None else now
        if stamp is None:
            import time

            stamp = time.time()
        view = list(registry_view) if registry_view is not None else []
        with self._lock:
            known_ids = {
                item_id
                for item_id, _lane, _ceiling, _measured, _samples in (
                    _view_fields(item) for item in view
                )
                if item_id
            }
            reclaimed = 0
            for rid, entry in list(self._inflight.items()):
                if rid in known_ids:
                    # The hand-off: the record owns the reservation now.
                    self._inflight.pop(rid, None)
                elif (float(stamp) - entry.admitted_at) > self._inflight_ttl_seconds:
                    self._inflight.pop(rid, None)
                    reclaimed += 1
                    self._reclaimed_total += 1
                    self._pending_reclaims += 1
                    logger.error(
                        "ram-guard: in-flight budget entry RECLAIMED "
                        "(reservation_id=%s lane=%s age=%.1fs > TTL %.1fs) "
                        "— the execution never registered and was never "
                        "released; the paper is returned to the fleet",
                        rid,
                        entry.lane_key,
                        float(stamp) - entry.admitted_at,
                        self._inflight_ttl_seconds,
                    )
            self._rederive_lanes(view)
            return reclaimed

    def _expire_inflight(
        self, now: float, known_ids: Optional[frozenset] = None
    ) -> int:
        """The admit-time TTL sweep — the same net, run at admission.

        (The tick's :meth:`reconcile` is the owner; this is the second
        sweep so a wedged tick thread cannot strand paper under an
        admission.)  **M4 invariant: a live entry is never RECLAIMED
        here.**  An id the registry view already owns is a REGISTERED,
        LIVE execution — its entry is HANDED OFF (popped silently, the
        record owns the derived paper), exactly like
        :meth:`reconcile`'s hand-off leg; only an entry that is BOTH
        unknown to the view AND older than the TTL is reclaimed (the
        leak backstop, counted).  Returns the number reclaimed.
        """
        known = known_ids if known_ids is not None else frozenset()
        reclaimed = 0
        for rid, entry in list(self._inflight.items()):
            if rid in known:
                # The hand-off — NOT a reclaim: the record owns the
                # reservation now (no leak counter, no error log for a
                # live execution).
                self._inflight.pop(rid, None)
                continue
            if (float(now) - entry.admitted_at) > self._inflight_ttl_seconds:
                self._inflight.pop(rid, None)
                reclaimed += 1
                self._reclaimed_total += 1
                self._pending_reclaims += 1
                logger.error(
                    "ram-guard: in-flight budget entry RECLAIMED at admit "
                    "(reservation_id=%s lane=%s age=%.1fs > TTL %.1fs)",
                    rid,
                    entry.lane_key,
                    float(now) - entry.admitted_at,
                    self._inflight_ttl_seconds,
                )
        return reclaimed

    def fleet_measured_unmeasured_bytes(self, registry_view) -> "tuple[int, int]":
        """The measured / provisional split of the paper — PURE.

        The same split the admission refuses on: Σ ``last_total_bytes``
        over SAMPLED records (``fleet_measured_bytes``) and Σ derived
        paper over UNsampled items — the view's records PLUS this
        ledger's own in-flight entries (``fleet_unmeasured_bytes``).
        No mutation, no clock; the observer's snapshot carries it
        (M6, additive — the snapshot schema version stays 1).
        """
        with self._lock:
            everything = list(registry_view) + list(self._inflight.values())
            measured = 0
            unmeasured = 0
            for _item_id, _lane, ceiling, item_measured, samples in (
                _view_fields(item) for item in everything
            ):
                paper = _paper_of(
                    ceiling_bytes=ceiling,
                    last_total_bytes=item_measured,
                    samples=samples,
                    floor_bytes=self._paper_floor_bytes,
                    margin_bytes=self._reserve_margin_bytes,
                    reserve_cap_bytes=self._reserve_cap_bytes,
                )
                if int(samples) <= 0:
                    unmeasured += paper
                else:
                    measured += max(0, int(item_measured))
            return measured, unmeasured

    def _rederive_lanes(self, registry_view) -> None:
        """Re-derive EVERY lane's ``reserved_bytes`` from the view.

        CALLER HOLDS THE LOCK.  ``lane.reserved_bytes`` is a derived
        field — the Σ of the derived papers of the lane's records and
        in-flight entries — never an accumulated amount.
        """
        inflight_items = list(self._inflight.values())
        per_lane: Dict[str, int] = {}
        for item in list(registry_view) + inflight_items:
            item_id, lane_key, ceiling, measured, samples = _view_fields(item)
            paper = _paper_of(
                ceiling_bytes=ceiling,
                last_total_bytes=measured,
                samples=samples,
                floor_bytes=self._paper_floor_bytes,
                margin_bytes=self._reserve_margin_bytes,
                reserve_cap_bytes=self._reserve_cap_bytes,
            )
            per_lane[lane_key] = per_lane.get(lane_key, 0) + paper
        for lane_key, lane in self._lanes.items():
            if not lane.unknown:
                lane.reserved_bytes = per_lane.pop(lane_key, 0)
        # Lanes that exist only in the view (never admitted against) get
        # a derived lane state too — the observer sees the whole fleet.
        for lane_key, reserved in per_lane.items():
            lane = self._lanes.setdefault(lane_key, _LaneState())
            if not lane.unknown:
                lane.reserved_bytes = reserved
        # The per-lane grant counts: the in-flight entries + one per
        # registered record (diagnostics only).
        counts: Dict[str, int] = {}
        for item in list(registry_view) + inflight_items:
            _item_id, lane_key, _ceiling, _measured, _samples = _view_fields(item)
            counts[lane_key] = counts.get(lane_key, 0) + 1
        for lane_key, lane in self._lanes.items():
            if not lane.unknown:
                lane.grants = counts.get(lane_key, 0)

    def mark_inconsistent(self, lane_key: Optional[str]) -> None:
        """Mark a lane's state UNKNOWN — the next admission refuses."""
        key = lane_key or LANE_KEY_DAEMON
        with self._lock:
            lane = self._lanes.setdefault(key, _LaneState())
            lane.unknown = True

    def snapshot_state(self) -> dict:
        """The ledger's state for the OBSERVER's snapshot.

        ``{"fleet_reserved_bytes", "lanes": {lane: {"reserved_bytes",
        "unknown"}}}`` — numbers and booleans only.  The values are the
        RECONCILE-DERIVED ones (fresh at every mutation + tick).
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
            self._inflight.clear()
            self._pending_reclaims = 0


__all__ = [
    "DEFAULT_FLEET_RESERVE_BYTES",
    "DEFAULT_RESERVE_CAP_BYTES",
    "DEFAULT_RESERVE_MARGIN_BYTES",
    "DEFAULT_UNMEASURED_BUDGET_BYTES",
    "INFLIGHT_TTL_S",
    "LANE_KEY_DAEMON",
    "REASON_BUDGET_EXHAUSTED",
    "REASON_BUDGET_INCONSISTENT",
    "REASON_BUDGET_RESERVATION_SATURATED",
    "AdmissionResult",
    "BudgetLedger",
    "BudgetSnapshot",
]
