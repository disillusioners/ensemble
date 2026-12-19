"""POK write-gate answer-classifier MATRIX (Wave-2 FIX 3).

The frozen contract of ``classify_answer``: NORMALISE (lower-case +
whitespace-collapse; empty → ``None``); tokenise with ``[a-z0-9]+``;
then:

* the LEADING-VERB leg — skip ONE optional leading "i", inspect the
  next token; a confirm verb decides CONFIRM, a decline verb decides
  DECLINE, and the text AFTER the verb is IGNORED (a quoted or negated
  clause later in the answer never flips a confirmation);
* the VERBLESS leg — the FIRST TOKEN ONLY (never anywhere else): the
  confirm synonyms "yes/y/ok/okay/approve/approved" decide CONFIRM,
  the decline synonyms "no/n" decide DECLINE;
* everything else is UNCLASSIFIABLE (``None``) and NEVER defaults to
  accept.

The two long shapes below are the REAL 2026-12-19 mis-declined
answers (truncated at 240 chars in the ledger; tails reconstructed
from the history record). The OLD bag-of-tokens classifier was
decline-FIRST and matched ANY decline token anywhere, so both were
mis-declined: shape 1 quoted the false "'No autonomous resolver'"
clause, shape 2 carried a "--no-local" flag. Both MUST now classify
CONFIRM because the leading verb is "confirm".
"""

from __future__ import annotations

import pytest

from daemon.services.pok_gate import AskOutcomeClass, classify_answer

#: Real 2026-12-19 shape 1 — the quoted "No autonomous resolver" clause
#: must never flip the leading "Confirm".
REAL_SHAPE_1 = (
    "Confirm the merge — write the judge's proposed merged body "
    "verbatim (it keeps the comparisons semantics, carries the "
    "real-arm-traffic pointer from the archived skill-evolution-04 "
    "row, and drops the false 'No autonomous resolver' clause)."
)

#: Real 2026-12-19 shape 2 — the "--no-local" flag must never flip the
#: leading "Confirm".
REAL_SHAPE_2 = (
    "Confirm the merge — write the judge's proposed merged body "
    "verbatim (repairs the truncated tail, keeps the "
    "hold-even-when-named rule, and carries the cp -a cause and "
    "git clone --no-local remedy folded in from the archived "
    "wt-copy-01 row)."
)


# ── the leading-verb leg ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "verb",
    [
        "confirm",
        "confirms",
        "confirmed",
        "confirming",
        "approve",
        "approves",
        "approved",
        "accept",
        "accepts",
        "accepted",
        "agree",
        "agrees",
        "agreed",
        "proceed",
        "merge",
        "merged",
    ],
)
def test_a_leading_confirm_verb_confirms(verb: str) -> None:
    assert classify_answer(verb) == AskOutcomeClass.CONFIRM
    assert classify_answer(f"{verb} it") == AskOutcomeClass.CONFIRM


@pytest.mark.parametrize(
    "verb",
    [
        "decline",
        "declines",
        "declined",
        "declining",
        "reject",
        "rejects",
        "rejected",
        "cancel",
        "cancels",
        "cancelled",
        "canceled",
        "abort",
        "aborts",
        "aborted",
        "stop",
        "stops",
        "stopped",
        "refuse",
        "refuses",
        "refused",
        "disagree",
        "disagrees",
        "disagreed",
    ],
)
def test_a_leading_decline_verb_declines(verb: str) -> None:
    assert classify_answer(verb) == AskOutcomeClass.DECLINE
    assert classify_answer(f"{verb} it") == AskOutcomeClass.DECLINE


def test_one_optional_leading_i_is_skipped_before_the_verb() -> None:
    assert classify_answer("I confirm the merge") == AskOutcomeClass.CONFIRM
    assert classify_answer("i approved it") == AskOutcomeClass.CONFIRM
    assert classify_answer("I decline this merge") == AskOutcomeClass.DECLINE
    assert classify_answer("i reject it") == AskOutcomeClass.DECLINE


def test_the_text_after_the_leading_verb_is_ignored() -> None:
    # A QUOTED / NEGATED clause later in the answer never flips a
    # confirmation — the two real 2026-12-19 shapes are exactly this.
    assert classify_answer(REAL_SHAPE_1) == AskOutcomeClass.CONFIRM
    assert classify_answer(REAL_SHAPE_2) == AskOutcomeClass.CONFIRM
    assert (
        classify_answer("Confirm — I do not reject or decline anything")
        == AskOutcomeClass.CONFIRM
    )
    assert (
        classify_answer("Decline — the word confirm appears in this sentence")
        == AskOutcomeClass.DECLINE
    )


def test_a_verb_after_the_first_token_is_never_a_verb_leg() -> None:
    # The verbless leg is FIRST TOKEN ONLY; a verb anywhere later does
    # NOT decide (conservative — never defaults to accept).
    assert classify_answer("do not confirm") is None
    assert classify_answer("wrong, decline") is None
    assert classify_answer("please confirm") is None
    assert classify_answer("hmm, maybe later") is None


# ── the verbless first-token leg ───────────────────────────────────────────


@pytest.mark.parametrize("token", ["yes", "y", "ok", "okay", "approve", "approved"])
def test_a_bare_first_token_confirm_synonym_confirms(token: str) -> None:
    assert classify_answer(token) == AskOutcomeClass.CONFIRM


@pytest.mark.parametrize("token", ["no", "n"])
def test_a_bare_first_token_decline_synonym_declines(token: str) -> None:
    assert classify_answer(token) == AskOutcomeClass.DECLINE


def test_the_synonyms_decide_on_the_first_token_only() -> None:
    assert classify_answer("yes, confirmed") == AskOutcomeClass.CONFIRM
    assert classify_answer("no, declined") == AskOutcomeClass.DECLINE
    assert classify_answer("No — decline this merge for now.") == AskOutcomeClass.DECLINE
    assert classify_answer("Decline — closing the pending gate.") == AskOutcomeClass.DECLINE
    # A synonym ANYWHERE but the first token never decides.
    assert classify_answer("well yes") is None
    assert classify_answer("actually no") is None


# ── normalisation + the never-default-to-accept guarantee ──────────────────


def test_normalisation_is_lowercase_and_whitespace_collapse() -> None:
    assert classify_answer("  CONFIRM\n\t the merge  ") == AskOutcomeClass.CONFIRM
    assert classify_answer("I   CONFIRM") == AskOutcomeClass.CONFIRM
    assert classify_answer("YES") == AskOutcomeClass.CONFIRM


def test_empty_answers_are_unclassifiable() -> None:
    assert classify_answer(None) is None
    assert classify_answer("") is None
    assert classify_answer("   \n\t ") is None


@pytest.mark.parametrize(
    "garbage",
    [
        "hmm, maybe later",
        "do not confirm",
        "wrong, decline",
        "what?",
        "later",
        "!!",
        "42",
        "i",
    ],
)
def test_garbage_never_defaults_to_accept(garbage: str) -> None:
    assert classify_answer(garbage) is None
