"""The RECEIPT COVERAGE computation per carrier (P4 T4.8).

PURE COMPUTATION MODULE — dormant, import-time-side-effect-free. It
never opens the ledger itself: the ledger read rides the FIXED
repository method ``count_ledger_instance_coverage`` through a
caller-supplied repo object (the tests drive a FAKE repo exposing
exactly that method — the real read is another lane's in-flight work),
so this module has no repository import at all.

WHAT THIS MODULE OWNS (T4.8)
============================
``coverage_floor`` (P2 T2.11) RENDERS P4's rows verbatim — it never
re-derives them. THIS module is the computation that produces the rows
the renderer consumes:

* ``compute_carrier_coverage`` — a PURE function of
  ``(numerator, denominator, separable)``. The denominator is THAT
  carrier's rows in the window, never the whole ledger (the ledger also
  holds non-RETRIEVAL gate-chain rows — the wrong-denominator shape);
* the published value block is the package's 4-tuple
  ``(value, method, coverage, timestamp)`` (``value_shape.VALUE_FIELDS``),
  and the verdict comes from ``coverage_floor.COVERAGE_VERDICTS``;
* the branches: at-or-above the floor; below the floor (the per-incident
  INJECTED verdict degrades to ``UNKNOWN-BY-COVERAGE(...)`` — the
  RENDERER does that, delegating to ``coverage_floor.unknown_by_coverage``;
  this module never says "not injected"); not separable ⇒ CANNOT_DERIVE;
  a zero-row window ⇒ CANNOT_DERIVE (never zero, never a full ratio);
* the QUERY leg renders through the COVERAGE FLOOR:
  ``UNKNOWN-BY-COVERAGE(value=0.00, floor=0.90, method=…)`` with the
  METHOD naming the structural cause ("the query leg is instance-less
  in v1: the query path receives no instance id"). **'UNKNOWN-BY-
  STRUCTURE' IS A CAUSE, NOT A LABEL** (D4.5, CORRECTED 2026-12-05):
  the CLOSED label set is P2's D2.16 — one row per LABEL NAME — so this
  module MINTS NO LABEL of its own: the leg's label is delegated to
  ``coverage_floor.unknown_by_coverage`` and its verdict is the degraded
  one (0.00 < floor ⇒ BELOW_FLOOR), never a "0% coverage" verdict. The
  refusal to READ ``source="query"`` from the ledger stays;
* the aggregates stay valid 4-tuples independent of the floor — only
  the per-incident INJECTED verdict degrades.

THE WRITE-SHAPE FENCE: the Phase 1 pack scans this package for mutation
verbs (AC12); a computation names no mutation path anywhere.
"""

from __future__ import annotations

from typing import Any

from . import coverage_floor
from .value_shape import value_block

__all__ = [
    "LEDGER_SOURCES",
    "SOURCE_INJECTION",
    "SOURCE_QUERY",
    "LEDGER_READ_METHOD",
    "QUERY_LEG_COVERAGE_VALUE",
    "QUERY_LEG_METHOD",
    "CoverageComputationError",
    "compute_carrier_coverage",
    "query_leg_row",
    "aggregate_value_block",
    "read_carrier_coverage",
]

#: The ledger's retrieval sources — RESTATED VERBATIM from
#: ``daemon/repositories/pok/models.py:238`` (``POK_LEDGER_SOURCES``;
#: enforced by the check constraint at :508).
#:
#: NOT IMPORTED, on purpose: that module imports SQLAlchemy/SQLModel and
#: registers its table classes at import time, so a dormant census
#: module must not drag it in. The restatement is PINNED BY TEST against
#: the source tuple (see ``test_receipt_coverage.py``) — this module
#: does not re-derive the vocabulary; it quotes the published one.
LEDGER_SOURCES: tuple[str, ...] = ("injection", "query")

#: The injection leg — the one the coverage read covers.
SOURCE_INJECTION: str = "injection"

#: The query leg — structurally unattributable (see below).
SOURCE_QUERY: str = "query"

#: The FIXED repository read this module consumes through a
#: caller-supplied repo (duck-typed; the tests fake it). Its contract:
#: ``repo.count_ledger_instance_coverage(project_id, *, source: str,
#: since: str, until: str) -> tuple[int, int]`` returning
#: ``(rows_with_non_null_instance_id, total_rows)`` for RETRIEVAL rows
#: in the half-open window ``[since, until)``.
LEDGER_READ_METHOD: str = "count_ledger_instance_coverage"

#: The query leg's structural cause, carried IN THE METHOD (D4.5,
#: CORRECTED 2026-12-05: the cause travels in the method string, so no
#: second label is minted for the same population).
QUERY_LEG_METHOD: str = (
    "the query leg is instance-less in v1: the query path receives no instance id"
)

#: P2's CLOSED verdict set — IMPORTED, not restated: the members are
#: P2's own tuple (``coverage_floor.COVERAGE_VERDICTS``). Every verdict
#: this module renders is looked up in it through :func:`_verdict`, which
#: REFUSES a name P2 does not publish (fail-closed: a renamed verdict
#: stops the module instead of emitting a stale label).
VERDICTS: tuple[str, ...] = coverage_floor.COVERAGE_VERDICTS

#: The coverage value the QUERY leg renders with (the amendment's
#: 0.00). The METHOD beside it is what keeps this from reading as a
#: measured zero.
QUERY_LEG_COVERAGE_VALUE: float = 0.0

#: The denominator note the published block carries on a computable row.
_PER_CARRIER_DENOMINATOR_NOTE: str = (
    "coverage = (rows with a non-null instance_id) ÷ (rows in THAT carrier's "
    "window) — the ledger also holds non-RETRIEVAL gate-chain rows, so the "
    "whole-ledger count is the wrong denominator"
)

#: The cannot-derive reasons. Neither names a percentage — the branch
#: exists precisely so the row never renders one.
CANNOT_DERIVE_INSEPARABLE_REASON: str = (
    "the carrier's rows are not separable from other ledger rows in this "
    "window — the denominator cannot be derived, so coverage is UNKNOWN for "
    "this carrier and every incident in it"
)

CANNOT_DERIVE_NO_ROWS_REASON: str = (
    "the carrier has no rows at all in this window — an empty denominator "
    "derives nothing: coverage is UNKNOWN, never zero and never a full ratio"
)

#: The query leg's published note (no percentage in it, by design; the
#: cause lives in the METHOD, the label is P2's).
_QUERY_LEG_NOTE: str = (
    "the query leg receives no instance id on its read path — the instance "
    "attribution is structurally absent, so the leg renders the coverage-floor "
    "degradation with the cause named in the method"
)


class CoverageComputationError(ValueError):
    """A coverage input violates the computation's contract."""


def _verdict(name: str) -> str:
    """Look a verdict up in P2's IMPORTED closed set — fail-closed.

    The name must be a member of ``coverage_floor.COVERAGE_VERDICTS``
    (imported as :data:`VERDICTS`); a name P2 does not publish is a
    REFUSAL, never a rendered label. This is what makes the verdict
    vocabulary IMPORTED rather than restated: the set P2 publishes is
    the only set this module can render from.
    """
    if name not in VERDICTS:
        raise CoverageComputationError(
            "%r is not in P2's closed verdict set %r" % (name, list(VERDICTS))
        )
    return name


def _validate_counts(numerator: Any, denominator: Any, method: Any) -> None:
    """Counts must be true ints (a bool is not a count), never negative;
    the method must name a read site."""
    for name, value in (("numerator", numerator), ("denominator", denominator)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise CoverageComputationError("%s must be an int, got %r" % (name, value))
        if value < 0:
            raise CoverageComputationError("%s must not be negative" % name)
    if not isinstance(method, str) or not method.strip():
        raise CoverageComputationError("method must name a read site")


def compute_carrier_coverage(
    *,
    carrier: str,
    window: str,
    numerator: int,
    denominator: int,
    method: str,
    timestamp: str,
    separable: bool = True,
    floor: float = coverage_floor.COVERAGE_FLOOR,
) -> dict[str, Any]:
    """Compute one carrier/window's coverage from raw counts.

    PURE: a function of ``(numerator, denominator, separable)`` and the
    labels. Returns a row shaped for ``coverage_floor.render_carrier_
    coverage`` (carrier, window, coverage, numerator, denominator,
    method, timestamp) PLUS this phase's own additions: ``verdict`` (one
    of ``coverage_floor.COVERAGE_VERDICTS``), ``cannot_derive_reason``,
    and ``published`` — the 4-tuple value block.
    """
    _validate_counts(numerator, denominator, method)
    if denominator == 0:
        coverage_value = None
        verdict = _verdict("CANNOT_DERIVE")
        reason: str | None = CANNOT_DERIVE_NO_ROWS_REASON
    elif not separable:
        coverage_value = None
        verdict = _verdict("CANNOT_DERIVE")
        reason = CANNOT_DERIVE_INSEPARABLE_REASON
    else:
        coverage_value = numerator / denominator
        if coverage_value < float(floor):
            verdict = _verdict("BELOW_FLOOR")
        else:
            verdict = _verdict("AT_OR_ABOVE_FLOOR")
        reason = None
    published_value = coverage_floor.UNKNOWN if coverage_value is None else coverage_value
    coverage_note = (
        (reason or CANNOT_DERIVE_INSEPARABLE_REASON)
        if coverage_value is None
        else _PER_CARRIER_DENOMINATOR_NOTE
    )
    return {
        "carrier": carrier,
        "window": window,
        "coverage": coverage_value,
        "numerator": numerator,
        "denominator": denominator,
        "method": method,
        "timestamp": timestamp,
        "verdict": verdict,
        "cannot_derive_reason": reason,
        "published": value_block(published_value, method, coverage_note, timestamp),
    }


def query_leg_row(
    *,
    window: str,
    timestamp: str,
    carrier: str = SOURCE_QUERY,
) -> dict[str, Any]:
    """The QUERY leg's row — rendered through the COVERAGE FLOOR.

    The query read path receives no instance id, so NOTHING was counted
    (numerator and denominator stay ``None``); the leg's label is
    DELEGATED to ``coverage_floor.unknown_by_coverage`` with
    ``value = 0.00`` and the METHOD naming the structural cause, and the
    verdict is the degraded one (0.00 < floor ⇒ BELOW_FLOOR) — never a
    "0% coverage" verdict, never a second label (D4.5, CORRECTED
    2026-12-05).
    """
    return {
        "carrier": carrier,
        "window": window,
        "coverage": QUERY_LEG_COVERAGE_VALUE,
        "numerator": None,
        "denominator": None,
        "method": QUERY_LEG_METHOD,
        "timestamp": timestamp,
        "verdict": _verdict("BELOW_FLOOR"),
        "cannot_derive_reason": None,
        "published": value_block(
            coverage_floor.unknown_by_coverage(
                QUERY_LEG_COVERAGE_VALUE,
                coverage_floor.COVERAGE_FLOOR,
                QUERY_LEG_METHOD,
            ),
            QUERY_LEG_METHOD,
            _QUERY_LEG_NOTE,
            timestamp,
        ),
    }


def aggregate_value_block(
    numerator: int,
    denominator: int,
    *,
    method: str,
    timestamp: str,
) -> dict[str, Any]:
    """An aggregate count as a valid 4-tuple, independent of the floor.

    The renderer validates every aggregate against ``VALUE_FIELDS``; the
    floor never invalidates one — only the per-incident INJECTED verdict
    degrades.
    """
    _validate_counts(numerator, denominator, method)
    return value_block(
        (numerator, denominator),
        method,
        "the aggregate count for the carrier/window — stays a valid 4-tuple "
        "whatever the coverage verdict says",
        timestamp,
    )


def read_carrier_coverage(
    repo: Any,
    project_id: str,
    *,
    source: str,
    since: str,
    until: str,
    carrier: str | None = None,
    window: str | None = None,
    timestamp: str = "",
    separable: bool = True,
    floor: float = coverage_floor.COVERAGE_FLOOR,
) -> dict[str, Any]:
    """Read one carrier/window's counts through the FIXED repository
    read, then compute the row.

    ``repo`` is duck-typed: it must expose
    ``count_ledger_instance_coverage(project_id, *, source, since,
    until)``. The QUERY source is REFUSED before the read — routing it
    through a coverage read would manufacture a measurement where the
    instance attribution is structurally absent; use
    ``query_leg_row`` instead. An unknown source is refused too: the
    vocabulary is the ledger's own.
    """
    if source == SOURCE_QUERY:
        raise CoverageComputationError(
            "the query leg is instance-less (a structural CAUSE recorded in the "
            "row's method, not a label) — use query_leg_row; a coverage read "
            "would manufacture a measurement the attribution cannot support"
        )
    if source not in LEDGER_SOURCES:
        raise CoverageComputationError(
            "source must be one of %r, got %r" % (LEDGER_SOURCES, source)
        )
    numerator, denominator = repo.count_ledger_instance_coverage(
        project_id, source=source, since=since, until=until
    )
    return compute_carrier_coverage(
        carrier=carrier if carrier is not None else source,
        window=window if window is not None else "[%s, %s)" % (since, until),
        numerator=numerator,
        denominator=denominator,
        method="%s.%s" % (type(repo).__name__, LEDGER_READ_METHOD),
        timestamp=timestamp,
        separable=separable,
        floor=floor,
    )

if __name__ == "__main__":  # pragma: no cover - a pure computation module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure computation module, not a script", file=sys.stderr); sys.exit(2)
