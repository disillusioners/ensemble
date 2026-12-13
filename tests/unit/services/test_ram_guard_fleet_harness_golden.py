"""The fleet-reservation HARNESS GOLDEN — the deliverable's numeric spine.

**Why this file exists (review B1).**  The harness
(``tests/helpers/ram_guard_fleet_harness.py``) carries the golden
reconciliation, but NO gate ran it: the golden lived only in an ad-hoc
``--json`` run.  This module asserts the numbers that are TRUE ON THE SIDE
UNDER TEST — the side is DERIVED FROM THE CODE (``side()``), never from a flag.

* **The TIP tree** (this tree — ``PAPER_FLOOR_CAP_BYTES`` present): the
  evidence-supported Instant-A split is **ADMITTED** with the measured numbers;
  the population is 3 live / 18 dead / 1 unsampled; the fail-closed case
  refuses with ``budget-exhausted``; both replay profiles refuse nothing.
* **The BASE golden is NOT reproducible at the tip** — the floor split changes
  the derived paper BY DESIGN — so it is never asserted here.  The harness's
  own ``golden_check`` verifies the floor-INDEPENDENT fields on BOTH sides
  (the fleet limit and the lane limit are identical before and after the fix).

The two evidence files are lane-owned and tracked on this branch.  If they are
absent (another branch, a shallow checkout) the tests **SKIP** with the reason —
a missing input is never a failure, and never a silent pass.
"""

from __future__ import annotations

import pytest

from tests.helpers import ram_guard_fleet_harness as harness


@pytest.fixture(scope="module")
def report():
    try:
        return harness.build_report()
    except harness.ParametersFileMissing as exc:
        pytest.skip(f"the lane's evidence files are absent on this tree: {exc}")


def test_this_tree_is_the_tip_side():
    """The side is DERIVED FROM THE CODE — the paper floor is present."""
    from daemon.services.ram_guard import budget as budget_module

    assert harness.side() == "tip"
    assert budget_module.PAPER_FLOOR_CAP_BYTES == 67108864


def test_the_evidence_supported_instant_a_is_admitted_with_the_measured_numbers(
    report,
):
    """THE deliverable's number — the same fan-out flips REFUSED → ADMITTED."""
    scenario = report["scenarios"]["evidence-supported"]
    assert scenario["admitted"] is True
    assert scenario["reason"] is None
    assert scenario["budget_kind"] == "projection"
    assert scenario["r_fleet_bytes"] == 2727997440
    assert scenario["ceiling_bytes"] == 3091252838
    assert scenario["fleet_remaining_bytes"] == 3024143974


def test_the_population_split_is_three_live_eighteen_dead_one_unsampled(report):
    """The split is an INPUT (R-GO-4) — never one split presented as "the" truth."""
    scenario = report["scenarios"]["evidence-supported"]
    assert scenario["records"] == 21
    assert scenario["live_records"] == 3
    assert scenario["dead_records"] == 18
    assert scenario["unsampled_records"] == 1
    per_shape = scenario["per_shape"]
    assert per_shape["live"]["records"] == 3
    assert per_shape["dead"]["records"] == 18


def test_the_bounds_bracket_the_point_estimate(report):
    """ALL-LIVE refuses on both sides; ALL-DEAD is admitted at the tip."""
    all_live = report["scenarios"]["all-live"]
    assert all_live["admitted"] is False
    assert all_live["reason"] == "budget-reservation-saturated"
    assert all_live["fleet_remaining_bytes"] < 0
    all_dead = report["scenarios"]["all-dead"]
    assert all_dead["admitted"] is True
    assert all_dead["r_fleet_bytes"] == 1409286144


def test_the_fail_closed_case_refuses_with_budget_exhausted(report):
    """``daemon_anon_bytes`` unreadable ⇒ the budget is ZERO ⇒ a typed refusal."""
    fail_closed = report["fail_closed"]
    assert fail_closed["admitted"] is False
    assert fail_closed["fleet_limit_bytes"] == 0
    assert fail_closed["reason"] == "budget-exhausted"


def test_both_replay_profiles_refuse_nothing_at_the_tip(report):
    """The time-averaged replay (P1 saturating, P2 non-saturating) — MEASURED."""
    p1 = report["profiles"]["P1-saturating"]
    assert p1["time_avg_fleet_reserved_bytes"] == 805306368
    assert p1["refusal_count"] == 0 and p1["attempts"] == 31
    p2 = report["profiles"]["P2-non-saturating"]
    assert p2["time_avg_fleet_reserved_bytes"] == 153391689
    assert p2["refusal_count"] == 0 and p2["attempts"] == 7


def test_the_harness_golden_check_passes_on_this_side(report):
    """The harness's OWN golden — the floor-INDEPENDENT fields, to the byte."""
    scenario = report["scenarios"]["evidence-supported"]
    golden = scenario["base_golden"]
    assert golden["all_ok"] is True, golden
    assert golden["fleet_limit_bytes"]["ok"] is True
    assert golden["lane_limit_bytes"]["ok"] is True


# ── The REPORTING AMENDMENT (review N5) — measured vs PAPER, buckets, causes ──


def test_measured_and_paper_are_reported_separately_with_their_bases(report):
    """`reserved != measured + unmeasured` — the GAP is PAPER (a projection)."""
    measurement = report["scenarios"]["evidence-supported"]["measurement"]
    assert measurement["reserved_bytes"] == 2727997440
    # the ONLY measured quantity: the sampled Σ
    assert measurement["measured_bytes"] == 714731520
    assert "SAMPLED records" in measurement["measured_basis"]
    # `unmeasured` carries ITS OWN basis — never compare it across sides
    assert measurement["unmeasured_bytes"] == 1275068416
    assert "ADMITTED" in measurement["unmeasured_basis"]
    assert "provisional + paper" in measurement["unmeasured_basis"]
    # the gap IS paper, and it is reported as such
    assert measurement["gap_bytes"] == 738197504
    assert measurement["gap_is_paper"] is True
    assert round(measurement["paper_share_of_reserved"], 4) == 0.2706
    assert round(measurement["measured_share_of_reserved"], 4) == 0.2620
    # the paper is a PROJECTION whose peak is a LOWER BOUND
    assert measurement["budget_kind"] == "projection"
    assert measurement["peak_is_lower_bound"] is True
    assert measurement["confirmed_pss_bytes"] is None


def test_the_gap_is_an_exact_floor_multiple_the_live_invariant(report):
    """The reproduction target is the INVARIANT, not a snapshot's bytes."""
    measurement = report["scenarios"]["evidence-supported"]["measurement"]
    # at the tip the gap is 11 × the small paper floor, EXACTLY
    assert measurement["gap_floor_count"] == 11
    assert measurement["gap_is_exact_floor_multiple"] is True
    assert measurement["gap_bytes"] == 11 * 67108864
    # and `reserved − measured` is an exact multiple of the paper floor too
    invariant = report["scenarios"]["evidence-supported"]["floor_invariant"]
    assert invariant["paper_floor_bytes"] == 67108864
    assert invariant["floor_count"] == 30
    assert invariant["measured_floor_sum_bytes"] == 2013265920
    assert invariant["invariant_ok"] is True


def test_the_four_buckets_are_disjoint_and_exhaustive(report):
    """The 'row 5 is a subset of row 6' trap must not reappear."""
    scenario = report["scenarios"]["evidence-supported"]
    buckets = scenario["population_buckets"]
    assert "EXACTLY ONE bucket" in buckets["rule"]
    assert buckets["disjoint"] is True
    assert buckets["records_total"] == scenario["records"] == 21
    assert buckets["paper_total_bytes"] == scenario["r_fleet_bytes"]
    # with the fence OFF (the production default): the GONE-shaped record reads
    # UNKNOWN ⇒ it is HELD; nothing is proven ⇒ nothing is retired
    off = buckets["buckets"]
    assert off["sampled"]["records"] == 20
    assert off["sampled"]["paper_bytes"] == 2660888576
    assert off["unsampled"]["records"] == 0
    assert off["stranded-unknown"]["records"] == 1
    assert off["stranded-unknown"]["paper_bytes"] == 67108864
    assert off["stranded-unknown"]["held"] is True
    assert off["stranded-proven"]["records"] == 0
    # the same population with the fence ARMED: the GONE shape becomes PROVEN
    armed = scenario["population_buckets_fence_armed"]
    assert armed["fence_armed"] is True
    assert armed["buckets"]["stranded-proven"]["records"] == 1
    assert armed["buckets"]["stranded-proven"]["paper_bytes"] == 67108864
    assert armed["buckets"]["stranded-unknown"]["records"] == 0


def test_paper_removed_vs_left_is_split_by_cause(report):
    """PROVEN death (leg A, ZERO in production) vs UNPROVEN retire (the sweep)."""
    scenario = report["scenarios"]["evidence-supported"]
    off = scenario["cause_split"]
    # fence OFF: leg A never fires ⇒ every removal is the sweep's unproven path
    assert off["proven_death_bytes"] == 0
    assert off["unproven_retire_bytes"] == 67108864
    assert off["left_bytes"] == 2660888576
    assert off["proven_death_bytes"] + off["unproven_retire_bytes"] + off["left_bytes"] == (
        scenario["r_fleet_bytes"]
    )
    # fence ARMED: the same paper moves to the PROVEN-death column
    armed = scenario["cause_split_fence_armed"]
    assert armed["proven_death_bytes"] == 67108864
    assert armed["unproven_retire_bytes"] == 0
    assert armed["left_bytes"] == 2660888576


def test_the_ceiling_moves_across_the_profile_and_the_invariant_holds(report):
    """The pool moves — the reproduction target is the floor count, not bytes."""
    p1 = report["profiles"]["P1-saturating"]
    assert len(p1["ceiling_distinct"]) > 1, p1["ceiling_distinct"]
    assert p1["invariant_ok_all_ticks"] is True
    # every tick's (reserved − measured) is an exact multiple of the paper floor
    for tick in p1["series"]:
        assert tick["invariant_ok"] is True
        assert tick["measured_floor_sum_bytes"] == tick["floor_count"] * 67108864


def test_the_instant_a_reconciliation_is_relabelled_as_a_scenario_check(report):
    """It is NOT a reproduction of the live pool's bytes."""
    assert "NOT a reproduction" in report["instant_a"]["reconciliation_kind"]
    assert "scenario reconciliation" in report["instant_a"]["reconciliation_kind"]
