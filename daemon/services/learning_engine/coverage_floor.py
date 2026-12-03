"""The COVERAGE FLOOR's rendering (P2 T2.11) — a cannot-derive branch, per carrier.

PURE DATA MODULE — dormant, import-time-side-effect-free.

D2.15 (AMD-4c): the receipt's coverage is computed PER CARRIER over a
window — ``coverage = (rows with a non-null instance_id) ÷ (rows in that
carrier's window)`` — and published as a 4-tuple
``(value, method, coverage, timestamp)``. The DENOMINATOR IS PER
CARRIER: the ledger also holds NON-RETRIEVAL gate-chain rows, so "rows
in the window" across the whole ledger is itself the wrong-denominator
shape.

**P2 RENDERS P4'S ROWS VERBATIM — IT NEVER RE-DERIVES THEM.** This
module takes P4-shaped rows as INPUT and renders them. It does not read
the ledger and it does not recompute a coverage value.

Two branches:

* **CANNOT-DERIVE** — the carrier's rows are not separable from other
  ledger rows in that window ⇒ coverage is UNKNOWN for that carrier and
  EVERY incident in it is UNKNOWN;
* **BELOW THE FLOOR (F = 0.90)** — the per-incident INJECTED stage
  renders ``UNKNOWN-BY-COVERAGE(...)``. **NEVER "not injected"**: a
  low-coverage window must not assert a negative the data cannot
  support.

Aggregate counts stay VALID 4-TUPLES in both branches — only the
per-incident INJECTED verdict degrades.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .value_shape import VALUE_FIELDS, value_block

#: The floor (D2.15).
COVERAGE_FLOOR = 0.90

#: The rendered form of a degraded per-incident verdict. The template is
#: the plan's; the rendered form fills the three slots.
UNKNOWN_BY_COVERAGE_TEMPLATE = "UNKNOWN-BY-COVERAGE(value, floor, method)"

#: The marker for the cannot-derive branch: the carrier's coverage is
#: UNKNOWN, not zero and not absent.
UNKNOWN = "UNKNOWN"

#: The verdicts the renderer can produce for a carrier/window.
COVERAGE_VERDICTS: tuple[str, ...] = (
    "AT_OR_ABOVE_FLOOR",
    "BELOW_FLOOR",
    "CANNOT_DERIVE",
)


class CoverageFloorError(ValueError):
    """A coverage row violates the floor's rendering contract."""


def unknown_by_coverage(value: Any, floor: float, method: str) -> str:
    """Render the degraded per-incident verdict.

    The rendered form carries the coverage value, the floor and the
    method — a threshold without its denominator invites the
    wrong-denominator shape, so the three travel together.
    """
    return "UNKNOWN-BY-COVERAGE(value=%s, floor=%s, method=%s)" % (value, floor, method)


def render_carrier_coverage(
    carrier_row: Mapping[str, Any],
    *,
    incidents: Sequence[Mapping[str, Any]] = (),
    aggregates: Sequence[Mapping[str, Any]] = (),
    floor: float = COVERAGE_FLOOR,
) -> dict[str, Any]:
    """Render one carrier/window's coverage against the floor.

    ``carrier_row`` is P4-shaped INPUT (D4.14 owns the computation):
    ``carrier``, ``window``, ``coverage`` (the computed value, or
    ``None`` when the denominator cannot be derived), ``numerator``,
    ``denominator``, ``method`` and ``timestamp``.

    The rendered block carries the DENOMINATOR BESIDE THE FLOOR — a
    threshold without its denominator is the wrong-denominator shape.
    """
    for field in ("carrier", "window", "method", "timestamp"):
        if field not in carrier_row:
            raise CoverageFloorError("the carrier row is missing %r" % field)
    if "coverage" not in carrier_row:
        raise CoverageFloorError("the carrier row is missing its coverage value")

    coverage_value = carrier_row.get("coverage")
    denominator = carrier_row.get("denominator")
    numerator = carrier_row.get("numerator")
    method = carrier_row.get("method")
    timestamp = carrier_row.get("timestamp")
    coverage_note = (
        "the carrier's own window — coverage = (rows with a non-null instance_id) "
        "÷ (rows in that carrier's window)"
    )

    floor_block = value_block(
        floor,
        "P2 D2.15 — the coverage floor the receipt's coverage is compared against",
        "the floor itself; it is meaningless without the denominator beside it",
        timestamp,
    )
    denominator_block = value_block(
        denominator,
        method,
        "the PER-CARRIER rows in this window (the denominator — published beside "
        "the floor)",
        timestamp,
    )
    numerator_block = value_block(
        numerator,
        method,
        "the per-carrier rows with a non-null instance_id (the numerator)",
        timestamp,
    )

    if coverage_value is None:
        # CANNOT-DERIVE: the carrier's rows are not separable in this
        # window, so the coverage is UNKNOWN and EVERY incident is
        # UNKNOWN. It is never rendered as 0.
        rendered_incidents = [
            dict(incident, injected_stage=UNKNOWN) for incident in incidents
        ]
        return {
            "carrier": carrier_row.get("carrier"),
            "window": carrier_row.get("window"),
            "coverage": UNKNOWN,
            "coverage_reason": (
                "the carrier's rows are not separable from other ledger rows in "
                "this window — the denominator cannot be derived, so coverage is "
                "UNKNOWN for this carrier"
            ),
            "floor": floor_block,
            "denominator": denominator_block,
            "numerator": numerator_block,
            "verdict": "CANNOT_DERIVE",
            "incidents": rendered_incidents,
            "aggregates": [dict(a) for a in aggregates],
        }

    below = float(coverage_value) < float(floor)
    rendered_incidents = []
    for incident in incidents:
        if below:
            rendered_incidents.append(
                dict(
                    incident,
                    injected_stage=unknown_by_coverage(coverage_value, floor, method),
                )
            )
        else:
            rendered_incidents.append(dict(incident))

    for aggregate in aggregates:
        if not isinstance(aggregate, Mapping) or not all(f in aggregate for f in VALUE_FIELDS):
            raise CoverageFloorError(
                "an aggregate must stay a valid 4-tuple — it carries %s"
                % (list(VALUE_FIELDS),)
            )

    return {
        "carrier": carrier_row.get("carrier"),
        "window": carrier_row.get("window"),
        "coverage": value_block(coverage_value, method, coverage_note, timestamp),
        "floor": floor_block,
        "denominator": denominator_block,
        "numerator": numerator_block,
        "verdict": "BELOW_FLOOR" if below else "AT_OR_ABOVE_FLOOR",
        "incidents": rendered_incidents,
        "aggregates": [dict(a) for a in aggregates],
    }


def render_coverage_floor(
    carrier_rows: Sequence[Mapping[str, Any]],
    *,
    incidents_by_carrier: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    aggregates_by_carrier: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    floor: float = COVERAGE_FLOOR,
) -> dict[str, Any]:
    """Render every carrier/window's coverage against the floor."""
    incidents_by_carrier = incidents_by_carrier or {}
    aggregates_by_carrier = aggregates_by_carrier or {}
    blocks = []
    for row in carrier_rows:
        carrier = row.get("carrier")
        blocks.append(
            render_carrier_coverage(
                row,
                incidents=incidents_by_carrier.get(carrier, ()),
                aggregates=aggregates_by_carrier.get(carrier, ()),
                floor=floor,
            )
        )
    return {
        "floor": value_block(
            floor,
            "P2 D2.15 — the coverage floor",
            "the floor itself",
            "not a measurement — a rule",
        ),
        "carriers": blocks,
        "rule": (
            "below the floor the per-incident INJECTED stage renders "
            "UNKNOWN-BY-COVERAGE(value, floor, method) — never 'not injected'; "
            "a cannot-derive carrier renders UNKNOWN for that carrier; aggregate "
            "counts stay valid 4-tuples"
        ),
    }

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
