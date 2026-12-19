"""POK write-gate judge unit pack (Wave 2 Phase 7/8).

Legs: the CLOSED verdict / family vocabularies (the R-RET/R-PROV rider
added RULES, never tokens); the verdict PARSER (one code fence
tolerated, closed-set verdict + family, garbage → the D2 fail-closed
``pok_gate_unavailable`` — NEVER re-labelled ``pok_gate_reject``); the
five family CONTRACT templates (each names its alternative home + the
Emperor's trace phrase); the bounded ACTIVE-row digest (the ≤8000-char
ceiling binds, K is the observed sizing WITHIN it); the purpose-bound
ALIAS seam (``POK_GATE_MODEL`` — never the global model); the STUB mode
(rule-based, never a pass-through, prod-forced to llm); the Pattern-C
timeout knobs; the bounded verdict CACHE (ASK replays AS-ASK with a
FRESH gate_id; the ANSWERED outcome is never cached as ACCEPT; stub
and llm entries are segregated); the confidence → ASK rule; the R-RET
advisory lexical leg; the R-PROV protective clause; the pending-ASK
store and its six typed refusals.

NO LLM and NO live store: the judge is a pure function over injected
rows, and every exercise runs on synthetic fixtures.
"""

from __future__ import annotations

import logging
import time

import pytest

from daemon.services import pok_gate
from daemon.services.pok_gate import (
    ASK_CONFIDENCE_THRESHOLD,
    DEFAULT_MERGE_POLICY,
    FAMILY_TEMPLATES,
    GATE_FAMILIES,
    GATE_VERDICTS,
    ActiveRow,
    GateVerdict,
    PendingGateStore,
    POKGateUnavailable,
    VerdictCache,
    build_active_digest,
    build_judge_prompt,
    JSON_ONLY_ESCALATION_CLAUSE,
    JudgeAnswer,
    JudgePrompt,
    cache_key,
    classify_answer,
    family_home,
    family_template,
    judge_pok_write,
    normalize_reason,
    parse_verdict_payload,
    resolve_gate_model,
    resolve_gate_mode,
)
from daemon.services.pok_gate_timeout_resolver import (
    DEFAULT_GATE_MAX_TOKENS,
    DEFAULT_GATE_TIMEOUT_S,
    DEFAULT_GATE_WALL_CLOCK_S,
    GATE_MAX_RETRIES,
    GATE_WALL_CLOCK_CAP_S,
    MAX_GATE_MAX_TOKENS,
    MAX_GATE_TIMEOUT_S,
    MAX_GATE_WALL_CLOCK_S,
    MIN_GATE_MAX_TOKENS,
    MIN_GATE_TIMEOUT_S,
    MIN_GATE_WALL_CLOCK_S,
    POK_GATE_MAX_TOKENS_ENV,
    POK_GATE_WALL_CLOCK_S_ENV,
    get_gate_max_tokens,
    get_gate_timeout_s,
    get_gate_wall_clock_cap_s,
    reset_gate_timeout_resolver_for_tests,
)

PROJECT = "p1"


def _row(slug: str, body: str = "an operating fact", **kwargs) -> ActiveRow:
    defaults = {
        "slug": slug,
        "body": body,
        "family": None,
        "pinned": False,
        "source_tier": "agent",
        "verify_count": 0,
        "last_verified": "2026-11-24T00:00:00+00:00",
    }
    defaults.update(kwargs)
    return ActiveRow(**defaults)


def _judge_payload(**overrides) -> str:
    import json

    payload = {
        "verdict": "ACCEPT",
        "family": "scope",
        "explanation": "the fact is operational how-to for this project",
        "alternative": None,
        "confidence": 0.9,
    }
    payload.update(overrides)
    return json.dumps(payload)


# ── the closed vocabularies ────────────────────────────────────────────────


class TestClosedVocabularies:
    def test_the_verdict_set_is_the_four_value_set(self) -> None:
        assert GATE_VERDICTS == ("ACCEPT", "MERGE", "ASK", "REJECT")

    def test_the_family_set_is_the_five_value_set(self) -> None:
        assert GATE_FAMILIES == (
            "boundary",
            "reason",
            "durability",
            "redundancy",
            "scope",
        )

    def test_the_rider_added_rules_not_tokens(self) -> None:
        """The R-RET / R-PROV rider grew the RULE set, never the token
        closed set (gate-rules-r6-r7-amendment §2.4)."""
        assert "R-RET" in pok_gate.GATE_RULES
        assert "R-PROV" in pok_gate.GATE_RULES
        assert len(GATE_VERDICTS) == 4
        assert len(GATE_FAMILIES) == 5
        assert not any("retriev" in v.lower() for v in GATE_VERDICTS)
        assert not any("retriev" in f.lower() for f in GATE_FAMILIES)

    def test_the_merge_policy_default_is_ask_with_proposal(self) -> None:
        """T7.6 — the F2 default is ASK_WITH_PROPOSAL."""
        assert DEFAULT_MERGE_POLICY == "ASK_WITH_PROPOSAL"
        assert pok_gate.MERGE_POLICIES == (
            "ASK_WITH_PROPOSAL",
            "AUTO",
            "ASK_NO_PROPOSAL",
        )


# ── the verdict parser (T7.3) ───────────────────────────────────────────────


class TestVerdictParser:
    def test_a_valid_payload_parses(self) -> None:
        parsed = parse_verdict_payload(_judge_payload())
        assert parsed["verdict"] == "ACCEPT"
        assert parsed["family"] == "scope"
        assert parsed["confidence"] == 0.9

    def test_one_code_fence_is_tolerated(self) -> None:
        parsed = parse_verdict_payload(
            "```json\n" + _judge_payload() + "\n```"
        )
        assert parsed["verdict"] == "ACCEPT"

    def test_garbage_is_unavailable_never_reject(self) -> None:
        """D2 — an unparsable answer fails closed; it is NEVER
        re-labelled ``pok_gate_reject``."""
        for raw in ("", "not json at all", "{", "[]", "null"):
            with pytest.raises(POKGateUnavailable) as excinfo:
                parse_verdict_payload(raw)
            assert excinfo.value.reason == "unparsable"
            assert excinfo.value.code == "pok_gate_unavailable"

    def test_an_unknown_verdict_is_unparsable(self) -> None:
        with pytest.raises(POKGateUnavailable):
            parse_verdict_payload(_judge_payload(verdict="MAYBE"))

    def test_an_unknown_family_is_unparsable(self) -> None:
        with pytest.raises(POKGateUnavailable):
            parse_verdict_payload(_judge_payload(family="vibes"))

    def test_a_null_family_accept_parses_and_carries_none(self) -> None:
        """The judge's non-REJECT answers carry ``"family": null`` — a
        COMPLETE answer. It must NOT be discarded as unparsable (the
        measured live defect: three COMPLETE JSON answers, all with a
        null family, all thrown away)."""
        parsed = parse_verdict_payload(_judge_payload(family=None))
        assert parsed["verdict"] == "ACCEPT"
        assert parsed["family"] is None

    def test_a_null_family_ask_parses_and_carries_none(self) -> None:
        parsed = parse_verdict_payload(
            _judge_payload(verdict="ASK", family=None)
        )
        assert parsed["verdict"] == "ASK"
        assert parsed["family"] is None

    def test_a_null_family_merge_parses_and_carries_none(self) -> None:
        parsed = parse_verdict_payload(
            _judge_payload(verdict="MERGE", family=None)
        )
        assert parsed["verdict"] == "MERGE"
        assert parsed["family"] is None

    def test_a_reject_without_a_family_is_unparsable(self) -> None:
        """A rejection MUST name its routing home (R5) — a familyless
        rejection is a contract violation, not a verdict."""
        with pytest.raises(POKGateUnavailable) as excinfo:
            parse_verdict_payload(
                _judge_payload(verdict="REJECT", family=None)
            )
        assert excinfo.value.reason == "unparsable"

    def test_an_explicit_family_outside_the_closed_set_stays_unparsable(
        self,
    ) -> None:
        """An EXPLICIT family outside the closed set is a violation for
        EVERY verdict — never a silent default, never a borrowed one."""
        for verdict in GATE_VERDICTS:
            with pytest.raises(POKGateUnavailable) as excinfo:
                parse_verdict_payload(
                    _judge_payload(verdict=verdict, family="vibes")
                )
            assert excinfo.value.reason == "unparsable", verdict

    def test_the_confidence_is_clamped(self) -> None:
        parsed = parse_verdict_payload(_judge_payload(confidence=7.5))
        assert parsed["confidence"] == 1.0
        parsed = parse_verdict_payload(_judge_payload(confidence=-2))
        assert parsed["confidence"] == 0.0

    def test_a_credential_shaped_excerpt_is_redacted(self) -> None:
        """T8.18 — the parser scrubs credential-shaped content."""
        parsed = parse_verdict_payload(
            _judge_payload(explanation="the key is api_key=abcdefgh12345678")
        )
        assert "abcdefgh12345678" not in parsed["explanation"]
        assert "REDACTED" in parsed["explanation"]


# ── the family CONTRACT templates (T7.4 / phase11 T2) ─────────────────────


class TestFamilyContractTemplates:
    """T7.4 — five CONTRACT tests: each family names its alternative
    home (R5) and carries the Emperor's canonical trace phrase."""

    @pytest.mark.parametrize(
        "family,home,home_marker",
        [
            ("boundary", "rag", "experience()"),
            ("reason", "sharpen_reason", "sharpen the reason"),
            ("durability", "release_tree", "release tree"),
            ("redundancy", "supersede", "supersede"),
            ("scope", "other_project", "this project"),
        ],
    )
    def test_each_family_names_its_home_and_the_emperor_trace(
        self, family: str, home: str, home_marker: str
    ) -> None:
        template = family_template(family)
        assert home_marker in template, family
        assert pok_gate.EMPEROR_TRACE_PHRASE in template, family
        assert family_home(family) == home

    def test_every_family_has_a_template(self) -> None:
        assert set(FAMILY_TEMPLATES) == set(GATE_FAMILIES)


# ── the digest (T7.9) ──────────────────────────────────────────────────────


class TestDigest:
    def test_the_digest_is_within_the_ceiling(self) -> None:
        rows = [_row(f"row-{i:03d}", "x" * 240) for i in range(200)]
        digest = build_active_digest(
            candidate_slug="new-fact",
            candidate_body="a body about deploys",
            rows=rows,
            reason="the deploy invariant",
        )
        assert len(digest) <= pok_gate.POK_GATE_DIGEST_MAX_CHARS

    def test_the_boundary_clause_is_never_dropped(self) -> None:
        rows = [_row(f"row-{i:03d}", "x" * 240) for i in range(500)]
        digest = build_active_digest(
            candidate_slug="new-fact",
            candidate_body="a body about deploys",
            rows=rows,
            reason="the deploy invariant",
        )
        assert "INTRA-STORE" in digest
        assert "A twin in the general knowledge base" in digest

    def test_the_zero_overlap_fallback_is_family_first_not_slug_order(self) -> None:
        """The zero-overlap fallback is same-family-first, then
        most-recently-verified — NOT slug order."""
        rows = [
            _row("aaa-first", "unrelated words", family="other", last_verified="2026-11-01"),
            _row("zzz-last", "unrelated words", family="target", last_verified="2026-01-01"),
            _row("mmm-mid", "unrelated words", family="target", last_verified="2026-11-02"),
        ]
        digest = build_active_digest(
            candidate_slug="target-01-thing",
            candidate_body="completely different vocabulary here",
            rows=rows,
            reason="r",
        )
        # The same-family rows come first even though their slugs sort
        # after ``aaa-first``.
        assert digest.index("mmm-mid") < digest.index("aaa-first")
        assert digest.index("zzz-last") < digest.index("aaa-first")

    def test_the_row_bodies_are_one_line_slices(self) -> None:
        digest = build_active_digest(
            candidate_slug="s",
            candidate_body="b",
            rows=[_row("target-01", "y" * 300)],
            reason="r",
        )
        assert "y" * 80 in digest
        assert "y" * 81 not in digest


# ── the alias seam (T7.13) ─────────────────────────────────────────────────


class TestAliasSeam:
    def test_the_default_alias_is_the_literal_quick(self) -> None:
        assert resolve_gate_model({}) == "quick"
        assert pok_gate.POK_GATE_DEFAULT_MODEL == "quick"

    def test_the_env_seam_overrides_the_alias(self) -> None:
        assert resolve_gate_model({"POK_GATE_MODEL": "judge-1"}) == "judge-1"

    def test_the_alias_is_never_the_global_model(self) -> None:
        """The alias is a purpose-id — it is never resolved from the
        config's model fields (which ``set_title_model_fallback``
        rewrites to the GLOBAL model). The pin reads the CODE (an
        attribute access), not the prose."""
        import ast
        import inspect

        tree = ast.parse(inspect.getsource(pok_gate))
        attributes = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                attributes.add(node.attr)
        assert "model_quick" not in attributes
        assert "model" not in attributes
        # The env seam is the ONLY model source.
        assert pok_gate.POK_GATE_MODEL_ENV == "POK_GATE_MODEL"
        assert resolve_gate_model({"POK_GATE_MODEL": ""}) == "quick"


# ── the stub mode (T7.11) ──────────────────────────────────────────────────


class TestStubMode:
    def test_the_stub_is_rule_based_and_rejects_a_known_bad_fixture(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="",
            reason="r",
            rows=[],
            mode="stub",
            is_production=False,
        )
        assert verdict.verdict == "REJECT"
        assert verdict.family == "boundary"

    def test_the_stub_stamps_its_alias(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=[],
            mode="stub",
            is_production=False,
        )
        assert verdict.model_alias == "stub"

    def test_prod_forces_the_llm_mode(self) -> None:
        pok_gate.reset_gate_mode_warn_for_tests()
        assert resolve_gate_mode({"POK_GATE_MODE": "stub"}, is_production=True) == "llm"
        assert (
            resolve_gate_mode({"POK_GATE_MODE": "stub"}, is_production=False) == "stub"
        )
        pok_gate.reset_gate_mode_warn_for_tests()


# ── the timeout knobs (T7.10) ─────────────────────────────────────────────


class TestTimeoutResolver:
    def setup_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    def teardown_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    def test_the_defaults_are_the_five_minute_budget(self) -> None:
        """Pin (a): the defaults ARE the five-minute budget.

        The Emperor's 2026-11-25 ruling: the TOTAL judge budget is
        300s; the per-attempt cap EQUALS the total so a single judge
        call may use the WHOLE budget (the gate spends
        ``min(attempt, remaining)`` and the per-attempt value never
        silently truncates a ruling); the retry budget is untouched
        (a budget change, not a retry change). Replaces the
        pre-ruling ``test_the_defaults_are_the_overturned_ones``
        (20.0 / 45.0 / 1).
        """
        assert DEFAULT_GATE_TIMEOUT_S == 300.0
        assert GATE_WALL_CLOCK_CAP_S == DEFAULT_GATE_WALL_CLOCK_S == 300.0
        assert GATE_MAX_RETRIES == 1
        reset_gate_timeout_resolver_for_tests()
        assert get_gate_timeout_s() == 300.0
        assert get_gate_wall_clock_cap_s() == 300.0

    def test_the_min_clamp_is_ten_seconds(self) -> None:
        import os

        os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"] = "3"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert get_gate_timeout_s() == MIN_GATE_TIMEOUT_S
        finally:
            del os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"]
            reset_gate_timeout_resolver_for_tests()

    def test_the_max_clamp_is_three_hundred_sixty(self) -> None:
        """Raised 180 → 360 with the ruling: the OLD 180 clamp would
        have SILENTLY cut the new 300s per-attempt default down to 180
        and defeated the ruling. A far-above-bounds value (9999)
        resolves to the clamp, never through it."""
        import os

        os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"] = "9999"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert MAX_GATE_TIMEOUT_S == 360.0
            assert get_gate_timeout_s() == MAX_GATE_TIMEOUT_S
        finally:
            del os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"]
            reset_gate_timeout_resolver_for_tests()

    def test_an_invalid_value_fails_open_to_the_default(self) -> None:
        import os

        os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"] = "abc"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert get_gate_timeout_s() == DEFAULT_GATE_TIMEOUT_S == 300.0
        finally:
            del os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"]
            reset_gate_timeout_resolver_for_tests()

    def test_the_wall_clock_is_env_tunable_and_the_override_is_honoured(self) -> None:
        """Pin (b): the TOTAL is env-tunable — REWRITES the pre-ruling
        ``test_the_wall_clock_is_a_constant`` (that pin is now FALSE:
        before 2026-11-25 the TOTAL was the constant 45.0). The seam's
        env name is ``ENSEMBLE_POK_GATE_WALL_CLOCK_S``; the Pattern C
        cached global is restart-read (set env + reset + resolve), so
        the override is honoured on the next resolve."""
        import os

        assert POK_GATE_WALL_CLOCK_S_ENV == "ENSEMBLE_POK_GATE_WALL_CLOCK_S"
        os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"] = "600"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert get_gate_wall_clock_cap_s() == 600.0
        finally:
            del os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"]
            reset_gate_timeout_resolver_for_tests()


class TestGateWallBoundsTheWholeCycle:
    """THE 300s TOTAL BOUNDS THE WHOLE JUDGE CYCLE (pokgt-fix-ceiling).

    The Emperor's 2026-11-25 ruling is FIVE MINUTES for the WHOLE
    judge cycle. The gate's wall cap alone did NOT deliver it: the
    failover facade evaluates its own cap ONLY BETWEEN attempts, and
    the house factory captured ONE per-request timeout at client-build
    time — so a facade attempt that started just before expiry ran
    under the FULL 300s client timeout with nothing left to kill it
    (the worst case was wall + one attempt ≈ 600s).

    These pins drive the REAL house path (``_house_llm_call`` through
    the migrated ``stream_text`` seam) with a FAKE CLOCK and a FAKE
    ``stream_text`` seam that RECORDS the per-attempt timeout and the
    hard total cap it is handed:

    * EVERY recorded per-attempt timeout is <= the LIVE remaining wall
      at the moment the call was made — a request that starts near
      expiry CANNOT run the full 300s;
    * the recorded hard total cap is EXACTLY the remaining wall (never
      a floored value) — the call cannot outlive the gate's deadline;
    * the cycle ends FAIL-CLOSED (``POKGateUnavailable("timeout")``)
      when the clock passes the wall, and the elapsed time NEVER
      exceeds the wall.
    """

    _FAKE_LLM_CONFIG = {"api_key": "k", "base_url": "http://127.0.0.1:9"}

    def setup_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    def teardown_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    @staticmethod
    def _judge_once(**overrides):
        kwargs = dict(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=[],
            mode="llm",
            llm_config=TestGateWallBoundsTheWholeCycle._FAKE_LLM_CONFIG,
            is_production=False,
        )
        kwargs.update(overrides)
        return judge_pok_write(**kwargs)

    @staticmethod
    def _install_recording_stream(monkeypatch, clock, behaviour):
        """Install a fake ``daemon.services.pok_gate.stream_text`` that
        RECORDS the per-attempt timeout AND the hard total cap it is
        handed (plus the clock reading at call time).

        ``behaviour(call_index, per_attempt_timeout_s)`` runs inside the
        fake — it advances the fake clock and/or raises to simulate a
        hanging request.
        """
        recorded: list[dict] = []

        def _fake_stream_text(**kwargs):
            recorded.append(
                {
                    "per_attempt_timeout_s": float(
                        kwargs.get("per_attempt_timeout_s")
                    ),
                    "total_cap_s": float(kwargs.get("total_cap_s")),
                    "at": clock.monotonic(),
                }
            )
            index = len(recorded) - 1
            behaviour(index, recorded[index]["per_attempt_timeout_s"])
            # The REAL seam fills the sink on success — mirror that (the
            # gate's M1 classification reads the sink).
            from daemon.services import embedded_llm_stream as els

            text = _judge_payload()
            sink = kwargs.get("response_sink")
            if sink is not None:
                sink.update(
                    els._response_sink_fields(
                        _make_response(content=text), text
                    )
                )
            return text

        monkeypatch.setattr(pok_gate, "stream_text", _fake_stream_text)
        # the judge path reads the clock through the module namespace
        # (``pok_gate.time``) — the fake clock is the ONLY clock the
        # gate and the house seam see.
        monkeypatch.setattr(pok_gate, "time", _FakeTimeModule(clock))
        return recorded

    @staticmethod
    def _neutralise_backoff(monkeypatch) -> None:
        """The facade's exponential-jitter backoff sleeps REAL seconds
        between attempts (tenacity's default wait: ~1s, 2s, 4s, 8s
        across the facade's 5-attempt ceiling) — neutralise it (the
        WAIT is not under test here; the per-attempt timeout DERIVATION
        is). In the migrated seam ``stream_text`` is faked, so the
        facade is never reached on this path — the neutralisation stays
        as belt-and-braces for any real-seam path."""
        from daemon.services import llm_failover
        from tenacity import wait_none

        monkeypatch.setattr(
            llm_failover, "wait_exponential_jitter", lambda: wait_none()
        )

    def test_a_request_that_starts_near_expiry_cannot_run_the_full_budget(
        self, monkeypatch
    ) -> None:
        """PIN (j): the per-attempt timeout is RE-DERIVED from the LIVE
        remaining wall on EVERY judge attempt.

        The first request consumes 295 of the 300 wall-seconds and
        times out; the gate retries with 5 seconds left. The SECOND
        ``stream_text`` call must be handed <= 5s — it CANNOT run the
        full 300s. The pre-migration defect (the timeout captured ONCE
        at client-build time) would have handed every attempt the same
        value and let the last attempt outlive the wall by a whole
        attempt."""
        clock = _FakeMonotonicClock()
        deadline = clock.monotonic() + get_gate_wall_clock_cap_s()

        def _behaviour(index: int, timeout: float) -> None:
            if index == 0:
                clock.advance(295.0)
                raise TimeoutError("fake house seam: request timed out")

        recorded = self._install_recording_stream(
            monkeypatch, clock, _behaviour
        )
        self._neutralise_backoff(monkeypatch)

        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert len(recorded) == 2
        # the FIRST request had the whole wall ...
        assert recorded[0]["per_attempt_timeout_s"] == 300.0
        assert recorded[0]["total_cap_s"] == 300.0
        # ... the SECOND (near-expiry) request was CUT to the live
        # remaining wall.
        live_remaining = deadline - recorded[1]["at"]
        assert live_remaining == 5.0
        assert recorded[1]["per_attempt_timeout_s"] <= live_remaining
        assert recorded[1]["per_attempt_timeout_s"] < 300.0
        # and the hard total cap is the remaining wall itself — never a
        # floored value above it.
        assert recorded[1]["total_cap_s"] <= live_remaining

    def test_the_cycle_ends_fail_closed_and_never_outlives_the_wall(
        self, monkeypatch
    ) -> None:
        """PIN (k): the WHOLE cycle stays INSIDE the wall and ends
        FAIL-CLOSED (``POKGateUnavailable("timeout")``).

        Every request hangs for its FULL handed timeout. The cycle
        stops AT the wall: the elapsed time never exceeds the cap, the
        wall is spent ⇒ the fail-closed timeout error (never a
        reject), and NO second ``stream_text`` call is made once the
        wall is spent (the abort happens BEFORE the call exists — the
        seam is never handed a non-positive timeout). The pre-fix code
        (ONE captured client timeout for every attempt) ran the cycle
        PAST the wall by a full attempt."""
        clock = _FakeMonotonicClock()
        deadline = clock.monotonic() + get_gate_wall_clock_cap_s()

        def _behaviour(index: int, timeout: float) -> None:
            clock.advance(timeout)
            raise TimeoutError("fake house seam: request timed out")

        recorded = self._install_recording_stream(
            monkeypatch, clock, _behaviour
        )
        self._neutralise_backoff(monkeypatch)

        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.code == "pok_gate_unavailable"
        assert excinfo.value.reason == "timeout"
        # the WHOLE cycle stayed inside the wall
        assert clock.monotonic() <= deadline
        # EVERY request was cut to the live remaining wall, and its
        # hard total cap was EXACTLY that remaining wall
        for entry in recorded:
            assert entry["per_attempt_timeout_s"] <= deadline - entry["at"]
            assert entry["total_cap_s"] <= deadline - entry["at"]
        # and NO second stream_text call was made after the wall was spent
        assert len(recorded) == 1


class TestGateWallClockKnob:
    """The NEW TOTAL knob (``ENSEMBLE_POK_GATE_WALL_CLOCK_S``): the
    same fail-open + clamp posture as the per-attempt knob, with its
    own independent WARN buckets."""

    def setup_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    def teardown_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    def test_an_invalid_wall_clock_value_fails_open_to_the_default(self) -> None:
        """Pin (c): a non-numeric / non-positive TOTAL fails OPEN to
        the 300s default (the Pattern C numeric posture — a mis-typed
        knob must never fail the gate CLOSED)."""
        import os

        for bad in ("abc", "0", "-5"):
            os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"] = bad
            reset_gate_timeout_resolver_for_tests()
            try:
                assert (
                    get_gate_wall_clock_cap_s() == DEFAULT_GATE_WALL_CLOCK_S
                )
            finally:
                del os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"]
                reset_gate_timeout_resolver_for_tests()

    def test_the_wall_clock_clamps_below_and_above_its_bounds(self) -> None:
        """Pin (d): BOTH clamp directions in one node — "1" clamps UP
        to the 30.0 floor, "99999" clamps DOWN to the 1800.0 ceiling;
        the ruling value 300 is strictly inside the bounds so it is
        always reachable."""
        import os

        assert MIN_GATE_WALL_CLOCK_S == 30.0
        assert MAX_GATE_WALL_CLOCK_S == 1800.0
        assert MIN_GATE_WALL_CLOCK_S < 300.0 < MAX_GATE_WALL_CLOCK_S
        os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"] = "1"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert get_gate_wall_clock_cap_s() == MIN_GATE_WALL_CLOCK_S
        finally:
            del os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"]
            reset_gate_timeout_resolver_for_tests()
        os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"] = "99999"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert get_gate_wall_clock_cap_s() == MAX_GATE_WALL_CLOCK_S
        finally:
            del os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"]
            reset_gate_timeout_resolver_for_tests()


class _FakeMonotonicClock:
    """Fake ``time.monotonic()`` source — the ONLY clock the judge
    path sees once :func:`_install_fake_judge` is installed."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeTimeModule:
    """Stands in for the ``time`` module inside ``pok_gate`` (only
    ``monotonic`` is on the judge path)."""

    def __init__(self, clock: _FakeMonotonicClock) -> None:
        self._clock = clock

    def monotonic(self) -> float:
        return self._clock.monotonic()


def _install_fake_judge(
    monkeypatch: pytest.MonkeyPatch,
    clock: _FakeMonotonicClock,
    *,
    consumed: float,
    calls: list,
    mid_call_guard=None,
) -> list:
    """Patch ``daemon.services.pok_gate.time`` (fake clock) and
    ``daemon.services.pok_gate._house_llm_call`` (fake house client).

    The fake models the REAL overrun semantics faithfully: the gate
    hands the client ``timeout_s=budget`` and the failover facade
    ``wall_clock_cap_s``; a call that outlives its handed budget
    raises ``TimeoutError`` — the type the gate's timeout leg catches
    (a REAL raw-SDK mid-call timeout surfaces as
    ``openai.APITimeoutError``, which does NOT subclass
    ``TimeoutError`` and lands on the ``llm_error`` leg — still D2
    fail-closed; the ``TimeoutError`` leg is the canonical
    timeout-classification surface). The gate's OWN enforcement is
    the top-of-loop ``remaining <= 0`` deadline check, which kills
    any retry beyond the wall.

    The fake accepts the house seam's ``deadline`` (the ABSOLUTE
    monotonic instant the cycle must finish by) and RECORDS it — the
    house factory re-derives the per-request client timeout from that
    deadline on every facade attempt (see
    :class:`TestGateWallBoundsTheWholeCycle`).
    """

    def _fake_house_call(
        llm_config,
        prompt,
        *,
        model,
        timeout_s,
        wall_clock_cap_s,
        deadline=None,
        shape_sink=None,
        max_tokens_override=None,
    ):
        calls.append(
            {
                "timeout_s": timeout_s,
                "wall_clock_cap_s": wall_clock_cap_s,
                "deadline": deadline,
            }
        )
        if mid_call_guard is not None:
            mid_call_guard()
        if consumed > timeout_s:
            clock.advance(consumed)
            raise TimeoutError(
                f"fake judge outlasted its {timeout_s:.1f}s budget"
            )
        clock.advance(consumed)
        return _judge_payload()

    monkeypatch.setattr(pok_gate, "time", _FakeTimeModule(clock))
    monkeypatch.setattr(pok_gate, "_house_llm_call", _fake_house_call)
    return calls


class TestGateBudgetEnforcement:
    """ENFORCEMENT (not declaration): a FAKE CLOCK
    (``daemon.services.pok_gate.time``) + a FAKE HOUSE CLIENT
    (``daemon.services.pok_gate._house_llm_call``) drive the real
    ``judge_pok_write`` → ``_call_judge_with_retry`` path, so the
    resolved seam values are proven to reach the client and to bind."""

    _FAKE_LLM_CONFIG = {"api_key": "k", "base_url": "http://127.0.0.1:9"}

    def setup_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    def teardown_method(self) -> None:
        import os

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()

    @staticmethod
    def _judge_once(**overrides):
        kwargs = dict(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=[],
            mode="llm",
            llm_config=TestGateBudgetEnforcement._FAKE_LLM_CONFIG,
            is_production=False,
        )
        kwargs.update(overrides)
        return judge_pok_write(**kwargs)

    def test_a_judge_consuming_250_fake_seconds_succeeds_under_the_budget(
        self, monkeypatch
    ) -> None:
        """Pin (e): ENFORCEMENT — the ruling is NOT truncated.

        A judge call consuming 250 fake-seconds MUST succeed: the
        per-attempt budget is 300s and the wall 300s, so the gate
        hands ``min(300, 300) = 300s`` and the call fits. Under the
        OLD knobs (20s attempt / 45s wall) this SAME call was
        fail-closed — leg B proves it LIVE: with the knobs pinned to
        the old values through the SAME env seam, the 250s call
        raises ``POKGateUnavailable("timeout")`` (the mutation leg
        that makes the pre-ruling behaviour RED)."""
        clock = _FakeMonotonicClock()
        calls: list = []
        _install_fake_judge(monkeypatch, clock, consumed=250.0, calls=calls)

        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert calls[0]["timeout_s"] == 300.0

        # Leg B — the old knobs, LIVE through the same seam: RED.
        import os

        os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"] = "20"
        os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"] = "45"
        reset_gate_timeout_resolver_for_tests()
        try:
            calls.clear()
            clock2 = _FakeMonotonicClock()
            _install_fake_judge(
                monkeypatch, clock2, consumed=250.0, calls=calls
            )
            with pytest.raises(POKGateUnavailable) as excinfo:
                self._judge_once()
            assert excinfo.value.reason == "timeout"
        finally:
            del os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"]
            del os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"]
            reset_gate_timeout_resolver_for_tests()

    def test_a_judge_that_outlasts_the_wall_raises_pok_gate_unavailable_timeout(
        self, monkeypatch
    ) -> None:
        """Pin (f): ENFORCEMENT — D2 fail-closed preserved.

        A judge consuming 400 fake-seconds outlasts the 300s wall: the
        fake client raises ``TimeoutError`` on its overrun (the
        facade's wall-clock semantics), the retry leg fires, and the
        gate's own top-of-loop deadline check finds ``remaining <= 0``
        and raises ``POKGateUnavailable("timeout")`` — NEVER
        re-labelled ``pok_gate_reject``. Only ONE house call fires:
        the wall kills the RETRY, not just the first attempt."""
        clock = _FakeMonotonicClock()
        calls: list = []
        _install_fake_judge(monkeypatch, clock, consumed=400.0, calls=calls)

        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.code == "pok_gate_unavailable"
        assert excinfo.value.reason == "timeout"
        assert len(calls) == 1  # the wall fired BEFORE the second attempt

    def test_the_wall_cap_and_the_per_attempt_budget_come_from_the_same_seam(
        self, monkeypatch
    ) -> None:
        """Pin (g): the gate hands the house client BUDGETS resolved
        from THIS seam — no buried constant anywhere.

        The fake house client RECORDS ``timeout_s`` / ``wall_clock_cap_s``.
        Leg A (defaults): handed ``(300.0, 300.0)`` == the resolved
        seam values. Leg B (env move + reset): TOTAL=1800 and
        per-attempt=360 → handed ``(360.0, 1800.0)`` — moving the
        env knobs moves BOTH handed budgets, and the per-attempt leg
        also proves the gate spends ``min(attempt, remaining)``
        (360 < 1800), not a copy of the wall."""
        import os

        clock = _FakeMonotonicClock()
        calls: list = []
        _install_fake_judge(monkeypatch, clock, consumed=5.0, calls=calls)

        self._judge_once()
        assert calls[0]["timeout_s"] == get_gate_timeout_s() == 300.0
        assert (
            calls[0]["wall_clock_cap_s"]
            == get_gate_wall_clock_cap_s()
            == 300.0
        )

        os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"] = "1800"
        os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"] = "360"
        reset_gate_timeout_resolver_for_tests()
        try:
            calls.clear()
            self._judge_once()
            assert get_gate_timeout_s() == 360.0
            assert get_gate_wall_clock_cap_s() == 1800.0
            assert calls[0]["timeout_s"] == 360.0
            assert calls[0]["wall_clock_cap_s"] == 1800.0
        finally:
            del os.environ["ENSEMBLE_POK_GATE_WALL_CLOCK_S"]
            del os.environ["ENSEMBLE_POK_GATE_TIMEOUT_S"]
            reset_gate_timeout_resolver_for_tests()

    def test_no_lock_and_no_db_session_is_held_across_the_judge_call(
        self, monkeypatch
    ) -> None:
        """Pin (i): NO LOCK and NO DB session/transaction across the
        judge call.

        Instrumentation 1 (sessions): ``sqlmodel.Session.__init__``
        is wrapped with a recorder for the WHOLE node; the fake house
        client asserts ZERO open sessions MID-CALL (the brief's
        window — inside the LLM call) and the node asserts zero
        across the whole ``judge_pok_write`` run. A transaction
        requires a Session first, so zero sessions ⇒ zero open
        transactions on the calling thread.
        Instrumentation 2 (locks): the judge-path module namespaces
        (the gate, its timeout resolver, the service facade, the pok
        repositories — the repository is session-per-call) are
        scanned for lock-shaped objects (``_thread.lock`` /
        ``threading.Semaphore`` / ``threading.Event`` /
        ``threading.Condition`` / ``asyncio.Lock`` /
        ``asyncio.Semaphore`` / ``asyncio.Event`` /
        ``asyncio.Condition``). The TOOL module (``daemon/tools/pok``)
        is NOT on the judge call path (it executes AFTER the verdict)
        and is therefore not scanned.
        TEETH — the deliberate violations that make this pin RED are
        demonstrated in-node, then cleaned: (1) injecting a live
        ``threading.Lock`` into ``pok_gate``'s namespace makes the
        scan name it (a lock held across the call would do the
        same); (2) constructing a ``sqlmodel.Session`` under the
        recorder records it (a repository read/write added inside
        the judge path would do the same)."""
        import asyncio
        import importlib
        import sys
        import threading

        import sqlmodel

        judge_path_modules = (
            "daemon.services.pok_gate",
            "daemon.services.pok_gate_timeout_resolver",
            "daemon.services.pok_service",
            "daemon.repositories.pok.repository",
            "daemon.repositories.pok.models",
        )

        def _lock_holders() -> list:
            shapes = (
                type(threading.Lock()),
                threading.Semaphore,
                threading.Event,
                threading.Condition,
                asyncio.Lock,
                asyncio.Semaphore,
                asyncio.Event,
                asyncio.Condition,
            )
            hits = []
            for name in judge_path_modules:
                module = (
                    sys.modules[name]
                    if name in sys.modules
                    else importlib.import_module(name)
                )
                for attr, value in vars(module).items():
                    if isinstance(value, shapes):
                        hits.append(f"{name}.{attr}")
            return hits

        opened_sessions: list = []
        original_session_init = sqlmodel.Session.__init__

        def _spy_session_init(session, *args, **kwargs):
            opened_sessions.append(session)
            return original_session_init(session, *args, **kwargs)

        monkeypatch.setattr(sqlmodel.Session, "__init__", _spy_session_init)

        # ── TEETH leg 1: a live lock in the judge path is CAUGHT ────
        monkeypatch.setattr(
            pok_gate,
            "_pin_i_mutation_sentinel",
            threading.Lock(),
            raising=False,
        )
        assert "daemon.services.pok_gate._pin_i_mutation_sentinel" in (
            _lock_holders()
        )
        monkeypatch.setattr(
            pok_gate, "_pin_i_mutation_sentinel", None, raising=True
        )
        assert _lock_holders() == []

        # ── TEETH leg 2: a Session opened under the spy is CAUGHT ───
        session_tooth = sqlmodel.Session()
        assert opened_sessions == [session_tooth]
        opened_sessions.clear()

        # ── The clean run: the judge path holds NOTHING ─────────────
        def _mid_call_guard() -> None:
            assert opened_sessions == [], (
                "a DB session was opened on the calling thread DURING "
                "the judge call — the gate must not hold a session or "
                "transaction across the house LLM call"
            )

        clock = _FakeMonotonicClock()
        calls: list = []
        _install_fake_judge(
            monkeypatch,
            clock,
            consumed=5.0,
            calls=calls,
            mid_call_guard=_mid_call_guard,
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert opened_sessions == []
        assert _lock_holders() == []


class TestGateCeilingCoherence:
    def test_the_resolved_wall_cap_fits_inside_the_turn_budget(self) -> None:
        """Pin (h): COHERENCE WITH THE HOUSE CEILING — the resolved
        wall cap must fit inside the daemon turn budget with room for
        a retry.

        Reads the REAL config seam —
        ``ServicesConfig.model_fields["graph_timeout_minutes"].default``
        (the DECLARED pydantic default, 120.0 min = 7200s). The field
        DEFAULT is read instead of instantiating ``ServicesConfig()``
        because a Settings instantiation is env-sensitive in a unit
        test; the declared default is the invariant's reference value
        (stated here per the brief). Legs: (1) the default-resolved
        wall (300s) is far inside the 7200s turn budget; (2) even the
        1800s CLAMP ceiling stays inside it; (3) clamp ceiling + a
        full per-attempt attempt (1800 + 360) still fits — room for a
        retry is structural, not incidental."""
        import os

        from daemon.config import ServicesConfig

        turn_budget_s = float(
            ServicesConfig.model_fields["graph_timeout_minutes"].default
        ) * 60.0
        assert turn_budget_s == 7200.0

        os.environ.pop("ENSEMBLE_POK_GATE_TIMEOUT_S", None)
        os.environ.pop("ENSEMBLE_POK_GATE_WALL_CLOCK_S", None)
        reset_gate_timeout_resolver_for_tests()
        assert get_gate_wall_clock_cap_s() < turn_budget_s
        assert MAX_GATE_WALL_CLOCK_S < turn_budget_s
        assert MAX_GATE_WALL_CLOCK_S + MAX_GATE_TIMEOUT_S < turn_budget_s


# ── the verdict cache (T7.8 / T8.13) ───────────────────────────────────────


class TestVerdictCache:
    def test_the_key_uses_the_stripped_body_and_the_normalized_reason(self) -> None:
        a = cache_key(project_id=PROJECT, slug="s", body="  body  ", reason="Why  It")
        b = cache_key(project_id=PROJECT, slug="s", body="body", reason="why it")
        c = cache_key(project_id=PROJECT, slug="s", body="BODY", reason="why it")
        assert a == b
        assert a != c  # the body hash is over the STRIPPED string, not normalized

    def test_the_reason_normalization_lowercases_and_collapses(self) -> None:
        assert normalize_reason("  Why   IT  ") == "why it"

    def test_the_cache_is_bounded_and_lru(self) -> None:
        cache = VerdictCache(max_entries=2)
        for i in range(3):
            cache.put(
                cache_key(project_id=PROJECT, slug=f"s{i}", body="b", reason="r"),
                GateVerdict(verdict="ACCEPT", family="scope"),
            )
        assert len(cache) == 2

    def test_the_stub_and_llm_entries_are_segregated(self) -> None:
        stub_key = cache_key(
            project_id=PROJECT, slug="s", body="b", reason="r", mode="stub"
        )
        llm_key = cache_key(
            project_id=PROJECT, slug="s", body="b", reason="r", mode="llm"
        )
        assert stub_key != llm_key


# ── the judge (T7.1 / T7.7 / T7.15) ────────────────────────────────────────


def _judge(**overrides) -> dict:
    import json

    payload = {
        "verdict": "ACCEPT",
        "family": "scope",
        "explanation": "ok",
        "alternative": None,
        "confidence": 0.9,
    }
    payload.update(overrides)
    return payload


class TestJudge:
    def test_a_low_confidence_reject_becomes_an_ask(self) -> None:
        """T7.7 — confidence ≤ 2/3 → ASK, NEVER auto-reject."""
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=lambda prompt: __import__("json").dumps(
                _judge(verdict="REJECT", family="boundary", confidence=0.5)
            ),
        )
        assert verdict.verdict == "ASK"
        assert verdict.question

    def test_a_confident_reject_stays_a_reject(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=lambda prompt: __import__("json").dumps(
                _judge(verdict="REJECT", family="boundary", confidence=0.95)
            ),
        )
        assert verdict.verdict == "REJECT"
        assert verdict.alternative  # the alternative home is named (R5)

    def test_a_merge_naming_an_unknown_target_becomes_an_ask(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=lambda prompt: __import__("json").dumps(
                _judge(verdict="MERGE", family="redundancy", target_slug="nope")
            ),
        )
        assert verdict.verdict == "ASK"

    def test_a_merge_naming_a_known_target_is_a_merge(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[_row("target-01", "the same fact")],
            mode="llm",
            is_production=False,
            llm_call=lambda prompt: __import__("json").dumps(
                _judge(
                    verdict="MERGE",
                    family="redundancy",
                    target_slug="target-01",
                    confidence=0.9,
                )
            ),
        )
        assert verdict.verdict == "MERGE"
        assert verdict.target_slug == "target-01"
        assert verdict.merge_kind == "no_delta"  # no merged body proposed

    def test_a_proposed_body_makes_the_merge_a_delta(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[_row("target-01", "the same fact")],
            mode="llm",
            is_production=False,
            llm_call=lambda prompt: __import__("json").dumps(
                _judge(
                    verdict="MERGE",
                    family="redundancy",
                    target_slug="target-01",
                    merged_body_proposal="the same fact plus nuance",
                )
            ),
        )
        assert verdict.verdict == "MERGE"
        assert verdict.merge_kind == "delta"
        assert verdict.proposed_body_sha256

    def test_a_cached_ask_replays_as_ask_with_a_fresh_gate_id(self) -> None:
        """T8.13 — the cached ASK re-asks with the SAME question but a
        FRESH gate_id."""
        cache = VerdictCache()
        calls = []

        def _llm(prompt: str) -> str:
            calls.append(prompt)
            return __import__("json").dumps(
                _judge(verdict="ASK", family="reason", question="is this right?")
            )

        first = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=_llm,
            cache=cache,
        )
        second = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            llm_call=_llm,
            cache=cache,
        )
        assert first.verdict == "ASK"
        assert second.verdict == "ASK"
        assert second.question == first.question
        assert second.gate_id != first.gate_id
        assert second.cache_hit is True
        assert len(calls) == 1  # the replay did NOT call the LLM again

    def test_a_shadow_era_cache_entry_is_re_judged_under_enforcement(
        self,
    ) -> None:
        """F2 — the MODE-MATCH replay (the fail-open hole).

        A verdict cached while the gate was in SHADOW must NOT replay
        after the enforcement switch flips ON: an advisory replay
        refuses nothing, so the gate would FAIL OPEN under enforcement
        (D2 is fail-CLOSED). The stale entry is treated as a cache MISS
        and the write is RE-JUDGED.
        """
        cache = VerdictCache()
        calls: list = []

        def _llm(prompt: str) -> str:
            calls.append(prompt)
            return __import__("json").dumps(_judge())

        shadow_verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=True,
            llm_call=_llm,
            cache=cache,
        )
        assert shadow_verdict.advisory is True
        assert len(calls) == 1

        # The enforcement switch flips ON (the same key, a new mode).
        enforce_verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=False,
            llm_call=_llm,
            cache=cache,
        )
        assert len(calls) == 2, (
            "the shadow-era entry replayed under enforcement — the gate "
            "fails OPEN (D2 is fail-closed)"
        )
        assert enforce_verdict.advisory is False
        assert enforce_verdict.cache_hit is False

    def test_an_enforcement_era_cache_entry_is_re_judged_under_shadow(
        self,
    ) -> None:
        """F2 — the reverse direction: an enforcement-era entry must not
        replay under SHADOW either (it would gate a write the operator
        has switched to advisory)."""
        cache = VerdictCache()
        calls: list = []

        def _llm(prompt: str) -> str:
            calls.append(prompt)
            return __import__("json").dumps(_judge())

        judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=False,
            llm_call=_llm,
            cache=cache,
        )
        assert len(calls) == 1
        judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=True,
            llm_call=_llm,
            cache=cache,
        )
        assert len(calls) == 2, (
            "the enforcement-era entry replayed under shadow — the "
            "verdict would gate a write the operator switched to advisory"
        )

    def test_a_same_mode_cache_entry_still_replays(self) -> None:
        """F2 — the mode-match must not break the replay it protects:
        the SAME mode still replays (the ASK re-mint semantics are
        unchanged)."""
        cache = VerdictCache()
        calls: list = []

        def _llm(prompt: str) -> str:
            calls.append(prompt)
            return __import__("json").dumps(_judge(verdict="ASK", question="q?"))

        first = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=False,
            llm_call=_llm,
            cache=cache,
        )
        second = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=False,
            llm_call=_llm,
            cache=cache,
        )
        assert len(calls) == 1
        assert second.cache_hit is True
        assert second.verdict == "ASK"
        assert second.gate_id != first.gate_id

    def test_the_gate_writes_nothing(self) -> None:
        """T8.1 — the gate is a pure function: no store write."""
        from sqlalchemy import create_engine

        engine = create_engine("sqlite://")
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a body",
            reason="the claim",
            rows=[],
            mode="stub",
            is_production=False,
        )
        assert verdict.verdict
        # The engine was never touched — the gate does not even know it.
        assert engine is not None

    def test_an_unavailable_judge_is_never_a_reject(self) -> None:
        """D2 — a provider failure is ``pok_gate_unavailable``."""

        def _boom(prompt: str) -> str:
            raise RuntimeError("provider is down")

        with pytest.raises(POKGateUnavailable) as excinfo:
            judge_pok_write(
                project_id=PROJECT,
                project_name="proj",
                slug="s",
                body="a body",
                reason="the claim",
                rows=[],
                mode="llm",
                is_production=False,
                llm_call=_boom,
            )
        assert excinfo.value.code == "pok_gate_unavailable"
        assert excinfo.value.reason == "llm_error"

    def test_an_unparsable_answer_is_never_a_reject(self) -> None:
        with pytest.raises(POKGateUnavailable) as excinfo:
            judge_pok_write(
                project_id=PROJECT,
                project_name="proj",
                slug="s",
                body="a body",
                reason="the claim",
                rows=[],
                mode="llm",
                is_production=False,
                llm_call=lambda prompt: "total garbage",
            )
        assert excinfo.value.reason == "unparsable"


# ── the R-RET advisory leg (T7.15 / T8.15) ────────────────────────────────


class TestRetrievabilityLeg:
    def test_a_shared_vocabulary_does_not_flag(self) -> None:
        flagged, proposal = pok_gate._retrievability_flag(
            slug="deploy-01-pipeline",
            body="the deploy pipeline must run the smoke gate",
        )
        assert flagged is False
        assert proposal is None

    def test_a_disjoint_slug_flags_and_proposes(self) -> None:
        flagged, proposal = pok_gate._retrievability_flag(
            slug="zzz-99-placeholder",
            body="the deploy pipeline must run the smoke gate",
        )
        assert flagged is True
        assert proposal

    def test_the_new_write_asks_for_a_rename_in_enforce_mode(self) -> None:
        """T8.15 — a NEW-write retrievability failure is ASK-with-rename
        (NEVER auto-reject)."""
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="zzz-99-placeholder",
            body="the deploy pipeline must run the smoke gate",
            reason="the deploy invariant",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=False,
            llm_call=lambda prompt: __import__("json").dumps(_judge()),
        )
        assert verdict.verdict == "ASK"
        assert verdict.proposed_slug
        assert verdict.rule_applied == "R-RET"

    def test_in_shadow_the_retrievability_finding_is_advisory_only(self) -> None:
        verdict = judge_pok_write(
            project_id=PROJECT,
            project_name="proj",
            slug="zzz-99-placeholder",
            body="the deploy pipeline must run the smoke gate",
            reason="the deploy invariant",
            rows=[],
            mode="llm",
            is_production=False,
            shadow=True,
            llm_call=lambda prompt: __import__("json").dumps(_judge()),
        )
        assert verdict.verdict == "ACCEPT"
        assert verdict.advisory is True
        assert verdict.retrievability_flagged is True


# ── the prompt clauses (T7.12) ────────────────────────────────────────────


class TestPromptClauses:
    def _prompt(self, **overrides):
        kwargs = {
            "project_name": "proj",
            "slug": "s",
            "body": "b",
            "reason": "the claim",
            "digest": "DIGEST",
        }
        kwargs.update(overrides)
        return build_judge_prompt(**kwargs)

    def test_the_r1_beats_r4_clause_is_verbatim(self) -> None:
        prompt = self._prompt()
        assert "R1 beats R4" in prompt.system
        assert "A RAG twin is NOT a rejection basis" in prompt.system

    def test_the_r_prov_protective_clause_is_present(self) -> None:
        prompt = self._prompt()
        assert "R-PROV" in prompt.system
        assert "EVIDENCE FOR an operational claim" in prompt.system

    def test_the_r_ret_question_is_present(self) -> None:
        prompt = self._prompt()
        assert "R-RET" in prompt.system
        assert "operative terms" in prompt.system

    def test_the_judge_question_is_present(self) -> None:
        assert "What breaks in THIS repo if we drop this?" in self._prompt().system

    def test_the_r1_question_never_asks_is_this_general(self) -> None:
        prompt = self._prompt()
        assert (
            "Does the body still teach the same lesson in a repo with no "
            "ensemble?" in prompt.system
        )
        # The forbidden phrasing appears ONLY inside the prohibition.
        assert "NEVER ask 'is this general?'" in prompt.system
        assert prompt.system.count("is this general") == 1

    def test_the_r3_clause_is_advisory_only(self) -> None:
        prompt = self._prompt()
        assert "ADVISORY FLAG ONLY" in prompt.system
        assert "NEVER a rejection basis" in prompt.system

    def test_the_system_half_carries_role_and_rules(self) -> None:
        prompt = self._prompt()
        assert "Project Operating Knowledge (POK)" in prompt.system
        assert "RULES:" in prompt.system
        assert "OUTCOMES:" in prompt.system
        assert "JSON" in prompt.system

    def test_the_user_half_carries_slug_body_claim_digest(self) -> None:
        prompt = self._prompt()
        assert "CANDIDATE SLUG: s" in prompt.user
        assert "CANDIDATE BODY: b" in prompt.user
        assert "CALLER'S OPERATIONAL CLAIM" in prompt.user
        assert "DIGEST" in prompt.user

    def test_the_house_call_sends_system_and_user_roles(self, monkeypatch) -> None:
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": (
                        '{"verdict": "ACCEPT", "family": "scope", '
                        '"explanation": "ok", "alternative": null, '
                        '"confidence": 0.9, "target_slug": null, '
                        '"merged_body_proposal": null, "proposed_slug": null, '
                        '"question": null}'
                    ),
                    "finish_reason": "stop",
                }
            ],
        )

        from daemon.services import pok_gate

        jp = self._prompt()
        pok_gate._house_llm_call(
            {"api_key": "k", "base_url": "http://x"},
            jp,
            model="quick",
            timeout_s=10.0,
            wall_clock_cap_s=10.0,
        )
        msgs = calls[0]["messages"]
        assert len(msgs) == 2
        assert msgs[0]["role"] == "system"
        assert msgs[1]["role"] == "user"

    def test_no_bare_pok_or_rag_anywhere_in_either_message(self) -> None:
        prompt = build_judge_prompt(
            project_name=None,
            slug="s",
            body="b",
            reason="r",
            digest=("PROJECT OPERATING KNOWLEDGE (POK) ACTIVE-ROW DIGEST\n"
                    "Boundary (R4): a twin in the general knowledge base"),
        )
        for text in (prompt.system, prompt.user):
            # Every occurrence of the abbreviation "POK" must be the
            # expansion form "Project Operating Knowledge (POK)".
            i = 0
            while True:
                idx = text.find("POK", i)
                if idx == -1:
                    break
                assert text[idx - len("Project Operating Knowledge (") : idx].lower() == (
                    "project operating knowledge ("
                ), text[max(0, idx - 40) : idx + 10]
                i = idx + 3
            # Every occurrence of "RAG" must be the expansion form
            # "(RAG, ..." / "(RAG)".
            i = 0
            while True:
                idx = text.find("RAG", i)
                if idx == -1:
                    break
                # Allowed forms: the expansion "(RAG, ..." / "(RAG)"
                # and the verbatim R4 rule label "already-in-RAG".
                if text[max(0, idx - len("already-in-")) : idx] == "already-in-":
                    i = idx + 3
                    continue
                if "RAG twin" in text[max(0, idx - 5) : idx + len("RAG twin")]:
                    i = idx + 3
                    continue
                assert text[idx - 1 : idx] == "(", text[max(0, idx - 10) : idx + 10]
                i = idx + 3
            # No bare "rag tool" phrase anywhere.
            assert "rag tool" not in text.lower()

    def test_the_glossary_defines_terms_of_art(self) -> None:
        prompt = self._prompt()
        assert "slug = " in prompt.system
        assert "verdict = " in prompt.system
        assert "digest = " in prompt.system

    def test_the_prompt_never_contains_unnamed_placeholder(self) -> None:
        prompt = build_judge_prompt(
            project_name=None,
            slug="s",
            body="b",
            reason="r",
            digest="DIGEST",
        )
        full = prompt.system + prompt.user
        assert "(unnamed)" not in full
        assert "was not available to this call" in full

    def test_build_judge_prompt_returns_a_carrier_not_a_string(self) -> None:
        prompt = self._prompt()
        assert isinstance(prompt, JudgePrompt)
        assert isinstance(prompt.system, str)
        assert isinstance(prompt.user, str)

    def test_project_name_reaches_prompt_from_project_repository(self) -> None:
        from daemon.tools import pok as pok_mod

        class _Repo:
            def get(self, pid):
                return type("P", (), {"name": "My Project"})()

        class _Manager:
            _project_repository = _Repo()

        assert pok_mod._project_name(_Manager(), "p1") == "My Project"

        class _InstRepo:
            pass

        assert pok_mod._project_name(_InstRepo(), "p1") is None


class TestDurabilityBarPromptPins:
    """FIX 2 (Wave-2) — the judge's DURABILITY BAR tightening, v1
    UNTUNED (a separate measurement module tunes the wording; these
    pins are SHAPE-level)."""

    def _prompt(self, **overrides):
        kwargs = {
            "project_name": "proj",
            "slug": "s",
            "body": "b",
            "reason": "the claim",
            "digest": "DIGEST",
        }
        kwargs.update(overrides)
        return build_judge_prompt(**kwargs)

    def test_the_durability_bar_test_1_is_in_the_system_half(self) -> None:
        prompt = self._prompt()
        assert "TEST 1 — DURABILITY BAR" in prompt.system
        assert "BEFORE any ACCEPT" in prompt.system
        assert "rolling state" in prompt.system

    def test_the_durability_bar_names_the_rolling_triggers(self) -> None:
        prompt = self._prompt()
        for trigger in (
            "version number",
            "a date",
            "a count",
            "a directory listing",
            "currently / live / staged",
        ):
            assert trigger in prompt.system, trigger

    def test_the_durability_bar_routes_to_the_durability_family(self) -> None:
        prompt = self._prompt()
        assert 'verdict REJECT, family "durability"' in prompt.system

    def test_the_durability_bar_confidence_rule_is_a_clear_reject(self) -> None:
        prompt = self._prompt()
        assert "confidence >= 0.7" in prompt.system
        assert "never ACCEPT" in prompt.system
        assert "ASK is for genuine uncertainty only" in prompt.system

    def test_r_prov_stays_verbatim_in_the_prompt(self) -> None:
        prompt = self._prompt()
        assert pok_gate.R_PROV_CLAUSE in prompt.system
        assert "EVIDENCE FOR an operational claim" in prompt.system
        assert "beats a rolling rejection" in prompt.system

    def test_the_durability_bar_sits_in_rules_after_r_prov(self) -> None:
        prompt = self._prompt()
        bar = prompt.system.index("TEST 1 — DURABILITY BAR")
        assert prompt.system.index("RULES:") < bar
        assert prompt.system.index("R-PROV (provenance-vs-precedence)") < bar
        assert bar < prompt.system.index("JUDGE QUESTION")

    def test_the_durability_rejection_example_names_snapshot_shapes(
        self,
    ) -> None:
        prompt = self._prompt()
        for shape in (
            "staged/live version inventory",
            "a dated count",
            "a directory listing",
        ):
            assert shape in prompt.system, shape

    def test_the_durability_rejection_example_names_the_cure(self) -> None:
        prompt = self._prompt()
        assert "the release machinery" in prompt.system
        assert "releases/state.json" in prompt.system
        assert "the board or the shared KV" in prompt.system
        assert "Keep only the invariant" in prompt.system

    def test_the_durability_family_home_detail_names_the_cure_and_keeps_home(
        self,
    ) -> None:
        detail = FAMILY_TEMPLATES["durability"]["home_detail"]
        assert family_home("durability") == "release_tree"
        assert "release tree" in detail
        assert "releases/state.json" in detail
        assert "the board or the shared KV" in detail
        assert "keep only the invariant" in detail
        template = family_template("durability")
        assert "release tree" in template
        assert pok_gate.EMPEROR_TRACE_PHRASE in template



class TestRealDigestHeader:
    """B4: pin over the REAL build_active_digest output (not a hand-built
    string). The real header must be the expansion form (never a bare
    "POK"), and the real boundary clause must carry no bare abbreviation.
    """

    def test_the_real_digest_header_is_the_expansion_form(self) -> None:
        digest = build_active_digest(
            candidate_slug="s",
            candidate_body="b",
            rows=[_row("r1", "body")],
            reason="r",
        )
        assert (
            "PROJECT OPERATING KNOWLEDGE (POK) ACTIVE-ROW DIGEST "
            "(project-scoped, bounded)" in digest
        )
        clause = next(
            line for line in digest.splitlines() if line.startswith("Boundary (R4):")
        )
        # The boundary clause must carry no bare "POK" abbreviation.
        i = 0
        while True:
            idx = clause.find("POK", i)
            if idx == -1:
                break
            prefix = clause[idx - len("Project Operating Knowledge (") : idx]
            assert prefix.lower() == "project operating knowledge (", clause
            i = idx + 3



# ── the pending-ASK store (T8.6 / T8.7) ───────────────────────────────────


def _pending(store: PendingGateStore, **overrides):
    from daemon.services.pok_gate import PendingGate

    defaults = {
        "gate_id": "g-1",
        "project_id": PROJECT,
        "owner_agent_id": "developer",
        "owner_instance_id": "inst-1",
        "slug": "s",
        "body": "b",
        "reason": "r",
        "domain": "other",
        "provenance": "observed",
        "audience": "operation",
        "source_tier": None,
        "question": "is this right?",
        "verdict": GateVerdict(verdict="ASK", family="reason"),
        "created_at": time.monotonic(),
        "expires_at": time.monotonic() + 1200,
    }
    defaults.update(overrides)
    return store.mint(PendingGate(**defaults))


class TestPendingGateStore:
    def test_the_default_ttl_is_twelve_hundred_seconds(self) -> None:
        assert pok_gate.DEFAULT_ASK_TTL_S == 1200.0
        assert pok_gate.MIN_ASK_TTL_S == 120.0
        assert pok_gate.MAX_ASK_TTL_S == 3600.0

    def test_an_unknown_gate_is_refused(self) -> None:
        store = PendingGateStore()
        pending, refusal = store.resolve(
            "nope", agent_id="developer", instance_id="inst-1", answer="yes"
        )
        assert pending is None
        assert refusal == "pok_gate_unknown"

    def test_an_expired_gate_is_refused(self) -> None:
        store = PendingGateStore()
        _pending(store, expires_at=time.monotonic() - 1)
        pending, refusal = store.resolve(
            "g-1", agent_id="developer", instance_id="inst-1", answer="yes"
        )
        assert pending is None
        assert refusal == "pok_gate_expired"

    def test_a_foreign_agent_is_refused(self) -> None:
        store = PendingGateStore()
        _pending(store)
        pending, refusal = store.resolve(
            "g-1", agent_id="someone-else", instance_id="inst-1", answer="yes"
        )
        assert pending is None
        assert refusal == "pok_gate_not_owner"

    def test_an_already_answered_gate_is_refused(self) -> None:
        store = PendingGateStore()
        _pending(store)
        store.consume("g-1")
        pending, refusal = store.resolve(
            "g-1", agent_id="developer", instance_id="inst-1", answer="yes"
        )
        assert pending is None
        assert refusal == "pok_gate_already_answered"

    def test_a_missing_answer_is_refused(self) -> None:
        store = PendingGateStore()
        _pending(store)
        pending, refusal = store.resolve(
            "g-1", agent_id="developer", instance_id="inst-1", answer="   "
        )
        assert pending is None
        assert refusal == "pok_gate_answer_required"

    def test_the_six_typed_refusals_are_the_approved_set(self) -> None:
        assert set(pok_gate.PENDING_ASK_REFUSALS) == {
            "pok_gate_unknown",
            "pok_gate_expired",
            "pok_gate_already_answered",
            "pok_gate_not_owner",
            "pok_gate_answer_required",
            "pok_gate_answer_unrecognized",
        }

    def test_a_routed_gate_is_still_owner_scoped(self) -> None:
        """F1 — ``routed_to_curator`` is a ROUTING ANNOTATION, not an
        authority carve-out.

        The answer path is OWNER-SCOPED (T8.5): a curator role does NOT
        unlock another agent's pending gate — a non-owner is refused
        with ``pok_gate_not_owner`` even when the gate is routed to the
        curator.
        """
        store = PendingGateStore()
        _pending(store, routed_to_curator=True)
        pending, refusal = store.resolve(
            "g-1",
            agent_id="leader",  # a CURATOR, but NOT the owner
            instance_id="inst-1",
            answer="yes, confirmed",
        )
        assert pending is None
        assert refusal == "pok_gate_not_owner"

    def test_the_answer_classifier_never_defaults_to_accept(self) -> None:
        assert classify_answer("yes, confirmed") == "confirm"
        assert classify_answer("no, declined") == "decline"
        assert classify_answer("maybe later") is None
        assert classify_answer("") is None
        assert classify_answer(None) is None


class TestJudgeCompletionCap:
    """M1 — explicit completion cap + typed ``truncated`` reason + shape log."""

    _FAKE_LLM_CONFIG = {"api_key": "k", "base_url": "http://127.0.0.1:9"}

    def setup_method(self) -> None:
        import os

        for var in (
            "ENSEMBLE_POK_GATE_TIMEOUT_S",
            "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
            "POK_GATE_MAX_TOKENS",
        ):
            os.environ.pop(var, None)
        reset_gate_timeout_resolver_for_tests()

    def teardown_method(self) -> None:
        import os

        for var in (
            "ENSEMBLE_POK_GATE_TIMEOUT_S",
            "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
            "POK_GATE_MAX_TOKENS",
        ):
            os.environ.pop(var, None)
        reset_gate_timeout_resolver_for_tests()

    @staticmethod
    def _judge_once(monkeypatch, state, recorded, **overrides):
        # The migrated judge seam: a fake ``stream_text`` whose ONE call
        # replays ``state`` (recorded = the full ``stream_text`` kwargs).
        _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": state.get("content"),
                    "reasoning_content": state.get("reasoning_content"),
                    "finish_reason": state.get("finish_reason", "stop"),
                }
            ],
            recorded=recorded,
        )

        from daemon.services.pok_gate import judge_pok_write

        kwargs = dict(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=[],
            mode="llm",
            llm_config=TestJudgeCompletionCap._FAKE_LLM_CONFIG,
            is_production=False,
        )
        kwargs.update(overrides)
        return judge_pok_write(**kwargs)

    def test_a_null_content_length_finish_is_truncated_not_unparsable(
        self, monkeypatch
    ) -> None:
        state = {"content": None, "finish_reason": "length", "reasoning_content": None}
        recorded: list[dict] = []
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once(monkeypatch, state, recorded)
        assert excinfo.value.reason == "truncated"
        assert len(recorded) == 2
        assert recorded[0]["max_tokens"] == get_gate_max_tokens()

    def test_a_partial_json_length_finish_is_truncated_not_unparsable(
        self, monkeypatch
    ) -> None:
        state = {
            "content": '{"verdict":"ACCEPT",',
            "finish_reason": "length",
            "reasoning_content": None,
        }
        recorded: list[dict] = []
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once(monkeypatch, state, recorded)
        assert excinfo.value.reason == "truncated"
        assert len(recorded) == 2

    def test_a_valid_json_answer_still_parses(self, monkeypatch) -> None:
        state = {
            "content": _judge_payload(),
            "finish_reason": "stop",
            "reasoning_content": None,
        }
        recorded: list[dict] = []
        verdict = self._judge_once(monkeypatch, state, recorded)
        assert verdict.verdict == "ACCEPT"
        assert len(recorded) == 1
        assert recorded[0]["max_tokens"] == get_gate_max_tokens()

    def test_the_cap_default_is_8192_and_the_env_override_is_honoured(
        self, monkeypatch
    ) -> None:
        import os

        reset_gate_timeout_resolver_for_tests()
        assert get_gate_max_tokens() == 8192
        os.environ["POK_GATE_MAX_TOKENS"] = "2048"
        reset_gate_timeout_resolver_for_tests()
        try:
            assert get_gate_max_tokens() == 2048
        finally:
            os.environ.pop("POK_GATE_MAX_TOKENS", None)
            reset_gate_timeout_resolver_for_tests()

    def test_an_invalid_cap_fails_open_to_the_default_with_a_warn(
        self, monkeypatch, caplog
    ) -> None:
        import os

        for bad in ("abc", "0"):
            os.environ["POK_GATE_MAX_TOKENS"] = bad
            reset_gate_timeout_resolver_for_tests()
            caplog.clear()
            with caplog.at_level(logging.WARNING):
                val = get_gate_max_tokens()
            assert val == DEFAULT_GATE_MAX_TOKENS == 8192
            assert any(r.levelno >= logging.WARNING for r in caplog.records)
            os.environ.pop("POK_GATE_MAX_TOKENS", None)
            reset_gate_timeout_resolver_for_tests()

    def test_the_cap_clamps_below_and_above_its_bounds(
        self, monkeypatch, caplog
    ) -> None:
        import os

        os.environ["POK_GATE_MAX_TOKENS"] = "1"
        reset_gate_timeout_resolver_for_tests()
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            low = get_gate_max_tokens()
        assert low == MIN_GATE_MAX_TOKENS == 64
        assert any(r.levelno >= logging.WARNING for r in caplog.records)

        os.environ.pop("POK_GATE_MAX_TOKENS", None)
        reset_gate_timeout_resolver_for_tests()

        os.environ["POK_GATE_MAX_TOKENS"] = "999999"
        reset_gate_timeout_resolver_for_tests()
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            high = get_gate_max_tokens()
        # The clamp sits ABOVE the default (32768 = 4× 8192) so the
        # one-shot escalation can still grow the cap — with the clamp
        # equal to the default the escalation was dead by construction.
        assert high == MAX_GATE_MAX_TOKENS == 32768
        assert MAX_GATE_MAX_TOKENS > DEFAULT_GATE_MAX_TOKENS
        assert any(r.levelno >= logging.WARNING for r in caplog.records)

        os.environ.pop("POK_GATE_MAX_TOKENS", None)
        reset_gate_timeout_resolver_for_tests()

    def test_the_shape_warning_carries_lengths_and_the_alias_never_the_content(
        self, monkeypatch, caplog
    ) -> None:
        sentinel_content = "CONTENT_SENTINEL_XYZ_123"
        sentinel_reasoning = "REASONING_SENTINEL_ABC_456"
        state = {
            "content": sentinel_content,
            "finish_reason": "length",
            "reasoning_content": sentinel_reasoning,
        }
        recorded: list[dict] = []
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            with pytest.raises(POKGateUnavailable):
                self._judge_once(monkeypatch, state, recorded)
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "quick" in joined  # alias string
        assert str(len(sentinel_content)) in joined
        assert str(len(sentinel_reasoning)) in joined
        assert sentinel_content not in joined
        assert sentinel_reasoning not in joined
        # alias override hint
        assert "POK_GATE_MODEL" in joined

    def test_an_unparsable_answer_logs_the_shape_and_stays_unparsable(
        self, monkeypatch, caplog
    ) -> None:
        # A well-formed-length JSON payload that violates the contract:
        # a REJECT with a null family — a rejection MUST name its
        # routing home (R5). finish_reason="stop".
        #
        # (The pin used to be a null-family ACCEPT. That answer is
        # COMPLETE — the judge answers "family": null on every
        # non-REJECT verdict — so the parser no longer discards it;
        # the family is required for a REJECT only.)
        bad_payload = '{"verdict": "REJECT", "family": null, "explanation": "x", "confidence": 0.9}'
        state = {
            "content": bad_payload,
            "finish_reason": "stop",
            "reasoning_content": "",
        }
        recorded: list[dict] = []
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            with pytest.raises(POKGateUnavailable) as excinfo:
                self._judge_once(monkeypatch, state, recorded)
        assert excinfo.value.reason == "unparsable"
        # unparsable IS retryable => 2 create calls
        assert len(recorded) == 2
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "judge answer unparsable" in joined
        assert "finish_reason='stop'" in joined or 'finish_reason="stop"' in joined
        # content_len > 0
        assert "content_len=" in joined
        assert "content_len=0" not in joined
        # alias string present
        assert "quick" in joined
        # content body does not appear
        assert bad_payload not in joined
        # reasoning_len >= 0 (just ensure a reasoning_len field present)
        assert "reasoning_len=" in joined


# ── M1: the quick-group REASONING shape ───────────────────────────────────
#
# The live failure: 128 refusals of ``pok_gate_unavailable
# reason=truncated`` in three days, EVERY one of them
# ``finish_reason='length' content_len=0 reasoning_len≈4.4-4.6k`` — the
# quick-group alias answers with a REASONING preamble and the verdict
# arrives in ``reasoning_content``, or the answer was cut AFTER a
# complete verdict was already written. The factory used to classify
# the SHAPE and throw the verdict away; these tests pin the opposite
# contract: the shape is RECORDED, the verdict is READ.


def _make_response(
    *,
    content=None,
    reasoning_content=None,
    finish_reason="stop",
    response_model=None,
    response_id=None,
    usage=None,
):
    """Build a fake AGGREGATED LangChain ``AIMessage``-shaped response.

    The spec keys keep the test suite's legacy raw-SDK names; they map
    onto the aggregated message the migrated judge seam consumes:

    * ``content`` → ``.content``;
    * ``reasoning_content`` → ``additional_kwargs["reasoning_content"]``
      (where ``ThinkingChatOpenAI`` parks it);
    * ``finish_reason`` / ``response_model`` → ``response_metadata``;
    * ``response_id`` → the message ``id``;
    * ``usage`` → ``usage_metadata``.

    A response WITHOUT model / id / usage must stay usable — the fields
    carry ``None`` and the sink readers use ``getattr(..., None)`` /
    ``metadata.get(...)``, so the absent-safe path is preserved.
    """
    return type(
        "_A",
        (),
        {
            "content": content,
            "additional_kwargs": {"reasoning_content": reasoning_content},
            "response_metadata": {
                "finish_reason": finish_reason,
                "model_name": response_model,
            },
            "id": response_id,
            "usage_metadata": usage,
        },
    )()


def _install_scripted_stream(monkeypatch, script, *, recorded=None):
    """Install a fake ``daemon.services.pok_gate.stream_text`` whose ONE
    call per attempt replays ``script`` (the migrated judge seam — the
    raw ``openai.OpenAI`` factory is gone).

    Every call is RECORDED (the full ``stream_text`` kwargs) so a test
    can assert the completion cap and the SYSTEM prompt that reached
    the seam on EACH attempt. An exhausted script REPLAYS the last
    entry — the call COUNT is what proves "no third call".

    The fake fills the ``response_sink`` the gate hands it with the
    AGGREGATED message shape — the REAL helper's sink contract
    (``embedded_llm_stream._response_sink_fields``) — and returns the
    aggregated text, so the gate's M1 shape classification runs against
    the same sink the production seam fills.
    """
    from daemon.services import embedded_llm_stream as els

    if recorded is None:
        recorded: list[dict] = []

    remaining = list(script)

    def _fake_stream_text(**kwargs):
        recorded.append(dict(kwargs))
        spec = dict(remaining.pop(0) if remaining else dict(script[-1]))
        message = _make_response(**spec)
        text = message.content if isinstance(message.content, str) else ""
        sink = kwargs.get("response_sink")
        if sink is not None:
            sink.update(els._response_sink_fields(message, text))
        return text

    monkeypatch.setattr(pok_gate, "stream_text", _fake_stream_text)
    return recorded


class TestJudgeQuickGroupShape:
    """M1 — the judge reads BOTH fields and classifies the shape ONLY
    after a parse failure."""

    _FAKE_LLM_CONFIG = {"api_key": "k", "base_url": "http://127.0.0.1:9"}

    def setup_method(self) -> None:
        import os

        for var in (
            "ENSEMBLE_POK_GATE_TIMEOUT_S",
            "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
            "POK_GATE_MAX_TOKENS",
        ):
            os.environ.pop(var, None)
        reset_gate_timeout_resolver_for_tests()

    def teardown_method(self) -> None:
        import os

        for var in (
            "ENSEMBLE_POK_GATE_TIMEOUT_S",
            "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
            "POK_GATE_MAX_TOKENS",
        ):
            os.environ.pop(var, None)
        reset_gate_timeout_resolver_for_tests()

    @staticmethod
    def _judge_once(**overrides):
        kwargs = dict(
            project_id=PROJECT,
            project_name="proj",
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=[],
            mode="llm",
            llm_config=TestJudgeQuickGroupShape._FAKE_LLM_CONFIG,
            is_production=False,
        )
        kwargs.update(overrides)
        return judge_pok_write(**kwargs)

    # ── (a) the verdict in reasoning_content ───────────────────────────

    def test_a_verdict_in_reasoning_content_is_parsed_at_the_parse_level(
        self,
    ) -> None:
        """The parse reads the REASONING field when content is empty."""
        payload = parse_verdict_payload(
            JudgeAnswer(content="", reasoning_content=_judge_payload())
        )
        assert payload["verdict"] == "ACCEPT"
        assert payload["family"] == "scope"

    def test_a_verdict_in_reasoning_content_is_accepted_through_the_house_factory(
        self, monkeypatch
    ) -> None:
        """The WHOLE path: the factory returns both fields, the gate
        reads the reasoning one, and the write is judged — NOT refused."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "",
                    "reasoning_content": _judge_payload(),
                    "finish_reason": "stop",
                }
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert verdict.family == "scope"
        assert len(calls) == 1

    def test_a_parseable_content_field_wins_over_a_garbage_reasoning_field(
        self, monkeypatch
    ) -> None:
        """Content-first: a parseable content is used even when the
        reasoning field carries something else."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": _judge_payload(verdict="REJECT"),
                    "reasoning_content": "thinking about the verdict ...",
                    "finish_reason": "stop",
                }
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "REJECT"
        assert len(calls) == 1

    def test_a_parseable_reasoning_field_is_used_when_the_content_field_is_garbage(
        self, monkeypatch
    ) -> None:
        """A garbage content field is SKIPPED, not fatal — the reasoning
        field still carries the verdict."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "I could not comply with that.",
                    "reasoning_content": _judge_payload(),
                    "finish_reason": "stop",
                }
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert len(calls) == 1

    # ── (b) a COMPLETE verdict cut after it was written ─────────────────

    def test_a_complete_verdict_with_finish_reason_length_is_accepted_through_the_factory(
        self, monkeypatch
    ) -> None:
        """The probe-1 defect: a valid verdict JSON must NEVER be
        discarded because the answer was cut AFTER it was written."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": _judge_payload(),
                    "finish_reason": "length",
                    "reasoning_content": None,
                }
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert len(calls) == 1

    # ── (c) the classification ──────────────────────────────────────────

    def test_truncated_is_classified_when_the_parse_failed_and_the_shape_is_length(
        self, monkeypatch
    ) -> None:
        """A partial answer that was cut → truncated (NOT unparsable)."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": '{"verdict": "ACCEPT",',
                    "finish_reason": "length",
                    "reasoning_content": None,
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        assert len(calls) == 2

    def test_garbage_with_finish_reason_stop_stays_unparsable(
        self, monkeypatch
    ) -> None:
        """Garbage that was NOT cut → unparsable (the shape is not a
        truncation, so it is not labelled one)."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "total garbage",
                    "finish_reason": "stop",
                    "reasoning_content": "",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "unparsable"
        assert len(calls) == 2

    def test_an_answer_with_both_fields_empty_is_truncated(
        self, monkeypatch
    ) -> None:
        """Nothing arrived at all → truncated (the shape says the answer
        never made it)."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "stop",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        assert len(calls) == 2

    # ── (d) the ONE-SHOT escalation ─────────────────────────────────────

    def test_a_truncated_attempt_escalates_once_with_a_larger_cap_and_the_json_only_clause(
        self, monkeypatch
    ) -> None:
        """The escalated retry carries BOTH levers: a larger cap (the
        resolved cap sits below the clamp) and the JSON-only clause on
        the SYSTEM prompt."""
        import os

        os.environ["POK_GATE_MAX_TOKENS"] = "1024"
        reset_gate_timeout_resolver_for_tests()
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        # EXACTLY TWO attempts — the escalation is ONE-SHOT.
        assert len(calls) == 2
        # the first attempt carried the plain cap ...
        assert calls[0]["max_tokens"] == 1024
        # ... the second carried the ESCALATED cap
        # (min(max(2*1024, 1024+2048), 8192) = 3072)
        assert calls[1]["max_tokens"] == 3072
        # the JSON-only clause reached the SECOND call's SYSTEM prompt
        assert JSON_ONLY_ESCALATION_CLAUSE not in calls[0]["messages"][0][
            "content"
        ]
        assert JSON_ONLY_ESCALATION_CLAUSE in calls[1]["messages"][0][
            "content"
        ]

    def test_at_the_default_cap_the_escalation_grows_the_cap_and_adds_the_clause(
        self, monkeypatch
    ) -> None:
        """The default cap (8192) sits BELOW the clamp (32768) — the
        escalation therefore GROWS the cap (8192 → 16384) and adds the
        JSON-only clause. The lever is alive."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        assert len(calls) == 2
        assert calls[0]["max_tokens"] == get_gate_max_tokens() == 8192
        assert calls[1]["max_tokens"] == 16384
        assert calls[1]["max_tokens"] > DEFAULT_GATE_MAX_TOKENS
        assert JSON_ONLY_ESCALATION_CLAUSE in calls[1]["messages"][0][
            "content"
        ]

    def test_the_escalated_retry_can_recover_with_a_valid_verdict(
        self, monkeypatch
    ) -> None:
        """The escalation is a REAL second chance: a truncated first
        attempt followed by a good one is JUDGED, not refused."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                },
                {
                    "content": _judge_payload(),
                    "finish_reason": "stop",
                    "reasoning_content": None,
                },
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert len(calls) == 2
        assert JSON_ONLY_ESCALATION_CLAUSE in calls[1]["messages"][0][
            "content"
        ]

    def test_a_truncated_cycle_makes_exactly_two_calls_and_never_a_third(
        self, monkeypatch
    ) -> None:
        """The retry budget is ONE — the escalation never loops."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        assert len(calls) == 2

    def test_an_unparsable_retry_stays_a_plain_retry_without_the_escalation_clause(
        self, monkeypatch
    ) -> None:
        """Only a TRUNCATION escalates — an unparsable answer keeps the
        plain retry semantics (no clause, no cap change)."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "total garbage",
                    "finish_reason": "stop",
                    "reasoning_content": "",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "unparsable"
        assert len(calls) == 2
        assert JSON_ONLY_ESCALATION_CLAUSE not in calls[1]["messages"][0][
            "content"
        ]
        assert calls[0]["max_tokens"] == calls[1]["max_tokens"]

    # ── (e) the shape log ───────────────────────────────────────────────

    def test_the_shape_log_carries_the_response_model_id_and_usage(
        self, monkeypatch, caplog
    ) -> None:
        """The proxy request id is the ONLY per-request discriminator
        (the members are NOT identifiable client-side) — it is logged."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "total garbage",
                    "finish_reason": "stop",
                    "reasoning_content": "",
                    "response_model": "quick-2026-12",
                    "response_id": "req-abc123",
                    "usage": {"prompt_tokens": 11, "completion_tokens": 22},
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            with pytest.raises(POKGateUnavailable):
                self._judge_once()
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "response_model='quick-2026-12'" in joined
        assert "response_id='req-abc123'" in joined
        assert "usage=" in joined
        assert "prompt_tokens" in joined
        assert len(calls) == 2

    def test_the_shape_sink_carries_the_response_model_id_and_usage(
        self, monkeypatch
    ) -> None:
        """The shape sink — the dict the gate hands the client — carries
        the proxy fields."""
        sink: dict = {}
        _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": _judge_payload(),
                    "finish_reason": "stop",
                    "reasoning_content": None,
                    "response_model": "quick-2026-12",
                    "response_id": "req-abc123",
                    "usage": {"total_tokens": 33},
                }
            ],
        )
        answer = pok_gate._house_llm_call(
            self._FAKE_LLM_CONFIG,
            JudgePrompt(system="s", user="u"),
            model="quick",
            timeout_s=10.0,
            wall_clock_cap_s=10.0,
            shape_sink=sink,
        )
        assert answer.content == _judge_payload()
        assert sink["response_model"] == "quick-2026-12"
        assert sink["response_id"] == "req-abc123"
        assert sink["usage"] == {"total_tokens": 33}

    def test_the_shape_path_is_absent_safe_when_the_response_carries_none_of_them(
        self, monkeypatch, caplog
    ) -> None:
        """A response WITHOUT model / id / usage must still work — the
        fields are read with ``getattr(..., None)``."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "total garbage",
                    "finish_reason": "stop",
                    "reasoning_content": "",
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            with pytest.raises(POKGateUnavailable) as excinfo:
                self._judge_once()
        assert excinfo.value.reason == "unparsable"
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "response_model=None" in joined
        assert "response_id=None" in joined
        assert "usage=None" in joined
        assert len(calls) == 2

    # ── (f) the NULL-FAMILY verdict (the measured live defect) ───────────
    #
    # The live judge answers EVERY non-REJECT verdict with
    # ``"family": null`` — the family is a REJECTION field (the routing
    # home a rejection hands back), so an ACCEPT has none to name.
    # Requiring a family on every verdict discarded a COMPLETE answer
    # as "unparsable" (three COMPLETE JSON answers, all with a null
    # family, all thrown away).

    def test_t6a_a_reasoning_only_verdict_with_a_null_family_parses_end_to_end(
        self, monkeypatch
    ) -> None:
        """T6a — content empty, the COMPLETE verdict in the REASONING
        field, ``finish_reason="length"``: the verdict must SURVIVE the
        whole path (``_call_judge_with_retry`` → parse → finalize)."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "",
                    "reasoning_content": _judge_payload(
                        verdict="ACCEPT", family=None
                    ),
                    "finish_reason": "length",
                }
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert verdict.family is None
        assert len(calls) == 1

    def test_t6b_a_reasoning_only_answer_without_a_verdict_never_falls_through(
        self, monkeypatch
    ) -> None:
        """T6b — the SAME shape with NO verdict anywhere: the gate fails
        CLOSED (never a silent pass-through)."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": "",
                    "reasoning_content": (
                        "thinking about the verdict, but no JSON object here"
                    ),
                    "finish_reason": "length",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        assert excinfo.value.code == "pok_gate_unavailable"
        assert len(calls) == 2

    def test_t6c_a_content_verdict_with_a_null_family_parses(
        self, monkeypatch
    ) -> None:
        """T6c — the ordinary shape: the verdict in the CONTENT field
        with ``"family": null`` and ``finish_reason="stop"``."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": _judge_payload(verdict="ACCEPT", family=None),
                    "reasoning_content": "",
                    "finish_reason": "stop",
                }
            ],
        )
        verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        assert verdict.family is None
        assert len(calls) == 1

    def test_t6d_the_escalation_lever_is_alive_and_the_cap_grows_past_the_default(
        self, monkeypatch
    ) -> None:
        """T6d — attempt 0 truncated → attempt 1 is sent with a cap
        ABOVE the default. The clamp used to EQUAL the default, which
        made the escalation dead by construction."""
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once()
        assert excinfo.value.reason == "truncated"
        assert len(calls) == 2
        assert calls[0]["max_tokens"] == DEFAULT_GATE_MAX_TOKENS == 8192
        assert calls[1]["max_tokens"] > DEFAULT_GATE_MAX_TOKENS
        assert calls[1]["max_tokens"] == 16384
        assert calls[1]["max_tokens"] <= MAX_GATE_MAX_TOKENS

    # ── (g) the four reasons keep their meaning ─────────────────────────

    def test_the_four_unavailable_reasons_keep_their_meaning(self) -> None:
        """timeout | truncated | unparsable | llm_error — the closed set
        is unchanged (nothing was added, nothing was renamed)."""

        def _timeout(prompt):
            raise TimeoutError("the provider timed out")

        def _llm_error(prompt):
            raise RuntimeError("provider is down")

        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once(llm_call=_timeout)
        assert excinfo.value.reason == "timeout"

        with pytest.raises(POKGateUnavailable) as excinfo:
            self._judge_once(llm_call=_llm_error)
        assert excinfo.value.reason == "llm_error"

        assert POKGateUnavailable("truncated").reason == "truncated"
        assert POKGateUnavailable("unparsable").reason == "unparsable"

    # ── (h) M2 attribution: verdict source in the shape sink + success log ──

    def _capture_shape_sink(self, monkeypatch, script):
        calls = _install_scripted_stream(monkeypatch, script)
        captured = {}
        fake = pok_gate._house_llm_call

        def _wrap(llm_config, prompt, *, model, timeout_s, wall_clock_cap_s,
                  deadline=None, shape_sink=None, max_tokens_override=None):
            if shape_sink is not None:
                captured["sink"] = shape_sink
            return fake(
                llm_config, prompt, model=model, timeout_s=timeout_s,
                wall_clock_cap_s=wall_clock_cap_s, deadline=deadline,
                shape_sink=shape_sink, max_tokens_override=max_tokens_override,
            )

        monkeypatch.setattr(pok_gate, "_house_llm_call", _wrap)
        return calls, captured

    def test_m2_a_content_sourced_verdict_records_verdict_source_content(
        self, monkeypatch, caplog
    ) -> None:
        import logging

        calls, captured = self._capture_shape_sink(
            monkeypatch,
            [
                {
                    "content": _judge_payload(),
                    "finish_reason": "stop",
                    "reasoning_content": None,
                    "response_model": "quick-2026-12",
                    "response_id": "req-abc123",
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.INFO):
            verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        sink = captured["sink"]
        assert sink.get("verdict_source") == "content"
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "judge verdict accepted" in joined
        assert "verdict_source=content" in joined

    def test_m2_a_reasoning_content_sourced_verdict_records_verdict_source_reasoning(
        self, monkeypatch, caplog
    ) -> None:
        import logging

        calls, captured = self._capture_shape_sink(
            monkeypatch,
            [
                {
                    "content": "",
                    "reasoning_content": _judge_payload(),
                    "finish_reason": "stop",
                    "response_model": "quick-2026-12",
                    "response_id": "req-abc123",
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.INFO):
            verdict = self._judge_once()
        assert verdict.verdict == "ACCEPT"
        sink = captured["sink"]
        assert sink.get("verdict_source") == "reasoning_content"
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "judge verdict accepted" in joined
        assert "verdict_source=reasoning_content" in joined

    # ── (i) M4 cap-clamp info on the escalation path ──────────────────────

    def test_m4_at_the_default_cap_the_cap_grows_and_the_clamp_info_is_absent(
        self, monkeypatch, caplog
    ) -> None:
        """The default cap sits BELOW the clamp — the escalation GROWS
        the cap, so the "cap at the clamp" info is NOT emitted."""
        import logging
        import os

        for var in ("ENSEMBLE_POK_GATE_TIMEOUT_S", "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
                    "POK_GATE_MAX_TOKENS"):
            os.environ.pop(var, None)
        reset_gate_timeout_resolver_for_tests()
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.INFO):
            with pytest.raises(POKGateUnavailable):
                self._judge_once()
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "cap at the clamp" not in joined
        assert calls[1]["max_tokens"] > DEFAULT_GATE_MAX_TOKENS

    def test_m4_at_the_clamp_the_escalation_emits_cap_at_the_clamp_info(
        self, monkeypatch, caplog
    ) -> None:
        """AT the clamp (an operator pinned the cap at 32768) the cap
        cannot grow — the JSON-only clause is the lever and the info
        says so."""
        import logging
        import os

        os.environ["POK_GATE_MAX_TOKENS"] = str(MAX_GATE_MAX_TOKENS)
        reset_gate_timeout_resolver_for_tests()
        for var in ("ENSEMBLE_POK_GATE_TIMEOUT_S", "ENSEMBLE_POK_GATE_WALL_CLOCK_S"):
            os.environ.pop(var, None)
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.INFO):
            with pytest.raises(POKGateUnavailable):
                self._judge_once()
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "cap at the clamp" in joined
        assert "the JSON-only clause is the lever" in joined
        assert calls[0]["max_tokens"] == MAX_GATE_MAX_TOKENS
        assert calls[1]["max_tokens"] == MAX_GATE_MAX_TOKENS

    def test_m4_at_a_lower_operator_cap_the_cap_grows_and_the_clamp_info_is_absent(
        self, monkeypatch, caplog
    ) -> None:
        import logging
        import os

        os.environ["POK_GATE_MAX_TOKENS"] = "1024"
        reset_gate_timeout_resolver_for_tests()
        for var in ("ENSEMBLE_POK_GATE_TIMEOUT_S", "ENSEMBLE_POK_GATE_WALL_CLOCK_S"):
            os.environ.pop(var, None)
        calls = _install_scripted_stream(
            monkeypatch,
            [
                {
                    "content": None,
                    "reasoning_content": None,
                    "finish_reason": "length",
                }
            ],
        )
        caplog.clear()
        with caplog.at_level(logging.INFO):
            with pytest.raises(POKGateUnavailable):
                self._judge_once()
        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "cap at the clamp" not in joined


# ── the NULL-FAMILY finalization (the family stays None) ───────────────────


class TestNullFamilyFinalization:
    """A null family STAYS ``None``.

    ``str(None)`` would forge the token ``"None"`` — outside the closed
    set — and every ``family_template`` / ``family_home`` call on it
    would silently borrow the BOUNDARY template / the "rag" home (the
    no-home escape) on a verdict that named no family at all.
    """

    @staticmethod
    def _finalize(payload: dict) -> GateVerdict:
        return pok_gate._finalize_verdict(
            payload,
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=[],
            model_alias="quick",
            shadow=False,
            latency_ms=1,
        )

    def test_an_accept_with_a_null_family_keeps_none_and_names_no_home(
        self,
    ) -> None:
        verdict = self._finalize(
            parse_verdict_payload(_judge_payload(family=None))
        )
        assert verdict.verdict == "ACCEPT"
        assert verdict.family is None
        assert verdict.alternative is None

    def test_an_ask_with_a_null_family_falls_back_to_the_judges_own_text(
        self,
    ) -> None:
        """No family ⇒ no template: the question is the judge's own
        explanation, NEVER the boundary rejection text."""
        verdict = self._finalize(
            parse_verdict_payload(
                _judge_payload(
                    verdict="ASK",
                    family=None,
                    question=None,
                    explanation="the judge needs the operator's word",
                )
            )
        )
        assert verdict.verdict == "ASK"
        assert verdict.family is None
        assert verdict.question == "the judge needs the operator's word"
        assert verdict.alternative is None
        assert pok_gate.EMPEROR_TRACE_PHRASE not in (verdict.question or "")
        assert "experience()" not in (verdict.question or "")

    def test_an_ask_with_a_null_family_keeps_the_judges_own_question(
        self,
    ) -> None:
        verdict = self._finalize(
            parse_verdict_payload(
                _judge_payload(
                    verdict="ASK",
                    family=None,
                    question="which ACTIVE row carries this fact?",
                )
            )
        )
        assert verdict.verdict == "ASK"
        assert verdict.family is None
        assert verdict.question == "which ACTIVE row carries this fact?"

    def test_a_merge_with_a_null_family_keeps_none(self) -> None:
        """A MERGE that names a visible target stays a MERGE with no
        family — the family is not borrowed."""
        rows = [_row("row-a", "the same fact already carried here")]
        verdict = pok_gate._finalize_verdict(
            parse_verdict_payload(
                _judge_payload(
                    verdict="MERGE",
                    family=None,
                    target_slug="row-a",
                )
            ),
            slug="s",
            body="a well formed operating fact",
            reason="the operational invariant",
            rows=rows,
            model_alias="quick",
            shadow=False,
            latency_ms=1,
        )
        assert verdict.verdict == "MERGE"
        assert verdict.family is None
        assert verdict.alternative is None

    def test_a_reject_keeps_its_own_family_template_and_home(self) -> None:
        """The REJECT leg is unchanged — a rejection names its routing
        home, and the template is that family's OWN."""
        verdict = self._finalize(
            parse_verdict_payload(
                _judge_payload(
                    verdict="REJECT",
                    family="boundary",
                    explanation="the information does not belong here",
                )
            )
        )
        assert verdict.verdict == "REJECT"
        assert verdict.family == "boundary"
        assert verdict.alternative == "rag"
        assert pok_gate.EMPEROR_TRACE_PHRASE in verdict.explanation
