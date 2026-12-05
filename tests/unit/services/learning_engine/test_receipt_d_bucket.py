"""G4.7 — the D-bucket test: drive the EXISTING classifier with P4's data.

Written BEFORE ``daemon/services/learning_engine/carriers.py`` exists
(the phase contract's RED-first rule); the RED run and the GREEN re-run
both go in the report.

What the gate pins (each assertion can fail):

* the classifier module is NOT modified — the shipped bucket table stays
  inert (five ``⟨TO FILL⟩`` rows ⇒ it classifies NOTHING);
* the harness is driven with a FILLED COPY of the table (the harness
  reads whatever rows a table carries) and the carrier properties THIS
  phase ships (``carriers.CARRIER_PROPERTIES``);
* SKILLS is the only carrier whose D verdict concludes (bucket ``D``) —
  and since the shipped usage-measurement state is ``not-yet-computed``,
  its D2.10 label is ``D-UNKNOWN``;
* every carrier with no usage table classifies ``D-BY-PROOF`` — never
  ``D-UNKNOWN``, never a guessed number — WITH OR WITHOUT a receipt
  (the structural proof consumes no receipt);
* the receipt side still holds: skills with no receipt ⇒ ``UNKNOWN``
  naming ``receipt`` — never ``D-UNKNOWN``.
"""

from __future__ import annotations

from typing import Any

import pytest

from daemon.services.learning_engine import carriers, classifier, classifier_table

#: The predicate's field: the evidence names the injection stage. The
#: D row is attempted when the evidence says the block was injected.
STAGE_FIELD = "stage"
STAGE_INJECTED = "injected"

#: A receipt-shaped evidence value (non-empty ⇒ present).
RECEIPT = {"injected_block_id": "cm-123", "instance_id": "inst-1"}


def _filled_table() -> dict[str, dict[str, Any]]:
    """A FILLED COPY of the shipped table — the shipped table itself is
    never mutated (asserted below)."""
    table = {bucket: dict(row) for bucket, row in classifier_table.CLASSIFIER_TABLE.items()}
    table["D"] = {
        "predicate": {STAGE_FIELD: STAGE_INJECTED},
        "required_evidence": [STAGE_FIELD],
        "definition": "bucket D — the USED stage (filled by P4's G4.7 harness)",
        "status": "filled for G4.7 — the shipped table stays inert",
    }
    return table


def _props_by_id() -> dict[str, dict[str, Any]]:
    return {row["carrier_id"]: dict(row) for row in carriers.CARRIER_PROPERTIES}


def _classify(carrier_props: dict[str, Any], *, with_receipt: bool, **carrier_overrides):
    evidence: dict[str, Any] = {STAGE_FIELD: STAGE_INJECTED}
    if with_receipt:
        evidence["receipt"] = RECEIPT
    props = dict(carrier_props)
    props.update(carrier_overrides)
    return classifier.classify(_filled_table(), props, evidence)


def test_shipped_table_stays_inert_and_unmutated() -> None:
    """The shipped table classifies NOTHING and was not touched."""
    props = _props_by_id()["skills"]
    result = classifier.classify(classifier_table.CLASSIFIER_TABLE, props, {STAGE_FIELD: STAGE_INJECTED, "receipt": RECEIPT})
    assert result.bucket == classifier.UNKNOWN
    assert not result.is_classified
    assert classifier_table.CLASSIFIER_TABLE["D"]["predicate"] == classifier_table.PLACEHOLDER


def test_skills_is_the_only_d_concluded_carrier() -> None:
    props = _props_by_id()["skills"]
    result = _classify(props, with_receipt=True)
    assert result.bucket == classifier.D_BUCKET
    assert result.is_classified
    # shipped state is not-yet-computed ⇒ D2.10's D-UNKNOWN label
    assert props["usage_measurement_state"] == classifier.USAGE_STATE_NOT_YET_COMPUTED
    assert result.label == classifier.D_UNKNOWN


def test_skills_with_computed_state_closes_without_a_label() -> None:
    props = _props_by_id()["skills"]
    result = _classify(props, with_receipt=True, usage_measurement_state=classifier.USAGE_STATE_COMPUTED)
    assert result.bucket == classifier.D_BUCKET
    assert result.label is None


def test_every_no_usage_table_carrier_is_d_by_proof() -> None:
    props_by_id = _props_by_id()
    no_table = {
        cid: props
        for cid, props in props_by_id.items()
        if not props["used_stage_computable_in_principle"]
    }
    assert len(no_table) == 14  # every carrier except skills
    for cid, props in no_table.items():
        result = _classify(props, with_receipt=True)
        assert result.bucket == classifier.D_BUCKET, cid
        assert result.label == classifier.D_BY_PROOF, cid
        assert result.label != classifier.D_UNKNOWN, cid
        assert result.missing_evidence == (), cid


def test_d_by_proof_consumes_no_receipt() -> None:
    """The structural proof is reachable WITHOUT a receipt too."""
    for cid in ("pok", "blueprint", "task_context"):
        props = _props_by_id()[cid]
        assert props["used_stage_computable_in_principle"] is False
        result = _classify(props, with_receipt=False)
        assert result.bucket == classifier.D_BUCKET, cid
        assert result.label == classifier.D_BY_PROOF, cid


def test_no_receipt_keeps_skills_at_unknown_naming_the_field() -> None:
    props = _props_by_id()["skills"]
    result = _classify(props, with_receipt=False)
    assert result.bucket == classifier.UNKNOWN
    assert not result.is_classified
    assert result.missing_evidence == (classifier.RECEIPT_FIELD,)
    assert result.label != classifier.D_UNKNOWN
    assert result.label != classifier.D_BY_PROOF


def test_missing_predicate_field_is_a_refusal_not_a_guess() -> None:
    """Evidence without the stage field ⇒ UNKNOWN naming it."""
    props = _props_by_id()["skills"]
    result = classifier.classify(_filled_table(), props, {"receipt": RECEIPT})
    assert result.bucket == classifier.UNKNOWN
    assert result.attempted_bucket == classifier.D_BUCKET
    assert result.missing_evidence == (STAGE_FIELD,)
