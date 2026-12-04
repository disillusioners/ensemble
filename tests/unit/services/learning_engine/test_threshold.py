"""T3.4 — the per-batch token threshold (G3.5 / G3.9 / R3.4) + T3.7's prose pin.

THE FIVE NAMED TESTS are here VERBATIM (phase3-plan.md T3.4(e)):
``test_threshold_unarmed_never_asks`` · ``test_threshold_under_budget_implements`` ·
``test_threshold_at_or_above_budget_escalates`` ·
``test_threshold_overrun_completes_and_publishes`` ·
``test_oversized_group_escalates_via_cap_not_token_path`` — plus the
CG-11 test (G3.5 vi) and the live-override test (R3.4).

WHAT MAKES EACH PIN RED
-----------------------
* the predicate — ``(threshold > 0) AND (batch_tokens >= threshold)``:
  an ``OR`` arm, a dropped ``threshold > 0`` conjunct (unarmed ⇒ ``0 >=
  0`` escalates) or a ``>`` instead of ``>=`` (the AT case stops
  escalating) each RED a named test;
* the cap path — the oversized-group reason is
  ``group_exceeds_batch_cap`` and is reached even when the knob is
  UNARMED; routing it through the token path (or letting the token
  reason win when both bind) is RED;
* CG-11 — ``record_escalated`` must NOT touch the carry-over; charging
  A's escalation tokens to B's predicted value is RED;
* the live read — a CACHED reader returns the stale default on the
  second call; that is RED here (R3.4);
* G3.9 — the registry entry's shape mirrors the sibling
  ``limits.metrics_cardinality_cap`` and the Field description is the
  plan's docstring character-for-character;
* T3.7 — the three prose census sites state the REAL count (derived
  from ``len(MANAGED_KEYS)`` at test time, so a future key that does
  not update the prose is RED).

HERMETIC SUBSTRATE (disclosed): the live-override tests build ONE
in-memory SQLite engine per test (``create_engine("sqlite://")`` — the
``sqlite3`` driver) holding only the ``app_settings`` table, and write
through the REAL ``SettingsService`` — the same store the reader
consults. No file DB, no PG, no daemon.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from daemon.config import LimitsConfig
from daemon.models.app_settings import AppSetting
from daemon.services import settings_service
from daemon.services.learning_engine import threshold as th
from daemon.services.settings_service import MANAGED_KEYS, SettingsService

REPO_ROOT = Path(__file__).resolve().parents[4]
PLAN = REPO_ROOT / ".agents" / "shared" / "planning" / "learning-engine" / "phase3-plan.md"

BUDGET = 10_000


# ── THE FIVE NAMED TESTS (T3.4(e), verbatim names) ────────────────────────


def test_threshold_unarmed_never_asks() -> None:
    """(i) B == 0 ⇒ implements, never asks — whatever the prediction.

    RED when the ``threshold > 0`` conjunct is dropped (``0 >= 0`` ⇒ the
    default posture escalates EVERY batch)."""
    decision = th.evaluate_gate(threshold=0, predicted_tokens=1_000_000)
    assert decision.escalate is False
    assert decision.implements is True
    assert decision.reason is None
    assert decision.armed is False
    assert decision.queue_blocked is False
    # …and the predicate agrees at the boundary the mutation would flip.
    assert th.escalates(threshold=0, batch_tokens=0) is False
    assert th.escalates(threshold=0, batch_tokens=10**12) is False


def test_threshold_under_budget_implements() -> None:
    """(ii) B > 0 and predicted < B ⇒ implements, never asks — one token
    under the budget included. RED when ``>=`` becomes ``>`` ONLY in the
    wrong direction (a ``<=`` would escalate the under-budget batch)."""
    for predicted in (0, 1, 9_999):
        decision = th.evaluate_gate(threshold=BUDGET, predicted_tokens=predicted)
        assert decision.escalate is False, predicted
        assert decision.implements is True
        assert decision.reason is None
        assert decision.armed is True


def test_threshold_at_or_above_budget_escalates() -> None:
    """(iii) B > 0 and predicted >= B ⇒ ESCALATES; the FIFO is left and
    the queue is NOT blocked. RED when ``>=`` becomes ``>`` (the AT
    case, 10_000, stops escalating) or when the decision grows a queue
    block. The QUEUE SEMANTICS ARE P5's — this pins only that the gate's
    DECISION does not block."""
    for predicted in (BUDGET, BUDGET + 1, 10 * BUDGET):
        decision = th.evaluate_gate(threshold=BUDGET, predicted_tokens=predicted)
        assert decision.escalate is True, predicted
        assert decision.implements is False
        assert decision.leaves_fifo is True
        assert decision.queue_blocked is False
        assert decision.reason == th.REASON_TOKEN_BUDGET == "predicted_tokens_at_or_over_budget"


def test_threshold_overrun_completes_and_publishes() -> None:
    """(iv) overrun: predicted < B ⇒ the batch COMPLETES; the actual >= B
    is PUBLISHED and the NEXT gate uses the ACTUAL. RED when the tracker
    stops carrying the actual forward (the next gate would evaluate the
    fresh 500 and implement) or stops publishing the overrun."""
    tracker = th.BatchGateTracker()
    gate = th.evaluate_gate(threshold=BUDGET, predicted_tokens=9_000)
    assert gate.implements is True  # the batch is auto-implemented and RUNS
    fact = tracker.record_implemented(
        batch_id="A", predicted_tokens=9_000, actual_tokens=12_000, threshold=BUDGET
    )
    # …the overrun is published…
    assert fact is not None
    assert (fact.batch_id, fact.predicted_tokens, fact.actual_tokens) == ("A", 9_000, 12_000)
    assert fact.over_by_tokens == 2_000
    assert tracker.overruns == (fact,)
    # …and the NEXT gate uses the ACTUAL, not a fresh prediction.
    assert tracker.predicted_for_next_gate(fresh_prediction=500) == 12_000
    next_gate = th.evaluate_gate(
        threshold=BUDGET, predicted_tokens=tracker.predicted_for_next_gate(500)
    )
    assert next_gate.escalate is True
    # A NON-overrun implemented batch carries its actual forward too, and
    # publishes nothing (RED if every implemented batch were an overrun).
    assert (
        tracker.record_implemented(
            batch_id="B", predicted_tokens=12_000, actual_tokens=3_000, threshold=BUDGET
        )
        is None
    )
    assert len(tracker.overruns) == 1
    assert tracker.predicted_for_next_gate(fresh_prediction=500) == 3_000


def test_oversized_group_escalates_via_cap_not_token_path() -> None:
    """(v) a group over the <=40-action cap escalates with reason
    ``group_exceeds_batch_cap`` — NEVER through the token path. RED when
    the cap check is dropped (41 actions, B=0 ⇒ implements), when the
    cap is checked only when armed, or when the token reason wins while
    both bind."""
    # Unarmed knob — the cap still binds.
    unarmed = th.evaluate_gate(threshold=0, predicted_tokens=1, group_action_count=41)
    assert unarmed.escalate is True
    assert unarmed.reason == th.REASON_GROUP_CAP == "group_exceeds_batch_cap"
    assert unarmed.queue_blocked is False
    # At the cap is fine; one over is not.
    assert th.evaluate_gate(threshold=0, predicted_tokens=1, group_action_count=40).implements
    # …and the two escalation reasons stay DISTINGUISHABLE…
    token_path = th.evaluate_gate(threshold=100, predicted_tokens=100, group_action_count=5)
    assert token_path.escalate is True
    assert token_path.reason == th.REASON_TOKEN_BUDGET
    assert token_path.reason != unarmed.reason
    assert {token_path.reason, unarmed.reason} == {
        th.REASON_TOKEN_BUDGET,
        th.REASON_GROUP_CAP,
    }
    # …even when BOTH bind: the cap reason wins (it is structural), so
    # a reader can always tell WHY a batch escalated.
    both = th.evaluate_gate(threshold=100, predicted_tokens=5_000, group_action_count=41)
    assert both.reason == th.REASON_GROUP_CAP
    # A group exactly at the cap takes the token path when over budget.
    assert (
        th.evaluate_gate(threshold=100, predicted_tokens=5_000, group_action_count=40).reason
        == th.REASON_TOKEN_BUDGET
    )


# ── CG-11 (G3.5 vi) ──────────────────────────────────────────────────────


def test_cg11_escalated_batch_tokens_are_not_charged_to_the_next_batch() -> None:
    """CG-11 — batch A escalates (predicted 15_000 >= B); its escalation
    path then consumes 20_000 tokens. Batch B's gate, given a fresh
    prediction of 3_000, must see A's tokens ABSENT. RED when
    ``record_escalated`` writes the carry-over (B would evaluate 20_000
    and escalate) — the double-throttle CG-11 forbids."""
    tracker = th.BatchGateTracker()
    gate_a = th.evaluate_gate(threshold=BUDGET, predicted_tokens=15_000)
    assert gate_a.escalate is True and gate_a.reason == th.REASON_TOKEN_BUDGET
    tracker.record_escalated(batch_id="A", escalation_tokens=20_000)
    assert tracker.predicted_for_next_gate(fresh_prediction=3_000) == 3_000
    gate_b = th.evaluate_gate(threshold=BUDGET, predicted_tokens=3_000)
    assert gate_b.implements is True
    # The excluded tokens are OBSERVABLE (the claim is a tally, not a promise).
    assert tracker.excluded_tokens == 20_000
    assert tracker.escalated_batches == ("A",)
    assert tracker.carry_over is None
    # THE RULE: the carry-over is the last IMPLEMENTED batch's actual —
    # an escalated batch leaves it UNCHANGED (here: a prior 4_000 stands).
    tracker.record_implemented(batch_id="Z", predicted_tokens=4_000, actual_tokens=4_000, threshold=BUDGET)
    assert tracker.predicted_for_next_gate(fresh_prediction=3_000) == 4_000
    tracker.record_escalated(batch_id="A2", escalation_tokens=50_000)
    assert tracker.predicted_for_next_gate(fresh_prediction=3_000) == 4_000
    assert tracker.excluded_tokens == 70_000


# ── the predicate itself ─────────────────────────────────────────────────


class TestThePredicate:
    def test_the_predicate_is_the_two_conjuncts(self) -> None:
        """D3.6 — ``ESCALATE iff (threshold > 0) AND (batch_tokens >= threshold)``,
        exhaustively over the boundary grid. RED on any truth-table
        drift (an OR arm; a ``>``; a missing armed conjunct)."""
        grid = []
        for threshold in (0, 1, 5):
            for tokens in (0, 1, 4, 5, 6):
                grid.append((threshold, tokens))
        for threshold, tokens in grid:
            expected = (threshold > 0) and (tokens >= threshold)
            assert th.escalates(threshold=threshold, batch_tokens=tokens) is expected
        # The two rows an OR-arm mutation would flip:
        assert th.escalates(threshold=0, batch_tokens=5) is False
        assert th.escalates(threshold=5, batch_tokens=0) is False

    def test_negative_inputs_are_refused(self) -> None:
        """A negative prediction would silently pass every ``>=``."""
        with pytest.raises(ValueError, match="non-negative"):
            th.escalates(threshold=10, batch_tokens=-1)
        with pytest.raises(ValueError, match="non-negative"):
            th.escalates(threshold=-1, batch_tokens=1)
        with pytest.raises(ValueError, match="non-negative"):
            th.BatchGateTracker().record_escalated(batch_id="A", escalation_tokens=-5)
        with pytest.raises(ValueError, match="positive"):
            th.evaluate_gate(threshold=1, predicted_tokens=1, batch_action_cap=0)


# ── the live read (R3.4) ─────────────────────────────────────────────────


def _override_store() -> Any:
    """The REAL override store — ``app_settings`` in an in-memory SQLite
    engine (``sqlite3`` driver, ``sqlite://`` — no file)."""
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
    return engine


def test_live_override_takes_effect_within_one_gate_cycle() -> None:
    """R3.4 — an override written through the SAME store the reader
    consults is returned by the NEXT read, with no re-construction.
    RED when the reader caches (the second read returns 0)."""
    engine = _override_store()
    try:
        first = th.read_threshold(engine)
        assert (first.value, first.source, first.armed) == (0, "default", False)
        SettingsService(engine=engine).set_override(th.THRESHOLD_KEY, 5_000)
        second = th.read_threshold(engine)  # the reader was NOT rebuilt
        assert (second.value, second.source, second.armed) == (5_000, "override", True)
        # …and a changed override is seen on the very next call too.
        SettingsService(engine=engine).set_override(th.THRESHOLD_KEY, 9_000)
        third = th.read_threshold(engine)
        assert third.value == 9_000
        # …and clearing it falls back to the default on the next call.
        SettingsService(engine=engine).clear_override(th.THRESHOLD_KEY)
        fourth = th.read_threshold(engine)
        assert (fourth.value, fourth.source) == (0, "default")
    finally:
        engine.dispose()


def test_a_degraded_read_returns_the_default_says_so_and_is_not_pinned(
    monkeypatch,
) -> None:
    """``read_gate_switches``' posture: a raising read ⇒ the registry
    default, labelled ``degraded``. RED when the degraded value is
    CACHED (the recovery call would still read degraded) or when the
    label is dropped (a reader could not tell a default from a failure)."""
    engine = _override_store()
    try:
        SettingsService(engine=engine).set_override(th.THRESHOLD_KEY, 7_000)
        real = SettingsService.get_overrides
        calls = {"n": 0}

        def _raise_once(self: SettingsService) -> dict:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("the settings store is down")
            return real(self)

        monkeypatch.setattr(SettingsService, "get_overrides", _raise_once)
        degraded = th.read_threshold(engine)
        assert (degraded.value, degraded.source, degraded.degraded) == (0, "degraded", True)
        # …the next call recovers the LIVE value — a failure is never pinned.
        recovered = th.read_threshold(engine)
        assert (recovered.value, recovered.source, recovered.degraded) == (7_000, "override", False)
        assert calls["n"] == 2
    finally:
        engine.dispose()
        monkeypatch.undo()


def test_no_engine_reads_the_default_and_an_unparseable_override_degrades(
    monkeypatch,
) -> None:
    """``engine is None`` ⇒ the default, silently (``read_gate_switches``'
    own posture). A DB row that is not an int is a degraded read — never
    a crash, never a coerced number."""
    none = th.read_threshold(None)
    assert (none.value, none.source, none.degraded) == (0, "default", False)

    class _JunkStore:
        def __init__(self, engine: Any) -> None:
            pass

        def get_overrides(self) -> dict[str, Any]:
            return {th.THRESHOLD_KEY: "not-a-number"}

    monkeypatch.setattr(settings_service, "SettingsService", _JunkStore)
    reading = th.read_threshold(object())
    assert (reading.value, reading.source, reading.degraded) == (0, "degraded", True)


# ── G3.9 — the registry entry and the Field ──────────────────────────────


class TestTheKeyRegistration:
    def test_the_registry_entry_is_shaped_on_the_sibling(self) -> None:
        """``limits.metrics_cardinality_cap``'s shape: int, default, ge/le,
        ``requires_restart=False``, ``sensitive=False``, dotted
        ``config_path``. RED on any drift from the sibling's kwargs."""
        spec = MANAGED_KEYS[th.THRESHOLD_KEY]
        sibling = MANAGED_KEYS["limits.metrics_cardinality_cap"]
        assert spec.key == spec.config_path == th.THRESHOLD_KEY
        assert spec.value_type == sibling.value_type == "int"
        assert spec.env_var == ""
        assert spec.default == 0  # D3.6: 0 = UNARMED
        assert spec.ge == 0
        assert spec.le is None  # no upper bound is given for a token budget
        assert spec.requires_restart is sibling.requires_restart is False
        assert spec.sensitive is sibling.sensitive is False
        assert set(spec.__dataclass_fields__) == set(sibling.__dataclass_fields__)

    def test_the_registry_default_mirrors_the_field_default(self) -> None:
        """The ONE-truth chain: ``LimitsConfig`` Field default == registry default."""
        assert LimitsConfig().learning_engine_token_budget_per_batch == 0
        assert (
            LimitsConfig.model_fields["learning_engine_token_budget_per_batch"].default
            == MANAGED_KEYS[th.THRESHOLD_KEY].default
        )

    def test_the_field_description_is_the_plan_docstring_verbatim(self) -> None:
        """D3.6 — character-for-character the plan's text (the plan wrote
        it down precisely so code and plan cannot drift). RED when either
        side edits a character."""
        plan = PLAN.read_text(encoding="utf-8")
        match = re.search(
            r"DOCSTRING TEXT \(verbatim, so the code and the plan cannot drift\):\*\* `\"(.*?)\"`",
            plan,
        )
        assert match, "the D3.6 docstring is not where the test expects it"
        verbatim = match.group(1)
        description = LimitsConfig.model_fields[
            "learning_engine_token_budget_per_batch"
        ].description
        assert description == verbatim
        # …and the registry's description opens with the same text.
        assert MANAGED_KEYS[th.THRESHOLD_KEY].description.startswith(verbatim)
        for phrase in (
            "0 = UNARMED",
            "PREDICTED token count",
            "ESCALATED (delivered un-throttled)",
            "Autonomy is throttled; delivery is never.",
        ):
            assert phrase in description, phrase

    def test_an_out_of_range_value_is_refused_by_the_registry_validator(self) -> None:
        """The ``ge=0`` bound is live: a negative budget cannot be written."""
        from daemon.services.settings_service import (
            SettingsValidationError,
            parse_and_validate,
        )

        spec = MANAGED_KEYS[th.THRESHOLD_KEY]
        assert parse_and_validate(spec, 0)[0] is True
        assert parse_and_validate(spec, 12_345)[0] is True
        assert parse_and_validate(spec, -1)[0] is False
        engine = _override_store()
        try:
            with pytest.raises(SettingsValidationError):
                SettingsService(engine=engine).set_override(th.THRESHOLD_KEY, -1)
            assert th.read_threshold(engine).value == 0
        finally:
            engine.dispose()


# ── T3.7 — the prose census states the real count ───────────────────────

_UNITS = (
    "ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE "
    "THIRTEEN FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN"
).split()
_TENS = (
    "",
    "",
    "TWENTY",
    "THIRTY",
    "FORTY",
    "FIFTY",
    "SIXTY",
    "SEVENTY",
    "EIGHTY",
    "NINETY",
)


def _words(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    tens, unit = divmod(n, 10)
    return _TENS[tens] + ("-" + _UNITS[unit] if unit else "")


class TestTheProseCensus:
    def test_the_three_sites_state_the_real_count(self) -> None:
        """T3.7 / D3.13 — the two dated history notes and the registry
        docstring each state the CURRENT count. RED when a key is added
        without the prose following (the count is DERIVED here from
        ``len(MANAGED_KEYS)``, never hard-coded)."""
        count = len(MANAGED_KEYS)
        spelled = _words(count)
        assert spelled == "TWENTY-SEVEN", (count, spelled)  # the pin's own sanity
        source = Path(settings_service.__file__).read_text(encoding="utf-8")
        flat = " ".join(source.split())  # prose wraps; compare unwrapped
        v12 = source.index("v1.2 (2026-10-28)")
        v13 = source.index("v1.3 (2026-10-29")
        registry_block = source.index("#: The managed-key registry. v1.1 union")
        v12_para = " ".join(source[v12:v13].split())
        v14_para = " ".join(source[v13: source.index('"""', v13)].split())
        registry_para = " ".join(
            source[registry_block: source.index("MANAGED_KEYS: dict", registry_block)].split()
        )
        assert "carries %s today" % spelled in v12_para
        assert "carries %s today" % spelled in v14_para
        assert "now carries %s entries" % spelled in registry_para
        # Exactly the three sites — a FOURTH stale "today" claim elsewhere
        # naming another number would be invisible to the slice checks.
        assert flat.count("%s today" % spelled) == 2
        assert flat.count("carries %s entries" % spelled) == 1

    def test_the_stale_present_tense_claims_are_gone(self) -> None:
        """The three stale sentences — "carries NINE", "carries EIGHTEEN
        entries", "now carries NINETEEN entries" — are gone as
        present-tense claims (the DATED facts survive with "carried")."""
        source = Path(settings_service.__file__).read_text(encoding="utf-8")
        flat = " ".join(source.split())
        assert "registry carries NINE managed keys." not in flat
        assert "registry now carries EIGHTEEN entries" not in flat
        assert "the registry now carries NINETEEN entries" not in flat
        # The dated facts are kept as history, not erased.
        assert "carried NINE managed keys AT v1.2" in flat
        assert "carried EIGHTEEN entries at v1.4" in flat
