"""G4.11 — the receipt coverage computation, all four clauses (P4 T4.8).

Written BEFORE ``daemon/services/learning_engine/receipt_coverage.py``
exists (the phase contract's RED-first rule); the RED run and the GREEN
re-run both go in the report.

What the gate pins (each assertion can fail):

(i)   the computation publishes the 4-tuple value block with a
      PER-CARRIER denominator (the fake repo's own counts ride through);
(ii)  coverage 0.89 ⇒ BELOW_FLOOR, and the per-incident INJECTED verdict
      degrades to ``UNKNOWN-BY-COVERAGE(...)`` for EVERY incident in that
      carrier/window via ``coverage_floor.unknown_by_coverage`` — NEVER
      "not injected";
(iii) a non-separable carrier ⇒ CANNOT_DERIVE with coverage UNKNOWN
      (never 0%); a zero-row window ⇒ CANNOT_DERIVE (never 0%, never
      100%); the QUERY leg renders the coverage-floor degradation
      ``UNKNOWN-BY-COVERAGE(value=0.00, floor=0.90, method=…)`` with the
      structural cause carried IN THE METHOD (D4.5, CORRECTED
      2026-12-05) — never a minted label, never a "0% coverage"
      verdict;
(iv)  the aggregates stay valid 4-tuples independent of the floor;
(v)   the module's vocabularies are BORROWED, not minted: the verdict
      set is P2's imported ``coverage_floor.COVERAGE_VERDICTS``, and the
      ledger's source tuple is pinned against its source module.

The ledger is NEVER opened: the repo is a FAKE exposing exactly the
fixed method name ``count_ledger_instance_coverage``.
"""

from __future__ import annotations

import pathlib

import pytest

from daemon.services.learning_engine import coverage_floor, labels, receipt_coverage
from daemon.services.learning_engine.value_shape import VALUE_FIELDS, is_value_block

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]

PROJECT = "p1"
SINCE = "2026-12-01T00:00:00Z"
UNTIL = "2026-12-05T00:00:00Z"
WINDOW = f"[{SINCE}, {UNTIL})"
TS = "2026-12-04T18:00:00Z"
METHOD = "FakeLedgerRepo.count_ledger_instance_coverage"


class FakeLedgerRepo:
    """A repo exposing EXACTLY the fixed method — never the real one.

    The real ``count_ledger_instance_coverage`` is another lane's
    in-flight work; this double records the call shape and returns
    canned ``(rows_with_non_null_instance_id, total_rows)`` pairs.
    """

    def __init__(self, rows_by_source: dict[str, tuple[int, int]]) -> None:
        self._rows = rows_by_source
        self.calls: list[dict] = []

    def count_ledger_instance_coverage(self, project_id, *, source, since, until):
        self.calls.append(
            {
                "project_id": project_id,
                "source": source,
                "since": since,
                "until": until,
            }
        )
        return self._rows[source]


def _read(fake: FakeLedgerRepo, **kwargs):
    kwargs.setdefault("timestamp", TS)
    return receipt_coverage.read_carrier_coverage(
        fake, PROJECT, source="injection", since=SINCE, until=UNTIL, **kwargs
    )


# ---------------------------------------------------------------------------
# (i) the 4-tuple with a per-carrier denominator
# ---------------------------------------------------------------------------


def test_publishes_value_block_with_per_carrier_denominator() -> None:
    fake = FakeLedgerRepo({"injection": (9, 10)})
    row = _read(fake)
    published = row["published"]
    assert is_value_block(published)
    assert set(VALUE_FIELDS) <= set(published)
    assert published["value"] == pytest.approx(0.9)
    assert published["method"] == METHOD
    assert published["timestamp"] == TS
    # the denominator is the CARRIER's rows in the window — exactly what
    # the fixed read returned, not a whole-ledger number
    assert row["denominator"] == 10
    assert row["numerator"] == 9
    assert row["coverage"] == pytest.approx(0.9)
    assert row["verdict"] == "AT_OR_ABOVE_FLOOR"
    assert row["verdict"] in coverage_floor.COVERAGE_VERDICTS
    # the call shape: the fixed method name, keyword-only window args
    assert fake.calls == [
        {
            "project_id": PROJECT,
            "source": "injection",
            "since": SINCE,
            "until": UNTIL,
        }
    ]
    assert receipt_coverage.LEDGER_READ_METHOD == "count_ledger_instance_coverage"
    assert receipt_coverage.LEDGER_SOURCES == ("injection", "query")


def test_row_shape_is_consumable_by_the_phase2_renderer() -> None:
    """The row feeds ``render_carrier_coverage`` verbatim (P2 renders P4's
    rows; it never re-derives them)."""
    fake = FakeLedgerRepo({"injection": (9, 10)})
    row = _read(fake)
    block = coverage_floor.render_carrier_coverage(row)
    assert block["carrier"] == row["carrier"]
    assert block["verdict"] == "AT_OR_ABOVE_FLOOR"


# ---------------------------------------------------------------------------
# (ii) coverage 0.89 ⇒ UNKNOWN-BY-COVERAGE for EVERY incident
# ---------------------------------------------------------------------------


def test_below_floor_degrades_every_incident_via_delegation() -> None:
    fake = FakeLedgerRepo({"injection": (89, 100)})
    row = _read(fake)
    assert row["verdict"] == "BELOW_FLOOR"
    assert row["coverage"] == pytest.approx(0.89)
    incidents = [
        {"turn_id": f"turn-{i}", "carrier": "pok"} for i in range(3)
    ]
    block = coverage_floor.render_carrier_coverage(row, incidents=incidents)
    assert block["verdict"] == "BELOW_FLOOR"
    expected = coverage_floor.unknown_by_coverage(0.89, coverage_floor.COVERAGE_FLOOR, METHOD)
    rendered = block["incidents"]
    assert len(rendered) == 3
    for incident in rendered:
        assert incident["injected_stage"] == expected
        assert "UNKNOWN-BY-COVERAGE" in incident["injected_stage"]
        assert "not injected" not in incident["injected_stage"].lower()


def test_at_or_above_floor_leaves_incidents_untouched() -> None:
    fake = FakeLedgerRepo({"injection": (95, 100)})
    row = _read(fake)
    assert row["verdict"] == "AT_OR_ABOVE_FLOOR"
    incidents = [{"turn_id": "t1", "carrier": "pok", "injected_stage": "INJECTED"}]
    block = coverage_floor.render_carrier_coverage(row, incidents=incidents)
    assert block["incidents"][0]["injected_stage"] == "INJECTED"


# ---------------------------------------------------------------------------
# (iii) cannot-derive branches and the query leg
# ---------------------------------------------------------------------------


def test_non_separable_carrier_is_cannot_derive_never_zero() -> None:
    fake = FakeLedgerRepo({"injection": (7, 10)})
    row = _read(fake, separable=False)
    assert row["verdict"] == "CANNOT_DERIVE"
    assert row["coverage"] is None
    assert row["published"]["value"] == coverage_floor.UNKNOWN
    assert row["numerator"] == 7 and row["denominator"] == 10
    # through the renderer: the carrier's coverage renders UNKNOWN —
    # never 0 — and every incident is UNKNOWN
    incidents = [{"turn_id": "t1", "carrier": "pok"}]
    block = coverage_floor.render_carrier_coverage(row, incidents=incidents)
    assert block["verdict"] == "CANNOT_DERIVE"
    assert block["coverage"] == coverage_floor.UNKNOWN
    assert block["incidents"][0]["injected_stage"] == coverage_floor.UNKNOWN


def test_zero_row_window_is_cannot_derive_never_zero_never_hundred() -> None:
    fake = FakeLedgerRepo({"injection": (0, 0)})
    row = _read(fake)
    assert row["verdict"] == "CANNOT_DERIVE"
    assert row["denominator"] == 0
    assert row["coverage"] is None
    assert row["published"]["value"] == coverage_floor.UNKNOWN
    assert "0%" not in str(row["cannot_derive_reason"])
    assert "100%" not in str(row["cannot_derive_reason"])


def test_query_leg_renders_through_the_coverage_floor() -> None:
    """D4.5 CORRECTED 2026-12-05: the query leg's rendering is the
    coverage-floor one — 'UNKNOWN-BY-STRUCTURE' is a CAUSE, not a label,
    so the METHOD carries the cause and the label is P2's delegated
    rendering. The verdict is the degraded one, never a '0% coverage'
    verdict."""
    row = receipt_coverage.query_leg_row(window=WINDOW, timestamp=TS)
    rendered = row["published"]["value"]
    # the label is DELEGATED to coverage_floor — never minted locally
    assert rendered == coverage_floor.unknown_by_coverage(
        receipt_coverage.QUERY_LEG_COVERAGE_VALUE,
        coverage_floor.COVERAGE_FLOOR,
        receipt_coverage.QUERY_LEG_METHOD,
    )
    assert rendered.startswith("UNKNOWN-BY-COVERAGE(")
    assert "value=0.0," in rendered  # the amendment's value = 0.00
    assert "floor=0.9," in rendered
    # the METHOD names the structural cause
    assert row["published"]["method"] == receipt_coverage.QUERY_LEG_METHOD
    assert "instance-less" in row["published"]["method"]
    assert "no instance id" in row["published"]["method"]
    # the verdict is the degraded one, from the CLOSED verdict set
    assert row["verdict"] == "BELOW_FLOOR"
    assert row["verdict"] in coverage_floor.COVERAGE_VERDICTS
    assert "0% coverage" not in rendered
    # nothing was counted — the attribution stays structurally absent
    assert row["numerator"] is None and row["denominator"] is None


def test_query_leg_row_flows_through_the_phase2_renderer() -> None:
    """The row is the coverage-floor rendering END TO END: the Phase 2
    renderer takes it and degrades every incident with the same P2
    label."""
    row = receipt_coverage.query_leg_row(window=WINDOW, timestamp=TS)
    incidents = [{"turn_id": "t1", "carrier": "pok"}]
    block = coverage_floor.render_carrier_coverage(row, incidents=incidents)
    assert block["verdict"] == "BELOW_FLOOR"
    expected = coverage_floor.unknown_by_coverage(
        receipt_coverage.QUERY_LEG_COVERAGE_VALUE,
        coverage_floor.COVERAGE_FLOOR,
        receipt_coverage.QUERY_LEG_METHOD,
    )
    assert block["incidents"][0]["injected_stage"] == expected


def test_module_mints_no_label_outside_the_closed_set() -> None:
    """G4.14(iii) shape: every label-shaped string in the module is a
    member of the CLOSED vocabularies (P2's COVERAGE_VERDICTS and the
    D2.16 label table) — a future label cannot be added silently."""
    import ast
    import re

    label_shape = re.compile(r"^[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)*$")
    module_path = REPO_ROOT / "daemon/services/learning_engine/receipt_coverage.py"
    parsed = ast.parse(module_path.read_text(encoding="utf-8"))
    # export NAMES in __all__ are identifiers, not labels — collect them
    # so the scan judges label VALUES only
    exports: set[str] = set()
    for node in parsed.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            for element in node.value.elts:
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    exports.add(element.value)
    found: set[str] = set()
    for node in ast.walk(parsed):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
            if len(text) <= 40 and label_shape.match(text):
                found.add(text)
    found -= exports
    closed: set[str] = set(coverage_floor.COVERAGE_VERDICTS)
    closed.update(row["label"] for row in labels.RECONCILIATION_TABLE)
    closed.update(labels.FRONT_DOOR_RELAYED_NAMES)
    closed.update(labels.COMMISSION_CANONICAL_IDS)
    closed.update(labels.COMMISSION_FD_FAMILY_IDS)
    assert found <= closed, sorted(found - closed)
    # the correction's named regression pin
    assert "UNKNOWN-BY-STRUCTURE" not in found


def test_ledger_sources_are_pinned_to_the_source_tuple() -> None:
    """MINOR-4: the ledger's source vocabulary is BORROWED, not minted.

    The dormant module restates it verbatim (importing the pok models
    module would drag SQLAlchemy/SQLModel table registration into a
    dormant census module), so the restatement is PINNED against the
    source tuple here — and the module is proven NOT to import it.
    """
    from daemon.repositories.pok.models import POK_LEDGER_SOURCES

    assert receipt_coverage.LEDGER_SOURCES == tuple(POK_LEDGER_SOURCES)
    # the dormant module must not import the heavy source module
    import ast

    module_path = REPO_ROOT / "daemon/services/learning_engine/receipt_coverage.py"
    parsed = ast.parse(module_path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(parsed):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert not any("daemon.repositories.pok" in name for name in imported), imported


def test_verdicts_are_imported_from_p2_not_restated() -> None:
    """MINOR-4: the verdict set is P2's IMPORTED tuple."""
    assert receipt_coverage.VERDICTS is coverage_floor.COVERAGE_VERDICTS
    # and a name P2 does not publish is refused, never rendered
    with pytest.raises(receipt_coverage.CoverageComputationError):
        receipt_coverage._verdict("NOT_A_P2_VERDICT")


def test_query_source_is_never_read_from_the_ledger() -> None:
    """The refusal to READ source="query" stays (D4.5 keeps it) — but the
    refusal is about the READ, not about a label."""
    fake = FakeLedgerRepo({"query": (5, 5)})
    with pytest.raises(receipt_coverage.CoverageComputationError):
        receipt_coverage.read_carrier_coverage(
            fake, PROJECT, source="query", since=SINCE, until=UNTIL, timestamp=TS
        )
    assert fake.calls == []  # the refusal happens BEFORE the read


def test_unknown_source_is_refused() -> None:
    fake = FakeLedgerRepo({"mystery": (1, 1)})
    with pytest.raises(receipt_coverage.CoverageComputationError):
        receipt_coverage.read_carrier_coverage(
            fake, PROJECT, source="mystery", since=SINCE, until=UNTIL, timestamp=TS
        )
    assert fake.calls == []


# ---------------------------------------------------------------------------
# (iv) aggregates stay valid 4-tuples independent of the floor
# ---------------------------------------------------------------------------


def test_aggregates_stay_valid_four_tuples() -> None:
    agg = receipt_coverage.aggregate_value_block(89, 100, method=METHOD, timestamp=TS)
    assert is_value_block(agg)
    assert set(VALUE_FIELDS) <= set(agg)
    assert agg["value"] == (89, 100)
    # the SAME aggregate block is accepted beside a BELOW_FLOOR row AND a
    # CANNOT_DERIVE row — the floor never invalidates it
    fake = FakeLedgerRepo({"injection": (89, 100)})
    below = _read(fake)
    fake2 = FakeLedgerRepo({"injection": (0, 0)})
    cannot = _read(fake2)
    for row in (below, cannot):
        block = coverage_floor.render_carrier_coverage(
            row, aggregates=[agg]
        )
        assert block["aggregates"] == [agg]


def test_compute_rejects_malformed_counts() -> None:
    with pytest.raises(receipt_coverage.CoverageComputationError):
        receipt_coverage.compute_carrier_coverage(
            carrier="pok",
            window=WINDOW,
            numerator=-1,
            denominator=10,
            method=METHOD,
            timestamp=TS,
        )
    with pytest.raises(receipt_coverage.CoverageComputationError):
        receipt_coverage.compute_carrier_coverage(
            carrier="pok",
            window=WINDOW,
            numerator=True,  # a bool is not a count
            denominator=10,
            method=METHOD,
            timestamp=TS,
        )
    with pytest.raises(receipt_coverage.CoverageComputationError):
        receipt_coverage.compute_carrier_coverage(
            carrier="pok",
            window=WINDOW,
            numerator=1,
            denominator=10,
            method="",
            timestamp=TS,
        )
