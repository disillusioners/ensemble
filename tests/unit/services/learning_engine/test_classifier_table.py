"""G2.9 — the classifier's A–E rows carry their own literal marker.

The census is over MARKED ROWS, not over prose mentions of the marker
(D2.7 / D2.9): the table DATA must contain exactly five rows, and every
row's ``status`` cell must carry the literal marker
``TO FILL FROM THE REVIEW'S TESTS — reconcile on relay``.

The shipped table is UNFILLED, so the harness classifies NOTHING with it
(G2.9's last clause; R2.9) — asserted here against the real shipped table,
not against a paraphrase of it.
"""

from __future__ import annotations

from daemon.services.learning_engine.classifier import (
    UNKNOWN,
    classify,
    usable_rows,
)
from daemon.services.learning_engine.classifier_table import (
    BUCKET_FIELDS,
    BUCKET_IDS,
    BUCKET_STATUS_MARKER,
    CLASSIFIER_TABLE,
    PLACEHOLDER,
    is_placeholder,
)


def _carrier(**kw):
    carrier = {
        "carrier_id": "fixture-carrier",
        "used_stage_computable_in_principle": True,
        "usage_measurement_state": "not-yet-computed",
    }
    carrier.update(kw)
    return carrier


def _evidence(**kw):
    evidence = {
        "outcome": "eligible",
        "eligibility_fact": "E1",
        "receipt": {"receipt_id": "R1"},
    }
    evidence.update(kw)
    return evidence


def test_table_has_exactly_five_bucket_rows():
    """MUTATION (drop a row): len becomes 4 ⇒ red."""
    assert len(CLASSIFIER_TABLE) == 5
    assert tuple(CLASSIFIER_TABLE.keys()) == ("A", "B", "C", "D", "E")
    assert BUCKET_IDS == ("A", "B", "C", "D", "E")


def test_every_row_carries_the_literal_status_marker():
    """MUTATION (retype the marker text): the equality fails ⇒ red."""
    for bucket_id in BUCKET_IDS:
        assert CLASSIFIER_TABLE[bucket_id]["status"] == BUCKET_STATUS_MARKER, bucket_id
    # the marker is the literal string the plan fixes — not a paraphrase
    assert BUCKET_STATUS_MARKER == "TO FILL FROM THE REVIEW'S TESTS — reconcile on relay"
    # the metric slots carry a DIFFERENT marker; the two are not consolidated
    assert "SPEC" not in BUCKET_STATUS_MARKER


def test_marker_census_counts_marked_rows_not_prose_mentions():
    """MUTATION (paste the marker into a definition cell): the marked-cell
    count becomes 6 ⇒ red."""
    marked_cells = 0
    for row in CLASSIFIER_TABLE.values():
        for field in BUCKET_FIELDS:
            if row[field] == BUCKET_STATUS_MARKER:
                marked_cells += 1
    assert marked_cells == 5
    # and every marked cell is a STATUS cell — the census is over rows
    for bucket_id, row in CLASSIFIER_TABLE.items():
        marked_fields = [f for f in BUCKET_FIELDS if row[f] == BUCKET_STATUS_MARKER]
        assert marked_fields == ["status"], (bucket_id, marked_fields)


def test_every_row_has_the_four_contract_fields():
    """MUTATION (rename a contract field): the key set differs ⇒ red."""
    for bucket_id, row in CLASSIFIER_TABLE.items():
        assert set(row.keys()) == set(BUCKET_FIELDS), bucket_id


def test_unfilled_content_cells_are_placeholders():
    """MUTATION (fill a predicate with a real condition): the placeholder
    equality fails ⇒ red.  Nothing is invented — the review's tests have
    not landed."""
    for bucket_id, row in CLASSIFIER_TABLE.items():
        for field in ("predicate", "required_evidence", "definition"):
            assert row[field] == PLACEHOLDER, (bucket_id, field)
            assert is_placeholder(row[field]) is True, (bucket_id, field)


def test_shipped_table_has_no_usable_row():
    """MUTATION (make an unfilled predicate count as usable): the tuple is
    no longer empty ⇒ red."""
    assert usable_rows(CLASSIFIER_TABLE) == ()


def test_shipped_table_classifies_nothing_for_every_input():
    """G2.9's last clause + R2.9.  MUTATION (treat an empty predicate as
    "always true"): the first input would classify ⇒ red."""
    inputs = [
        (_carrier(), _evidence()),
        (_carrier(), _evidence(outcome="used")),
        (_carrier(used_stage_computable_in_principle=False), _evidence(outcome="used")),
        (_carrier(), _evidence(receipt=None)),
        (_carrier(), _evidence(outcome="never-seen")),
    ]
    for carrier, evidence in inputs:
        result = classify(CLASSIFIER_TABLE, carrier, evidence)
        assert result.bucket == UNKNOWN, (carrier, evidence, result)
        assert result.is_classified is False


def test_empty_table_classifies_unknown_for_every_input():
    """R2.9 — a harness that needs its buckets to exist is not table-driven.
    MUTATION (add a default bucket): the result would be a bucket letter
    ⇒ red."""
    for carrier, evidence in inputs_for_empty_table():
        result = classify({}, carrier, evidence)
        assert result.bucket == UNKNOWN, (carrier, evidence, result)


def inputs_for_empty_table():
    return [
        (_carrier(), _evidence()),
        (_carrier(), _evidence(outcome="used", receipt=None)),
        (_carrier(used_stage_computable_in_principle=False), _evidence(outcome="used")),
    ]


def test_is_placeholder_semantics():
    """MUTATION (drop the 'TO FILL' substring test): the status marker would
    read as filled ⇒ red."""
    assert is_placeholder(PLACEHOLDER) is True
    assert is_placeholder(BUCKET_STATUS_MARKER) is True
    assert is_placeholder(None) is True
    assert is_placeholder("") is True
    assert is_placeholder([]) is True
    assert is_placeholder(["x"]) is False
    assert is_placeholder(["x", PLACEHOLDER]) is True
    assert is_placeholder("receipt") is False
    assert is_placeholder({"field": "value"}) is False
