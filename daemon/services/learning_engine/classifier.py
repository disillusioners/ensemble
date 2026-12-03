"""The table-driven classifier harness (P2 T2.5) — D2.9 / D2.10 / D2.11.

THE HARNESS IS GENERIC OVER THE TABLE.  It reads the rows a table carries
and never hard-codes a bucket's content: the bucket set is DATA
(``daemon.services.learning_engine.classifier_table``), so the relay fills a
table and not a code path (D2.9, R2.9).

WHAT IT REFUSES TO DO (each refusal is a TEST, not a convention — D2.11):

* **No bucket row ⇒ ``UNKNOWN`` for every input.**  There is NO DEFAULT
  BUCKET: a default IS a guess (D2.11).
* **An unfilled predicate ⇒ no classification.**  An empty predicate means
  "no classification", never "always true" (D2.9, G2.9).  The SHIPPED table
  is unfilled, so it classifies NOTHING: every input returns ``UNKNOWN``
  (G2.9, R2.9).
* **A missing required-evidence field ⇒ ``UNKNOWN``, naming the field.**
  The attempt does NOT fall through to a neighbouring bucket (D2.9's
  "Wrong" column, G2.4, G2.5).
* **No receipt ⇒ ``UNKNOWN``, never a guess** — for EVERY carrier,
  including skills, the one carrier whose USED stage is closed (D2.11,
  G2.4).  This is the ONE rule wired now.

NO P4 REASON TOKENS ARE EMITTED.  The plan's §7 attributes "the classifier's
``refused_by_reason`` column" to P2, but that column is the CAPTURE
ADMISSION signal's column (D2.5, T2.3 — the parallel coder's row shape),
and P4 owns the reason-token vocabulary.  This module therefore emits NO
``refused_by_reason`` lexeme at all: a refusal NAMES THE MISSING EVIDENCE
FIELD (``missing_evidence``), which is what D2.11's rule needs.  The
attribution in §7 is a PLAN AMBIGUITY — see the report.

RECONCILIATION (LABELLED) — the D2.10 / D2.11 / G2.4 / G2.5 interplay
=======================================================================
D2.11 says "no receipt ⇒ UNKNOWN, for ANY carrier"; D2.10 + G2.5 say "a
carrier with NO usage table classifies as D-BY-PROOF"; R2.4 warns that
parking such a carrier in ``UNKNOWN`` "under-reports the structural limit".
Those could not all hold for a no-usage-table carrier that has no receipt
until the plan ruled on whether the D-BY-PROOF verdict CONSUMES the receipt.
**RULED 2026-12-03 (D2.11 AMENDED in ``decisions.md`` + ``phase2-plan.md``;
the implementation below MATCHES the ruling — no behavioural change):** the
no-receipt rule governs every **EVIDENTIARY** classification; **``D-BY-PROOF``
is a STRUCTURAL proof and consumes no receipt** (its absence is provable from
the system's shape); **``D-UNKNOWN`` is reachable only with a receipt
present.** The reading, implemented here and previously labelled in the code:

* ``D-BY-PROOF`` is a STRUCTURAL PROOF about the carrier's MECHANISM (no
  usage table / no feedback hook / no per-item access log ⇒ the USED stage
  is not computable IN PRINCIPLE).  It consumes NO receipt and infers
  nothing from the receipt's absence — it does not conclude "not used"; it
  concludes "not computable".  It is therefore reachable with or without a
  receipt, and P4's D=0-BY-PROOF baseline stays renderable (P4 D4.7,
  G4.7; R2.4).
* EVERY OTHER classification consumes the receipt, so a missing receipt
  yields ``UNKNOWN`` — including for skills, whose USED stage is closed
  (D2.11, G2.4, P4 G4.7 "the C/D 'unknown' bucket still holds for the
  RECEIPT side").
* ``D-UNKNOWN`` is the label for a carrier whose USED stage IS computable in
  principle but whose USED-side measurement is NOT YET COMPUTED — D2.10's
  operative parenthetical.  It is reachable only with a receipt present,
  because D2.11's rule keeps the no-receipt case at ``UNKNOWN``.

THE RELAY'S FILL-IN CONTRACT (the grammar for a filled row)
==========================================================
A bucket row is ``{predicate, required_evidence[], definition, status}``.

* ``predicate`` — EITHER a MAPPING ``{evidence_field: expected_value}``
  (every field must be present in the evidence and equal the expected
  value; booleans compare by type and value), OR a callable
  ``predicate(evidence) -> bool``.  An empty mapping, an empty string, a
  placeholder, or ``None`` makes the row INERT (it cannot classify).
* ``required_evidence`` — a LIST of evidence field names the row needs.
  A non-list, an empty list, or a list holding a placeholder makes the row
  INERT (fail-closed).
* ``definition`` / ``status`` — prose; never read by the harness.

THE CARRIER-PROPERTIES INPUT (DATA the harness CONSUMES)
=========================================================
The harness does NOT define the carrier enum — its content is P4's T4.5.
It consumes a carrier-properties record:

``{"carrier_id": str,
   "used_stage_computable_in_principle": bool,
   "usage_measurement_state": "computed" | "not-yet-computed"}``

``used_stage_computable_in_principle`` is P4 D4.7's INPUT: it is False for
the carriers with no usage table / no feedback hook / no per-item access
log, and True for skills (``skill_usage_records``).  A missing or
non-boolean value is a missing evidence field: the harness refuses with
``UNKNOWN`` and names it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from daemon.services.learning_engine.classifier_table import is_placeholder

#: The refusal bucket.  Not a bucket letter — the plan fixes five buckets
#: (A–E) and this is the refusal they all share.
UNKNOWN = "UNKNOWN"

#: D2.10's two labels for bucket D.
D_BY_PROOF = "D-BY-PROOF"
D_UNKNOWN = "D-UNKNOWN"

#: The bucket whose two labels D2.10 / G2.5 / G2.9 name.
D_BUCKET = "D"

#: The evidence field that carries the receipt (P4 produces it; the harness
#: only reads it).  Its NAME is a harness contract constant — the plan does
#: not fix it.
RECEIPT_FIELD = "receipt"

#: Carrier-property keys (P4 D4.7's input; the carrier enum's CONTENT is
#: P4's T4.5 — the harness consumes the properties, it does not define the
#: carriers).
CARRIER_ID_FIELD = "carrier_id"
CARRIER_USED_COMPUTABLE_FIELD = "used_stage_computable_in_principle"
CARRIER_USAGE_STATE_FIELD = "usage_measurement_state"

#: The two USED-side measurement states.  ``not-yet-computed`` is D2.10's
#: "computable in principle, not yet computed" ⇒ the ``D-UNKNOWN`` label.
USAGE_STATE_COMPUTED = "computed"
USAGE_STATE_NOT_YET_COMPUTED = "not-yet-computed"


@dataclass(frozen=True)
class ClassificationResult:
    """The harness's verdict.

    ``bucket`` is one of A–E or ``UNKNOWN``.  ``label`` carries D2.10's
    sub-label for bucket D (``D-BY-PROOF`` / ``D-UNKNOWN``) and is ``None``
    otherwise.  ``missing_evidence`` NAMES the missing evidence FIELD(S) —
    it is not a reason code, and no ``refused_by_reason`` lexeme is ever
    emitted (see the module docstring).
    """

    bucket: str
    label: str | None = None
    carrier: str | None = None
    attempted_bucket: str | None = None
    missing_evidence: tuple[str, ...] = ()

    @property
    def is_classified(self) -> bool:
        """True iff a bucket was actually concluded (not a refusal)."""
        return self.bucket != UNKNOWN

    def to_dict(self) -> dict[str, Any]:
        return {
            "bucket": self.bucket,
            "label": self.label,
            "carrier": self.carrier,
            "attempted_bucket": self.attempted_bucket,
            "missing_evidence": list(self.missing_evidence),
        }


class _PredicateUnreadable(Exception):
    """A predicate raised instead of answering — the harness refuses."""


def _is_inert_predicate(predicate: Any) -> bool:
    """True iff the predicate cannot classify (empty / placeholder / None).

    An EMPTY predicate means "no classification", NEVER "always true"
    (D2.9, G2.9).  An empty MAPPING is included here for the same reason: a
    vacuous conjunction of zero conditions would hold for every input.
    """
    if is_placeholder(predicate):
        return True
    if isinstance(predicate, Mapping) and not predicate:
        return True
    return False


def _required_evidence(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The row's required evidence fields (empty when the cell is not a list)."""
    value = row.get("required_evidence")
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    return ()


def _has_usable_required_evidence(row: Mapping[str, Any]) -> bool:
    """True iff the row declares a real (non-placeholder, non-empty) list."""
    value = row.get("required_evidence")
    if not isinstance(value, (list, tuple)) or len(value) == 0:
        return False
    return not any(is_placeholder(item) for item in value)


def usable_rows(table: Any) -> tuple[tuple[str, Mapping[str, Any]], ...]:
    """The table's rows that CAN classify, in declared order.

    A row is INERT when its predicate is unfilled/empty (D2.9) or its
    ``required_evidence`` cell is unfilled (fail-closed).  An inert row is
    skipped — it can neither classify nor block.  The SHIPPED table has five
    inert rows, so it has NO usable row and therefore classifies nothing
    (G2.9, R2.9).
    """
    if not isinstance(table, Mapping):
        return ()
    rows: list[tuple[str, Mapping[str, Any]]] = []
    for bucket_id, row in table.items():
        if not isinstance(row, Mapping):
            continue
        if _is_inert_predicate(row.get("predicate")):
            continue
        if not _has_usable_required_evidence(row):
            continue
        rows.append((str(bucket_id), row))
    return tuple(rows)


def _predicate_inputs(predicate: Any) -> tuple[str, ...]:
    """The evidence fields a mapping predicate reads."""
    if isinstance(predicate, Mapping):
        return tuple(str(key) for key in predicate.keys())
    return ()


def _value_matches(actual: Any, expected: Any) -> bool:
    """Strict equality: booleans match booleans only, never 0/1."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return isinstance(actual, bool) and isinstance(expected, bool) and actual is expected
    return actual == expected


def _evaluate_predicate(predicate: Any, evidence: Mapping[str, Any]) -> bool:
    """True iff the predicate holds against the evidence.

    Raises ``_PredicateUnreadable`` when a callable predicate raises: an
    unreadable predicate is a refusal, never a guess.
    """
    if isinstance(predicate, Mapping):
        for field, expected in predicate.items():
            if not _value_matches(evidence.get(str(field)), expected):
                return False
        return True
    if callable(predicate):
        try:
            return bool(predicate(evidence))
        except Exception as exc:  # noqa: BLE001 — a raising predicate is a refusal
            raise _PredicateUnreadable(str(exc)) from exc
    raise _PredicateUnreadable("unsupported predicate type: %s" % type(predicate).__name__)


def receipt_present(evidence: Mapping[str, Any]) -> bool:
    """True iff the receipt evidence is PRESENT.

    Absent means: the field is missing, ``None``, or an empty container.
    "Absent" is the D2.11 trigger — it never means "there is no receipt
    because nothing happened"; it means the harness cannot see one.
    """
    if not isinstance(evidence, Mapping):
        return False
    value = evidence.get(RECEIPT_FIELD)
    if value is None:
        return False
    if isinstance(value, (Mapping, list, tuple, str, bytes)) and len(value) == 0:
        return False
    return True


def _used_stage_computable(carrier: Any) -> tuple[bool | None, tuple[str, ...]]:
    """``(computable, missing_fields)`` from the carrier properties.

    ``None`` in the first slot means the property itself is missing or is
    not a boolean — a missing evidence field, refused (fail-closed).
    """
    if not isinstance(carrier, Mapping) or CARRIER_USED_COMPUTABLE_FIELD not in carrier:
        return None, (CARRIER_USED_COMPUTABLE_FIELD,)
    value = carrier[CARRIER_USED_COMPUTABLE_FIELD]
    if not isinstance(value, bool):
        return None, (CARRIER_USED_COMPUTABLE_FIELD,)
    return value, ()


def _usage_measurement_state(carrier: Any) -> tuple[str | None, tuple[str, ...]]:
    """``(state, missing_fields)`` from the carrier properties."""
    if not isinstance(carrier, Mapping) or CARRIER_USAGE_STATE_FIELD not in carrier:
        return None, (CARRIER_USAGE_STATE_FIELD,)
    value = carrier[CARRIER_USAGE_STATE_FIELD]
    if value not in (USAGE_STATE_COMPUTED, USAGE_STATE_NOT_YET_COMPUTED):
        return None, (CARRIER_USAGE_STATE_FIELD,)
    return value, ()


def classify(
    table: Any,
    carrier: Any,
    evidence: Any,
) -> ClassificationResult:
    """Classify one input against the bucket TABLE.

    ``table`` is the bucket table (DATA); ``carrier`` is the
    carrier-properties record (P4 D4.7's input — see the module docstring);
    ``evidence`` is the evidence bundle the predicates read and the receipt
    is carried in.

    THE LADDER (each step is a refusal, never a guess):

    1. No usable row ⇒ ``UNKNOWN``.  No default bucket exists.
    2. For each usable row, in declared order:
       a. the predicate's fields must be present in the evidence — an
          unreadable predicate is a refusal naming the missing field;
       b. the predicate must hold, else the next row is tried;
       c. the row's required evidence must be present — a missing field
          yields ``UNKNOWN`` naming it, with NO fall-through to the next
          row;
       d. for bucket D: the carrier's structural verdict (see the
          reconciliation in the module docstring);
       e. the receipt must be present — otherwise ``UNKNOWN`` naming
          ``receipt`` (D2.11, the ONE wired rule);
       f. otherwise the bucket is concluded, with D2.10's label for bucket D.
    3. No row's predicate held ⇒ ``UNKNOWN``.  No default bucket.
    """
    carrier_map: Mapping[str, Any] = carrier if isinstance(carrier, Mapping) else {}
    evidence_map: Mapping[str, Any] = evidence if isinstance(evidence, Mapping) else {}
    carrier_id = carrier_map.get(CARRIER_ID_FIELD)
    carrier_id = carrier_id if isinstance(carrier_id, str) else None

    rows = usable_rows(table)
    if not rows:
        return ClassificationResult(bucket=UNKNOWN, carrier=carrier_id)

    for bucket_id, row in rows:
        predicate = row.get("predicate")

        # (a) the predicate's own fields must be readable
        absent_inputs = [f for f in _predicate_inputs(predicate) if f not in evidence_map]
        if absent_inputs:
            return ClassificationResult(
                bucket=UNKNOWN,
                carrier=carrier_id,
                attempted_bucket=bucket_id,
                missing_evidence=tuple(absent_inputs),
            )

        # (b) the predicate decides WHICH bucket is attempted
        try:
            holds = _evaluate_predicate(predicate, evidence_map)
        except _PredicateUnreadable:
            return ClassificationResult(
                bucket=UNKNOWN,
                carrier=carrier_id,
                attempted_bucket=bucket_id,
            )
        if not holds:
            continue

        # (c) the attempted bucket's required evidence must be complete —
        #     NO fall-through to a neighbouring bucket
        missing = [f for f in _required_evidence(row) if f not in evidence_map]
        if missing:
            return ClassificationResult(
                bucket=UNKNOWN,
                carrier=carrier_id,
                attempted_bucket=bucket_id,
                missing_evidence=tuple(missing),
            )

        # (d) bucket D's structural verdict: D-BY-PROOF consumes NO receipt
        #     (see the RECONCILIATION block in the module docstring)
        if bucket_id == D_BUCKET:
            computable, missing_property = _used_stage_computable(carrier_map)
            if missing_property:
                return ClassificationResult(
                    bucket=UNKNOWN,
                    carrier=carrier_id,
                    attempted_bucket=bucket_id,
                    missing_evidence=missing_property,
                )
            if not computable:
                return ClassificationResult(
                    bucket=D_BUCKET,
                    label=D_BY_PROOF,
                    carrier=carrier_id,
                    attempted_bucket=bucket_id,
                )

        # (e) THE ONE WIRED RULE — no receipt ⇒ UNKNOWN, never a guess
        if not receipt_present(evidence_map):
            return ClassificationResult(
                bucket=UNKNOWN,
                carrier=carrier_id,
                attempted_bucket=bucket_id,
                missing_evidence=(RECEIPT_FIELD,),
            )

        # (f) the verdict
        label: str | None = None
        if bucket_id == D_BUCKET:
            state, missing_state = _usage_measurement_state(carrier_map)
            if missing_state:
                return ClassificationResult(
                    bucket=UNKNOWN,
                    carrier=carrier_id,
                    attempted_bucket=bucket_id,
                    missing_evidence=missing_state,
                )
            if state == USAGE_STATE_NOT_YET_COMPUTED:
                label = D_UNKNOWN
        return ClassificationResult(
            bucket=bucket_id,
            label=label,
            carrier=carrier_id,
            attempted_bucket=bucket_id,
        )

    # No row's predicate held — NO default bucket.
    return ClassificationResult(bucket=UNKNOWN, carrier=carrier_id)

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
