"""Phase 2 — THE TWO MANDATED SIGNALS: STALENESS + CAPTURE ADMISSION.

Covers G2.10 (the two signals render in their exact shapes) and D2.6
(verdict metrics count JUDGED WRITES, not ledger rows).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from daemon.services.learning_engine import report_schema as rs
from daemon.services.learning_engine import signals

#: The repo root, resolved from THIS FILE's own path.
REPO_ROOT = Path(__file__).resolve().parents[4]

#: The six fields of a STALENESS leg row (T2.3).
LEG_FIELDS = {"leg", "label", "value", "method", "coverage", "timestamp"}

#: The five CAPTURE ADMISSION columns (D2.5).
ADMISSION_COLUMNS = {"attempted", "admitted", "refused_by_reason", "ineligible", "unknown"}


def _staleness(semantic_enforcement: bool = False):
    return signals.render_staleness(
        semantic_enforcement=semantic_enforcement,
        last_verified_coverage="3/4 carriers",
        verify_count=0,
        method="daemon/services/pok_service.py:577-584",
        timestamp="2026-12-03",
    )


def _admission():
    return signals.render_capture_admission(
        attempted=12,
        admitted=5,
        refused_by_reason={
            "pok_family_full": {
                "value": 2,
                "method": "daemon/services/pok_service.py:711",
                "coverage": "the carrier's window",
                "timestamp": "2026-12-03",
            }
        },
        ineligible=332,
        unknown=1,
        method="daemon/repositories/pok/models.py:443",
        timestamp="2026-12-03",
    )


# ── STALENESS — two labelled legs, never merged ────────────────────────


def test_g2_10_staleness_renders_two_legs():
    block = _staleness()
    assert len(block["legs"]) == 2


def test_g2_10_every_leg_carries_the_fixed_shape_and_a_valid_label():
    for leg in _staleness()["legs"]:
        assert LEG_FIELDS <= set(leg), leg
        assert leg["label"] in {"LIVE", "DARK"}, leg
        assert leg["leg"].strip()
        assert leg["method"].strip()


def test_g2_10_the_legs_are_never_merged():
    legs = _staleness()["legs"]
    assert legs[0]["leg"] != legs[1]["leg"]
    assert len({leg["leg"] for leg in legs}) == 2


def test_g2_10_with_enforcement_off_the_gate_leg_reads_dark_with_a_reason():
    legs = _staleness(semantic_enforcement=False)["legs"]
    gate = next(leg for leg in legs if leg["leg"] == "gate_verify_count")
    assert gate["label"] == "DARK"
    assert gate["reason"].strip()
    assert "semantic_enforcement" in gate["reason"]
    # and it is NOT rendered as a zero
    assert gate["value"] != 0


def test_g2_10_with_enforcement_on_the_gate_leg_reads_live():
    legs = _staleness(semantic_enforcement=True)["legs"]
    gate = next(leg for leg in legs if leg["leg"] == "gate_verify_count")
    assert gate["label"] == "LIVE"


def test_g2_10_the_artifact_never_says_never_verified():
    artifact = rs.render(
        posture="dormant",
        staleness=_staleness(False),
        capture_admission=_admission(),
    )
    blob = json.dumps(artifact, ensure_ascii=False)
    assert "never verified" not in blob
    assert "never-verified" not in blob


# ── CAPTURE ADMISSION — exactly five columns ──────────────────────────


def test_g2_10_capture_admission_renders_exactly_five_columns():
    columns = _admission()["columns"]
    assert set(columns) == ADMISSION_COLUMNS
    assert len(columns) == 5


def test_g2_10_every_column_is_a_value_block():
    for name, column in _admission()["columns"].items():
        assert {"value", "method", "coverage", "timestamp"} <= set(column), name
        assert column["method"].strip(), name


def test_g2_10_the_ineligible_bucket_names_the_family_cap_vacuity_in_band():
    columns = _admission()["columns"]
    vacuity = columns["ineligible"]["vacuity"]
    assert "pok_family_full" in vacuity
    assert "cannot fire" in vacuity
    assert "denominator" in vacuity


def test_g2_10_the_refusal_column_carries_the_published_lexeme():
    columns = _admission()["columns"]
    assert "pok_family_full" in columns["refused_by_reason"]["value"]


def test_g2_10_a_refusal_entry_that_is_not_a_value_block_is_refused():
    with pytest.raises(signals.SignalShapeError):
        signals.render_capture_admission(
            attempted=1,
            admitted=1,
            refused_by_reason={"pok_family_full": {"count": 2}},
            ineligible=0,
            unknown=0,
            method="m",
            timestamp="t",
        )


def test_g2_10_the_rendered_column_order_is_the_five_columns_in_order():
    block = _admission()
    assert list(block["column_order"]) == [
        "attempted",
        "admitted",
        "refused_by_reason",
        "ineligible",
        "unknown",
    ]
    assert list(block["columns"]) == list(block["column_order"])


def test_g2_10_the_published_reason_lexemes_exist_in_this_tree():
    """The lexemes must join against the tree that produces them."""
    source = (REPO_ROOT / "daemon" / "services" / "pok_service.py").read_text(encoding="utf-8")
    for lexeme in signals.PUBLISHED_REFUSAL_REASON_LEXEMES:
        assert lexeme in source, lexeme


def test_g2_10_the_ledger_tokens_match_the_repository():
    from daemon.repositories.pok.models import POK_LEDGER_PHASES, POK_LEDGER_VERDICTS

    assert set(signals.LEDGER_PHASES) == set(POK_LEDGER_PHASES)
    assert set(signals.LEDGER_VERDICTS) == set(POK_LEDGER_VERDICTS)
    assert set(signals.JUDGED_VERDICTS) <= set(POK_LEDGER_VERDICTS)
    assert "ASK" not in signals.JUDGED_VERDICTS


# ── D2.6 — judged writes, not ledger rows ─────────────────────────────


def test_g2_10_verdict_metrics_count_judged_writes_not_ledger_rows():
    ledger = [
        {"phase": "ADMISSION", "verdict": "ACCEPT"},
        {"phase": "ADMISSION", "verdict": "MERGE"},
        {"phase": "ADMISSION", "verdict": "REJECT"},
        {"phase": "ADMISSION", "verdict": "ASK"},
        {"phase": "RETRIEVAL", "verdict": None},
        {"phase": "EXECUTION", "verdict": None},
        {"phase": "ASK_MINTED", "verdict": "ASK"},
        {"phase": "ASK_ANSWERED", "verdict": "ACCEPT"},
        {"phase": "ASK_EXECUTED", "verdict": None},
    ]
    judged = signals.count_judged_writes(ledger)
    assert judged == 3, judged
    assert judged != len(ledger), "the ledger-row denominator would pass this fixture"


def test_g2_10_a_ledger_of_only_ledger_rows_counts_zero():
    ledger = [
        {"phase": "RETRIEVAL", "verdict": None},
        {"phase": "EXECUTION", "verdict": None},
    ]
    assert signals.count_judged_writes(ledger) == 0


def test_g2_10_the_judged_writes_rule_is_stated_in_the_rendered_signal():
    block = _admission()
    assert "JUDGED WRITES" in block["judged_writes_rule"]
    assert "ADMISSION" in block["judged_writes_rule"]
