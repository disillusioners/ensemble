"""The classifier's bucket table (P2 T2.5) — DATA, never code.

THE WHOLE POINT OF D2.9 IS THAT THE BUCKET SET IS DATA.  The harness
(``daemon.services.learning_engine.classifier``) reads this table; the
harness body never names a bucket's content, so the relay fills a TABLE and
not a code path (R2.9: "the classifier harness is written to the buckets it
will one day have and must be rewritten on relay" — this table is the
answer to that risk).

FIVE ROWS, A–E, EXACTLY (G2.9).  Every row's ``status`` cell carries the
LITERAL marker ``TO FILL FROM THE REVIEW'S TESTS — reconcile on relay``
(D2.7/D2.9: the markers are literal and are not paraphrased).  The G2.9
census is over MARKED ROWS, not over prose mentions of the marker: a reader
(or a script) must find five marked ROWS in the table data.

NOTHING IS INVENTED.  The ``predicate`` / ``required_evidence`` /
``definition`` cells are the placeholder ``⟨TO FILL⟩`` on every row,
because the review's TESTS have not landed.  §4.0 says the columns are
"empty until the relay fills them"; the placeholder IS that emptiness.  An
unfilled predicate means **NO CLASSIFICATION** — never "always true"
(D2.9, G2.9) — so the SHIPPED TABLE CLASSIFIES NOTHING: every input returns
``UNKNOWN`` until the relay fills the rows.

The ``required_evidence`` cell is rendered here exactly as §4.0 renders it
(the bare placeholder token).  A FILLED row must supply a LIST of evidence
field names; the harness reads any non-list / placeholder value as
"unfilled", which makes the row inert (§"no classification").

The relay's fill-in contract (the harness's grammar for a filled row) is
documented in ``daemon/services/learning_engine/classifier.py``.
"""

from __future__ import annotations

from typing import Any

#: The literal marker D2.7/D2.9 fixes for the classifier rows.  The metric
#: slots carry the parallel marker "TO FILL FROM THE REVIEW'S SPEC — ...".
#: The two markers are NOT the same string and are NOT consolidated.
BUCKET_STATUS_MARKER = "TO FILL FROM THE REVIEW'S TESTS — reconcile on relay"

#: The unfilled-cell placeholder, verbatim from the plan's §4.0 tables.
PLACEHOLDER = "⟨TO FILL⟩"

#: The five bucket ids, exactly (G2.9).  The harness does not depend on this
#: tuple — it reads whatever rows a table carries — but the census and the
#: relay contract are stated against it.
BUCKET_IDS: tuple[str, ...] = ("A", "B", "C", "D", "E")

#: The four fields every bucket row carries (D2.9 / T2.5):
#: ``{bucket -> {predicate, required_evidence[], definition, status}}``.
BUCKET_FIELDS: tuple[str, ...] = ("predicate", "required_evidence", "definition", "status")


def _unfilled_row() -> dict[str, Any]:
    """One unfilled bucket row — the placeholder in every content cell.

    ``status`` carries the LITERAL marker (not the placeholder): the status
    cell states that the row is unreconciled, and G2.9 counts those cells.
    """
    return {
        "predicate": PLACEHOLDER,
        "required_evidence": PLACEHOLDER,
        "definition": PLACEHOLDER,
        "status": BUCKET_STATUS_MARKER,
    }


#: THE TABLE.  Five rows, A–E; every content cell is the placeholder; every
#: status cell carries the literal marker.  Mutate a copy, never this.
CLASSIFIER_TABLE: dict[str, dict[str, Any]] = {
    bucket_id: _unfilled_row() for bucket_id in BUCKET_IDS
}


def is_placeholder(value: Any) -> bool:
    """True iff ``value`` is an UNFILLED cell (the relay has not landed).

    Unfilled means: ``None``; the empty string; a string carrying a
    "TO FILL" marker (so both ``⟨TO FILL⟩`` and the long status marker read
    as unfilled); or a list/tuple that is empty or that holds ANY unfilled
    entry (a requirement list holding a placeholder is not a requirement
    list — fail-closed, because a bucket that "needs no evidence" would
    otherwise be indistinguishable from an unfilled one, and an unfilled
    bucket must not classify).
    """
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == "" or "TO FILL" in value.upper()
    if isinstance(value, (list, tuple)):
        return len(value) == 0 or any(is_placeholder(item) for item in value)
    return False

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
