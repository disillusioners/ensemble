"""THE CALLER-SIDE CONTRACT for the disk in-flight census.

Two project-operating-knowledge rules govern this file, and it exists only to
pin them where a CONSUMER can be held to them:

* ``inflight-census-01-degraded-not-clear`` — a census leg that CANNOT RUN
  means in-flight state is UNKNOWN, never clear.  A degraded reading is not a
  negative reading; it is the ABSENCE of a reading.
* ``inflight-census-02-degraded-shape-not-falsy`` — a degraded reading must be
  unreadable as clean by ANY field combination.  Consumers branch on FIELD
  VALUES, not on exit codes.  The degraded reading is labelled
  ``measurement: degraded`` and the positive token is EXCLUSIVE to a real
  read — so a consumer that gates on the token cannot be fooled by a null or
  an empty list, whichever shape the payload happens to carry.

Token names align with the sibling detector branch
(``fix/disk-inflight-detector-degraded-measurement``): the detector emits
``measurement`` as ``ok`` | ``capture`` | ``degraded``, and every blind path
NULLs the census fields (``disk_pct`` / ``sustained_pct`` / ``in_flight`` /
``action_needed``).

SCOPE — THIS FILE PINS THE CALLER SIDE ONLY.  It deliberately does NOT
duplicate the instrument-level tests in the sibling lane's
``tests/unit/test_disk_inflight_detector_degraded_measurement.py``: that file
proves the DETECTOR emits the right shape; this one proves that a CONSUMER of
that shape cannot be fooled into reading a blind measurement as clean.  The
two are complementary halves of one contract, and neither is a substitute for
the other.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
GITER_SKILL = REPO_ROOT / "agents" / "giter" / "skills-template" / "worktree-reclaim.md"
ARI_SKILL = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
WEEKLY_SWEEP_SKILL = (
    REPO_ROOT / "agents" / "maintenancer" / "skills-template" / "lane-disk-sweep.md"
)

#: The "nothing in flight" CONTRAST — the phrase a skill must carry to say
#: that an unknown reading is NOT an empty population.  Hyphen-tolerant: the
#: ari skill renders it SPACED ("nothing in flight") in one revision and
#: HYPHENATED ("nothing-in-flight") in the next, and the RULE is identical in
#: both.  A literal match would make the pin a hostage to that rewording, so
#: the pin is the REGEX — and the regex's own tolerance is self-checked
#: inside the ari test that uses it.
NOTHING_IN_FLIGHT_RE = re.compile(r"nothing[\s\-]in[\s\-]flight", re.IGNORECASE)


# ─────────────────────────────────────────────────────────────────────────────
# The predicates — the caller contract, and the two forbidden naive variants
# ─────────────────────────────────────────────────────────────────────────────

def census_permits_action(census: dict) -> bool:
    """THE REQUIRED CALLER PREDICATE (positive-token, fail-closed).

    True ONLY IF all three hold:

      * ``census.get("measurement") == "ok"`` — the positive token, EXCLUSIVE
        to a REAL read;
      * ``census.get("error") in (None, "")`` — no error at all;
      * ``census.get("in_flight") == []`` — a REAL empty list, not None, not
        absent, not a non-list.

    EVERYTHING else is False: an absent token, ``measurement`` equal to
    ``degraded`` / ``capture`` / anything else, any non-empty ``error``, and
    ``in_flight`` None / absent / non-list.  Unknown-in-flight => refuse.
    """
    return (census.get("measurement") == "ok"
            and census.get("error") in (None, "")
            and census.get("in_flight") == [])


def naive_census_permits_action(census: dict) -> bool:
    """THE FORBIDDEN naive predicate a prose sweep writes: ``not census.get("in_flight")``.

    TRAP: ``not []`` is True AND ``not None`` is True — it reads a degraded
    reading as 'nothing in flight' and PROCEEDS.  Forbidden in every caller;
    kept only as the pinned trap.
    """
    return not census.get("in_flight")


def naive_action_needed_permits_action(census: dict) -> bool:
    """Second FORBIDDEN naive variant: ``census.get("action_needed") is False``.

    TRAP on the LEGACY degraded body (``action_needed=false`` is pass-shaped).
    The remediated body NULLs the field so this variant reads False there —
    but the first variant still proceeds on null, so the naive FAMILY stays
    unsafe.
    """
    return census.get("action_needed") is False


# ─────────────────────────────────────────────────────────────────────────────
# The payloads under contract
# ─────────────────────────────────────────────────────────────────────────────

#: The LEGACY (pre-remediation) degraded body — the exact rc=2 host body the
#: base detector emitted when the database target could not be resolved: the
#: ``DbResolutionError`` catch at
#: ``scripts/maintenance/disk_inflight_detector.py:2965-2968`` (this tree)
#: emits ``error=str(exc)`` — the raise literal at ``:2213`` — and ``emit()``'s
#: ``suppression_reason`` default at ``:2912`` supplies the reason.  It is
#: PASS-SHAPED: ``in_flight`` is ``[]`` and ``action_needed`` is ``false``, so a
#: truthiness consumer reads it as "nothing in flight".
LEGACY_DEGRADED = {
    "disk_pct": 0.0,
    "sustained_pct": None,
    "in_flight": [],
    "action_needed": False,
    "error": "no database target: pass --db-url or set DATABASE_URL / POSTGRES_HOST+POSTGRES_DB",
    "db_target": None,
    "suppression_reason": "no_sustained_sample",
}

#: The REMEDIATED degraded body — the sibling detector branch's shape: the
#: census fields are NULL (never ``[]`` / ``false`` / ``0.0``) and the payload
#: carries the explicit ``measurement: degraded`` label.  Verified against the
#: sibling detector's ``DbResolutionError`` emit site
#: (``scripts/maintenance/disk_inflight_detector.py:3011-3016`` in that tree):
#: ``error`` is ``str(exc)`` — the same raise literal as the base tree
#: (``:2239-2241`` there) — and ``suppression_reason`` is the emitted
#: ``db_target_unresolved``; ``emit()``'s fail-closed defaults are at
#: ``:2949-2950`` there (``measurement`` defaults to ``degraded``).
REMEDIATED_DEGRADED = {
    "disk_pct": None,
    "sustained_pct": None,
    "in_flight": None,
    "action_needed": None,
    "error": "no database target: pass --db-url or set DATABASE_URL / POSTGRES_HOST+POSTGRES_DB",
    "db_target": None,
    "suppression_reason": "db_target_unresolved",
    "measurement": "degraded",
}

#: A rc=0 body that never carried the positive token — the "never checked"
#: shape (e.g. the ``--dump-fixture`` path before remediation).  No error, an
#: empty ``in_flight``, and NO ``measurement`` key at all.
LEGACY_SUCCESS_NO_TOKEN = {
    "disk_pct": 61.2,
    "sustained_pct": None,
    "in_flight": [],
    "action_needed": False,
    "db_target": "x",
    "suppression_reason": "no_sustained_sample",
}

#: A REAL read that found nothing in flight — the only shape that permits
#: action.
REAL_CLEAN = {**LEGACY_SUCCESS_NO_TOKEN, "measurement": "ok"}

#: A REAL read that FOUND a reclaim lane in flight — the negative control.
REAL_IN_FLIGHT = {
    "disk_pct": 77.0,
    "sustained_pct": 96.1,
    "in_flight": [{"lane": "central-maintenance-weekly-v2", "kind": "disk-cleanup"}],
    "action_needed": False,
    "db_target": "x",
    "suppression_reason": "cleanup_in_flight",
    "measurement": "ok",
}


# ─────────────────────────────────────────────────────────────────────────────
# The caller contract
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "census",
    [LEGACY_DEGRADED, REMEDIATED_DEGRADED],
    ids=["legacy-pass-shaped", "remediated-null"],
)
def test_degraded_reading_cannot_satisfy_the_caller_contract(census):
    """A degraded reading NEVER satisfies the caller contract.

    Both shapes of the same blindness are covered: the LEGACY pass-shaped
    body (``in_flight: []`` / ``action_needed: false``) and the REMEDIATED
    null body (``in_flight: null`` / ``action_needed: null``).  The remediation
    changed the SHAPE; it did not change the obligation on the caller.
    """
    assert census_permits_action(census) is False, (
        "a degraded reading permitted action — blindness read as health"
    )


def test_naive_predicate_is_fooled_by_degraded_reading():
    """THE TRAP PIN — WHY THE POSITIVE TOKEN IS MANDATORY.

    The forbidden naive predicates read a degraded reading as 'nothing in
    flight' and PROCEED.  They are FORBIDDEN in every caller; they are kept
    here only so the trap stays pinned.

    The truth table, asserted as it actually is:

    * ``naive_census_permits_action`` is fooled by BOTH fixtures — ``not []``
      is True AND ``not None`` is True, so the remediation did NOT save this
      variant;
    * ``naive_action_needed_permits_action`` is fooled by the LEGACY body
      (``action_needed=false`` is pass-shaped) and is NEUTRALISED by the
      REMEDIATED body (the field is NULL, so ``is False`` is False) — but the
      first variant still proceeds on that same null, so the naive FAMILY stays
      unsafe.
    """
    # the FORBIDDEN variant: fooled by the legacy pass-shaped body
    assert naive_census_permits_action(LEGACY_DEGRADED) is True
    # the FORBIDDEN variant: STILL fooled after remediation (not None is True)
    assert naive_census_permits_action(REMEDIATED_DEGRADED) is True
    # the second FORBIDDEN variant: fooled by the legacy body
    assert naive_action_needed_permits_action(LEGACY_DEGRADED) is True
    # ...and neutralised by the remediation ONLY for THIS variant
    assert naive_action_needed_permits_action(REMEDIATED_DEGRADED) is False
    # the contrast: the REQUIRED predicate refuses BOTH degraded readings
    assert census_permits_action(LEGACY_DEGRADED) is False
    assert census_permits_action(REMEDIATED_DEGRADED) is False


def test_absent_measurement_token_is_unknown_not_clean():
    """The absence of the positive token is UNKNOWN-IN-FLIGHT, never clean.

    A body that carries no ``measurement`` token at all — the rc=0
    "never checked" shape — is not a clean reading.  It is an unlabelled
    reading, and an unlabelled reading cannot permit a destructive action.
    """
    assert census_permits_action(LEGACY_SUCCESS_NO_TOKEN) is False, (
        "a body with no measurement token was read as clean — the absent "
        "token must read as UNKNOWN-IN-FLIGHT"
    )
    # pin the fixture shape this rests on
    assert "measurement" not in LEGACY_SUCCESS_NO_TOKEN
    assert LEGACY_SUCCESS_NO_TOKEN["in_flight"] == []


def test_non_empty_in_flight_refuses_even_with_positive_token():
    """NEGATIVE CONTROL — the gate is not a rubber stamp in the other
    direction either: a REAL read that FOUND a lane in flight is refused,
    even though it carries the positive token and no error."""
    assert census_permits_action(REAL_IN_FLIGHT) is False


def test_real_clean_reading_proceeds():
    """POSITIVE CONTROL — the gate is not always-refuse.

    A REAL read (``measurement: "ok"``), no error, and a genuinely empty
    ``in_flight`` permits action.  Without this leg the contract could be
    satisfied by refusing everything, and the pin would be vacuous.
    """
    assert census_permits_action(REAL_CLEAN) is True


def test_positive_token_does_not_rescue_a_null_in_flight():
    """The positive token does NOT rescue a null (or absent) population.

    This pins the STRICT ``== []`` conjunct of the contract: a body that
    carries ``measurement: "ok"`` and no error still fails when ``in_flight``
    is null, and it still fails when ``in_flight`` is absent altogether.

    A falsy ``not in_flight`` mutation returns True here, so this leg goes
    RED under that mutation — it is what keeps the null/absent case from
    being untested.
    """
    assert census_permits_action({"measurement": "ok", "error": None, "in_flight": None}) is False
    assert census_permits_action({"measurement": "ok", "error": None}) is False


def test_positive_token_does_not_rescue_a_non_empty_error():
    """The positive token does NOT rescue a non-empty error.

    This pins the ``error`` conjunct: a body that carries ``measurement:
    "ok"`` and an empty ``in_flight`` still fails when the payload carries an
    error.  Dropping the ``error`` conjunct returns True here, so this leg
    goes RED under that mutation.
    """
    assert census_permits_action({"measurement": "ok", "error": "boom", "in_flight": []}) is False


def test_giter_read_contract_requires_positive_token():
    """PROSE PIN — the giter skill's detector read contract.

    The giter skill is the CALLER that invokes the fail-closed envelope
    wrapper.  Its read contract must therefore state the positive-token rule
    (read ``measurement`` first; proceed only on ``measurement == "ok"`` with
    no error and a REAL empty ``in_flight``) and the unknown-in-flight rule
    (refuse to act and report it as unknown-in-flight — never as "nothing in
    flight").

    The assertion is scoped to the ``## Detector invocation`` section and is
    version-tolerantly phrased (no line numbers, no whole-sentence equality),
    so it survives the wording changes a later skill revision carries.
    """
    text = GITER_SKILL.read_text(encoding="utf-8")
    section = text.split("## Detector invocation", 1)[1].split("\n## ", 1)[0]
    assert "measurement" in section, (
        "the giter read contract must name the `measurement` token"
    )
    assert re.search(r'measurement\s*==\s*"ok"', section), (
        'the giter read contract must require the positive token '
        '(measurement == "ok")'
    )
    assert "error" in section, (
        "the giter read contract must name the `error` field"
    )
    assert re.search(r"[Uu]NKNOWN-?[Ii]n-?[Ff]light|unknown-in-flight", section), (
        "the giter read contract must name the UNKNOWN-IN-FLIGHT rule"
    )
    assert re.search(r"refuse|never act", section, re.IGNORECASE), (
        "the giter read contract must say what to do on an unknown reading: "
        "refuse to act (never act on it)"
    )
    assert NOTHING_IN_FLIGHT_RE.search(section), (
        'the giter read contract must keep the "nothing in flight" contrast — '
        "an unknown reading is NOT nothing in flight"
    )


def test_ari_read_contract_carries_degraded_rules():
    """REGRESSION PIN — the ari skill keeps the degraded-label rule.

    READ-ONLY on the ari skill.  The rule it must carry: a degraded
    measurement is LABELLED (``measurement: degraded``, and/or the consumer
    gate ``measurement == "ok"``) and an unreadable in-flight state is
    reported as UNKNOWN-IN-FLIGHT, never as "nothing in flight".

    The phrasing is tolerant of the sibling branch's rewording (v1.3.1 and
    v1.3.2): the rule is pinned by its MEANING, not by its sentence, and the
    assertions carry NO line numbers.  The "nothing in flight" contrast is
    matched HYPHEN-TOLERANTLY — the ari skill renders it SPACED in one
    revision and HYPHENATED in the next, and the rule is identical in both —
    so the third assertion uses ``NOTHING_IN_FLIGHT_RE`` rather than a
    literal.
    """
    text = ARI_SKILL.read_text(encoding="utf-8")
    assert (re.search(r"measurement: degraded", text)
            or re.search(r'measurement\s*==\s*"ok"', text)), (
        "the ari skill must carry the degraded-labelling rule "
        "(`measurement: degraded` / the `measurement == \"ok\"` consumer gate)"
    )
    assert re.search(r"[Uu]nknown-?[Ii]n-?[Ff]light", text), (
        "the ari skill must carry the unknown-in-flight rule"
    )
    assert NOTHING_IN_FLIGHT_RE.search(text), (
        'the ari skill must keep the "nothing in flight" contrast'
    )
    # the TOLERANCE itself must not silently regress to a brittle literal:
    assert NOTHING_IN_FLIGHT_RE.search(
        "reported as unknown-in-flight — not the same as nothing in flight"
    ), "the contrast must match the SPACED form"
    assert NOTHING_IN_FLIGHT_RE.search(
        "degraded = UNKNOWN-in-flight, NOT nothing-in-flight"
    ), "the contrast must match the HYPHENATED form"


def test_weekly_sweep_skill_binds_its_destructive_path_to_the_fence():
    """THE WEEKLY SWEEP'S ACTUAL GATE — pin the invariant, not the wording.

    The weekly sweep (``central-maintenance-weekly-v2``, schedule row
    ``34464b40-d1c1-42c7-9fee-78fed75610a5``) NEVER invokes the in-flight
    detector: its destructive path is the SHELL FENCE under a binding
    fail-closed exit-code contract.  Tracked row-body evidence:
    ``.agents/shared/planning/disk-cleanup-fence/evidence/post-substitution-message-2026-12-05.txt``
    — line 150, "the envelope does not RUN the detector"; the fence leg
    (L664-672), "DELETE NOTHING" on every non-zero fence exit.

    So the weekly sweep's contract is a DIFFERENT contract from the detector
    caller's, and it must not be silently swapped for it: the fence names the
    artifact, ``FENCE_OK`` is a necessary-but-not-sufficient delete-verdict
    gate, the fence fails closed, and a refused candidate must not be deleted.

    The pins are version-tolerantly phrased (no line numbers) so they survive
    the skill's v1.6.0+ delivery.
    """
    text = WEEKLY_SWEEP_SKILL.read_text(encoding="utf-8")

    def _near(first: str, second: str, span: int = 200) -> bool:
        """True when the two needles occur within ``span`` characters."""
        a = re.compile(re.escape(first), re.IGNORECASE)
        b = re.compile(re.escape(second), re.IGNORECASE)
        return any(abs(m.start() - n.start()) <= span
                   for m in a.finditer(text) for n in b.finditer(text))

    assert "scripts/maintenance/disk_sweep_fence.sh" in text, (
        "the weekly sweep skill must name the fence artifact"
    )
    assert _near("FENCE_OK", "delete verdict"), (
        "FENCE_OK must sit at the delete-verdict gate — a candidate receives "
        "a delete verdict only on FENCE_OK"
    )
    assert re.search(r"FAILS CLOSED|FAIL CLOSED|fail closed|fails closed", text), (
        "the weekly sweep skill must state that the fence fails closed"
    )
    assert ("MUST NOT be deleted" in text) or _near("refused", "delete"), (
        "a candidate the fence refused MUST NOT be deleted"
    )
