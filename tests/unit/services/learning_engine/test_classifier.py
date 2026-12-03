"""G2.4 / G2.5 — the classifier harness refuses to be talked into a guess.

Every leg here names the MUTATION that would turn it red (the house rule:
no assertion that cannot fail).

The fixture table is a FILLED table — the shape the relay will fill (P2's
T2.5: the bucket set is DATA).  The SHIPPED table is unfilled and is
covered in ``test_classifier_table.py``.
"""

from __future__ import annotations

import ast
import inspect

from daemon.services.learning_engine import classifier as classifier_module
from daemon.services.learning_engine.classifier import (
    CARRIER_USAGE_STATE_FIELD,
    CARRIER_USED_COMPUTABLE_FIELD,
    D_BY_PROOF,
    D_UNKNOWN,
    RECEIPT_FIELD,
    UNKNOWN,
    ClassificationResult,
    classify,
)
from daemon.services.learning_engine.classifier_table import (
    CLASSIFIER_TABLE,
    PLACEHOLDER,
)


def _filled_table():
    """A FILLED table — the relay's shape.

    The rows are mutually exclusive on the ``outcome`` field, so a fixture
    selects exactly one bucket, and every row declares one required
    evidence field of its own.
    """
    return {
        "A": {
            "predicate": {"outcome": "eligible"},
            "required_evidence": ["eligibility_fact"],
            "definition": "FIXTURE — eligible",
            "status": "FIXTURE",
        },
        "B": {
            "predicate": {"outcome": "admitted"},
            "required_evidence": ["admission_fact"],
            "definition": "FIXTURE — admitted",
            "status": "FIXTURE",
        },
        "C": {
            "predicate": {"outcome": "injected"},
            "required_evidence": ["injection_fact"],
            "definition": "FIXTURE — injected",
            "status": "FIXTURE",
        },
        "D": {
            "predicate": {"outcome": "used"},
            "required_evidence": ["used_stage_fact"],
            "definition": "FIXTURE — used",
            "status": "FIXTURE",
        },
        "E": {
            "predicate": {"outcome": "other"},
            "required_evidence": ["other_fact"],
            "definition": "FIXTURE — other",
            "status": "FIXTURE",
        },
    }


def _carrier(**kw):
    """A carrier-properties record (P4 D4.7's input; the carrier enum's
    CONTENT is P4's T4.5 — this is a fixture, not an enum)."""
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
        "admission_fact": "A1",
        "injection_fact": "I1",
        "used_stage_fact": "U1",
        "other_fact": "O1",
        "receipt": {"receipt_id": "R1"},
    }
    evidence.update(kw)
    return evidence


def _no_receipt_evidence(**kw):
    evidence = _evidence(**kw)
    evidence.pop(RECEIPT_FIELD)
    return evidence


# --------------------------------------------------------------------------
# POSITIVE CONTROL — the harness CAN classify.  Without this leg every
# refusal below would be vacuously green.
# --------------------------------------------------------------------------


def test_positive_control_the_fixture_classifies_into_bucket_a():
    """MUTATION (make the harness always refuse): the bucket would be
    UNKNOWN ⇒ red."""
    result = classify(_filled_table(), _carrier(), _evidence())
    assert result.bucket == "A"
    assert result.label is None
    assert result.is_classified is True
    assert result.attempted_bucket == "A"
    assert result.missing_evidence == ()


def test_every_fixture_row_is_reachable_through_its_own_predicate():
    """MUTATION (hard-code the bucket selection): the per-bucket equality
    fails ⇒ red."""
    for outcome, expected in (
        ("eligible", "A"),
        ("admitted", "B"),
        ("injected", "C"),
        ("used", "D"),
        ("other", "E"),
    ):
        result = classify(_filled_table(), _carrier(), _evidence(outcome=outcome))
        assert result.bucket == expected, (outcome, result)


def test_harness_is_generic_over_the_table_not_over_a_to_e():
    """MUTATION (hard-code the A–E bucket ids): the 'X' row would not be
    selected ⇒ red."""
    table = {
        "X": {
            "predicate": {"outcome": "eligible"},
            "required_evidence": ["eligibility_fact"],
            "definition": "FIXTURE",
            "status": "FIXTURE",
        },
        "Y": {
            "predicate": {"outcome": "other"},
            "required_evidence": ["other_fact"],
            "definition": "FIXTURE",
            "status": "FIXTURE",
        },
    }
    result = classify(table, _carrier(), _evidence())
    assert result.bucket == "X"


# --------------------------------------------------------------------------
# G2.4 — THE UNKNOWN RULE, enforced by test (D2.11).
# --------------------------------------------------------------------------


def test_no_receipt_is_unknown_for_every_carrier_with_a_usable_used_stage():
    """MUTATION (make the receipt check pass when the field is absent): the
    result would be a bucket letter ⇒ red."""
    carriers = [
        _carrier(carrier_id="skills"),
        _carrier(carrier_id="fixture-carrier"),
        _carrier(carrier_id="skills", usage_measurement_state="computed"),
    ]
    for carrier in carriers:
        for outcome in ("eligible", "admitted", "injected", "used", "other"):
            result = classify(
                _filled_table(), carrier, _no_receipt_evidence(outcome=outcome)
            )
            assert result.bucket == UNKNOWN, (carrier, outcome, result)
            assert result.label is None, (carrier, outcome, result)


def test_missing_receipt_for_skills_is_unknown_never_d():
    """D2.11 verbatim — the skills carrier's USED stage is CLOSED
    (skill_usage_records, P4 D4.7) and a missing receipt is UNKNOWN, not D.
    MUTATION (let the D bucket conclude without a receipt): the bucket
    would be 'D' ⇒ red."""
    result = classify(
        _filled_table(),
        _carrier(carrier_id="skills"),
        _no_receipt_evidence(outcome="used"),
    )
    assert result.bucket == UNKNOWN
    assert result.bucket != "D"
    assert result.label != D_UNKNOWN
    assert result.label != D_BY_PROOF


def test_missing_receipt_is_refused_with_the_receipt_field_named():
    """MUTATION (name nothing, or name a reason code instead of the field):
    the tuple would differ ⇒ red."""
    result = classify(_filled_table(), _carrier(), _no_receipt_evidence())
    assert result.bucket == UNKNOWN
    assert result.missing_evidence == (RECEIPT_FIELD,)
    assert result.attempted_bucket == "A"


def test_an_empty_receipt_container_counts_as_absent():
    """MUTATION (treat an empty receipt record as a receipt): the result
    would be a bucket letter ⇒ red."""
    for empty in ({}, [], ""):
        result = classify(
            _filled_table(), _carrier(), _evidence(receipt=empty)
        )
        assert result.bucket == UNKNOWN, (empty, result)
        assert result.missing_evidence == (RECEIPT_FIELD,), (empty, result)


# --------------------------------------------------------------------------
# G2.5 — THE HARNESS REFUSES TO CLASSIFY WITHOUT EVIDENCE.
# --------------------------------------------------------------------------


def test_removing_one_required_evidence_field_refuses_and_names_it():
    """G2.5's first clause, per bucket row.  MUTATION (drop the
    required-evidence check): the result would be the bucket letter ⇒ red."""
    table = _filled_table()
    for bucket_id, outcome, required_field in (
        ("A", "eligible", "eligibility_fact"),
        ("B", "admitted", "admission_fact"),
        ("C", "injected", "injection_fact"),
        ("D", "used", "used_stage_fact"),
        ("E", "other", "other_fact"),
    ):
        evidence = _evidence(outcome=outcome)
        evidence.pop(required_field)
        result = classify(table, _carrier(), evidence)
        assert result.bucket == UNKNOWN, (bucket_id, result)
        assert result.attempted_bucket == bucket_id, (bucket_id, result)
        assert result.missing_evidence == (required_field,), (bucket_id, result)


def test_missing_required_evidence_does_not_fall_through_to_a_neighbour():
    """D2.9's "Wrong" column + G2.5 — the attempt must NOT slide into the
    next bucket.  MUTATION (continue the loop instead of returning): the
    result would be 'B' ⇒ red."""
    evidence = _evidence(outcome="eligible")
    evidence.pop("eligibility_fact")
    result = classify(_filled_table(), _carrier(), evidence)
    assert result.bucket == UNKNOWN
    assert result.bucket != "B"
    assert result.missing_evidence == ("eligibility_fact",)


def test_missing_predicate_input_refuses_and_names_it():
    """MUTATION (skip the unreadable row instead of refusing): the harness
    would slide to another bucket ⇒ red."""
    evidence = _evidence()
    evidence.pop("outcome")
    result = classify(_filled_table(), _carrier(), evidence)
    assert result.bucket == UNKNOWN
    assert result.missing_evidence == ("outcome",)
    assert result.attempted_bucket == "A"


def test_no_default_bucket_when_no_predicate_holds():
    """D2.11 — a default bucket IS a guess.  MUTATION (default to 'A'):
    the result would be 'A' ⇒ red."""
    result = classify(_filled_table(), _carrier(), _evidence(outcome="never-seen"))
    assert result.bucket == UNKNOWN
    assert result.attempted_bucket is None
    assert result.missing_evidence == ()


def test_empty_predicate_means_no_classification_not_always_true():
    """D2.9 / G2.9 — an empty predicate means NO CLASSIFICATION, never
    "always true".  MUTATION (treat an empty predicate as satisfied): the
    result would be 'A' ⇒ red."""
    for predicate in ({}, "", None, PLACEHOLDER):
        table = {
            "A": {
                "predicate": predicate,
                "required_evidence": ["eligibility_fact"],
                "definition": "FIXTURE",
                "status": "FIXTURE",
            },
        }
        result = classify(table, _carrier(), _evidence())
        assert result.bucket == UNKNOWN, (predicate, result)
        assert result.missing_evidence == (), (predicate, result)


def test_a_row_whose_required_evidence_is_unfilled_cannot_classify():
    """Fail-closed: an unfilled requirement list is not "no requirement".
    MUTATION (accept a placeholder requirement list): the result would be
    'A' ⇒ red."""
    for required in (PLACEHOLDER, [], ["⟨TO FILL⟩"], "eligibility_fact"):
        table = {
            "A": {
                "predicate": {"outcome": "eligible"},
                "required_evidence": required,
                "definition": "FIXTURE",
                "status": "FIXTURE",
            },
        }
        result = classify(table, _carrier(), _evidence())
        assert result.bucket == UNKNOWN, (required, result)


# --------------------------------------------------------------------------
# G2.5 / R2.4 / P4 G4.7 — D-BY-PROOF vs D-UNKNOWN.
# --------------------------------------------------------------------------


def test_carrier_with_no_usage_table_classifies_as_d_by_proof():
    """P4 D4.7: no usage table / no feedback hook / no per-item access log
    ⇒ the USED stage is not computable IN PRINCIPLE ⇒ D=0-BY-PROOF is a
    STRUCTURAL LIMIT.  MUTATION (label it D-UNKNOWN): the label differs
    ⇒ red."""
    result = classify(
        _filled_table(),
        _carrier(carrier_id="no-usage-table", used_stage_computable_in_principle=False),
        _evidence(outcome="used"),
    )
    assert result.bucket == "D"
    assert result.label == D_BY_PROOF


def test_d_by_proof_and_d_unknown_are_distinguishable():
    """G2.5's "the two are distinguishable".  MUTATION (return one label
    for both): the two labels would be equal ⇒ red."""
    by_proof = classify(
        _filled_table(),
        _carrier(carrier_id="no-usage-table", used_stage_computable_in_principle=False),
        _evidence(outcome="used"),
    )
    unknown = classify(
        _filled_table(),
        _carrier(carrier_id="skills", used_stage_computable_in_principle=True),
        _evidence(outcome="used"),
    )
    assert by_proof.bucket == unknown.bucket == "D"
    assert by_proof.label == D_BY_PROOF
    assert unknown.label == D_UNKNOWN
    assert by_proof.label != unknown.label


def test_d_by_proof_is_a_proof_not_a_measurement_of_the_receipt():
    """R2.4 — parking a structurally-unmeasurable carrier in UNKNOWN
    under-reports the structural limit, so the D-BY-PROOF verdict does NOT
    consume the receipt (it infers nothing from the receipt's absence).
    LABELLED DEVIATION from G2.4's literal "every carrier" wording; the
    tiebreak is R2.4 + G2.5 + P4 G4.7, which all REQUIRE D-BY-PROOF to be
    reachable.  MUTATION (apply the receipt gate before the structural
    verdict): the result would be UNKNOWN ⇒ red."""
    result = classify(
        _filled_table(),
        _carrier(carrier_id="no-usage-table", used_stage_computable_in_principle=False),
        _no_receipt_evidence(outcome="used"),
    )
    assert result.bucket == "D"
    assert result.label == D_BY_PROOF


def test_d_unknown_is_the_not_yet_computed_usable_used_stage():
    """D2.10's operative clause — computable in principle, NOT YET
    COMPUTED ⇒ D-UNKNOWN.  MUTATION (return a plain D): the label differs
    ⇒ red."""
    result = classify(
        _filled_table(),
        _carrier(carrier_id="skills", usage_measurement_state="not-yet-computed"),
        _evidence(outcome="used"),
    )
    assert result.bucket == "D"
    assert result.label == D_UNKNOWN


def test_a_computed_used_stage_concludes_a_plain_d():
    """MUTATION (always label D-UNKNOWN): the label would differ ⇒ red."""
    result = classify(
        _filled_table(),
        _carrier(carrier_id="skills", usage_measurement_state="computed"),
        _evidence(outcome="used"),
    )
    assert result.bucket == "D"
    assert result.label is None


def test_missing_carrier_property_refuses_and_names_it():
    """Fail-closed: the carrier properties are DATA the harness consumes;
    a missing property is a missing evidence field.  MUTATION (default the
    property): the result would be a bucket letter ⇒ red."""
    carrier = _carrier()
    carrier.pop(CARRIER_USED_COMPUTABLE_FIELD)
    result = classify(_filled_table(), carrier, _evidence(outcome="used"))
    assert result.bucket == UNKNOWN
    assert result.missing_evidence == (CARRIER_USED_COMPUTABLE_FIELD,)


def test_missing_usage_state_refuses_and_names_it():
    """MUTATION (default the usage state): the result would be a bucket
    letter ⇒ red."""
    carrier = _carrier()
    carrier.pop(CARRIER_USAGE_STATE_FIELD)
    result = classify(_filled_table(), carrier, _evidence(outcome="used"))
    assert result.bucket == UNKNOWN
    assert result.missing_evidence == (CARRIER_USAGE_STATE_FIELD,)


def test_carrier_properties_are_only_consulted_for_bucket_d():
    """MUTATION (require the carrier properties for every bucket): the
    'A' classification would become UNKNOWN ⇒ red."""
    carrier = {"carrier_id": "fixture-carrier"}
    result = classify(_filled_table(), carrier, _evidence())
    assert result.bucket == "A"


# --------------------------------------------------------------------------
# Shape / vocabulary guards.
# --------------------------------------------------------------------------


def test_result_shape_is_stable():
    """MUTATION (add or rename a result field): the key set differs ⇒
    red."""
    result = classify(_filled_table(), _carrier(), _evidence())
    assert set(result.to_dict().keys()) == {
        "bucket",
        "label",
        "carrier",
        "attempted_bucket",
        "missing_evidence",
    }
    assert isinstance(result, ClassificationResult)


def test_carrier_id_is_carried_into_the_result():
    """MUTATION (drop the carrier id from the result): the value would be
    None ⇒ red."""
    result = classify(_filled_table(), _carrier(carrier_id="skills"), _evidence())
    assert result.carrier == "skills"


def _code_string_literals(source: str) -> list[str]:
    """The module's string literals EXCLUDING its docstrings.

    A docstring may CITE the plan's attribution (that is prose); a string
    literal in the code is something the harness could EMIT.  Only the
    latter may carry a P4 reason lexeme.
    """
    tree = ast.parse(source)
    docstring_nodes = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            docstring_nodes.add(id(first.value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstring_nodes
    ]


def test_no_p4_reason_token_is_emitted():
    """The plan's §7 attributes a ``refused_by_reason`` column to P2, but
    that column is the CAPTURE ADMISSION signal's (D2.5 / T2.3) and P4 owns
    the reason vocabulary: this module emits NO reason token — a refusal
    NAMES THE MISSING EVIDENCE FIELD.  MUTATION (add a refused_by_reason
    string literal to the code): the assertion fails ⇒ red."""
    literals = _code_string_literals(inspect.getsource(classifier_module))
    assert not any("refused_by_reason" in literal for literal in literals), literals
    result = classify(_filled_table(), _carrier(), _no_receipt_evidence())
    assert not hasattr(result, "refused_by_reason")
    assert "refused_by_reason" not in result.to_dict()
    assert result.missing_evidence == (RECEIPT_FIELD,)


def test_shipped_table_is_the_one_the_harness_reads():
    """The shipped table classifies NOTHING (G2.9) — asserted through the
    real table, not a paraphrase.  MUTATION (make an unfilled predicate
    usable): the result would be a bucket letter ⇒ red."""
    result = classify(CLASSIFIER_TABLE, _carrier(), _evidence())
    assert result.bucket == UNKNOWN
    assert result.missing_evidence == ()


def test_a_raising_predicate_is_refused_not_guessed():
    """MUTATION (treat a raising predicate as satisfied): the result would
    be 'A' ⇒ red."""
    def _boom(_evidence):
        raise RuntimeError("predicate exploded")

    table = {
        "A": {
            "predicate": _boom,
            "required_evidence": ["eligibility_fact"],
            "definition": "FIXTURE",
            "status": "FIXTURE",
        },
    }
    result = classify(table, _carrier(), _evidence())
    assert result.bucket == UNKNOWN
    assert result.attempted_bucket == "A"


def test_boolean_predicate_values_are_type_strict():
    """A predicate expecting True must not be satisfied by 1.  MUTATION
    (drop the bool guard): the result would be 'A' ⇒ red."""
    table = {
        "A": {
            "predicate": {"flag": True},
            "required_evidence": ["eligibility_fact"],
            "definition": "FIXTURE",
            "status": "FIXTURE",
        },
    }
    result = classify(table, _carrier(), _evidence(flag=1))
    assert result.bucket == UNKNOWN
    assert result.attempted_bucket is None
    positive = classify(table, _carrier(), _evidence(flag=True))
    assert positive.bucket == "A"
