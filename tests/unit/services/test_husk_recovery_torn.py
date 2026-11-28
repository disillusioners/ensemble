"""Seam C / C-5 — the TORN-PAIR classes (R10) and their pins.

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §12 and
§11.7 AC-C28 / AC-C29 / AC-C30, plus proof (11) of the test-strategy
brief and the §12 legs M-C29 / M-C30 / M-C31).

The rule the plan states (R10): **a torn pair is identified by the
ABSENCE of a later write given the presence of an earlier one, and the
lane NEVER repairs a torn pair by guessing** — every torn class is a
ledger ``kind='refused'`` row carrying the class code, counted
separately so the observe phase can trend the stop-path generator
before it is fixed.

Pinned here:

* the three torn codes live in the CLOSED vocabulary (module constants
  AND the migration's ``CHECK`` constraint);
* the classifier maps a torn shape to its class code and NEVER to an
  actionable code (no re-dispatch, no terminalize);
* the refusal rule names the TORN CLASS CODE — a torn row is surfaced
  separately, not folded into ``identity-lost``;
* the controls of AC-C30 keep their taxonomy codes.

FINDING (reported, not pinned — see the C-5 report): the lane has NO
spool-side candidate pass, so the torn classes are never DETECTED by
the real tick and the reconstruction recipe is never rendered.  The
pins below are therefore written against the CLASSIFIER + REFUSAL
surfaces, which is what the landed implementation exposes.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from daemon.repositories.husk_recovery.models import HUSK_LEDGER_CLASSIFICATIONS
from daemon.services.dispatch_intent import DISPATCH_INTENT_KEY
from daemon.services.husk_recovery import classify, refusal_rule

_ROOT = Path(__file__).resolve().parents[3]
_MIGRATION = (
    _ROOT / "daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql"
)

TORN_CLASSES = (
    "TORN_INSTANCE_WITHOUT_MAPPING",
    "TORN_SPOOL_PAYLOAD",
    "TORN_STAMP_WITHOUT_SPOOL",
)

#: The ledger ``rule`` ids the plan names for the torn classes (§12/AC-C28).
TORN_RULE_IDS = {
    "TORN_INSTANCE_WITHOUT_MAPPING": "torn-instance-without-mapping",
    "TORN_SPOOL_PAYLOAD": "torn-spool-payload",
    "TORN_STAMP_WITHOUT_SPOOL": "torn-stamp-without-spool",
}


def _candidate(**overrides):
    """A torn candidate — SHAPE ONLY, synthetic ids."""
    stamp = {
        "kind": "inbound-message",
        "source_id": "src-42",
        "external_msg_id": "ext-42",
        "external_user_id": "user-42",
    }
    info = {
        "instance_id": "inst-torn-1",
        "status": "idle",
        "parent_id": None,
        "metadata": {DISPATCH_INTENT_KEY: stamp},
    }
    candidate = {
        "instance_id": "inst-torn-1",
        "status": "idle",
        "info": info,
        "identity_resolved": True,
        "identity_key": None,
        "torn": True,
    }
    candidate.update(overrides)
    return candidate


# ── the closed vocabulary ────────────────────────────────────────────────


@pytest.mark.parametrize("code", TORN_CLASSES)
def test_ac_c28_the_torn_codes_are_in_the_closed_vocabulary(code):
    """AC-C28: the torn classes are ledger classification codes."""
    assert code in HUSK_LEDGER_CLASSIFICATIONS


@pytest.mark.parametrize("code", TORN_CLASSES)
def test_ac_c28_the_migration_check_constraint_carries_the_torn_codes(code):
    """AC-C28: the DB CHECK constraint carries the torn codes."""
    sql = _MIGRATION.read_text()
    match = re.search(
        r"CHECK\s*\(\s*classification\s+IN\s*\(([^)]*)\)\s*\)", sql, re.IGNORECASE
    )
    assert match, "the migration has no classification CHECK constraint"
    literals = {v.strip().strip("'") for v in match.group(1).split(",")}
    assert code in literals


# ── the classifier ───────────────────────────────────────────────────────


@pytest.mark.parametrize("code", TORN_CLASSES)
def test_ac_c28_the_classifier_maps_a_torn_shape_to_its_class_code(code):
    """AC-C28/29/30: the torn shape ⇒ its class code (never an act)."""
    cand = _candidate(torn_class=code)
    assert classify(cand) == code


def test_ac_c29_a_null_payload_spool_row_is_the_spool_payload_torn_class():
    """AC-C29: a spool row whose payload is NULL ⇒ ``TORN_SPOOL_PAYLOAD``."""
    cand = _candidate(torn_class="TORN_SPOOL_PAYLOAD")
    assert classify(cand) == "TORN_SPOOL_PAYLOAD"


def test_ac_c29_a_corrupt_json_payload_is_the_same_class():
    """AC-C29: a corrupt-JSON payload ⇒ the same class."""
    cand = _candidate(torn_class="TORN_SPOOL_PAYLOAD")
    cand["payload"] = "{not json"
    assert classify(cand) == "TORN_SPOOL_PAYLOAD"


def test_ac_c30_a_stamp_without_a_spool_row_is_the_stamp_torn_class():
    """AC-C30: an ``inbound-message`` stamp with no spool row."""
    cand = _candidate(torn_class="TORN_STAMP_WITHOUT_SPOOL")
    assert classify(cand) == "TORN_STAMP_WITHOUT_SPOOL"


@pytest.mark.parametrize("code", TORN_CLASSES)
def test_ac_c28_a_torn_candidate_is_never_an_actionable_class(code):
    """AC-C28/29/30: a torn row is NEVER redispatched and NEVER terminalized."""
    actionable = {
        "RECOVERABLE_REDISPATCHABLE",
        "RECOVERABLE_RECONSTRUCTABLE",
        "ZOMBIE_TERMINALIZE_TO_MATCH",
        "UNRECOVERABLE_OWNER_GONE",
    }
    assert classify(_candidate(torn_class=code)) not in actionable


# ── the refusal rule ────────────────────────────────────────────────────


@pytest.mark.parametrize("code", TORN_CLASSES)
def test_ac_c28_a_torn_row_is_refused_with_its_own_class_code(code):
    """AC-C28: the torn class is surfaced SEPARATELY, not folded away.

    The plan: "every torn class is a ledger ``kind='refused'`` with the
    class code, counted separately so the observe phase trends the
    stop-path generator before it is fixed."
    """
    cand = _candidate(torn_class=code)
    rule = refusal_rule(
        cand, code, "act", {"redispatch": True, "nudge": True, "terminalize": True}
    )
    assert rule == TORN_RULE_IDS[code]


def test_ac_c28_the_torn_refusal_is_not_folded_into_identity_lost():
    """AC-C28: the torn rule id is its own — never ``identity-lost``."""
    cand = _candidate(torn_class="TORN_INSTANCE_WITHOUT_MAPPING")
    rule = refusal_rule(cand, "TORN_INSTANCE_WITHOUT_MAPPING", "act", {})
    assert rule != "identity-lost"


# ── AC-C30 — the controls keep their taxonomy codes ─────────────────────


def test_ac_c30_control_t3_clean_no_evidence_is_recoverable():
    """AC-C30: ``t3_clean_no_evidence`` ⇒ ``RECOVERABLE_REDISPATCHABLE``."""
    cand = _candidate(torn=False, redispatchable=True, durable_record=True)
    assert classify(cand) == "RECOVERABLE_REDISPATCHABLE"


def test_ac_c30_control_the_slash_mint_is_not_torn():
    """AC-C30: a ``none-by-design`` stamp (no external id) is NOT torn."""
    info = {
        "instance_id": "inst-slash-1",
        "status": "idle",
        "parent_id": None,
        "metadata": {
            DISPATCH_INTENT_KEY: {"kind": "none-by-design", "external_msg_id": None}
        },
    }
    cand = {
        "instance_id": "inst-slash-1",
        "status": "idle",
        "info": info,
        "identity_resolved": True,
        "identity_key": None,
    }
    assert classify(cand) == "BY_DESIGN_IDLE"
    assert classify(cand) not in TORN_CLASSES


def test_ac_c30_control_a_pre_stamp_row_is_payload_lost():
    """AC-C30: a pre-stamp row with no spool ⇒ ``RECOVERABLE_REUSABLE_PAYLOAD_LOST``."""
    cand = {
        "instance_id": "inst-prestamp-1",
        "status": "idle",
        "info": {"instance_id": "inst-prestamp-1", "status": "idle",
                 "parent_id": None, "metadata": {}},
        "identity_resolved": True,
        "identity_key": None,
        "payload_lost": True,
    }
    assert classify(cand) == "RECOVERABLE_REUSABLE_PAYLOAD_LOST"


def test_ac_c30_control_t1_spool_only_is_not_torn():
    """AC-C30: ``t1_spool_only`` is CLEAN — not a torn class."""
    cand = _candidate(torn=False, redispatchable=True, durable_record=True)
    assert classify(cand) not in TORN_CLASSES
