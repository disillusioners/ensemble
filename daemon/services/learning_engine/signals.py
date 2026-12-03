"""The TWO MANDATED SIGNALS' row shapes (P2 T2.3).

PURE DATA MODULE — dormant, import-time-side-effect-free.

* **STALENESS** is TWO LABELLED LEGS (D2.4). Leg 1 is the
  ``last_verified`` coverage, labelled **LIVE**. Leg 2 is the gate's
  ``verify_count``, labelled **DARK until ``pok_gate.semantic_enforcement``
  is ON**. The two legs are NEVER merged, and leg 2 is NEVER printed as
  ``0`` (a structural zero reported as a store property is ``S4``) nor
  as "never verified" (the dark leg is DARK, not empty).
* **CAPTURE ADMISSION** is a REACHABILITY DENOMINATOR plus an
  INELIGIBLE BUCKET — exactly five columns (D2.5). ``ineligible`` is a
  NAMED bucket, not a residue, and the ``pok_family_full`` vacuity is
  named IN-BAND.

THE VERDICT-COUNTING RULE (D2.6): a slot that counts gate outcomes
counts JUDGED WRITES, not ledger rows — the ledger is multi-phase by
construction, and one write produces two to three rows.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from .value_shape import VALUE_FIELDS, value_block as _value_block

#: The four fields of the report's value rule (D5.3). Every value is
#: rendered as ``(value, method, coverage, timestamp)`` or as
#: ``UNMEASURABLE(<reason>)``. Re-exported from ``value_shape`` so the
#: signal shape and the contract share ONE definition.
__all__ = [
    "VALUE_FIELDS",
    "value_block",
    "STALENESS_LEG_LABELS",
    "STALENESS_LEG_FIELDS",
    "STALENESS_LEGS",
    "STALENESS_DARK_REASON",
    "STALENESS_LIVE_REASON",
    "SEMANTIC_ENFORCEMENT_KEY",
    "CAPTURE_ADMISSION_COLUMNS",
    "LEDGER_PHASES",
    "LEDGER_VERDICTS",
    "JUDGED_VERDICTS",
    "ADMISSION_PHASE",
    "PUBLISHED_REFUSAL_REASON_LEXEMES",
    "REASON_TOKEN_MAPPING",
    "INELIGIBLE_VACUITY",
    "SignalShapeError",
    "staleness_leg",
    "render_staleness",
    "count_judged_writes",
    "render_capture_admission",
    "render_signals",
]

#: STALENESS leg labels (D2.4). A leg is LIVE or DARK — there is no
#: third label, and "never verified" is BANNED.
STALENESS_LEG_LABELS: tuple[str, ...] = ("LIVE", "DARK")

#: The six fields of a STALENESS leg row (T2.3). The row is a
#: VALUE-BLOCK SUPERSET: the four value fields plus the leg's identity
#: and its label.
STALENESS_LEG_FIELDS: tuple[str, ...] = (
    "leg",
    "label",
    "value",
    "method",
    "coverage",
    "timestamp",
)

#: The legs themselves. Two, never merged.
STALENESS_LEGS: tuple[str, ...] = ("last_verified_coverage", "gate_verify_count")

#: The switch that makes leg 2 DARK until it is ON.
SEMANTIC_ENFORCEMENT_KEY = "pok_gate.semantic_enforcement"

#: Why leg 2 is DARK while the switch is OFF. The ``verify_count``
#: writer is STRUCTURALLY UNREACHABLE in SHADOW: the gate returns
#: ``(None, verdict)`` early and no MERGE executes, so "0 verified"
#: would be a FALSE statement (D2.4).
STALENESS_DARK_REASON = (
    "DARK: the gate's verify_count has exactly one writer — the tool's "
    "no-delta MERGE path — and that path is structurally unreachable while "
    f"{SEMANTIC_ENFORCEMENT_KEY} is OFF (the gate returns (None, verdict) "
    "early in SHADOW and no MERGE executes). Reporting it as 0 would be a "
    "structural zero presented as a store property (S4)."
)

#: The LIVE leg's reason — the no-op echo path refreshes last_verified.
STALENESS_LIVE_REASON = (
    "LIVE: the no-op echo path refreshes last_verified, so the coverage leg "
    "is a live read."
)

#: CAPTURE ADMISSION's five columns, EXACTLY (D2.5).
CAPTURE_ADMISSION_COLUMNS: tuple[str, ...] = (
    "attempted",
    "admitted",
    "refused_by_reason",
    "ineligible",
    "unknown",
)

#: The ledger's phases, as published in
#: ``daemon/repositories/pok/models.py`` (``POK_LEDGER_PHASES``). The
#: token spellings are carried HERE as published lexemes — never
#: re-derived — so a P2/P4 join on the same token is possible.
LEDGER_PHASES: tuple[str, ...] = (
    "ADMISSION",
    "RETRIEVAL",
    "EXECUTION",
    "ASK_MINTED",
    "ASK_ANSWERED",
    "ASK_EXECUTED",
    "ASK_EXPIRED",
    "ASK_SHADOW",
)

#: The ledger's verdict tokens, as published in
#: ``daemon/repositories/pok/models.py`` (``POK_LEDGER_VERDICTS``).
LEDGER_VERDICTS: tuple[str, ...] = ("ACCEPT", "MERGE", "ASK", "REJECT")

#: The JUDGED verdicts (D2.6). ``ASK`` is a QUESTION, not a judgement —
#: and its rows live in the ``ASK_*`` phases, so a phase filter already
#: excludes it. A counted verdict is the gate's own decision.
JUDGED_VERDICTS: tuple[str, ...] = ("ACCEPT", "MERGE", "REJECT")

#: The phase a JUDGED write is recorded under (D2.6).
ADMISSION_PHASE = "ADMISSION"

#: The PUBLISHED refusal lexemes this tree already produces at or around
#: the admission boundary, each with its read anchor. The reason-token
#: ENUM is owned by the snapshot-substrate lane and is NOT committed in
#: this tree (``daemon/services/snapshot_reason_codes.py`` does not
#: exist), so — per the plan's §7 — the rendered token IS the published
#: lexeme, with a documented mapping, and is NEVER a re-derived synonym.
PUBLISHED_REFUSAL_REASON_LEXEMES: dict[str, str] = {
    "pok_gate_reject": "daemon/services/pok_service.py:850",
    "pok_active_cap": "daemon/services/pok_service.py:648",
    "pok_family_full": "daemon/services/pok_service.py:711",
    "pok_dispute_laundering": "daemon/services/pok_service.py:630",
    "pok_slug_conflict": "daemon/services/pok_service.py:783",
}

#: The documented mapping used until the reason-code enum is committed:
#: the published lexeme renders AS ITSELF. When the enum lands, the
#: rendered token becomes the enum member NAME (the plan's blocking
#: condition) — the mapping stays identity for these lexemes because
#: they are already the tree's own spellings, so a P2↔P4 join cannot
#: silently miss.
REASON_TOKEN_MAPPING: dict[str, str] = {
    lexeme: lexeme for lexeme in PUBLISHED_REFUSAL_REASON_LEXEMES
}

#: The ineligible bucket's NAMED VACUITY (D2.5). The family cap is
#: applied only when the slug HAS a family key, so a slug with no family
#: key can never trigger the family cap — those rows' absence from
#: ``refused_by_reason`` is a STRUCTURAL property of the denominator,
#: not a pass.
INELIGIBLE_VACUITY = (
    "pok_family_full cannot fire for the rows with no family key — a slug "
    "with no family has no family to exceed, so its absence from "
    "refused_by_reason is a STRUCTURAL property of the denominator, not a "
    "pass. (The plan's 332 no-family-key rows are a RELAYED probe finding, "
    "not a measurement taken by this phase.)"
)


class SignalShapeError(ValueError):
    """A signal row violates the fixed shape."""


def value_block(
    value: Any,
    method: str,
    coverage: str,
    timestamp: str,
    **extra: Any,
) -> dict[str, Any]:
    """Build a ``(value, method, coverage, timestamp)`` block.

    ``extra`` carries the shape's own extra fields (a leg's ``reason``,
    an ineligible bucket's ``vacuity``). The four VALUE fields are
    always present, and ``method`` is never empty — a value without a
    named read site is not a value (D5.3).
    """
    return _value_block(value, method, coverage, timestamp, **extra)


def staleness_leg(
    leg: str,
    label: str,
    value: Any,
    method: str,
    coverage: str,
    timestamp: str,
    reason: str = "",
) -> dict[str, Any]:
    """Build one STALENESS leg row.

    The row carries the six named fields of T2.3's shape — ``leg``,
    ``label``, ``value``, ``method``, ``coverage``, ``timestamp`` — plus
    the leg's ``reason``, which G2.10 requires on a DARK leg ("the gate
    leg reads DARK with a reason"). The four value fields make the row a
    VALUE BLOCK, so the row is never a bare number.
    """
    if label not in STALENESS_LEG_LABELS:
        raise SignalShapeError(
            "a staleness leg label must be one of %s, got %r"
            % (list(STALENESS_LEG_LABELS), label)
        )
    if not isinstance(reason, str) or not reason.strip():
        raise SignalShapeError("a staleness leg must carry a reason")
    row = value_block(value, method, coverage, timestamp)
    row["leg"] = leg
    row["label"] = label
    row["reason"] = reason
    return row


def render_staleness(
    *,
    semantic_enforcement: bool,
    last_verified_coverage: Any,
    verify_count: Any,
    method: str,
    timestamp: str,
    coverage: str = "the carrier's window",
) -> dict[str, Any]:
    """Render the STALENESS signal — TWO legs, never merged.

    Leg 1 (``last_verified`` coverage) is LIVE. Leg 2 (the gate's
    ``verify_count``) is DARK while ``pok_gate.semantic_enforcement`` is
    OFF and LIVE once it is ON. The two legs are separate rows with
    separate labels; the dark leg is never rendered as ``0`` and never
    as "never verified".
    """
    leg1 = staleness_leg(
        leg="last_verified_coverage",
        label="LIVE",
        value=last_verified_coverage,
        method=method,
        coverage=coverage,
        timestamp=timestamp,
        reason=STALENESS_LIVE_REASON,
    )
    if semantic_enforcement:
        leg2 = staleness_leg(
            leg="gate_verify_count",
            label="LIVE",
            value=verify_count,
            method=method,
            coverage=coverage,
            timestamp=timestamp,
            reason=(
                "LIVE: the gate's no-delta MERGE path executes once "
                f"{SEMANTIC_ENFORCEMENT_KEY} is ON, so verify_count is a "
                "live read."
            ),
        )
    else:
        leg2 = staleness_leg(
            leg="gate_verify_count",
            label="DARK",
            value="UNMEASURABLE(dark leg — %s is OFF)" % SEMANTIC_ENFORCEMENT_KEY,
            method=method,
            coverage=coverage,
            timestamp=timestamp,
            reason=STALENESS_DARK_REASON,
        )
    return {
        "signal": "staleness",
        "legs": [leg1, leg2],
        "leg_count": value_block(
            2,
            "the staleness shape — two labelled legs, never merged",
            "the staleness signal's legs",
            timestamp,
        ),
    }


def count_judged_writes(rows: Iterable[Mapping[str, Any]]) -> int:
    """Count JUDGED WRITES — never ledger rows (D2.6).

    A judged write is a ledger row whose ``phase`` is ``ADMISSION`` and
    whose ``verdict`` is a JUDGED verdict. The ledger also holds
    ``RETRIEVAL`` rows, the ``ASK_*`` chain rows and ``EXECUTION``
    rows, so a ledger-row denominator over-counts every write by two to
    three times.
    """
    count = 0
    for row in rows:
        if row.get("phase") != ADMISSION_PHASE:
            continue
        if row.get("verdict") not in JUDGED_VERDICTS:
            continue
        count += 1
    return count


def render_capture_admission(
    *,
    attempted: Any,
    admitted: Any,
    refused_by_reason: Mapping[str, Any],
    ineligible: Any,
    unknown: Any,
    method: str,
    timestamp: str,
    coverage: str = "the carrier's window",
) -> dict[str, Any]:
    """Render the CAPTURE ADMISSION signal — exactly FIVE columns.

    Each column is a VALUE BLOCK (no bare numbers). The ``ineligible``
    bucket carries its NAMED VACUITY in-band, so a reader cannot read
    the absence of a family-cap refusal as a pass.
    """
    refused: dict[str, Any] = {}
    for lexeme, block in refused_by_reason.items():
        if not isinstance(block, dict) or not all(f in block for f in VALUE_FIELDS):
            raise SignalShapeError(
                "refused_by_reason entry %r is not a value block" % lexeme
            )
        refused[lexeme] = dict(block)

    columns = {
        "attempted": value_block(attempted, method, coverage, timestamp),
        "admitted": value_block(admitted, method, coverage, timestamp),
        "refused_by_reason": value_block(refused, method, coverage, timestamp),
        "ineligible": value_block(
            ineligible, method, coverage, timestamp, vacuity=INELIGIBLE_VACUITY
        ),
        "unknown": value_block(unknown, method, coverage, timestamp),
    }
    missing = [c for c in CAPTURE_ADMISSION_COLUMNS if c not in columns]
    if missing:
        raise SignalShapeError("capture admission is missing columns: %s" % missing)
    extra = [c for c in columns if c not in CAPTURE_ADMISSION_COLUMNS]
    if extra:
        raise SignalShapeError("capture admission carries unknown columns: %s" % extra)
    return {
        "signal": "capture_admission",
        "columns": columns,
        "column_order": list(CAPTURE_ADMISSION_COLUMNS),
        "judged_writes_rule": (
            "verdict metrics count JUDGED WRITES (phase=ADMISSION rows whose "
            "verdict is %s), not ledger rows" % (", ".join(JUDGED_VERDICTS),)
        ),
    }


def render_signals(
    *,
    staleness: Mapping[str, Any] | None = None,
    capture_admission: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render BOTH mandated signals into one block (report section 3).

    An absent signal renders ``UNMEASURABLE(<reason>)`` IN PLACE — it is
    never omitted, because an omitted section reads as "not applicable",
    which is a different claim.
    """
    out: dict[str, Any] = {}
    for key, block in (
        ("staleness", staleness),
        ("capture_admission", capture_admission),
    ):
        if block is None:
            out[key] = "UNMEASURABLE(the signal was not supplied to this render)"
        else:
            out[key] = dict(block)
    return out

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
