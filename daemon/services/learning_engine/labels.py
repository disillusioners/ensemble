"""The CLOSED false-dark label vocabulary + D2.16's reconciliation table (P2 T2.2).

PURE DATA MODULE — dormant, import-time-side-effect-free. It touches no
DB, no network and no filesystem; importing it starts nothing and wires
nothing (fence 9 / §2 Out: "no daemon behaviour, no runtime wiring").

The table below is D2.16's reconciliation table, transcribed VERBATIM
(``.agents/shared/planning/learning-engine/phase2-plan.md`` §4.0b). It is
the AUTHORITATIVE statement of the closed set. Every population the
programme quotes — names enumerated, rows, canonical ids, defined,
emittable — is DERIVED from this table; none of them is a literal
asserted beside it (D2.2: "The count now comes from this table alone").

THE `defined` FLAG IS DERIVED, NOT A COLUMN (G2.3(b)): D2.16 fixes the
columns to nine, so `defined` cannot be one of them. An ALIAS row
INHERITS its canonical target's flag; the FD family row is false; a
placeholder ("NOT DEFINED IN THIS TREE", "(none — …)") NEVER satisfies a
definition; and a REAL definition or example on a `defined=false` row is
a FAIL (raised here, not tolerated).
"""

from __future__ import annotations

import re
from typing import Any, Sequence

#: The NINE columns D2.16 fixes, transcribed verbatim from §4.0b's
#: header row. `defined` is NOT among them.
RECONCILIATION_COLUMNS: tuple[str, ...] = (
    "label",
    "in plan?",
    "in commission?",
    "FD family?",
    "keep/drop/alias",
    "canonical id",
    "definition",
    "example",
    "provenance",
)

#: Placeholder markers. A placeholder NEVER satisfies a definition
#: (G2.3(b)) and is permitted ONLY on a `defined=false` row.
PLACEHOLDER_DEFINITION_MARKER = "NOT DEFINED IN THIS TREE"
PLACEHOLDER_EXAMPLE_MARKER = "(none"

#: The FD family stands for SEVEN names in ONE row (D2.16's preamble
#: states the granularity once). Its verdict is the FAMILY's verdict.
FD_FAMILY_ROW_COUNT = 7


class LabelTableError(ValueError):
    """The reconciliation table violates one of its own rules."""


def _row(
    label: str,
    in_plan: str,
    in_commission: str,
    fd_family: str,
    verdict: str,
    canonical_id: str,
    definition: str,
    example: str,
    provenance: str,
) -> dict[str, str]:
    return {
        "label": label,
        "in plan?": in_plan,
        "in commission?": in_commission,
        "FD family?": fd_family,
        "keep/drop/alias": verdict,
        "canonical id": canonical_id,
        "definition": definition,
        "example": example,
        "provenance": provenance,
    }


#: D2.16's reconciliation table — THIRTEEN rows, one per LABEL NAME
#: across every vocabulary the programme knows. Markdown emphasis in the
#: source table is TYPOGRAPHY, not data; the emphasis markers are
#: stripped and the prose is otherwise verbatim.
RECONCILIATION_TABLE: tuple[dict[str, str], ...] = (
    _row(
        label="two-ceilings / two-populations",
        in_plan="yes",
        in_commission="yes (S1)",
        fd_family="—",
        verdict="keep",
        canonical_id="S1",
        definition="two ceilings or two populations averaged into one number",
        example='a "carrier count" without the three-population split',
        provenance="commission (`_commission-brief.md:170`)",
    ),
    _row(
        label="stale-snapshot-survives-restart",
        in_plan="yes",
        in_commission="yes (S2)",
        fd_family="—",
        verdict="keep",
        canonical_id="S2",
        definition="a census read from a boot-time snapshot after a registration changed",
        example="the census served from a boot snapshot",
        provenance="commission (`:170`)",
    ),
    _row(
        label="headline-describes-dark-behavior",
        in_plan="yes",
        in_commission="yes (S3)",
        fd_family="—",
        verdict="keep",
        canonical_id="S3",
        definition="the headline describes dark behaviour as if it were live",
        example='"the metrics door is dark" (it is LIVE)',
        provenance="commission (`:170`)",
    ),
    _row(
        label="structural-zero-reported-as-store-property",
        in_plan="yes",
        in_commission="yes (S4)",
        fd_family="—",
        verdict="keep",
        canonical_id="S4",
        definition="a structural zero reported as a property of the store",
        example='"the engine produces nothing" (it writes 3 `SKIPPED_SHADOW` rows/interval)',
        provenance="commission (`:170`)",
    ),
    _row(
        label="denominator-wrong-by-construction",
        in_plan="yes",
        in_commission="yes (S5)",
        fd_family="—",
        verdict="keep",
        canonical_id="S5",
        definition="the denominator is wrong by construction",
        example="a closed injector count; an unqualified lane-hours figure",
        provenance="commission (`:170`)",
    ),
    _row(
        label="key-queried-by-wrong-name-reads-as-absent",
        in_plan="yes",
        in_commission="yes (S6)",
        fd_family="—",
        verdict="keep",
        canonical_id="S6",
        definition="the key was queried by the wrong name, so it reads as absent",
        example="a prefix-dropped managed key",
        provenance="commission (`:170`)",
    ),
    _row(
        label="switch-scope misread",
        in_plan="yes (S7)",
        in_commission="no",
        fd_family="—",
        verdict="keep",
        canonical_id="S7",
        definition=(
            'a switch whose OFF state is read as "the mechanism is off" while '
            "it gates only a FRAGMENT"
        ),
        example='`limits.metrics_enabled=false` read as "metrics are off"',
        provenance="plan — `consolidation-map.md` §6 (D-CM-1)",
    ),
    _row(
        label="reason-code-collapse",
        in_plan="no",
        in_commission="no",
        fd_family="—",
        verdict="alias → `S3`",
        canonical_id="S3",
        definition=(
            "the reason code collapses several distinct causes into one, so the "
            "headline describes dark behaviour"
        ),
        example='one verdict token standing for "several causes"',
        provenance="front-door relayed — NOT in this tree",
    ),
    _row(
        label="wrong-subject",
        in_plan="no",
        in_commission="no",
        fd_family="—",
        verdict="alias → `S4`",
        canonical_id="S4",
        definition=(
            "the number measured belongs to a different subject than the one reported"
        ),
        example="a per-store count rendered as a property of the mechanism",
        provenance="front-door relayed — NOT in this tree",
    ),
    _row(
        label="proxy-for-state",
        in_plan="no",
        in_commission="no",
        fd_family="—",
        verdict="alias → `S5`",
        canonical_id="S5",
        definition="a proxy is reported where the state itself was never measured",
        example="an access count standing in for a use count",
        provenance="front-door relayed — NOT in this tree",
    ),
    _row(
        label="turn-end≠dead",
        in_plan="no",
        in_commission="no",
        fd_family="—",
        verdict="alias → `S2`",
        canonical_id="S2",
        definition=(
            "the end of a turn is not the same fact as death, so a stale snapshot survives"
        ),
        example='"the turn ended" read as "the instance is dead"',
        provenance="front-door relayed — NOT in this tree",
    ),
    _row(
        label="render-time-silent-drop",
        in_plan="no",
        in_commission="no",
        fd_family="—",
        verdict="alias → `S4`",
        canonical_id="S4",
        definition=(
            "a structural zero is dropped at render time and reported as a store property"
        ),
        example="a tier-3 render omitting a failing series ⇒ reported as absent",
        provenance="front-door relayed — NOT in this tree",
    ),
    _row(
        label="census labels FD-1 … FD-7",
        in_plan="yes (7 rows)",
        in_commission="yes (the FAMILY)",
        fd_family="yes",
        verdict="keep the family; NOT EMITTABLE until defined",
        canonical_id="FD-1 … FD-7",
        definition=(
            "NOT DEFINED IN THIS TREE — the names are carried by the commission "
            "(`:171`) but no in-tree document defines them"
        ),
        example="(none — a definition is required before an example can exist)",
        provenance=(
            "commission, family named only; definitions = a routed research task "
            "(AMD-11 / AMD-13(a))"
        ),
    ),
)


#: The five FRONT-DOOR-RELAYED names (AMD-11) — they appear in NO
#: in-tree document, so their provenance reads "front-door relayed — NOT
#: in this tree". They are ALIASED onto existing canonical ids, so they
#: add ROWS to the table but no IDS to the set.
FRONT_DOOR_RELAYED_NAMES: tuple[str, ...] = (
    "reason-code-collapse",
    "wrong-subject",
    "proxy-for-state",
    "turn-end≠dead",
    "render-time-silent-drop",
)

#: The commission's own names: S1–S6 + the FD family (13 names,
#: `_commission-brief.md:170-173`).
COMMISSION_CANONICAL_IDS: tuple[str, ...] = ("S1", "S2", "S3", "S4", "S5", "S6")
COMMISSION_FD_FAMILY_IDS: tuple[str, ...] = tuple(
    "FD-%d" % i for i in range(1, FD_FAMILY_ROW_COUNT + 1)
)

_ELLIPSIS_RE = re.compile(r"^([A-Za-z]+)-(\d+)\s*(?:…|\.\.\.)\s*([A-Za-z]+)-(\d+)$")


def expand_canonical_ids(cell: str) -> list[str]:
    """Expand a canonical-id CELL into the ids it stands for.

    ``"S1"`` → ``["S1"]``; ``"FD-1 … FD-7"`` → the seven ids. The FD
    family occupies ONE row standing for SEVEN names (D2.16), so the
    cell — not the row count — is the unit of expansion.
    """
    text = (cell or "").strip()
    if not text:
        return []
    m = _ELLIPSIS_RE.match(text)
    if not m:
        return [text]
    prefix, start, prefix2, end = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
    if prefix != prefix2:
        raise LabelTableError("canonical-id cell mixes prefixes: %r" % cell)
    if end < start:
        raise LabelTableError("canonical-id cell has a descending range: %r" % cell)
    return ["%s-%d" % (prefix, i) for i in range(start, end + 1)]


def is_placeholder(text: str) -> bool:
    """True when the text is a PLACEHOLDER, not a real definition/example.

    A placeholder NEVER satisfies a definition (G2.3(b)). Empty text is
    a placeholder too — "not written yet" is the same absence.
    """
    if text is None:
        return True
    stripped = text.strip()
    if not stripped:
        return True
    if PLACEHOLDER_DEFINITION_MARKER.lower() in stripped.lower():
        return True
    if stripped.lower().startswith(PLACEHOLDER_EXAMPLE_MARKER):
        return True
    return False


def _verdict_kind(row: dict[str, str]) -> str:
    """``keep`` / ``alias`` / ``drop`` — derived from the verdict cell."""
    verdict = (row.get("keep/drop/alias") or "").strip().lower()
    if verdict.startswith("alias"):
        return "alias"
    if verdict.startswith("drop"):
        return "drop"
    if verdict.startswith("keep"):
        return "keep"
    raise LabelTableError("unrecognised verdict cell: %r" % row.get("keep/drop/alias"))


def _alias_target(row: dict[str, str]) -> str:
    """The canonical id an ALIAS row points at (its canonical-id cell)."""
    ids = expand_canonical_ids(row.get("canonical id", ""))
    if len(ids) != 1:
        raise LabelTableError("alias row must name exactly one target: %r" % row.get("label"))
    return ids[0]


def derive_rows(rows: Sequence[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """Derive the per-row facts the table does NOT carry as columns.

    ``rows`` defaults to the module's own table; a caller may pass a
    synthetic table to exercise the derivation's RULES (the placeholder
    rule and the real-definition-on-an-undefined-row FAIL) without
    touching the shipped table.

    Derived facts per row: ``verdict_kind``, ``canonical_ids`` (the
    expanded cell), ``introduced_ids`` (the ids this row ADDS to the
    set — an alias adds none), ``names`` (the LABEL NAMES this row
    enumerates) and ``defined`` (the DERIVED flag).

    Raises :class:`LabelTableError` when a row violates D2.16's rules —
    most importantly when a ``defined=false`` row carries a REAL
    definition or example.
    """
    rows = list(RECONCILIATION_TABLE if rows is None else rows)
    for row in rows:
        missing = [c for c in RECONCILIATION_COLUMNS if c not in row]
        if missing:
            raise LabelTableError("row %r is missing columns: %s" % (row.get("label"), missing))
        extra = [k for k in row if k not in RECONCILIATION_COLUMNS]
        if extra:
            raise LabelTableError("row %r carries unknown columns: %s" % (row.get("label"), extra))

    # pass 1 — the mechanical facts
    derived: list[dict[str, Any]] = []
    for row in rows:
        kind = _verdict_kind(row)
        ids = expand_canonical_ids(row.get("canonical id", ""))
        if not ids:
            raise LabelTableError("row %r names no canonical id" % row.get("label"))
        derived.append(
            {
                "row": row,
                "verdict_kind": kind,
                "canonical_ids": ids,
                "introduced_ids": [] if kind == "alias" else list(ids),
                # An alias row enumerates ONE name (the relayed name);
                # a keep row enumerates one name per canonical id it
                # stands for (the FD family stands for seven).
                "names": 1 if kind == "alias" else len(ids),
                "alias_target": _alias_target(row) if kind == "alias" else None,
                "defined": None,
            }
        )

    # pass 2 — `defined`, derived per G2.3(b)
    keep_by_id: dict[str, dict[str, Any]] = {}
    for d in derived:
        if d["verdict_kind"] != "alias":
            for cid in d["canonical_ids"]:
                keep_by_id[cid] = d
    for d in derived:
        row = d["row"]
        if d["verdict_kind"] == "alias":
            target = keep_by_id.get(d["alias_target"])
            if target is None:
                raise LabelTableError(
                    "alias row %r targets %r, which no keep row introduces"
                    % (row.get("label"), d["alias_target"])
                )
            d["defined"] = target["defined"]
            continue
        real_definition = not is_placeholder(row.get("definition", ""))
        real_example = not is_placeholder(row.get("example", ""))
        d["defined"] = bool(real_definition and real_example)

    # pass 3 — the FAIL rule: a defined=false row may carry ONLY
    # placeholder text. A REAL definition/example there is a defect.
    for d in derived:
        if d["defined"] is not False:
            continue
        row = d["row"]
        if not is_placeholder(row.get("definition", "")) or not is_placeholder(row.get("example", "")):
            raise LabelTableError(
                "row %r is NOT emittable yet but carries a real definition/example — "
                "a placeholder is permitted ONLY on a defined=false row"
                % row.get("label")
            )
    return derived


DERIVED_ROWS: list[dict[str, Any]] = derive_rows()


def canonical_ids(rows: Sequence[dict[str, str]] | None = None) -> tuple[str, ...]:
    """Every canonical id the TABLE knows — the 14 (``S1``–``S7`` +
    ``FD-1``…``FD-7``), sorted.

    ``rows`` defaults to the module's own table; a caller may pass a
    modified table to prove the derived quantities FOLLOW the table
    rather than restate it.
    """
    ids: set[str] = set()
    for d in DERIVED_ROWS if rows is None else derive_rows(rows):
        ids.update(d["introduced_ids"])
    return tuple(sorted(ids))


def defined_ids(rows: Sequence[dict[str, str]] | None = None) -> tuple[str, ...]:
    """The canonical ids whose DEFINITION landed — DERIVED, never a literal."""
    ids: set[str] = set()
    for d in DERIVED_ROWS if rows is None else derive_rows(rows):
        if d["defined"]:
            ids.update(d["introduced_ids"])
    return tuple(sorted(ids))


def defined_labels(rows: Sequence[dict[str, str]] | None = None) -> dict[str, dict[str, Any]]:
    """The DEFINED label set: ``{id, definition, example, evidence}``.

    Built from the rows that INTRODUCE a canonical id (an alias row
    inherits its target's flag and adds no id). The FD half is absent
    today — its definitions are a routed research task (AMD-11 /
    AMD-13(a)) — so it is NOT emittable until that task lands.
    """
    catalog: dict[str, dict[str, Any]] = {}
    for d in DERIVED_ROWS if rows is None else derive_rows(rows):
        if d["verdict_kind"] == "alias" or not d["defined"]:
            continue
        row = d["row"]
        for cid in d["introduced_ids"]:
            catalog[cid] = {
                "id": cid,
                "definition": row["definition"],
                "example": row["example"],
                "evidence": row["provenance"],
                "canonical_id": cid,
                "label": row["label"],
                "verdict": row["keep/drop/alias"],
            }
    return catalog


def population_counts(rows: Sequence[dict[str, str]] | None = None) -> dict[str, int]:
    """The FOUR populations the programme quotes — ALL derived.

    ``names_enumerated`` · ``table_rows`` · ``canonical_ids`` ·
    ``defined`` · ``emittable``. ``emittable`` is the DEFINED set: the
    emitter's closed-set assertion compares against the DEFINED set,
    not an empty half.

    NOTHING here is a literal: the counts FOLLOW the table, so a
    hard-coded count is observable the moment the table moves.
    """
    derived = DERIVED_ROWS if rows is None else derive_rows(rows)
    names = sum(d["names"] for d in derived)
    ids: set[str] = set()
    defined: set[str] = set()
    for d in derived:
        ids.update(d["introduced_ids"])
        if d["defined"]:
            defined.update(d["introduced_ids"])
    return {
        "names_enumerated": names,
        "table_rows": len(RECONCILIATION_TABLE if rows is None else rows),
        "canonical_ids": len(ids),
        "defined": len(defined),
        "emittable": len(defined),
    }


def row_verdicts() -> dict[str, str]:
    """``{label name → verdict cell}`` — every name carries a verdict."""
    out: dict[str, str] = {}
    for row in RECONCILIATION_TABLE:
        out[row["label"]] = row["keep/drop/alias"]
    return out


def emittable_table() -> list[dict[str, Any]]:
    """The table as the report renders it: the rows plus the DERIVED flag.

    The rendered row carries the nine columns plus the derived
    ``defined`` flag and the row's canonical ids — a reader of the
    artifact can see WHY a row is (or is not) emittable.
    """
    out: list[dict[str, Any]] = []
    for d in DERIVED_ROWS:
        row = dict(d["row"])
        row["defined"] = bool(d["defined"])
        row["canonical_ids"] = list(d["canonical_ids"])
        row["verdict_kind"] = d["verdict_kind"]
        out.append(row)
    return out


def as_value_blocks(method: str, timestamp: str) -> list[dict[str, Any]]:
    """Render the label table as value blocks (the report's value rule).

    Every emitted row is a ``(value, method, coverage, timestamp)``
    block — a row count is never a bare number (D5.3).
    """
    out: list[dict[str, Any]] = []
    for d in DERIVED_ROWS:
        row = d["row"]
        out.append(
            {
                "value": {
                    "label": row["label"],
                    "canonical_id": row["canonical id"],
                    "canonical_ids": list(d["canonical_ids"]),
                    "verdict": row["keep/drop/alias"],
                    "verdict_kind": d["verdict_kind"],
                    "defined": bool(d["defined"]),
                    "emittable": bool(d["defined"]),
                    "definition": row["definition"],
                    "example": row["example"],
                    "evidence": row["provenance"],
                },
                "method": method,
                "coverage": "the whole reconciliation table (13 rows, every name)",
                "timestamp": timestamp,
            }
        )
    return out

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
