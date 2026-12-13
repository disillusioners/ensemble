# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""The measured-anchored reservation ledger (ram-gate-reservation, v0.32.49).

**The one rule that replaces the static grant** (architecture-recommendation.md
§3, the APPROVED design — Option C corrected):

> The per-execution ceiling is computed once at admission and never moves.
> The ledger reservation is NOT the ceiling — it is re-derived every tick
> from what the execution actually measures:
> ``clamp(measured + M, F, min(ceiling, RC))`` — a fresh/unmeasured
> execution holds only ``F`` (256 MiB) until its first sample.

**The defect this closes (the Phase-1 root cause).**  The static grant made
the reservation EQUAL the ceiling: with a 4 GiB ``MemoryMax`` per execution,
two grants (8 GiB of paper) can never fit a 6 GiB fleet, so the fleet is
saturated BY CONSTRUCTION and the third ``bash.exec`` is refused with
``budget-exhausted`` before it ever starts — on a healthy host.  The RED
legs below pin exactly that refusal shape against the pre-fix tree.

**The negative space (kept honest).**  A genuinely short host — measured
usage near the fleet limit — still refuses with ``budget-exhausted``:
the reason split reserves that code for the MEASURED shortage
(``measured + F > L``) and moves every projection-bound refusal to
``budget-reservation-saturated``.  The starved-host leg (A = 2 GiB with
D = 2.8 GiB) is byte-identical across the fix — it is the control that
must NOT flip.

House fences: no subprocesses, no signals, no host mutation — the ledger
is in-memory and the registry view is duck-typed test records.
"""

from __future__ import annotations

import inspect

import pytest

from daemon.services.ram_guard.budget import BudgetLedger, REASON_BUDGET_EXHAUSTED

MIB = 1024 * 1024
GIB = 1024 * MIB

#: The new refusal code — a LITERAL (not an import) so this file runs
#: unchanged against the PRE-FIX tree for the RED capture.
REASON_BUDGET_RESERVATION_SATURATED = "budget-reservation-saturated"

#: The safety reserve (R = 0.5 GiB) — the fleet algebra's third term.
RESERVE = 512 * MIB
#: The admission floor F (256 MiB) — the ADMISSION gate (unchanged).
FLOOR = 256 * MIB

#: The PAPER floor — the paper an UNMEASURED execution holds (the
#: fleet-reservation lane's split: the ADMISSION floor stays F, the
#: PAPER floor is derived from it).  The import is GUARDED so this file
#: still runs against the PRE-FIX tree (where the paper floor IS F).
try:
    from daemon.services.ram_guard.budget import PAPER_FLOOR_CAP_BYTES
except ImportError:  # pragma: no cover — the pre-fix tree
    PAPER_FLOOR_CAP_BYTES = FLOOR

#: The paper floor the LEDGER uses — DERIVED from the code, never a
#: literal ⇒ the assertions follow the production constant.
PAPER_FLOOR = min(FLOOR, PAPER_FLOOR_CAP_BYTES)

#: The unmeasured-exposure cap U (2 GiB) — the burst window's bound.
UNMEASURED_BUDGET = 2 * GIB


def burst_window() -> int:
    """How many fresh executions the unmeasured cap admits.

    The window is U of PROVISIONAL paper: the refusal fires when
    ``provisional + F > min(U, L − F)`` ⇒ the count scales with the
    PAPER floor (the algebra is unchanged).  At the PRE-FIX tree the
    paper floor IS F ⇒ the count is 8 ⇒ the base's own expectation.
    """
    return int((UNMEASURED_BUDGET - FLOOR) // PAPER_FLOOR) + 1


def _ledger(**kwargs) -> BudgetLedger:
    options = dict(
        fleet_fraction=0.60,
        fleet_reserve_bytes=RESERVE,
        fleet_hard_cap_bytes=6 * GIB,
        lane_fraction=0.75,
        ceiling_floor_bytes=FLOOR,
    )
    options.update(kwargs)
    return BudgetLedger(**options)


def _admit(ledger, lane_key, requested, available, footprint, **kwargs):
    """One admission through the ledger (the shared call shape)."""
    return ledger.admit(
        lane_key=lane_key,
        requested_ceiling_bytes=requested,
        mem_available_bytes=available,
        daemon_anon_bytes=footprint,
        reserve_bytes=RESERVE,
        **kwargs,
    )


class _ViewRecord:
    """A duck-typed registry record for the ledger's view.

    The ledger reads ``tracking_id`` / ``lane_key`` / ``ceiling_bytes`` /
    ``last_total_bytes`` / ``samples`` — exactly the SpawnRecord surface
    it reconciles against.
    """

    def __init__(
        self,
        tracking_id: str,
        lane_key: str,
        *,
        ceiling_bytes: int = 4 * GIB,
        last_total_bytes: int = 0,
        samples: int = 0,
    ) -> None:
        self.tracking_id = tracking_id
        self.lane_key = lane_key
        self.ceiling_bytes = ceiling_bytes
        self.last_total_bytes = last_total_bytes
        self.samples = samples


def _supports_registry_view() -> bool:
    """Does this tree's ``BudgetLedger.admit`` take a registry view?

    The measured-shortage / unmeasured-cap / derived-paper legs NEED the
    new-API parameter (a view of sampled records): on the PRE-FIX tree
    they are SKIPPED — the RED proof for this file is carried by the two
    regression classes below, whose scenario and assertions are
    base-compatible (they fail there on the refusal shape itself).
    """
    return "registry_view" in inspect.signature(BudgetLedger.admit).parameters


needs_registry_view = pytest.mark.skipif(
    not _supports_registry_view(),
    reason="the measured-anchored ledger API (registry_view) is not on this tree",
)


# ── The RED → GREEN regression — the brief's envelope shape ────────────────


class TestTheBriefsEnvelopeShape:
    """Two 4 GiB grants saturating a 6 GiB fleet ⇒ the third exec refused.

    The brief's exact shape: fleet hard cap 6 GiB binding (A = 12 GiB with
    D = 2.8 GiB ⇒ L = min(0.6·A = 7.2, A − D − R = 8.7, 6 GiB) = 6 GiB;
    lane limit 4.5 GiB), two lanes.  At the PRE-FIX tree the reservations
    are STATIC and equal the ceiling: exec 1 holds 4 GiB, exec 2 holds
    what remains of the fleet (2 GiB), and exec 3 finds a NEGATIVE
    remaining and is REFUSED with ``budget-exhausted`` — on a healthy
    host, with NOTHING measured yet.  Under the measured-anchored ledger
    the fresh executions hold F each, so all three are admitted with full
    ceilings.
    """

    AVAILABLE = 12 * GIB
    FOOTPRINT = int(2.8 * GIB)
    REQUESTED = 4 * GIB

    def test_three_executions_are_admitted_with_full_ceilings(self):
        ledger = _ledger()
        first = _admit(ledger, "i-a", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
        assert first.admitted is True, first.reason
        assert first.ceiling_bytes == 4 * GIB, first.budget.as_dict()

        second = _admit(ledger, "i-b", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
        assert second.admitted is True, second.reason
        # The other lane still gets a usable grant on BOTH legs (the base
        # gave it the fleet's remainder — 2 GiB ≥ the 1.8 GiB envelope).
        assert second.ceiling_bytes >= int(1.8 * GIB), second.budget.as_dict()

        third = _admit(ledger, "i-b", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
        # THE REGRESSION: the third execution must NOT be refused while
        # nothing has been measured.
        assert third.admitted is True, (
            "a healthy host refused a fresh execution — the static grant "
            "saturates the fleet by construction: %s" % (third.budget.as_dict(),)
        )
        assert third.ceiling_bytes == 4 * GIB, third.budget.as_dict()

    def test_the_fresh_paper_stays_at_the_floor(self):
        """Property (a): with measured = 0, one execution's paper is ≤ F.

        The ledger never hands out the 4 GiB ceiling as paper again — the
        reservation a fresh execution holds against the fleet is the
        admission floor, so the fleet's remaining budget stays positive.
        """
        ledger = _ledger()
        first = _admit(ledger, "i-a", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
        assert first.admitted is True
        # ``reserved_bytes`` is the PROVISIONAL paper (0 when refused).
        paper = int(getattr(first, "reserved_bytes", 0) or 0)
        assert 0 < paper <= FLOOR, paper
        fleet_reserved = int(first.budget.as_dict()["fleet_reserved_bytes"])
        assert fleet_reserved == paper, (fleet_reserved, paper)


# ── The RED → GREEN regression — the same-lane starvation (C2) ─────────────


class TestTheSameLaneStarvation:
    """The second exec in ONE lane was starved to a 0.4 GiB MemoryMax.

    Lanes are per instance: on the operator host (A = 9.8 GiB, D = 2 GiB
    ⇒ L = 5.88 GiB, lane limit 4.41 GiB) the FIRST 4 GiB grant left the
    lane 0.41 GiB — the second exec was granted a 0.4 GiB ``MemoryMax``
    (a legitimate heavy job kernel-OOM-killed by its own unit) and the
    THIRD was refused outright.  Measured-anchored: all three admitted,
    the second and third at (near-)full ceilings — §3.3 rows 1–3.
    """

    AVAILABLE = int(9.8 * GIB)
    FOOTPRINT = 2 * GIB
    REQUESTED = 4 * GIB

    def _lane_limit(self, ledger) -> int:
        fleet = ledger.fleet_budget_bytes(
            mem_available_bytes=self.AVAILABLE,
            daemon_anon_bytes=self.FOOTPRINT,
            reserve_bytes=RESERVE,
        )
        return ledger.lane_budget_bytes(fleet)

    def test_the_second_and_third_same_lane_execs_keep_full_ceilings(self):
        ledger = _ledger()
        lane_limit = self._lane_limit(ledger)
        assert lane_limit > self.REQUESTED, lane_limit

        first = _admit(ledger, "i-1", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
        assert first.admitted is True, first.reason
        assert first.ceiling_bytes == 4 * GIB, first.budget.as_dict()

        second = _admit(ledger, "i-1", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
        # THE C2 DEFECT: at base this is the 0.41 GiB remainder — a
        # legitimate execution capped at a sixth of its ceiling.
        assert second.admitted is True, second.reason
        assert second.ceiling_bytes == 4 * GIB, (
            "the second same-lane execution was starved below its "
            "requested ceiling with nothing measured: %s" % (second.budget.as_dict(),)
        )

        # The lane's remaining binds only once the lane's PAPER is
        # exhausted ⇒ the fan-out that reaches it scales with the PAPER
        # floor (the algebra is unchanged: the lane, not the floor, is
        # what caps the execution).
        fan_out = int((lane_limit - self.REQUESTED) // PAPER_FLOOR) + 2
        admitted = []
        for index in range(fan_out):
            admitted.append(
                _admit(ledger, "i-1", self.REQUESTED, self.AVAILABLE, self.FOOTPRINT)
            )
        last = admitted[-1]
        assert last.admitted is True, last.reason
        # the lane's paper is the FIRST TWO admissions plus the fan-out
        prior = 2 + (fan_out - 1)
        assert last.ceiling_bytes == lane_limit - prior * PAPER_FLOOR, (
            last.budget.as_dict()
        )
        assert last.ceiling_bytes < self.REQUESTED, (
            "the lane's remaining did not bind: %s" % (last.budget.as_dict(),)
        )


# ── The NEGATIVE control — the starved host must NOT flip ──────────────────


class TestTheStarvedHostStaysRefused:
    """A = 2 GiB with D = 2.8 GiB ⇒ L = 0 ⇒ EVERY admission refused.

    This is the fail-closed contract the fix must keep BYTE-IDENTICAL
    (architecture-recommendation.md §3.3, the ``test_ram_guard_budget``
    starved-host pin).  With L = 0 the measured term alone refuses:
    ``measured (0) + F > L`` holds even for a fresh execution, so the
    reason stays ``budget-exhausted`` on BOTH sides of the fix.
    """

    def test_every_admission_is_refused_and_nothing_is_reserved(self):
        ledger = _ledger()
        fleet = ledger.fleet_budget_bytes(
            mem_available_bytes=2 * GIB,
            daemon_anon_bytes=int(2.8 * GIB),
            reserve_bytes=RESERVE,
        )
        assert fleet == 0, fleet
        result = _admit(
            ledger, "i-1", 4 * GIB, 2 * GIB, int(2.8 * GIB)
        )
        assert result.admitted is False
        assert result.reason == REASON_BUDGET_EXHAUSTED
        assert result.budget.execution_ceiling_bytes == 0
        assert result.budget.fleet_remaining_bytes <= 0
        assert ledger.fleet_reserved_bytes() == 0
        assert ledger.live_grants() == 0


# ── The reason split (§5.2) — measured vs projection ───────────────────────


@needs_registry_view
class TestTheReasonSplit:
    """``budget-exhausted`` ONLY for the genuine measured shortage.

    Each predicate row of §5.2 maps to exactly one reason: the
    ceiling-floor refusal carries ``budget-exhausted`` iff
    ``measured + F > L``, else ``budget-reservation-saturated``; the
    unmeasured-exposure cap ALWAYS carries the saturated reason.
    """

    # A healthy host with L = 3.6 GiB: A = 6 GiB, D = 1 GiB, R = 0.5 GiB
    # ⇒ L = min(3.6, 4.5, 6) = 3.6 GiB; lane limit 2.7 GiB.
    AVAILABLE = 6 * GIB
    FOOTPRINT = 1 * GIB

    def _ledger(self) -> BudgetLedger:
        return _ledger()

    def test_measured_shortage_refuses_budget_exhausted(self):
        ledger = self._ledger()
        # Two SAMPLED executions at 3 GiB measured each: measured = 6 GiB
        # > L = 3.6 GiB, so the measured term alone refuses.  (Their
        # paper is clamp(3 GiB + M, F, min(4 GiB, RC = 2 GiB)) = 2 GiB
        # each — the RC binds — which also drives the fleet remaining
        # negative.)
        view = [
            _ViewRecord("t-1", "i-1", last_total_bytes=3 * GIB, samples=7),
            _ViewRecord("t-2", "i-1", last_total_bytes=3 * GIB, samples=9),
        ]
        result = _admit(
            ledger, "i-2", 4 * GIB, self.AVAILABLE, self.FOOTPRINT,
            registry_view=view,
        )
        assert result.admitted is False
        assert result.reason == REASON_BUDGET_EXHAUSTED, result.reason
        snapshot = result.budget.as_dict()
        assert snapshot["budget_kind"] == "measured", snapshot
        assert snapshot["fleet_measured_bytes"] == 6 * GIB, snapshot

    def test_projection_saturation_refuses_the_saturated_reason(self):
        ledger = self._ledger()
        # Fresh/unmeasured paper only: the in-flight entries hold F each.
        # 14 fresh executions = 3.5 GiB of paper > L = 3.6 − F … the
        # fleet remaining drops below the floor while measured stays 0.
        admitted = 0
        result = None
        # the fan-out that saturates the fleet scales with the PAPER floor
        # (the algebra is unchanged: fresh paper only, measured stays 0)
        for index in range(int(4 * GIB // PAPER_FLOOR) + 2):
            result = _admit(
                ledger, "i-%d" % index, 4 * GIB, self.AVAILABLE, self.FOOTPRINT
            )
            if result.admitted:
                admitted += 1
                continue
            break
        assert result is not None and result.admitted is False, (
            "the projection paper must saturate the fleet"
        )
        assert result.reason == REASON_BUDGET_RESERVATION_SATURATED, result.reason
        snapshot = result.budget.as_dict()
        assert snapshot["budget_kind"] == "projection", snapshot
        assert snapshot["fleet_measured_bytes"] == 0, snapshot
        assert snapshot["fleet_unmeasured_bytes"] > 0, snapshot

    def test_the_unmeasured_cap_refuses_with_the_saturated_reason(self):
        """``provisional + F > min(U, L − F)`` ⇒ the new reason, measured 0.

        The unmeasured-exposure cap bounds the burst window WITHOUT the
        fleet's ceiling arithmetic: eight fresh executions (F each)
        reach the 2 GiB default U on a host whose L is far larger.
        """
        ledger = self._ledger()
        admitted = 0
        result = None
        # the burst window is U of PROVISIONAL paper ⇒ the admitted count
        # is derived from U and the paper floor (the algebra is unchanged)
        expected = burst_window()
        for index in range(expected + 4):
            result = _admit(
                ledger, "i-%d" % index, 256 * MIB, self.AVAILABLE, self.FOOTPRINT
            )
            if result.admitted:
                admitted += 1
                continue
            break
        assert admitted == expected, (admitted, expected, result.reason if result else None)
        assert result is not None and result.admitted is False
        assert result.reason == REASON_BUDGET_RESERVATION_SATURATED, result.reason
        snapshot = result.budget.as_dict()
        assert snapshot["budget_kind"] == "projection", snapshot
        # The measured term did NOT produce this refusal.
        assert snapshot["fleet_measured_bytes"] == 0, snapshot

    def test_budget_exhausted_is_never_emitted_when_measured_fits(self):
        """The negative: measured + F ≤ L ⇒ NEVER ``budget-exhausted``.

        The same-lane C2 shape under the new algebra refuses (if it
        refuses at all) with the SATURATED reason — the exhaustion code
        is reserved for the measured shortage.
        """
        ledger = self._ledger()
        # Fill the fleet with fresh paper until a refusal appears.
        result = None
        for index in range(64):
            result = _admit(
                ledger, "i-%d" % index, 4 * GIB, self.AVAILABLE, self.FOOTPRINT
            )
            if not result.admitted:
                break
        assert result is not None and result.admitted is False
        snapshot = result.budget.as_dict()
        measured = int(snapshot["fleet_measured_bytes"])
        assert measured + FLOOR <= snapshot["fleet_limit_bytes"], snapshot
        assert result.reason != REASON_BUDGET_EXHAUSTED, snapshot
        assert result.reason == REASON_BUDGET_RESERVATION_SATURATED


# ── Property (a) — a projection can never exhaust the fleet by itself ──────


@needs_registry_view
class TestTheDerivedPaperAccounting:
    """The ledger's paper is DERIVED, never accumulated.

    Fresh ⇒ ``min(F, ceiling)``; sampled ⇒ ``clamp(measured + M, F,
    min(ceiling, RC))``; the fleet total is the Σ of the derived papers
    (records ∪ in-flight) — and a self-healing tick (samples landing)
    re-admits what the transient burst window refused.
    """

    AVAILABLE = int(9.8 * GIB)
    FOOTPRINT = 2 * GIB

    def test_a_fresh_execution_holds_only_the_floor(self):
        ledger = _ledger()
        result = _admit(ledger, "i-1", 4 * GIB, self.AVAILABLE, self.FOOTPRINT)
        assert result.admitted is True
        snapshot = result.budget.as_dict()
        # the PAPER floor (the admission floor F is unchanged; the paper
        # floor is the split's derived value)
        assert snapshot["fleet_reserved_bytes"] == PAPER_FLOOR, snapshot
        assert snapshot["fleet_unmeasured_bytes"] == PAPER_FLOOR, snapshot
        assert snapshot["fleet_measured_bytes"] == 0, snapshot

    def test_the_sampled_paper_is_clamped_by_the_reserve_cap(self):
        ledger = _ledger()
        first = _admit(ledger, "i-1", 4 * GIB, self.AVAILABLE, self.FOOTPRINT)
        assert first.admitted is True
        # The execution registers (hand-off) and samples 3 GiB: the
        # margin paper is clamp(3 GiB + 256 MiB, F, min(4 GiB, 2 GiB))
        # = 2 GiB — the RC binds, never the ceiling.
        view = [
            _ViewRecord(
                str(first.reservation_id), "i-1", last_total_bytes=3 * GIB, samples=3
            )
        ]
        ledger.reconcile(view, now=0.0)
        papers = ledger.reservation_papers(view)
        assert papers[str(first.reservation_id)] == 2 * GIB, papers
        snapshot = ledger.snapshot_state()
        assert snapshot["fleet_reserved_bytes"] == 2 * GIB, snapshot

    def test_a_growing_execution_never_frees_paper(self):
        """The literal Option C formula is rejected — paper grows with use.

        ``Σ grants − Σ measured`` would REWARD growth with budget; the
        derived paper only ever moves UP with the measured value.
        """
        ledger = _ledger()
        first = _admit(ledger, "i-1", 4 * GIB, self.AVAILABLE, self.FOOTPRINT)
        rid = str(first.reservation_id)
        view = [_ViewRecord(rid, "i-1", last_total_bytes=1 * GIB, samples=2)]
        ledger.reconcile(view, now=0.0)
        small = ledger.reservation_papers(view)[rid]
        view[0].last_total_bytes = 3 * GIB
        ledger.reconcile(view, now=0.0)
        large = ledger.reservation_papers(view)[rid]
        assert large > small, (small, large)

    def test_the_burst_window_self_heals_once_samples_land(self):
        """The burst window's refusal heals after one tick.

        Property (a), bounded: the transient refusal is
        ``budget-reservation-saturated`` and the NEXT admission after a
        reconcile with samples goes through (the margin paper replaced
        the provisional paper).

        The window's SIZE scales with the PAPER floor (the algebra is
        unchanged); the HEAL is checked at a fan-out the fleet can hold
        once the records are sampled (the cap reads the PROVISIONAL
        paper, and that becomes 0).
        """
        ledger = _ledger()
        results = []
        burst = burst_window()
        for index in range(burst + 1):
            results.append(
                _admit(ledger, "i-%d" % index, 4 * GIB, self.AVAILABLE, self.FOOTPRINT)
            )
        assert results[burst - 1].admitted is True
        assert results[burst].admitted is False
        assert results[burst].reason == REASON_BUDGET_RESERVATION_SATURATED
        # One tick: the live executions sample 300 MiB each.
        held = 8
        heal_ledger = _ledger()
        heal = []
        for index in range(held):
            heal.append(
                _admit(
                    heal_ledger,
                    "h-%d" % index,
                    4 * GIB,
                    self.AVAILABLE,
                    self.FOOTPRINT,
                )
            )
        view = [
            _ViewRecord(
                str(result.reservation_id),
                "h-%d" % index,
                last_total_bytes=300 * MIB,
                samples=1,
            )
            for index, result in enumerate(heal)
        ]
        heal_ledger.reconcile(view, now=0.0)
        ninth = _admit(
            heal_ledger, "h-%d" % held, 4 * GIB, self.AVAILABLE, self.FOOTPRINT
        )
        assert ninth.admitted is True, (
            "the transient burst refusal never healed: %s" % (ninth.budget.as_dict(),)
        )

class TestTheZeroCeilingIsNeverAGrant:
    """F10 — the floor-EXEMPT path could admit ``ceiling_i = 0``.

    The refusal predicate was ``ceiling_i < floor``: with the floor
    EXEMPTED (an explicit per-call ceiling, ``floor_bytes = 0``) a
    starved host (``L = 0``) yields ``ceiling_i = 0`` and ``0 < 0`` is
    false — the admission GRANTED a zero ceiling (a ``MemoryMax = 0``
    execution) instead of refusing.  The tightened predicate
    (``ceiling_i < floor or ceiling_i <= 0``) refuses it.  The
    production floor F is unchanged — this tightens ONLY the exempt
    path; the healthy-host explicit admission is the control.
    """

    def test_an_explicit_ceiling_on_a_starved_host_is_refused(self):
        ledger = _ledger()
        # A = 2 GiB with D = 2.8 GiB ⇒ L = 0 ⇒ fleet_remaining = 0 ⇒
        # ceiling_i = min(4 GiB, 0, 0) = 0 — the explicit (floor-exempt)
        # request must be REFUSED, never granted at zero.
        result = _admit(
            ledger, "i-1", 4 * GIB, 2 * GIB, int(2.8 * GIB), floor_bytes=0
        )
        assert result.admitted is False, result.budget.as_dict()
        assert result.ceiling_bytes == 0, result.budget.as_dict()
        # The measured term fits (0 + 0 ≤ 0) ⇒ the PROJECTION reason —
        # the exhaustion code stays reserved for the genuine shortage.
        assert result.reason == REASON_BUDGET_RESERVATION_SATURATED, result.reason
        assert result.budget.budget_kind == "projection", result.budget.as_dict()
        assert ledger.fleet_reserved_bytes() == 0
        assert ledger.live_grants() == 0

    def test_the_explicit_ceiling_still_admits_on_a_healthy_host(self):
        """The control: the floor-exempt path is unchanged where it fits."""
        ledger = _ledger()
        result = _admit(
            ledger, "i-1", 4 * GIB, 12 * GIB, int(2.8 * GIB), floor_bytes=0
        )
        assert result.admitted is True, result.reason
        assert result.ceiling_bytes == 4 * GIB, result.budget.as_dict()
        assert ledger.fleet_reserved_bytes() == result.reserved_bytes > 0


# ── The limit is derived INSIDE the lock; the formula is unchanged ─────────


class TestTheFleetFormulaIsUnchanged:
    """L = max(0, min(0.60·A, A − D − R, 6 GiB)) — no re-base.

    The pinned contract (``test_the_live_usage_is_not_added_back``)
    holds: the fleet budget is a function of MemAvailable, the daemon's
    anon footprint and the reserve — NEVER of the fleet's own measured
    usage.  The derived reservations change what the ledger HOLDS, not
    what the fleet budget IS.
    """

    def test_the_budget_formula_ignores_the_ledgers_paper(self):
        ledger = _ledger()
        available = 8 * GIB
        footprint = 1 * GIB
        before = ledger.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=RESERVE,
        )
        first = _admit(ledger, "i-1", 4 * GIB, available, footprint)
        assert first.admitted is True
        view = [
            _ViewRecord("t-1", "i-1", last_total_bytes=3 * GIB, samples=5)
        ] if _supports_registry_view() else []
        if view:
            ledger.reconcile(view, now=0.0)
        after = ledger.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=RESERVE,
        )
        assert after == before, (
            "the fleet budget must NOT be inflated by the fleet's own usage"
        )
