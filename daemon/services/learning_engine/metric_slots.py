"""The SEVEN-SLOT metric structure + the CUT-LIST (P2 T2.4).

PURE DATA MODULE — dormant, import-time-side-effect-free.

D5.18: the seven metric slots are a TABLE SHAPE with four fields each —
``name · surface · computation · EXISTS|CREATE`` — and EVERY slot is
marked ``TO FILL FROM THE REVIEW'S SPEC — reconcile on relay``. **No
metric is invented**: the slots are a shape to reconcile on relay, not a
populated spine. The cost probe's ``M1``–``M7`` is explicitly NOT "the
seven" (D5.18).

D2.8: the PROVISIONAL-to-CUT migration rule is a SCHEMA FIELD —
``superseded_proposals[]`` on EVERY slot row, plus ``provisional_from``
(the citable probe finding that populated a slot). On relay, any
provisional metric outside the seven MOVES to the CUT-LIST with its
evidence, and the report NAMES which earlier proposals did not survive.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from .value_shape import value_block

#: The literal marker, VERBATIM (D2.7). It is greppable and must not
#: be paraphrased: a reader (or a script) greps the artifact for it and
#: finds the MARKED ROWS.
TO_FILL_MARKER = "TO FILL FROM THE REVIEW'S SPEC — reconcile on relay"

#: The per-field placeholder the plan's table uses.
TO_FILL_VALUE = "⟨TO FILL⟩"

#: The four fields of a slot row (D5.18).
SLOT_FIELDS: tuple[str, ...] = ("name", "surface", "computation", "EXISTS|CREATE")

#: Every field a slot row carries. The four named fields come first;
#: the schema fields (D2.8) follow.
SLOT_ROW_FIELDS: tuple[str, ...] = (
    "slot",
    *SLOT_FIELDS,
    "status",
    "provisional_from",
    "superseded_proposals",
)

#: The CUT-LIST's columns. Every cut row carries its EVIDENCE.
CUT_LIST_COLUMNS: tuple[str, ...] = ("proposal", "why_cut", "evidence")

#: The cost probe's list is NOT "the seven" (D5.18). These strings must
#: never appear as a label for the seven.
FORBIDDEN_SLOT_LABELS: tuple[str, ...] = ("M1–M7", "M1-M7")


class MetricSlotError(ValueError):
    """The slot table or the cut list violates its own rules."""


def _slot(n: int) -> dict[str, Any]:
    return {
        "slot": str(n),
        "name": TO_FILL_VALUE,
        "surface": TO_FILL_VALUE,
        "computation": TO_FILL_VALUE,
        "EXISTS|CREATE": TO_FILL_VALUE,
        "status": TO_FILL_MARKER,
        # No slot is populated today, so neither schema field carries a
        # value: `provisional_from` names the citable probe finding that
        # populated a slot (there is none yet) and
        # `superseded_proposals[]` is empty.
        "provisional_from": None,
        "superseded_proposals": [],
    }


#: The SEVEN slot rows — the shape only, every field a placeholder.
METRIC_SLOTS: tuple[dict[str, Any], ...] = tuple(_slot(n) for n in range(1, 8))

#: The CUT-LIST. It is populated ON RELAY: "a provisional metric outside
#: the seven moves to the cut list with evidence on relay" (the
#: consolidation map's §4 note). Nothing has been populated from a
#: provisional source yet — every slot is still TO FILL — so the list is
#: EMPTY today. It is a TABLE with its columns, not a paragraph.
CUT_LIST: tuple[dict[str, str], ...] = ()


def slot_is_populated(row: Mapping[str, Any]) -> bool:
    """True when a slot row carries a real value in any of its four fields."""
    for field in SLOT_FIELDS:
        value = row.get(field)
        if value is None:
            continue
        if isinstance(value, str) and value.strip() in ("", TO_FILL_VALUE):
            continue
        return True
    return False


def marked_slot_rows(rows: Iterable[Mapping[str, Any]] = METRIC_SLOTS) -> int:
    """The census over MARKED ROWS — not over prose mentions (D2.7).

    Only a table ROW may carry the marker; the programme may REFER to
    the marker string in prose, and that prose is NOT a marked row.
    """
    return sum(1 for row in rows if row.get("status") == TO_FILL_MARKER)


def validate_metric_slots(rows: Iterable[Mapping[str, Any]] = METRIC_SLOTS) -> None:
    """Validate the slot table. Raises :class:`MetricSlotError`.

    * exactly SEVEN rows;
    * every row carries the four named fields plus the three schema
      fields;
    * every row's status cell carries the LITERAL marker;
    * a POPULATED row carries a non-empty ``provisional_from`` (R2.1);
    * every ``superseded_proposals[]`` entry carries its evidence.
    """
    rows = list(rows)
    if len(rows) != 7:
        raise MetricSlotError("the metric table must have exactly 7 rows, got %d" % len(rows))
    for row in rows:
        missing = [f for f in SLOT_ROW_FIELDS if f not in row]
        if missing:
            raise MetricSlotError("slot %r is missing fields: %s" % (row.get("slot"), missing))
        extra = [f for f in row if f not in SLOT_ROW_FIELDS]
        if extra:
            raise MetricSlotError("slot %r carries unknown fields: %s" % (row.get("slot"), extra))
        if row.get("status") != TO_FILL_MARKER:
            raise MetricSlotError(
                "slot %r does not carry the literal marker %r" % (row.get("slot"), TO_FILL_MARKER)
            )
        if not isinstance(row.get("superseded_proposals"), list):
            raise MetricSlotError("slot %r: superseded_proposals must be a list" % row.get("slot"))
        if slot_is_populated(row):
            source = row.get("provisional_from")
            if not (isinstance(source, str) and source.strip()):
                raise MetricSlotError(
                    "slot %r is populated but carries no provisional_from — a populated "
                    "row without a citable source is a fabricated metric" % row.get("slot")
                )
        for entry in row.get("superseded_proposals") or []:
            if not isinstance(entry, Mapping):
                raise MetricSlotError(
                    "slot %r: a superseded proposal must be a mapping" % row.get("slot")
                )
            if not entry.get("proposal") or not entry.get("evidence"):
                raise MetricSlotError(
                    "slot %r: a superseded proposal must carry its proposal AND its evidence"
                    % row.get("slot")
                )


def validate_cut_list(rows: Iterable[Mapping[str, str]] = CUT_LIST) -> None:
    """Validate the CUT-LIST. Raises :class:`MetricSlotError`.

    Every cut row carries its columns and its EVIDENCE — a cut without
    evidence is a silent drop (D2.8).
    """
    for row in rows:
        missing = [c for c in CUT_LIST_COLUMNS if c not in row]
        if missing:
            raise MetricSlotError("cut row %r is missing columns: %s" % (row.get("proposal"), missing))
        if not (row.get("proposal") or "").strip():
            raise MetricSlotError("a cut row must name the proposal it cut")
        if not (row.get("why_cut") or "").strip():
            raise MetricSlotError("cut row %r carries no reason" % row.get("proposal"))
        if not (row.get("evidence") or "").strip():
            raise MetricSlotError("cut row %r carries no evidence" % row.get("proposal"))


def render_metric_slots(
    *,
    method: str = "the P2 metric-slots table (the shape only — no metric is invented)",
    timestamp: str = "not a measurement — a table shape awaiting the review's spec",
) -> dict[str, Any]:
    """Render the seven-slot table + the cut list as value blocks."""
    validate_metric_slots()
    validate_cut_list()
    rows = [
        {
            "value": {
                "slot": row["slot"],
                "name": row["name"],
                "surface": row["surface"],
                "computation": row["computation"],
                "EXISTS|CREATE": row["EXISTS|CREATE"],
                "status": row["status"],
                "provisional_from": row["provisional_from"],
                "superseded_proposals": list(row["superseded_proposals"]),
            },
            "method": method,
            "coverage": "the seven-slot table shape (all seven rows)",
            "timestamp": timestamp,
        }
        for row in METRIC_SLOTS
    ]
    cut_rows = [
        {
            "value": {
                "proposal": row["proposal"],
                "why_cut": row["why_cut"],
                "evidence": row["evidence"],
            },
            "method": method,
            "coverage": "the cut list (empty until the relay moves a provisional metric into it)",
            "timestamp": timestamp,
        }
        for row in CUT_LIST
    ]
    return {
        "rows": rows,
        "row_count": value_block(
            len(rows),
            method,
            "the seven-slot table shape (all seven rows)",
            timestamp,
        ),
        "marked_row_count": value_block(
            marked_slot_rows(),
            method,
            "the census over MARKED ROWS — not over prose mentions of the marker",
            timestamp,
        ),
        "cut_list": {
            "columns": list(CUT_LIST_COLUMNS),
            "rows": cut_rows,
            "row_count": value_block(
                len(cut_rows),
                method,
                "the cut list (empty until the relay moves a provisional metric into it)",
                timestamp,
            ),
            "note": (
                "the cut list is populated ON RELAY — a provisional metric outside "
                "the seven moves here with its evidence; it is never silently kept"
            ),
        },
        "migration_rule": (
            "on relay, any provisional metric outside the seven moves to the cut "
            "list with its evidence, and the report names which earlier proposals "
            "did not survive"
        ),
    }

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
