"""The heuristic-fallback CONTRACT pin (commission pok-store-tooling,
FIX 2).

``daemon.tools.pok.build_heuristic_fallback_verdict`` is the ONE-SIDED
fallback used when the LLM judge is UNAVAILABLE: it FAILS OPEN on an
admissible write (the write is admitted, nothing raises) and the marker
payload names the DECISION PATH it took. These legs pin the OBSERVED
behaviour so a later change to the fallback is a visible, deliberate
diff:

* an ADMISSIBLE write under an unavailable judge → ACCEPT, no raise,
  and the explanation carries the marker + the unavailable reason +
  the FAMILY TAKEN FROM THE WRITE + the route + ``route_fired=false`` +
  ``store=pok``; the confidence is NULL and the advisory flag follows
  the enforcement posture;
* a ``board_or_kv`` family (durability) → the bypass DECISION is
  ``route``, naming the board/KV route and the release machinery as the
  snapshot home, with the derived allow-list NOT carrying it;
* a family the route table does not map → ``refuse`` in ENFORCE (never
  an accidental admission), ``admit`` in SHADOW (advisory only);
* the defensive re-verification still refuses a structurally broken
  write (never admits a write the mechanical fences would refuse).

PURE unit pins: no engine, no store, no network, no LLM.
"""

from __future__ import annotations

import pytest

from daemon.services.pok_service import POKError
from daemon.tools.pok import (
    POK_BYPASS_ADMISSIBLE_FAMILIES,
    POK_GATE_HEURISTIC_FALLBACK_MARKER,
    POK_GATE_UNAVAILABLE_REASONS,
    build_heuristic_fallback_verdict,
    bypass_decision,
)


class TestFallbackAdmitsAnAdmissibleWrite:
    def test_reason_family_is_admitted_with_the_marker_payload(self) -> None:
        verdict = build_heuristic_fallback_verdict(
            slug="reason-01-invariant",
            body="the refusal names the cure, not just the bound",
            reason="the invariant the fact protects",
            unavailable_reason="timeout",
            enforcement_on=True,
        )
        # FAILS OPEN: an ACCEPT, no raise.
        assert verdict.verdict == "ACCEPT"
        assert verdict.family == "reason"
        assert verdict.confidence is None
        assert verdict.model_alias == "heuristic"
        assert verdict.rule_applied == "heuristic-fallback"
        assert verdict.unavailable_reason == "timeout"
        assert verdict.advisory is False
        explanation = verdict.explanation
        assert f"[{POK_GATE_HEURISTIC_FALLBACK_MARKER}]" in explanation
        assert "unavailable_reason=timeout" in explanation
        assert "family=reason" in explanation
        assert "route=pok" in explanation
        assert "route_fired=false" in explanation
        assert "store=pok" in explanation
        assert "confidence is NULL by design" in explanation

    def test_shadow_posture_is_advisory(self) -> None:
        verdict = build_heuristic_fallback_verdict(
            slug="reason-01-invariant",
            body="the refusal names the cure, not just the bound",
            reason="the invariant the fact protects",
            unavailable_reason="llm_error",
            enforcement_on=False,
        )
        assert verdict.verdict == "ACCEPT"
        assert verdict.advisory is True
        assert verdict.unavailable_reason == "llm_error"

    @pytest.mark.parametrize("reason_token", POK_GATE_UNAVAILABLE_REASONS)
    def test_every_d2_reason_token_is_accepted(self, reason_token: str) -> None:
        verdict = build_heuristic_fallback_verdict(
            slug="reason-01-invariant",
            body="the refusal names the cure, not just the bound",
            reason="the invariant the fact protects",
            unavailable_reason=reason_token,
            enforcement_on=True,
        )
        assert verdict.unavailable_reason == reason_token


class TestBypassDecisionOnABoardOrKvFamily:
    def test_durability_routes_to_the_board_or_kv(self) -> None:
        decision = bypass_decision("durability", enforcement_on=True)
        assert decision["decision"] == "route"
        assert decision["route"] == "board_or_kv"
        # FIX 2 route cure: the episode destination names BOTH homes.
        assert "release machinery" in decision["destination"]
        assert "releases/state.json" in decision["destination"]
        assert "board" in decision["destination"]
        assert "shared KV" in decision["destination"]
        assert "board" in decision["categories"]
        assert "shared_meta_kv" in decision["categories"]
        # the derived allow-list never carries a routed family
        assert "durability" not in POK_BYPASS_ADMISSIBLE_FAMILIES

    def test_durability_fallback_refuses_with_the_route(self) -> None:
        with pytest.raises(POKError) as ei:
            build_heuristic_fallback_verdict(
                slug="durability-01-episode",
                body="the release ran at 14:02",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        err = ei.value
        # The fallback NEVER writes a routed fact into POK: the route fires.
        assert err.code == "pok_gate_bypass_route"
        assert err.details["family"] == "durability"
        assert err.details["route"] == "board_or_kv"
        assert "release machinery" in err.details["destination"]
        assert err.details["unavailable_reason"] == "timeout"
        assert err.details["gate_id"]

    def test_durability_in_shadow_is_admitted(self) -> None:
        decision = bypass_decision("durability", enforcement_on=False)
        assert decision["decision"] == "admit"


class TestBypassDecisionUnmappedFamily:
    def test_unmapped_family_refuses_in_enforce(self) -> None:
        decision = bypass_decision("no-such-family", enforcement_on=True)
        assert decision["decision"] == "refuse"
        assert decision["code"] == "pok_gate_bypass_family_unmapped"

    def test_unmapped_family_admits_in_shadow(self) -> None:
        decision = bypass_decision("no-such-family", enforcement_on=False)
        assert decision["decision"] == "admit"

    def test_no_family_refuses_in_enforce(self) -> None:
        decision = bypass_decision(None, enforcement_on=True)
        assert decision["decision"] == "refuse"
        assert decision["code"] == "pok_gate_bypass_no_family"


class TestFallbackNeverAdmitsABrokenWrite:
    def test_a_fenced_body_is_refused(self) -> None:
        with pytest.raises(POKError) as ei:
            build_heuristic_fallback_verdict(
                slug="reason-01-invariant",
                body="line one\nline two",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert ei.value.code == "pok_body_structural_token"

    def test_a_missing_reason_is_refused(self) -> None:
        with pytest.raises(POKError) as ei:
            build_heuristic_fallback_verdict(
                slug="reason-01-invariant",
                body="the refusal names the cure",
                reason="   ",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert ei.value.code == "pok_reason_required"

    def test_an_invalid_slug_is_refused(self) -> None:
        with pytest.raises(POKError) as ei:
            build_heuristic_fallback_verdict(
                slug="Not A Slug",
                body="the refusal names the cure",
                reason="the invariant",
                unavailable_reason="timeout",
                enforcement_on=True,
            )
        assert ei.value.code == "pok_slug_invalid"

    def test_an_unknown_unavailable_reason_is_refused(self) -> None:
        with pytest.raises(POKError) as ei:
            build_heuristic_fallback_verdict(
                slug="reason-01-invariant",
                body="the refusal names the cure",
                reason="the invariant",
                unavailable_reason="making-it-up",
                enforcement_on=True,
            )
        assert ei.value.code == "pok_gate_unavailable_reason_invalid"
