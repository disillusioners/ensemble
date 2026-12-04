"""T3.3 — the lane rollup (G3.3 exactness + coverage, G3.4 lineage, D3.5 lane-hours).

WHAT THIS FILE PROVES, AND WHAT MAKES EACH PIN RED
--------------------------------------------------
* G3.3 — the recursive CTE's per-lane sums equal a PYTHON-computed sum
  over the same member set (exact equality, no tolerance), on a
  branching tree, a mid-tree lane and a leaf lane;
* G3.3 — every value block's ``coverage`` is EXACTLY ``LOWER BOUND``
  (never empty, never ``complete``, never a percentage);
* G3.3 / D5.3 — an EMPTY ledger renders the token value
  ``UNMEASURABLE(<reason>)`` — never a bare ``0`` — while the row
  COUNT is still stated as a measured count carrying its method;
* G3.4 — the module source contains ZERO references to the transient
  hierarchy table, and a child with NO hierarchy row (indeed: no such
  table at all) still rolls up to its parent through
  ``instances.parent_id``;
* D3.5 — lane-hours is the wall-clock SUM with its caveat INSIDE the
  value block, and the probe finding is cited as RELAYED;
* the raw-DBAPI path (the one-shot connection the pull adapter hands
  the module) yields the SAME payload as the SQLAlchemy path.

HERMETIC SUBSTRATE (disclosed): every test builds its own IN-MEMORY
SQLite database — ``sqlalchemy.create_engine("sqlite://")`` (the
``sqlite3`` driver, no file) and, for the raw path, one
``sqlite3.connect(":memory:")`` per test. No file DB, no PG, no daemon,
no network.

The M1 fixture DDL mirrors the real migration
(``daemon/migrations/versions/*_create_llm_token_ledger.sql``) column
for column; :class:`TestTheSchemaContract` pins that equality against
the file when it is present in the tree.
"""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from daemon.services.learning_engine import lane_rollup as lr
from daemon.services.learning_engine.value_shape import ValueShapeError

REPO_ROOT = Path(__file__).resolve().parents[4]

#: The name of the table D3.4 forbids — spelled HERE (in the test), never
#: in the module under test.
FORBIDDEN_TABLE = "instance_hierarchy"

# ── the M1 contract DDL (mirrors the migration) ──────────────────────────

LEDGER_DDL = (
    "CREATE TABLE IF NOT EXISTS llm_token_ledger ("
    " id INTEGER PRIMARY KEY,"
    " instance_id TEXT,"
    " site TEXT NOT NULL,"
    " call_ordinal INTEGER NOT NULL,"
    " model TEXT,"
    " input_tokens INTEGER,"
    " output_tokens INTEGER,"
    " total_tokens INTEGER,"
    " attempt INTEGER NOT NULL DEFAULT 1,"
    " usage_missing BOOLEAN NOT NULL DEFAULT FALSE,"
    " created_at TIMESTAMP NOT NULL"
    ")"
)

INSTANCES_DDL = "CREATE TABLE instances (id TEXT PRIMARY KEY, parent_id TEXT)"
TASK_DDL = (
    "CREATE TABLE task (id INTEGER PRIMARY KEY, instance_id TEXT,"
    " started_at TIMESTAMP, completed_at TIMESTAMP)"
)

#: The eleven labels (D3.2 §3.1) — the fixture seeds a subset by name.
SITES = (
    "dispatch",
    "dispatch_heal_retry",
    "post_compaction",
    "post_compaction_heal_retry",
    "pre_terminal_repair",
    "summarizer_loop_repair",
    "watchover_check",
    "watchover_snapshot",
    "summarizer_compaction",
    "summarizer_symptom",
    "skill_selector",
)


def _create(conn: Connection, *, with_hierarchy_table: bool = False) -> None:
    conn.execute(text(INSTANCES_DDL))
    conn.execute(text(TASK_DDL))
    conn.execute(text(LEDGER_DDL))
    if with_hierarchy_table:
        # Present but EMPTY — a revived child has no row here.
        conn.execute(
            text(
                "CREATE TABLE %s (parent_id TEXT PRIMARY KEY, child_id TEXT,"
                " depth INTEGER)" % FORBIDDEN_TABLE
            )
        )


def _insert_rows(conn: Connection, table: str, rows: list[dict[str, Any]]) -> None:
    for row in rows:
        columns = ", ".join(row.keys())
        binds = ", ".join(":" + name for name in row)
        conn.execute(text("INSERT INTO %s (%s) VALUES (%s)" % (table, columns, binds)), row)


#: THE FIXTURE TREE — two lanes plus a NULL-instance tail.
#:
#:   root ── a ── a1
#:        ├─ a2
#:        └─ b          (b's rows are ALL usage_missing)
#:   other              (a second lane)
#:   (NULL instance_id) (belongs to no lane)
TREE: list[tuple[str, str | None]] = [
    ("root", None),
    ("a", "root"),
    ("a1", "a"),
    ("a2", "a"),
    ("b", "root"),
    ("other", None),
]

LEDGER: list[tuple[str | None, str, int | None, bool]] = [
    ("root", "dispatch", 100, False),
    ("root", "watchover_check", 40, False),
    ("a", "dispatch", 50, False),
    ("a1", "summarizer_loop_repair", 25, False),
    ("a2", "dispatch", 5, False),
    ("b", "dispatch", None, True),
    ("b", "dispatch", None, True),
    ("other", "skill_selector", 7, False),
    (None, "dispatch", 1000, False),
    (None, "skill_selector", 3, False),
]

TASKS: list[tuple[str, str | None, str | None]] = [
    # (instance, started_at, completed_at) — ISO strings (how the house's
    # SQLite stores stamps).
    ("root", "2026-12-01T00:00:00+00:00", "2026-12-01T01:30:00+00:00"),  # 1.5 h
    ("a1", "2026-12-01T00:30:00+00:00", "2026-12-01T01:00:00+00:00"),  # 0.5 h, OVERLAPS root's
    ("a2", "2026-12-01T02:00:00+00:00", None),  # still running
    ("other", "2026-12-01T05:00:00+00:00", "2026-12-01T04:00:00+00:00"),  # backwards
]


def _seed(conn: Connection, *, with_hierarchy_table: bool = False) -> None:
    _create(conn, with_hierarchy_table=with_hierarchy_table)
    _insert_rows(conn, "instances", [{"id": i, "parent_id": p} for i, p in TREE])
    _insert_rows(
        conn,
        "llm_token_ledger",
        [
            {
                "instance_id": inst,
                "site": site,
                "call_ordinal": n,
                "model": "m",
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": tok,
                "attempt": 1,
                "usage_missing": miss,
                "created_at": "2026-12-01T00:00:00+00:00",
            }
            for n, (inst, site, tok, miss) in enumerate(LEDGER)
        ],
    )
    _insert_rows(
        conn,
        "task",
        [
            {"instance_id": inst, "started_at": s, "completed_at": e}
            for inst, s, e in TASKS
        ],
    )


def _python_members(root: str) -> set[str]:
    """The root + descendants, computed in PYTHON from the fixture's
    ``parent_id`` pairs — the oracle the CTE's sums are checked against."""
    members = {root}
    changed = True
    while changed:
        changed = False
        for child, parent in TREE:
            if parent in members and child not in members:
                members.add(child)
                changed = True
    return members


def _python_sums(root: str) -> dict[str, int]:
    members = _python_members(root)
    rows = [r for r in LEDGER if r[0] is not None and r[0] in members]
    return {
        "ledger_rows": len(rows),
        "known_rows": sum(1 for r in rows if r[2] is not None),
        "tokens": sum(r[2] for r in rows if r[2] is not None),
        "usage_missing_rows": sum(1 for r in rows if r[3]),
        "member_count": len(members),
    }


@pytest.fixture
def conn() -> Any:
    """A seeded in-memory SQLite connection (SQLAlchemy). sqlite3 connect:
    ONE in-memory engine per test (``sqlite://`` — no file)."""
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        _seed(connection)
        yield connection
    engine.dispose()


def _raw_seed() -> Any:
    """A seeded RAW sqlite3 connection — the executor kind the pull
    adapter hands the module. sqlite3 connect: ``:memory:``."""
    raw = sqlite3.connect(":memory:")
    for statement in (INSTANCES_DDL, TASK_DDL, LEDGER_DDL):
        raw.execute(statement)
    raw.executemany(
        "INSERT INTO instances (id, parent_id) VALUES (?, ?)", TREE
    )
    raw.executemany(
        "INSERT INTO llm_token_ledger (instance_id, site, call_ordinal, model,"
        " input_tokens, output_tokens, total_tokens, attempt, usage_missing,"
        " created_at) VALUES (?, ?, ?, 'm', NULL, NULL, ?, 1, ?, ?)",
        [
            (inst, site, n, tok, miss, "2026-12-01T00:00:00+00:00")
            for n, (inst, site, tok, miss) in enumerate(LEDGER)
        ],
    )
    raw.executemany(
        "INSERT INTO task (instance_id, started_at, completed_at) VALUES (?, ?, ?)",
        TASKS,
    )
    return raw


def _value_blocks(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {k: v for k, v in payload.items() if isinstance(v, dict) and "value" in v}


# ── G3.3 — exactness ──────────────────────────────────────────────────────


class TestTheRollupIsExact:
    def test_the_cte_sum_equals_the_python_sum_for_the_root_lane(self, conn) -> None:
        """G3.3 — exact equality over the same member set (not a tolerance).

        RED when the CTE drops a generation (e.g. the recursive term
        loses its ``JOIN … ON c.parent_id = lane.id``) — a2's 5 tokens
        vanish and 220 becomes 215.
        """
        expected = _python_sums("root")
        payload = lr.compute_lane_rollup(conn, "root", timestamp="T")
        assert payload["tokens"]["value"] == expected["tokens"] == 220
        assert payload["ledger_rows"]["value"] == expected["ledger_rows"] == 7
        assert payload["known_rows"]["value"] == expected["known_rows"] == 5
        assert payload["usage_missing_rows"]["value"] == expected["usage_missing_rows"] == 2
        assert payload["member_count"]["value"] == expected["member_count"] == 5

    def test_the_cte_sum_is_exact_for_a_mid_tree_lane_and_a_leaf(self, conn) -> None:
        """The lane is PER ANCESTOR: ``a`` (a, a1, a2) and the leaf ``a1``.

        RED when the base case is dropped from the CTE (the root's own
        rows vanish: ``a`` reads 30 instead of 80, ``a1`` reads
        UNMEASURABLE instead of 25).
        """
        a = lr.compute_lane_rollup(conn, "a", timestamp="T")
        assert a["tokens"]["value"] == _python_sums("a")["tokens"] == 80
        assert a["member_count"]["value"] == 3
        leaf = lr.compute_lane_rollup(conn, "a1", timestamp="T")
        assert leaf["tokens"]["value"] == _python_sums("a1")["tokens"] == 25
        assert leaf["member_count"]["value"] == 1
        # The parent's tokens never leak into a child's lane.
        assert leaf["tokens"]["value"] < a["tokens"]["value"]

    def test_the_sum_uses_total_tokens_and_skips_usage_missing_rows(
        self, conn
    ) -> None:
        """``b`` has two rows, both ``usage_missing`` — counted, summed as
        nothing. RED if the sum coalesces NULL to 0 per row AND the
        known-row count is dropped (b would read 0 tokens, the S4 shape)."""
        b = lr.compute_lane_rollup(conn, "b", timestamp="T")
        assert b["ledger_rows"]["value"] == 2
        assert b["known_rows"]["value"] == 0
        assert b["usage_missing_rows"]["value"] == 2
        assert b["tokens"]["value"].startswith("UNMEASURABLE(")
        assert "usage_missing" in b["tokens"]["value"]
        assert b["tokens"]["value"] == "UNMEASURABLE(%s)" % b["tokens"]["reason"]

    def test_null_instance_rows_count_toward_the_global_total_and_no_lane(
        self, conn
    ) -> None:
        """D3.3 — a NULL ``instance_id`` row is recorded (global) and
        belongs to NO lane. RED when the lane CTE stops excluding NULLs
        (root's dispatch sum would absorb 1000) or when the global read
        grows an instance filter (dispatch drops 1003)."""
        by_site = lr.global_tokens_by_site(conn)
        assert by_site["dispatch"]["tokens"] == 100 + 50 + 5 + 1000
        assert by_site["dispatch"]["ledger_rows"] == 6  # root, a, a2, b×2, NULL
        assert by_site["skill_selector"]["tokens"] == 7 + 3
        root = lr.compute_lane_rollup(conn, "root", timestamp="T")
        assert root["tokens"]["value"] == 220
        # Every lane together must account for exactly the non-NULL rows.
        lanes = lr.rollup_all_lanes(conn, timestamp="T")
        lane_rows = sum(p["ledger_rows"]["value"] for p in lanes.values())
        total_rows = sum(s["ledger_rows"] for s in by_site.values())
        assert lane_rows == total_rows - 2 == 8

    def test_a_parent_id_cycle_terminates_and_counts_each_member_once(
        self, conn
    ) -> None:
        """``UNION`` (not ``UNION ALL``) is what makes a cycle stop. RED
        when the recursive term becomes ``UNION ALL`` — the statement
        never returns (the test times out) or the cycle's members
        multiply."""
        conn.execute(
            text("INSERT INTO instances (id, parent_id) VALUES ('cy1', 'cy2'), ('cy2', 'a1')")
        )
        conn.execute(
            text(
                "INSERT INTO llm_token_ledger (instance_id, site, call_ordinal,"
                " total_tokens, usage_missing, created_at)"
                " VALUES ('cy1', 'dispatch', 1, 11, FALSE, '2026-12-01T00:00:00+00:00')"
            )
        )
        payload = lr.compute_lane_rollup(conn, "a1", timestamp="T")
        assert payload["member_count"]["value"] == 3  # a1, cy2, cy1 — each ONCE
        assert payload["tokens"]["value"] == 25 + 11

    def test_rollup_all_lanes_agrees_with_the_per_lane_reads(self, conn) -> None:
        """The two-statement all-lanes walk and the per-lane walk say the
        same thing. RED when the roots CTE (up(id, root)) loses a level
        — a1/a2's tokens land on ``a`` instead of ``root``."""
        lanes = lr.rollup_all_lanes(conn, timestamp="T")
        assert set(lanes) == {"root", "other"}  # only lanes WITH ledger rows
        for root, payload in lanes.items():
            per_lane = lr.compute_lane_rollup(conn, root, timestamp="T")
            assert payload == per_lane, root
        # An orphan (parent row gone) is its own lane — never lost.
        conn.execute(text("INSERT INTO instances (id, parent_id) VALUES ('orphan', 'gone')"))
        conn.execute(
            text(
                "INSERT INTO llm_token_ledger (instance_id, site, call_ordinal,"
                " total_tokens, usage_missing, created_at)"
                " VALUES ('orphan', 'dispatch', 1, 9, FALSE, '2026-12-01T00:00:00+00:00')"
            )
        )
        lanes = lr.rollup_all_lanes(conn, timestamp="T")
        assert lanes["orphan"]["tokens"]["value"] == 9
        assert lanes["orphan"]["member_count"]["value"] == 1


class TestTheRawDbapiPathMatches:
    def test_a_raw_sqlite_connection_yields_the_sqlalchemy_payload(self, conn) -> None:
        """The pull adapter hands the module a RAW one-shot connection.
        RED when the raw branch mis-compiles the bind (a ``?`` qmark
        with a dict ⇒ ProgrammingError) or the dialect is wrong — the
        raw payload diverges from the SQLAlchemy one."""
        raw = _raw_seed()
        try:
            assert lr.compute_lane_rollup(raw, "root", timestamp="T") == lr.compute_lane_rollup(
                conn, "root", timestamp="T"
            )
            assert lr.global_tokens_by_site(raw) == lr.global_tokens_by_site(conn)
            assert lr.rollup_all_lanes(raw, timestamp="T") == lr.rollup_all_lanes(
                conn, timestamp="T"
            )
        finally:
            raw.close()

    def test_the_psycopg_compilation_renders_pyformat_placeholders(self) -> None:
        """The PG leg, without a PG: compiled for psycopg, the statement
        carries ``%(root)s`` and NO sqlite-style ``:root``. RED when the
        dialect bridge stops selecting the psycopg dialect (a ``:root``
        would reach psycopg and the first live tick would fail)."""
        from sqlalchemy.dialects import postgresql

        compiled = lr._LANE_TOKENS_SQL.bindparams(root="r").compile(
            dialect=lr._dialect_for(_FakePsycopg())
        )
        assert isinstance(lr._dialect_for(_FakePsycopg()), postgresql.psycopg.dialect)
        assert "%(root)s" in compiled.string
        assert ":root" not in compiled.string
        assert compiled.params == {"root": "r"}

    def test_a_non_executor_is_refused_by_name(self) -> None:
        """A plain object with no cursor/execute is a caller bug — refused
        loudly, never a silent empty result."""
        with pytest.raises(TypeError, match="Session/Connection or a raw DBAPI"):
            lr.compute_lane_rollup(object(), "root")


class _FakePsycopg:
    """Stands in for a psycopg connection for DIALECT selection only."""

    __module__ = "psycopg"


# ── G3.3 — the coverage literal ───────────────────────────────────────────


class TestTheCoverageLiteral:
    def test_every_value_block_says_exactly_lower_bound(self, conn) -> None:
        """G3.3 — ``coverage`` is the literal ``LOWER BOUND`` on EVERY
        block. RED when the literal becomes ``COMPLETE``, a percentage,
        or a sentence (an exact ``==`` pin, so a prefixed variant such
        as ``'LOWER BOUND — …'`` is RED too)."""
        for root in ("root", "a", "a1", "b"):
            blocks = _value_blocks(lr.compute_lane_rollup(conn, root, timestamp="T"))
            assert blocks, root
            for name, block in blocks.items():
                assert block["coverage"] == "LOWER BOUND", (root, name, block["coverage"])
                assert block["coverage"].strip() != ""
                assert block["coverage"].lower() != "complete"
                assert "%" not in block["coverage"]
        # …and on the all-lanes walk, which shares the builder.
        for payload in lr.rollup_all_lanes(conn, timestamp="T").values():
            for block in _value_blocks(payload).values():
                assert block["coverage"] == lr.COVERAGE_LOWER_BOUND == "LOWER BOUND"

    def test_the_coverage_text_names_the_exclusion_not_a_gap(self) -> None:
        """D3.4 — the lower bound follows from the ENUMERATED exclusion
        (11 covered / 19 excluded), never from a gap in the eleven."""
        assert lr.SITES_COVERED == 11 and lr.SITES_EXCLUDED == 19
        assert "covers the 11 in-scope" in lr.TOKEN_METHOD
        assert "excludes the 19 out-of-scope" in lr.TOKEN_METHOD
        assert "11 in-scope" in lr.GLOBAL_METHOD and "19" in lr.GLOBAL_METHOD


# ── G3.3 / D5.3 — UNMEASURABLE on empty, never a bare 0 ───────────────────


class TestUnmeasurableOnEmpty:
    def test_an_empty_ledger_renders_tokens_unmeasurable_never_zero(self) -> None:
        """G3.3 / D5.3 — no M1 rows ⇒ ``UNMEASURABLE(<reason>)``, never a
        bare 0. RED when the empty branch is dropped (``SUM`` over zero
        rows is NULL ⇒ the value reads 0 — the S4 structural zero)."""
        engine = create_engine("sqlite://")  # sqlite3 in-memory
        with engine.begin() as connection:
            _seed(connection)
            connection.execute(text("DELETE FROM llm_token_ledger"))
            payload = lr.compute_lane_rollup(connection, "root", timestamp="T")
            # With the task rows gone too, hours render UNMEASURABLE as well.
            connection.execute(text("DELETE FROM task"))
            no_tasks = lr.compute_lane_rollup(connection, "root", timestamp="T")
        engine.dispose()
        tokens = payload["tokens"]
        assert tokens["value"].startswith("UNMEASURABLE(")
        assert tokens["value"] != 0 and tokens["value"] != "0"
        assert "0 rows is NOT 0 tokens" in tokens["value"]
        # The block still carries its four fields and a reason.
        assert set(tokens) == {"value", "method", "coverage", "timestamp", "reason"}
        assert tokens["coverage"] == "LOWER BOUND" and tokens["timestamp"] == "T"
        # The CHOICE for a measured ``0 rows`` count: stated as a measured
        # count WITH its method — a count of what the table holds.
        assert payload["ledger_rows"]["value"] == 0
        assert "COUNT(*)" in payload["ledger_rows"]["method"]
        assert payload["known_rows"]["value"] == 0
        assert payload["usage_missing_rows"]["value"] == 0
        # Hours are an INDEPENDENT measurement: the task rows are still
        # there, so lane-hours is still measured while tokens are not.
        # (RED when the hours leg is keyed off the ledger leg.)
        assert payload["lane_hours"]["value"] == 2.0
        assert no_tasks["lane_hours"]["value"].startswith("UNMEASURABLE(")
        assert no_tasks["lane_hours"]["caveat"] == lr.LANE_HOURS_CAVEAT
        # Members are still counted — the lane exists.
        assert payload["member_count"]["value"] == 5
        assert no_tasks["member_count"]["value"] == 5

    def test_an_unknown_root_renders_unmeasurable_with_zero_members(self, conn) -> None:
        """RED when the CTE's base case becomes a literal (an unknown root
        would report 1 member and a real-looking lane)."""
        payload = lr.compute_lane_rollup(conn, "no-such-root", timestamp="T")
        assert payload["member_count"]["value"] == 0
        assert payload["tokens"]["value"].startswith("UNMEASURABLE(")
        assert payload["ledger_rows"]["value"] == 0

    def test_a_root_id_is_required(self, conn) -> None:
        with pytest.raises(ValueError, match="root_instance_id"):
            lr.compute_lane_rollup(conn, "", timestamp="T")


# ── D3.5 — lane-hours ─────────────────────────────────────────────────────


class TestLaneHours:
    def test_lane_hours_is_the_wall_clock_sum_with_the_caveat_inside(
        self, conn
    ) -> None:
        """1.5 h + 0.5 h = 2.0 — the two tasks OVERLAP and the sum counts
        both (a union would read 1.5). RED when the sum becomes a union,
        or when the caveat leaves the value block (``caveat`` missing)."""
        payload = lr.compute_lane_rollup(conn, "root", timestamp="T")
        hours = payload["lane_hours"]
        assert hours["value"] == 2.0
        assert hours["caveat"] == lr.LANE_HOURS_CAVEAT
        assert hours["fidelity"] == "ROUGH"
        assert hours["coverage"] == "LOWER BOUND"
        assert payload["task_rows"]["value"] == 2
        assert payload["task_rows"]["caveat"] == lr.LANE_HOURS_CAVEAT

    def test_the_probe_finding_is_cited_as_relayed_not_measured(self) -> None:
        """D3.5 — ``320 task rows / 6,457 instances`` is a PROBE finding,
        RELAYED. RED when the caveat drops the relay marker (it would read
        as a live measurement this module never made)."""
        caveat = lr.LANE_HOURS_CAVEAT
        assert "320 task rows / 6,457 instances" in caveat
        assert "probe finding, relayed" in caveat
        assert "not a live measurement" in caveat
        assert "ROUGH" in caveat

    def test_irregular_tasks_are_counted_not_summed(self, conn) -> None:
        """A running task (no completed_at) and a backwards one are
        excluded from the sum and COUNTED. RED when they are silently
        dropped (``irregular_task_rows`` reads 0 for ``root``'s a2 and
        ``other``'s backwards row) or silently summed (a negative
        duration would lower ``other``'s hours)."""
        root = lr.compute_lane_rollup(conn, "root", timestamp="T")
        assert root["irregular_task_rows"]["value"] == 1  # a2, still running
        other = lr.compute_lane_rollup(conn, "other", timestamp="T")
        assert other["irregular_task_rows"]["value"] == 1  # completed < started
        assert other["lane_hours"]["value"].startswith("UNMEASURABLE(")

    def test_a_lane_without_completed_tasks_renders_hours_unmeasurable(
        self, conn
    ) -> None:
        lane = lr.compute_lane_rollup(conn, "a2", timestamp="T")
        assert lane["tokens"]["value"] == 5  # tokens ARE measured here…
        assert lane["lane_hours"]["value"].startswith("UNMEASURABLE(")  # …hours are not
        assert lane["lane_hours"]["caveat"] == lr.LANE_HOURS_CAVEAT

    def test_stamps_parse_from_strings_and_datetimes(self) -> None:
        """The PG leg hands ``datetime`` objects, the SQLite leg strings.

        RED when a naive datetime stops being read as UTC, a ``Z``
        suffix stops parsing, or garbage stops reading as ``None``."""
        aware = datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc)
        assert lr._parse_stamp("2026-12-01T01:30:00Z") == aware
        assert lr._parse_stamp("2026-12-01T01:30:00+00:00") == aware
        assert lr._parse_stamp("2026-12-01 01:30:00") == aware  # SQLite TEXT form
        assert lr._parse_stamp(datetime(2026, 12, 1, 1, 30)) == aware
        assert lr._parse_stamp(aware) is aware
        assert lr._parse_stamp("not a stamp") is None
        assert lr._parse_stamp("") is None
        assert lr._parse_stamp(None) is None


# ── G3.4 — the lineage edge ───────────────────────────────────────────────


class TestTheLineageEdge:
    def test_the_module_source_has_zero_references_to_the_forbidden_table(
        self,
    ) -> None:
        """G3.4 — ZERO references, docstrings included. RED when the name
        appears anywhere in the module (a walk, a comment, a docstring)."""
        source = Path(lr.__file__).read_text(encoding="utf-8")
        assert FORBIDDEN_TABLE not in source
        assert FORBIDDEN_TABLE not in " ".join(lr._LANE_CTE.split())
        assert "instances" in lr._LANE_CTE and "parent_id" in lr._LANE_CTE

    def test_a_revived_child_rolls_up_through_parent_id_without_a_hierarchy_row(
        self,
    ) -> None:
        """G3.4 — the fixture has the hierarchy table present but EMPTY
        (a revived child's transient row is gone) and the child still
        rolls up to its parent. RED when the CTE walks that table
        instead of ``instances.parent_id`` (every non-root lane reads
        UNMEASURABLE)."""
        engine = create_engine("sqlite://")  # sqlite3 in-memory
        with engine.begin() as connection:
            _seed(connection, with_hierarchy_table=True)
            payload = lr.compute_lane_rollup(connection, "root", timestamp="T")
        engine.dispose()
        assert payload["tokens"]["value"] == 220
        assert payload["member_count"]["value"] == 5

    def test_the_rollup_needs_no_hierarchy_table_at_all(self, conn) -> None:
        """The default fixture never creates the table — the read cannot
        depend on it. Paired with the test above: present-but-empty AND
        absent both roll up."""
        rows = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'")
        ).scalars().all()
        assert FORBIDDEN_TABLE not in rows
        assert lr.compute_lane_rollup(conn, "a", timestamp="T")["tokens"]["value"] == 80


# ── the P2 contract + dormancy ────────────────────────────────────────────


class TestThePayloadObeysP2AndStaysDormant:
    def test_the_self_check_has_teeth(self, conn, monkeypatch) -> None:
        """The module runs P2's ``assert_value_shape`` on every payload.
        RED-proving the check is LIVE: with ``value_block`` doctored in
        memory to drop ``coverage`` from one block, the read RAISES
        instead of rendering a shape-violating payload downstream."""
        real = lr.value_block

        def _drop_coverage(value, method, coverage, timestamp, **extra):
            block = real(value, method, coverage, timestamp, **extra)
            if method == lr.TOKEN_METHOD:
                block.pop("coverage")
            return block

        monkeypatch.setattr(lr, "value_block", _drop_coverage)
        with pytest.raises(ValueShapeError, match="missing \\['coverage'\\]"):
            lr.compute_lane_rollup(conn, "root", timestamp="T")

    def test_the_clean_payload_passes_both_rules(self, conn) -> None:
        from daemon.services.learning_engine.value_shape import (
            assert_secret_free,
            assert_value_shape,
        )

        for payload in (
            lr.compute_lane_rollup(conn, "root", timestamp="T"),
            lr.compute_lane_rollup(conn, "b", timestamp="T"),
            lr.rollup_all_lanes(conn, timestamp="T")["root"],
        ):
            assert_value_shape(payload)
            assert_secret_free(payload)
            # No bare number anywhere outside a value block.
            for key, item in payload.items():
                assert not isinstance(item, (int, float)), key

    def test_importing_the_module_imports_no_engine(self) -> None:
        """DORMANT: a FRESH interpreter importing the module must not
        pull ``daemon.services.engine``. The probe is proven
        discriminating in the same run — it DOES see ``sqlalchemy``,
        which the module legitimately imports."""
        probe = (
            "import sys; import daemon.services.learning_engine.lane_rollup as m;"
            "print(int('daemon.services.engine' in sys.modules),"
            " int('sqlalchemy' in sys.modules),"
            " sorted(k for k in sys.modules if k.startswith('daemon.services.engine'))[:1])"
        )
        completed = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(REPO_ROOT),
            # The worktree FIRST on the path: the venv's editable .pth
            # points at the MAIN checkout, so an explicit PYTHONPATH keeps
            # this probe resolving THIS tree's ``daemon``.
            env={
                **os.environ,
                "PYTHONPATH": str(REPO_ROOT)
                + os.pathsep
                + os.environ.get("PYTHONPATH", ""),
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        assert completed.returncode == 0, completed.stderr
        engine_imported, sqlalchemy_imported, first_engine = completed.stdout.split()
        assert engine_imported == "0", first_engine
        assert sqlalchemy_imported == "1"  # the probe can see an import


# ── the M1 schema contract ────────────────────────────────────────────────


class TestTheSchemaContract:
    def test_the_fixture_matches_the_real_m1_migration_column_for_column(
        self,
    ) -> None:
        """The fixture DDL mirrors the REAL migration's column names.
        RED when either side renames a column the rollup's SQL names
        (``instance_id`` / ``site`` / ``total_tokens`` / ``usage_missing``).
        Skips, saying so, while the migration is not yet in the tree."""
        migrations = sorted(
            (REPO_ROOT / "daemon" / "migrations" / "versions").glob(
                "*_create_llm_token_ledger.sql"
            )
        )
        if not migrations:
            pytest.skip("the M1 migration is not in this tree yet")
        sql = migrations[-1].read_text(encoding="utf-8")
        body = re.search(r"CREATE TABLE IF NOT EXISTS llm_token_ledger \((.*?)\);", sql, re.S)
        assert body, migrations[-1]
        migrated = {
            line.strip().split()[0]
            for line in body.group(1).splitlines()
            if line.strip() and not line.strip().startswith("--")
        }
        raw = sqlite3.connect(":memory:")  # sqlite3 in-memory: PRAGMA probe only
        try:
            raw.execute(LEDGER_DDL)
            fixture = {row[1] for row in raw.execute("PRAGMA table_info(llm_token_ledger)")}
        finally:
            raw.close()
        assert fixture == migrated, (fixture ^ migrated)
        # …and the columns the rollup's SQL names are all real.
        for column in ("instance_id", "site", "total_tokens", "usage_missing"):
            assert column in migrated, column
