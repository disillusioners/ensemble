"""Phase 2 — THE TABLES: the six budgets, the seven slots, the coverage floor.

Covers G2.6 (no budget cut-set is claimed), G2.8 (the seven slots, the
cut list and the markers are exact) and G2.14 (the coverage floor
renders as UNKNOWN-BY-COVERAGE, never as a negative).
"""

from __future__ import annotations

import json

import pytest

from daemon.services.learning_engine import budgets
from daemon.services.learning_engine import coverage_floor
from daemon.services.learning_engine import metric_slots


# ── G2.6 — the six budgets, delivered-vs-exists, NO cut-set ───────────


def _budget_rows() -> list:
    return budgets.render_budgets()["rows"]


def test_g2_6_there_are_six_budget_rows():
    rows = _budget_rows()
    assert len(rows) == 6


def test_g2_6_every_row_carries_its_observability_class():
    for row in _budget_rows():
        assert row["observability_class"] in budgets.OBSERVABILITY_CLASSES, row["budget"]


def test_g2_6_exactly_two_rows_drop_before_admission():
    pre = [row for row in _budget_rows() if row["drops_before_admission"]]
    assert len(pre) == 2, [row["budget"] for row in pre]


def test_g2_6_the_two_pre_admission_drops_are_named():
    payload = budgets.render_budgets()
    names = " ".join(payload["pre_admission_drops"][d]["drop"] for d in range(2))
    assert "skills" in names
    assert "blueprint" in names


def test_g2_6_the_skills_row_is_marked_a_search_result_cap():
    payload = budgets.render_budgets()
    skills = next(row for row in payload["rows"] if row["budget"] == "max_inject_skills")
    assert budgets.SKILLS_CAP_CLASSIFICATION in skills["what_survives"]
    assert payload["skills_cap_classification"] == budgets.SKILLS_CAP_CLASSIFICATION


def test_g2_6_the_conclusion_is_present_adjacent_to_the_table():
    payload = budgets.render_budgets()
    assert payload["conclusion"] == (
        "no budget cut is observable as a structured receipt field at any seam"
    )
    assert "conclusion" in payload
    assert "rows" in payload


def test_g2_6_no_payload_field_names_the_rows_a_budget_cut():
    payload = budgets.render_budgets()
    for name in payload:
        assert "cut" not in name.lower(), name
    for row in payload["rows"]:
        for name in row:
            assert "cut" not in name.lower(), (row["budget"], name)


def test_g2_6_no_budget_row_carries_a_cut_set():
    for row in _budget_rows():
        for name, value in row.items():
            if name == "value":
                # the caps travel as VALUE BLOCKS — never as a list of
                # dropped row ids.
                for cap in value:
                    assert {"value", "method", "coverage", "timestamp"} <= set(cap), (
                        row["budget"],
                        name,
                    )
                continue
            assert not isinstance(value, list), (row["budget"], name)


def test_g2_6_the_named_drops_name_mechanisms_not_rows():
    payload = budgets.render_budgets()
    for entry in payload["pre_admission_drops"]:
        assert set(entry) == {"drop", "anchor", "note"}
        assert entry["drop"].strip()
        assert entry["anchor"].strip()


def test_g2_6_the_budget_validation_has_teeth():
    broken = list(budgets.BUDGETS)
    broken[0] = dict(broken[0], observability_class="a class outside the vocabulary")
    with pytest.raises(budgets.BudgetShapeError):
        budgets.validate_budgets(tuple(broken))


# ── G2.8 — the seven slots, the cut list, the markers ─────────────────


def test_g2_8_there_are_exactly_seven_slot_rows():
    assert len(metric_slots.METRIC_SLOTS) == 7


def test_g2_8_every_slot_row_carries_exactly_four_named_fields():
    for row in metric_slots.METRIC_SLOTS:
        for field in metric_slots.SLOT_FIELDS:
            assert field in row, (row["slot"], field)
        assert set(metric_slots.SLOT_FIELDS) == {"name", "surface", "computation", "EXISTS|CREATE"}


def test_g2_8_every_slot_row_carries_the_literal_marker():
    marked = metric_slots.marked_slot_rows()
    assert marked == 7, marked
    for row in metric_slots.METRIC_SLOTS:
        assert row["status"] == "TO FILL FROM THE REVIEW'S SPEC — reconcile on relay"


def test_g2_8_the_census_is_over_marked_rows_not_prose_mentions():
    payload = metric_slots.render_metric_slots()
    assert payload["marked_row_count"]["value"] == 7
    assert payload["row_count"]["value"] == 7
    # the marker string appears elsewhere in the module's prose — the
    # census must NOT count those.
    assert metric_slots.marked_slot_rows() == 7


def test_g2_8_the_cut_list_table_exists_with_its_columns():
    payload = metric_slots.render_metric_slots()
    assert payload["cut_list"]["columns"] == ["proposal", "why_cut", "evidence"]


def test_g2_8_every_cut_row_must_carry_its_evidence():
    # the shipped cut list is EMPTY (nothing is populated until the
    # relay), so the RULE is exercised on a synthetic row — otherwise
    # the clause would be vacuous.
    with pytest.raises(metric_slots.MetricSlotError):
        metric_slots.validate_cut_list([{"proposal": "x", "why_cut": "y", "evidence": ""}])
    with pytest.raises(metric_slots.MetricSlotError):
        metric_slots.validate_cut_list([{"proposal": "x", "why_cut": "", "evidence": "z"}])
    metric_slots.validate_cut_list([{"proposal": "x", "why_cut": "y", "evidence": "z"}])


def test_g2_8_every_populated_row_must_carry_provisional_from():
    populated = dict(metric_slots.METRIC_SLOTS[0])
    populated["name"] = "a real metric name"
    with pytest.raises(metric_slots.MetricSlotError):
        metric_slots.validate_metric_slots([populated] + list(metric_slots.METRIC_SLOTS[1:]))
    populated["provisional_from"] = "probe finding X"
    metric_slots.validate_metric_slots([populated] + list(metric_slots.METRIC_SLOTS[1:]))


def test_g2_8_no_shipped_slot_is_populated():
    for row in metric_slots.METRIC_SLOTS:
        assert not metric_slots.slot_is_populated(row), row["slot"]


def test_g2_8_the_cost_probe_list_is_never_a_label_for_the_seven():
    payload = metric_slots.render_metric_slots()
    blob = json.dumps(payload, ensure_ascii=False)
    for forbidden in metric_slots.FORBIDDEN_SLOT_LABELS:
        assert forbidden not in blob, forbidden


# ── G2.14 — the coverage floor ────────────────────────────────────────


def _carrier_row(coverage):
    return {
        "carrier": "pok",
        "window": "2026-12",
        "coverage": coverage,
        "numerator": 89,
        "denominator": 100,
        "method": "daemon/repositories/pok/models.py:443",
        "timestamp": "2026-12-03",
    }


def _incidents():
    return [
        {"incident": "i1", "injected_stage": "not injected"},
        {"incident": "i2", "injected_stage": "not injected"},
    ]


def _aggregates():
    return [
        {
            "value": 12,
            "method": "daemon/repositories/pok/models.py:443",
            "coverage": "the carrier's window",
            "timestamp": "2026-12-03",
        }
    ]


def test_g2_14_below_the_floor_every_incident_degrades():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(0.89), incidents=_incidents(), aggregates=_aggregates()
    )
    assert block["verdict"] == "BELOW_FLOOR"
    assert len(block["incidents"]) == 2
    for incident in block["incidents"]:
        assert incident["injected_stage"].startswith("UNKNOWN-BY-COVERAGE("), incident


def test_g2_14_the_degraded_verdict_carries_the_value_the_floor_and_the_method():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(0.89), incidents=_incidents(), aggregates=_aggregates()
    )
    stage = block["incidents"][0]["injected_stage"]
    assert "0.89" in stage
    assert "0.9" in stage
    assert "daemon/repositories/pok/models.py:443" in stage


def test_g2_14_below_the_floor_the_artifact_never_says_not_injected():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(0.89), incidents=_incidents(), aggregates=_aggregates()
    )
    blob = json.dumps(block, ensure_ascii=False)
    assert "not injected" not in blob


def test_g2_14_a_cannot_derive_carrier_renders_unknown():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(None), incidents=_incidents(), aggregates=_aggregates()
    )
    assert block["verdict"] == "CANNOT_DERIVE"
    assert block["coverage"] == "UNKNOWN"
    for incident in block["incidents"]:
        assert incident["injected_stage"] == "UNKNOWN", incident


def test_g2_14_the_aggregates_stay_valid_four_tuples():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(0.89), incidents=_incidents(), aggregates=_aggregates()
    )
    assert block["aggregates"] == _aggregates()
    for aggregate in block["aggregates"]:
        assert {"value", "method", "coverage", "timestamp"} <= set(aggregate)


def test_g2_14_a_non_four_tuple_aggregate_is_refused():
    with pytest.raises(coverage_floor.CoverageFloorError):
        coverage_floor.render_carrier_coverage(
            _carrier_row(0.89), incidents=_incidents(), aggregates=[{"value": 3}]
        )


def test_g2_14_the_denominator_rides_beside_the_floor():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(0.89), incidents=_incidents(), aggregates=_aggregates()
    )
    assert block["floor"]["value"] == 0.90
    assert block["denominator"]["value"] == 100
    assert block["numerator"]["value"] == 89
    # the four ride together in ONE block
    assert "floor" in block and "denominator" in block and "coverage" in block


def test_g2_14_at_or_above_the_floor_the_incidents_are_untouched():
    block = coverage_floor.render_carrier_coverage(
        _carrier_row(0.95), incidents=_incidents(), aggregates=_aggregates()
    )
    assert block["verdict"] == "AT_OR_ABOVE_FLOOR"
    for incident in block["incidents"]:
        assert incident["injected_stage"] == "not injected", incident


def test_g2_14_the_floor_is_ninety_percent():
    assert coverage_floor.COVERAGE_FLOOR == 0.90
