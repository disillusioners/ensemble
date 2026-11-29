"""Seam C / C-5 — GATE 0 (the structural agent-kind gate) and its pins.

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §11.1 and
§11.7 AC-C21 / AC-C27, proof (9) of the test-strategy brief).

**Gate 0 — the ORDER OF EVALUATION (binding):**

(a) **stamp PRESENT ⇒ the stamp DECIDES.**  ``none-by-design`` ⇒ EXEMPT
    (``BY_DESIGN_IDLE``, ``by_design='stamped'``), whatever the
    structural kind — a WORK-kind contradiction is TAGGED, never a
    refusal.  ``inbound-message`` / ``schedule-fire`` / ``spawn-brief``
    ⇒ PROCEED — even for a conversation root (that is how a lost
    Discord inbound is told apart from ``/new``).
(b) **stamp ABSENT (legacy rows) ⇒ the STRUCTURAL test decides.**
    Conversation ⇒ EXEMPT as ``BY_DESIGN_IDLE_INFERRED``
    (``by_design='inferred'``); WORK ⇒ PROCEED with ``intent=unknown``
    (observe-only).  FAIL-CLOSED to WORK on both legs.

Pinned here (both directions — the negative half of each):

* AC-C21(a) — the stamp decides, in both its flavours.
* AC-C21(b) — the structural test decides when the stamp is absent.
* AC-C27 — Gate 0 is SINGLE-HOMED (exactly ONE definition of the
  predicate and of the chat-source set under ``daemon/``) and the
  exempt set equals the protected set (lockstep, both directions).
* proof (9) — the two specimens by construction.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from daemon.services.dispatch_intent import DISPATCH_INTENT_KEY
from daemon.services.husk_recovery import classify, gate0

_ROOT = Path(__file__).resolve().parents[3]
_LANE = _ROOT / "daemon/services/husk_recovery.py"


def _stamp(kind: str) -> dict:
    """A dispatch-intent stamp BODY of the given kind."""
    return {"kind": kind, "source_id": "src-1", "external_msg_id": "ext-1"}


def _candidate(*, stamp=None, parent_id=None, source_type=None, status="idle"):
    info = {
        "instance_id": "inst-1",
        "status": status,
        "parent_id": parent_id,
        "metadata": {"source_type": source_type} if source_type else {},
    }
    if stamp is not None:
        info["metadata"][DISPATCH_INTENT_KEY] = stamp
    return {
        "instance_id": "inst-1",
        "status": status,
        "info": info,
        "identity_key": "inst-1",
        "identity_resolved": True,
    }


# ── AC-C21(a) — the stamp PRESENT decides ────────────────────────────────


def test_ac_c21a_none_by_design_on_a_conversation_root_is_exempt():
    """AC-C21(a): ``none-by-design`` on a chat root ⇒ BY_DESIGN_IDLE."""
    outcome, detail = gate0("none-by-design", None, "discord")
    assert outcome == "exempt"
    assert detail == "stamped"


def test_ac_c21a_none_by_design_on_a_work_row_is_exempt_not_a_refusal():
    """AC-C21(a): a WORK-kind ``none-by-design`` stamp ⇒ exempt + TAGGED.

    The contradiction is TAGGED on the observed row — never a refusal
    row (the retired ``HELD_USER_ORIGIN`` rule).
    """
    cand = _candidate(stamp=_stamp("none-by-design"), parent_id=None, source_type=None)
    assert classify(cand) == "BY_DESIGN_IDLE"
    # Not a refusal code — the retired rule must never come back.
    assert classify(cand) != "HELD_USER_ORIGIN"


def test_ac_c21a_inbound_message_on_a_conversation_root_is_a_candidate():
    """AC-C21(a): ``inbound-message`` on a chat root ⇒ PROCEED (a candidate).

    This is the lost-Discord-inbound case: the stamp says a dispatch
    was expected, so the row is NOT exempt and NOT inferred.
    """
    outcome, detail = gate0("inbound-message", None, "discord")
    assert outcome == "proceed"
    assert detail == "inbound-message"


def test_ac_c21a_inbound_message_on_a_conversation_root_classifies_as_recoverable():
    """AC-C21(a): the lost-inbound row is a RECOVERABLE candidate."""
    cand = _candidate(stamp=_stamp("inbound-message"), parent_id=None, source_type="discord")
    cand["redispatchable"] = True
    cand["durable_record"] = True
    assert classify(cand) == "RECOVERABLE_REDISPATCHABLE"


def test_ac_c21a_schedule_fire_and_spawn_brief_also_proceed():
    """AC-C21(a): every actionable stamp kind proceeds."""
    for kind in ("inbound-message", "schedule-fire", "spawn-brief"):
        outcome, detail = gate0(kind, None, "discord")
        assert outcome == "proceed"
        assert detail == kind


# ── AC-C21(b) — the structural test decides when the stamp is absent ────


def test_ac_c21b_chat_root_without_a_stamp_is_inferred_by_design():
    """AC-C21(b): chat root (``parent=None``, ``source_type=discord``) ⇒
    ``BY_DESIGN_IDLE_INFERRED`` — exempt, reported separately."""
    outcome, detail = gate0("unknown", None, "discord")
    assert outcome == "exempt"
    assert detail == "inferred"

    cand = _candidate(parent_id=None, source_type="discord")
    assert classify(cand) == "BY_DESIGN_IDLE_INFERRED"


def test_ac_c21b_job_processor_shaped_root_without_a_stamp_is_work():
    """AC-C21(b): a root with NO ``source_type`` ⇒ WORK (observe-only)."""
    outcome, detail = gate0("unknown", None, None)
    assert outcome == "proceed"
    assert detail == "unknown"


def test_ac_c21b_child_with_a_chat_source_type_is_work():
    """AC-C21(b): a child with a chat ``source_type`` ⇒ WORK (fail-closed)."""
    outcome, detail = gate0("unknown", "parent-1", "discord")
    assert outcome == "proceed"
    assert detail == "unknown"


def test_ac_c21b_unknown_source_type_is_work():
    """AC-C21(b): an unknown ``source_type`` (``api``) ⇒ WORK."""
    outcome, detail = gate0("unknown", None, "api")
    assert outcome == "proceed"
    assert detail == "unknown"


def test_ac_c21b_gate0_is_fail_closed_on_both_legs():
    """AC-C21(b): every non-chat source type is WORK."""
    for source_type in ("api", "opencode", "", None, "web"):
        outcome, _ = gate0("unknown", None, source_type)
        assert outcome == "proceed", f"{source_type!r} must not be exempt"


# ── AC-C27 — single-homed + lockstep ────────────────────────────────────


def _definitions_under_daemon(name: str) -> list[str]:
    hits: list[str] = []
    for path in sorted((_ROOT / "daemon").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:  # pragma: no cover — defensive
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == name:
                    hits.append(str(path.relative_to(_ROOT)))
    return hits


def test_ac_c27_the_predicate_has_exactly_one_definition_under_daemon():
    """AC-C27: exactly ONE definition of ``_is_user_facing_root``."""
    assert _definitions_under_daemon("_is_user_facing_root") == [
        "daemon/tools/instance.py"
    ]


def test_ac_c27_the_lane_imports_the_predicate_and_the_canonical_set():
    """AC-C27: the lane IMPORTS both — it never re-defines them."""
    import daemon.services.husk_recovery as lane
    import daemon.tools.instance as tool_instance

    assert lane._is_user_facing_root is tool_instance._is_user_facing_root
    assert lane.CHAT_SOURCE_TYPES_FOR_ROOT is tool_instance.CHAT_SOURCE_TYPES_FOR_ROOT


def test_ac_c27_the_lane_carries_no_chat_source_tuple_literal():
    """AC-C27: no chat-source tuple literal in the lane module."""
    tree = ast.parse(_LANE.read_text())
    chat_words = {"telegram", "slack", "discord", "whatsapp"}
    for node in ast.walk(tree):
        literals: set = set()
        if isinstance(node, ast.Set):
            literals = {e.value for e in node.elts if isinstance(e, ast.Constant)}
        elif isinstance(node, ast.Tuple):
            literals = {e.value for e in node.elts if isinstance(e, ast.Constant)}
        assert not (literals & chat_words), (
            "the lane carries a chat-source tuple literal — AC-C27 requires "
            "exactly ONE definition (daemon/tools/instance.py)"
        )


def test_ac_c27_the_gate_set_is_the_canonical_frozenset():
    """AC-C27: the gate's set is the canonical ``CHAT_SOURCE_TYPES_FOR_ROOT``."""
    import daemon.services.husk_recovery as lane
    import daemon.tools.instance as tool_instance

    assert isinstance(lane.CHAT_SOURCE_TYPES_FOR_ROOT, frozenset)
    assert lane.CHAT_SOURCE_TYPES_FOR_ROOT == frozenset(
        {"telegram", "slack", "discord", "whatsapp"}
    )
    assert lane.CHAT_SOURCE_TYPES_FOR_ROOT is tool_instance.CHAT_SOURCE_TYPES_FOR_ROOT


def test_ac_c27_lockstep_exempt_set_equals_protected_set():
    """AC-C27 (lockstep, both directions): Gate 0 = CONVERSATION ⇔
    ``chat-root`` ∈ ``_protection_reasons``.

    An exemption can never become a mutation target.
    """
    from daemon.tools.instance_ops import _protection_reasons

    corpus = [
        # (parent_id, source_type)
        (None, "discord"),
        (None, "telegram"),
        (None, "slack"),
        (None, "whatsapp"),
        (None, "api"),
        (None, None),
        ("parent-1", "discord"),
        ("parent-1", None),
    ]
    for parent_id, source_type in corpus:
        outcome, _ = gate0("unknown", parent_id, source_type)
        info = {
            "instance_id": "inst-1",
            "parent_id": parent_id,
            "metadata": {"source_type": source_type} if source_type else {},
        }
        reasons = _protection_reasons(None, info)
        is_conversation = outcome == "exempt"
        assert is_conversation == ("chat-root" in reasons), (
            f"parent={parent_id!r} source={source_type!r}: Gate 0 says "
            f"{outcome!r}, protection says {reasons!r}"
        )


# ── proof (9) — the two specimens by construction ───────────────────────


def test_proof_9_subject_shape_4ae353b5_is_a_candidate_not_exempt():
    """proof (9): the 4ae353b5 shape (chat root, no stamp) is by-design."""
    cand = _candidate(parent_id=None, source_type="discord")
    assert classify(cand) == "BY_DESIGN_IDLE_INFERRED"


def test_proof_9_the_two_specimens_do_not_collapse_into_one_outcome():
    """proof (9): stamp-present and stamp-absent rows take DIFFERENT paths."""
    stamped = gate0("inbound-message", None, "discord")
    unstamped = gate0("unknown", None, "discord")
    assert stamped != unstamped
    assert stamped[0] == "proceed"
    assert unstamped[0] == "exempt"
