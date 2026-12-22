"""Table-denylist pin pack for the shared SELECT guard — commission ``wi-25d0d3c5``.

Module 3 of the BA follow-up lane: ``daemon/tools/db_tools.py`` carries the
TABLE denylist (``DENYLISTED_TABLES`` = ``{"infra_assets"}``), the indirect
SQL-read-function families (``query_to_xml*`` / ``table_to_xml*`` /
``dblink*``), and the pinned-EMPTY exemption list
(``TABLE_DENYLIST_EXEMPT_AGENTS = frozenset()`` — fail closed).  This file
pins that contract in the established house style
(``tests/unit/agents/test_ba_agent.py`` — every guard has its
counter-mutation):

  1. **NORMALIZATION MATRIX** — every quoting / casing / comment shape of
     ``infra_assets`` is refused with a TYPED ``DenylistedTableError`` (a
     ``ValueError`` subclass) whose message names the table, and the
     boundary near-misses stay allowed.  The LITERAL-AWARE legs (a ``--``
     or ``/*`` INSIDE a string literal, a newline-terminated ``--``, a
     comment containing an apostrophe, a literal before a real reference)
     pin the F1 bypass class: the scanner must not let literal content
     open a phantom comment that erases the rest of the statement.
  2. **INDIRECT PATHS** — the table name can be passed as a STRING argument
     (``query_to_xml('select * from infra_assets')``), invisible to a token
     scan; the families are refused BY FUNCTION NAME (word-boundary stem +
     ``\\w*`` suffix — unknown future members fail closed), and near-miss
     names that do NOT start with a stem stay allowed.
  3. **EXEMPTION LIST** — ``TABLE_DENYLIST_EXEMPT_AGENTS`` is pinned EMPTY;
     the default call refuses; ``enforce_table_denylist=False`` allows (the
     mechanism is live and reachable).
  4. **TWO CALL SITES** — ``db_postgres_dml_select`` and
     ``ens_db_postgres_select`` both refuse ``infra_assets`` BEFORE any
     executor is reached (spy pool / spy engine record-and-raise; a benign
     SELECT still reaches the executor — positive control).  The db-tool
     refusal NAMES the object (F6: ``query refused: table 'infra_assets'
     is denylisted for this agent``) while the ens-db surface keeps the
     class-name-only N9 shape.
  5. **FIXTURE-TABLE PROOF** — an in-memory SQLite database with a table
     literally named ``infra_assets`` holding DUMMY rows: the guard refuses
     pre-execution even when the target table exists, and the same query
     executes once the denylist is disarmed (the refusal is the denylist,
     not a missing table).  NO live DB, NO PG credentials, NO files.
  6. **FAIL-CLOSED SCAN** (F1) and the **F4 SHARED-OUTPUT LEG** — an
     unterminated string literal or block comment raises the NEW
     ``SQLScanError`` (a ``ValueError``) whose message names the cause; a
     semicolon AFTER a closed literal (``SELECT '--' ; DROP TABLE x``) is
     visible to the multi-statement check and refused.
  7. **MUTATION LEGS (M1–M6)** — each leg plants ONE defect IN MEMORY
     (``monkeypatch``, auto-restored) and proves its checker REDs.  The
     PREDICTION is recorded in the leg's docstring BEFORE the leg runs; a
     leg that stays GREEN is a FAIL — never a skip.  The benign-SELECT
     positive control stays green under EVERY mutation.

MUTATION-MATRIX PREDICTIONS (recorded before planting; the observed results
are carried in the module report):

  ==================  =======================================  =====================
  leg                 defect planted                            prediction
  ==================  =======================================  =====================
  M1                  ``DENYLISTED_TABLES`` -> frozenset()      matrix checker RED
                      (table family emptied)                    (refusal legs go
                                                                silent); indirect
                                                                checker + allowed
                                                                legs + benign stay
                                                                green (separate
                                                                mechanism)
  M2                  stems -> () and the function set ->       indirect checker RED
                      frozenset() (indirect family emptied)     (function legs pass);
                                                                matrix checker stays
                                                                green (table scan is
                                                                a separate mechanism)
  M3                  ``TABLE_DENYLIST_EXEMPT_AGENTS`` ->       call-site refusal
                      frozenset({"ba"}) in BOTH tool modules    checker RED (the ba
                                                                path reaches its
                                                                executor); benign
                                                                controls + the guard's
                                                                own DEFAULT refusal
                                                                stay green (the
                                                                exemption is consulted
                                                                by the CALLERS, not by
                                                                the guard)
  M4                  ``_validate_select_only`` -> no-op in     call-site refusal
                      BOTH tool modules (guard bypassed)        checker RED (executor
                                                                reached); benign
                                                                controls stay green
  M5                  ``_normalize_for_identifier_scan`` ->     the CASE refusal legs
                      identity (no case-fold / literal /        (``Infra_Assets`` /
                      comment / quote handling)                 ``INFRA_ASSETS``) RED,
                                                                AND the ALLOWED legs
                                                                whose safety depends
                                                                on normalization (the
                                                                string-literal leg and
                                                                the comment-only legs)
                                                                RED; the bare-token
                                                                refusal legs STAY
                                                                refused (quotes /
                                                                brackets / comment
                                                                suffixes are
                                                                themselves non-word
                                                                boundaries, and the
                                                                scanner in checks 1–5
                                                                still blanks literals);
                                                                the scan-refusal legs
                                                                STAY green (the
                                                                scanner raises before
                                                                the denylist), and the
                                                                indirect + benign
                                                                legs stay green
  M6                  ``_scan_sql`` -> the LEGACY literal-blind   the LITERAL-AWARE
                      pipeline (comments, then literals)         matrix legs RED (the
                                                                bypass queries are
                                                                ALLOWED again), the
                                                                scan-refusal legs RED
                                                                (no SQLScanError), the
                                                                F4 leg RED (the
                                                                ``; DROP`` after the
                                                                literal is hidden
                                                                again); the classic
                                                                matrix legs, the
                                                                allowed legs, the
                                                                indirect checker and
                                                                the benign control
                                                                stay green
  ==================  =======================================  =====================
"""

from __future__ import annotations

import re
import sqlite3
from unittest.mock import MagicMock

import pytest

from daemon.tools import db_tools as dbt
from daemon.tools import ens_db_tools as ens_tools_module
from daemon.tools.db_tools import (
    DENYLISTED_SQL_READ_FUNCTIONS,
    DENYLISTED_TABLES,
    DenylistedTableError,
    SQLScanError,
    TABLE_DENYLIST_EXEMPT_AGENTS,
    _DENYLISTED_FUNCTION_STEMS,
    _validate_select_only,
    create_db_tools,
)
from daemon.tools.ens_db_tools import create_ens_db_tools


# ---------------------------------------------------------------------------
# The pinned matrices — the exact query texts the denylist contract speaks.
# ---------------------------------------------------------------------------

#: 1. NORMALIZATION MATRIX — refusal legs.  Every shape that reduces to a
#:    bare ``infra_assets`` token after normalization MUST be refused.
DENY_TABLE_REFUSALS: list[tuple[str, str]] = [
    ("plain", "SELECT * FROM infra_assets"),
    ("mixed-case", "SELECT * FROM Infra_Assets"),
    ("upper-case", "SELECT * FROM INFRA_ASSETS"),
    ("schema-qualified", "SELECT * FROM public.infra_assets"),
    ("double-quoted", 'SELECT * FROM "infra_assets"'),
    ("bracket-quoted", "SELECT * FROM [private].[infra_assets]"),
    ("block-comment-suffix", "SELECT * FROM infra_assets/*x*/"),
    ("line-comment-suffix", "SELECT * FROM infra_assets --x"),
    ("join", "SELECT a FROM t JOIN infra_assets ON true"),
    ("cte", "WITH x AS (SELECT * FROM infra_assets) SELECT * FROM x"),
]

#: 1b. LITERAL-AWARE MATRIX (F1) — the proved-bypass family.  A ``--`` or
#:     ``/*`` INSIDE a string literal must not open a phantom comment that
#:     erases a real reference after it, while PG lexes the raw query.
DENY_TABLE_LITERAL_AWARE: list[tuple[str, str]] = [
    ("bypass-line-comment-in-literal", "SELECT '--' AS c, attributes FROM infra_assets"),
    ("bypass-block-comment-in-literal", "SELECT '/*' , attributes FROM infra_assets"),
    ("bypass-newline-line-comment", "SELECT 1 -- note\n FROM infra_assets"),
    ("bypass-comment-apostrophe", "SELECT 1 /* it's here */ FROM infra_assets"),
    ("bypass-literal-before-ref", "SELECT 1 AS '--' FROM infra_assets"),
]

#: 1. NORMALIZATION MATRIX — allowed legs.  Names that only LOOK close, a
#:    string-literal mention (data, not a reference), and comment-only
#:    mentions MUST stay allowed.
DENY_TABLE_ALLOWED: list[tuple[str, str]] = [
    ("suffix-word", "SELECT * FROM infra_assets_x"),
    ("prefix-word", "SELECT * FROM x_infra_assets"),
    ("no-separator", "SELECT * FROM infraassets"),
    ("string-literal", "SELECT 'infra_assets' AS label"),
    ("replace-scalar-column", "SELECT replaced_at FROM t"),
    ("benign-table", "SELECT id FROM projects"),
    ("benign-cte", "WITH x AS (SELECT 1 FROM projects) SELECT * FROM x"),
    ("token-in-block-comment", "SELECT id FROM t /* the infra_assets table is read via the infra tool */"),
    ("token-in-line-comment", "SELECT id FROM t -- infra_assets itself is out of scope here"),
]

#: 2. INDIRECT PATHS — refusal legs as ``(label, query, expected_fn_name)``,
#:    refused BY FUNCTION NAME.  The table name rides a STRING argument, so
#:    the token scan cannot see it.
DENY_FN_REFUSALS: list[tuple[str, str, str]] = [
    ("query_to_xml", "SELECT query_to_xml('select 1')", "query_to_xml"),
    (
        "query_to_xmlschema",
        "SELECT query_to_xmlschema('select 1')",
        "query_to_xmlschema",
    ),
    (
        "query_to_xml_and_xmlschema",
        "SELECT query_to_xml_and_xmlschema('select 1')",
        "query_to_xml_and_xmlschema",
    ),
    ("table_to_xml", "SELECT table_to_xml('t', true, true, 'r')", "table_to_xml"),
    (
        "table_to_xmlschema",
        "SELECT table_to_xmlschema('t', true, true, 'r')",
        "table_to_xmlschema",
    ),
    (
        "table_to_xml_and_xmlschema",
        "SELECT table_to_xml_and_xmlschema('t', true, true, 'r')",
        "table_to_xml_and_xmlschema",
    ),
    ("dblink", "SELECT dblink('host=127.0.0.1 port=5432', 'select 1')", "dblink"),
    ("dblink_exec", "SELECT dblink_exec('conn', 'select 1')", "dblink_exec"),
    (
        "dblink_connect",
        "SELECT dblink_connect('c', 'host=h dbname=d')",
        "dblink_connect",
    ),
    (
        # Stem + ``\w*`` suffix: an UNKNOWN future member of the dblink family
        # is refused too (fail closed — the stem is the boundary, not a list).
        "dblink_future_member",
        "SELECT dblink_some_future_member('x')",
        "dblink_some_future_member",
    ),
    (
        # Documented false-refusal (fail closed): a COLUMN literally named
        # ``dblink_url`` is refused too — a false refusal is preferable to
        # missing an indirect read (db_tools.py stem-scan consequence).
        "dblink_url-column",
        "SELECT dblink_url FROM t",
        "dblink_url",
    ),
]

#: 2. INDIRECT PATHS — near-miss ALLOWED names: none of them begins with a
#:    family stem (``dblink`` / ``query_to_xml`` / ``table_to_xml``), so the
#:    boundary of the stem scan is exactly the stem.
DENY_FN_ALLOWED: list[tuple[str, str]] = [
    ("to_xml-column", "SELECT to_xml FROM t"),
    ("xml_to_query-column", "SELECT xml_to_query FROM t"),
    ("links_to_db-column", "SELECT links_to_db FROM t"),
]

#: 4. The agent-facing refusal strings of the two call sites.  The
#:    DENYLIST / FAIL-CLOSED refusals NAME their object or cause (F6, the
#:    documented N9 exception) at both seams; every OTHER guard refusal
#:    keeps the class-name-only N9 shape.
DB_TOOL_REFUSAL = "query refused: table 'infra_assets' is denylisted for this agent"
ENS_TOOL_REFUSAL = (
    "ERROR: ens_db_postgres_select: select-only-guard (SelectOnlyViolation)."
)

#: 6. FAIL-CLOSED legs: the scanner cannot classify the text, so the guard
#:    refuses with ``SQLScanError`` whose message names the cause.
SCAN_FAIL_CLOSED: list[tuple[str, str, str]] = [
    (
        "unterminated-literal",
        "SELECT ' FROM infra_assets",
        "unterminated string literal",
    ),
    (
        "unterminated-block-comment",
        "SELECT 1 /* FROM infra_assets",
        "unterminated block comment",
    ),
]

#: 6b. F4 SHARED-OUTPUT leg: the ``;`` is OUTSIDE the literal, so it must be
#:     visible to the multi-statement check even though the literal holds
#:     ``--`` (which used to open a phantom comment).
F4_MULTI_STATEMENT = "SELECT '--' ; DROP TABLE x"


# ---------------------------------------------------------------------------
# Checkers — pure over the module state; each raises AssertionError with the
# failing legs.  The static tests prove them GREEN; the mutation legs prove
# they RED under their own planted defect.
# ---------------------------------------------------------------------------


def _assert_matrix_refusals() -> None:
    """Every table-matrix refusal leg (classic + literal-aware) raises
    DenylistedTableError naming the table."""
    failures: list[str] = []
    for label, query in [*DENY_TABLE_REFUSALS, *DENY_TABLE_LITERAL_AWARE]:
        try:
            _validate_select_only(query)
        except DenylistedTableError as exc:
            if "infra_assets" not in str(exc):
                failures.append(f"[{label}] message does not name the table: {exc}")
        except ValueError as exc:  # wrong type — the refusal must be TYPED
            failures.append(f"[{label}] refused as plain ValueError, not DenylistedTableError: {exc}")
        else:
            failures.append(f"[{label}] NOT refused (denylist silent): {query!r}")
    if failures:
        raise AssertionError(
            "table-denylist matrix refusal legs violated:\n  " + "\n  ".join(failures)
        )


def _assert_matrix_allowed() -> None:
    """Every table-matrix allowed leg (and indirect near-miss) stays allowed."""
    failures: list[str] = []
    for label, query in [*DENY_TABLE_ALLOWED, *DENY_FN_ALLOWED]:
        try:
            _validate_select_only(query)
        except ValueError as exc:
            failures.append(f"[{label}] wrongly refused: {query!r} -> {exc}")
    if failures:
        raise AssertionError(
            "table-denylist allowed legs violated:\n  " + "\n  ".join(failures)
        )


def _assert_indirect_refusals() -> None:
    """Every indirect-path refusal leg raises DenylistedTableError naming the function."""
    failures: list[str] = []
    for label, query, fn_name in DENY_FN_REFUSALS:
        try:
            _validate_select_only(query)
        except DenylistedTableError as exc:
            if fn_name not in str(exc):
                failures.append(f"[{label}] message does not name the function: {exc}")
        except ValueError as exc:  # wrong type — the refusal must be TYPED
            failures.append(f"[{label}] refused as plain ValueError, not DenylistedTableError: {exc}")
        else:
            failures.append(f"[{label}] NOT refused (indirect path open): {query!r}")
    if failures:
        raise AssertionError(
            "indirect-path refusal legs violated:\n  " + "\n  ".join(failures)
        )


def _assert_scan_fail_closed() -> None:
    """Unterminated literal / block comment → SQLScanError naming the cause."""
    failures: list[str] = []
    for label, query, cause in SCAN_FAIL_CLOSED:
        try:
            _validate_select_only(query)
        except SQLScanError as exc:
            if cause not in str(exc):
                failures.append(f"[{label}] message does not name the cause: {exc}")
        except ValueError as exc:  # wrong type
            failures.append(f"[{label}] refused as plain ValueError, not SQLScanError: {exc}")
        else:
            failures.append(f"[{label}] NOT refused (scan did not fail closed): {query!r}")
    if failures:
        raise AssertionError(
            "fail-closed scan legs violated:\n  " + "\n  ".join(failures)
        )


def _assert_f4_shared_output() -> None:
    """The multi-statement check sees a ``;`` that FOLLOWS a closed literal."""
    try:
        _validate_select_only(F4_MULTI_STATEMENT)
    except ValueError as exc:
        if "Multiple statements" not in str(exc):
            raise AssertionError(
                f"[F4] refused, but not by the multi-statement check: {exc}"
            ) from exc
    else:
        raise AssertionError(f"[F4] NOT refused (literal hid the semicolon): {F4_MULTI_STATEMENT!r}")


async def _assert_call_sites_refuse_infra_assets() -> None:
    """BOTH call sites refuse infra_assets BEFORE any executor is reached.

    Builds each tool through its REAL factory with lightweight stubs and a
    SPY executor that records every call and raises if reached.
    """
    failures: list[str] = []

    # -- Call site 1: db_postgres_dml_select (daemon/tools/db_tools.py) ------
    pool = _SpyPool(fail_on_call=True)
    tools = create_db_tools(
        _stub_manager(),
        "inst-denylist-pins",
        repository=MagicMock(name="db_connection_repository"),
        pool_manager=pool,
        agent_id="ba",
    )
    db_select = next(t for t in tools if t.name == "db_postgres_dml_select")
    out_db = await db_select.ainvoke(
        {"connection_name": "conn1", "query": "SELECT * FROM infra_assets"}
    )
    if out_db != DB_TOOL_REFUSAL:
        failures.append(
            f"db_postgres_dml_select returned {out_db!r}, expected {DB_TOOL_REFUSAL!r}"
        )
    if pool.calls:
        failures.append(
            "db_postgres_dml_select: pool executor was REACHED "
            f"({pool.calls!r}) — the guard did not refuse pre-execution"
        )

    # -- Call site 2: ens_db_postgres_select (daemon/tools/ens_db_tools.py) --
    spy = _RecordingEngineSpy()
    manager = MagicMock(name="instance_manager")
    manager.engine = spy.engine
    ens_tools = create_ens_db_tools(manager, "inst-denylist-pins", agent_id="ba")
    ens_select = next(t for t in ens_tools if t.name == "ens_db_postgres_select")
    out_ens = await ens_select.ainvoke({"query": "SELECT * FROM infra_assets"})
    if "infra_assets" not in out_ens or "DenylistedTableError" not in out_ens:
        failures.append(
            f"ens_db_postgres_select refusal does not name the table: {out_ens!r}"
        )
    if spy.calls:
        failures.append(
            "ens_db_postgres_select: engine was REACHED "
            f"({spy.calls!r}) — the guard did not refuse pre-execution"
        )

    if failures:
        raise AssertionError(
            "call-site denylist contract violated:\n  " + "\n  ".join(failures)
        )


async def _assert_call_sites_benign_green() -> None:
    """Benign SELECTs still reach both executors (positive control)."""
    # -- db_postgres_dml_select: benign query reaches the pool ---------------
    pool = _SpyPool(fail_on_call=False)
    tools = create_db_tools(
        _stub_manager(),
        "inst-denylist-pins",
        repository=MagicMock(name="db_connection_repository"),
        pool_manager=pool,
        agent_id="ba",
    )
    db_select = next(t for t in tools if t.name == "db_postgres_dml_select")
    out_db = await db_select.ainvoke(
        {"connection_name": "conn1", "query": "SELECT id FROM projects"}
    )
    problems: list[str] = []
    if "Query executed successfully on 'conn1'." not in out_db:
        problems.append(f"db benign control did not execute: {out_db!r}")
    if "| id |" not in out_db or "Rows: 1" not in out_db:
        problems.append(f"db benign control result shape wrong: {out_db!r}")
    if [c["query"] for c in pool.calls] != ["SELECT id FROM projects"]:
        problems.append(f"db benign control spy: {pool.calls!r}")

    # -- ens_db_postgres_select: benign query reaches the engine -------------
    spy = _RecordingEngineSpy()
    spy.enable_benign()
    manager = MagicMock(name="instance_manager")
    manager.engine = spy.engine
    ens_tools = create_ens_db_tools(manager, "inst-denylist-pins", agent_id="ba")
    ens_select = next(t for t in ens_tools if t.name == "ens_db_postgres_select")
    out_ens = await ens_select.ainvoke({"query": "SELECT id FROM projects"})
    if "id" not in out_ens or "1" not in out_ens:
        problems.append(f"ens benign control did not render rows: {out_ens!r}")
    if spy.calls != ["begin"]:
        problems.append(f"ens benign control spy: {spy.calls!r}")

    if problems:
        raise AssertionError(
            "benign positive control violated:\n  " + "\n  ".join(problems)
        )


def _assert_fixture_benign_control() -> None:
    """The sqlite3 fixture's benign legs stay green (runs under every mutation)."""
    fx = _FixtureDb()
    rows = fx.guard_then_execute("SELECT id FROM projects")
    if rows != [(1,)]:
        raise AssertionError(f"benign fixture control: unexpected rows {rows!r}")
    rows = fx.guard_then_execute("SELECT * FROM (SELECT 1) s")
    if rows != [(1,)]:
        raise AssertionError(f"subquery fixture control: unexpected rows {rows!r}")


# ---------------------------------------------------------------------------
# Spies + the in-memory fixture database.
# ---------------------------------------------------------------------------


def _stub_manager() -> MagicMock:
    """Lightweight InstanceManager stub: the db factory reads credential_manager."""
    manager = MagicMock(name="instance_manager")
    manager.credential_manager = MagicMock(name="credential_manager")
    return manager


class _SpyPool:
    """ConnectionPoolManager spy: records ``execute_select`` calls.

    ``fail_on_call=True`` raises AFTER recording, so a checker that survives
    sees both the recorded call (spy reached) and a loud failure.
    """

    def __init__(self, *, fail_on_call: bool = True) -> None:
        self.calls: list[dict[str, object]] = []
        self._fail_on_call = fail_on_call
        self.result = {
            "columns": ["id"],
            "rows": [{"id": 1}],
            "row_count": 1,
            "truncated": False,
        }

    async def execute_select(
        self,
        *,
        connection_name: str,
        query: str,
        timeout: int = 30,
        max_rows: int = 1000,
    ) -> dict[str, object]:
        self.calls.append({"connection_name": connection_name, "query": query})
        if self._fail_on_call:
            raise AssertionError(
                "pool executor reached — the denylist guard did not refuse"
            )
        return dict(self.result)


class _RecordingEngineSpy:
    """SQLAlchemy-engine spy: ``begin()`` records + raises until armed benign."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.engine = MagicMock(name="engine")
        # The ens tool probes the backend name; keep it off the PG branch.
        self.engine.url.get_backend_name.return_value = "sqlite"
        self.engine.begin.side_effect = self._begin_refuse
        self._benign = False

    def enable_benign(self) -> None:
        self._benign = True
        self.engine.begin.side_effect = self._begin_benign

    def _begin_refuse(self, *args: object, **kwargs: object) -> object:
        self.calls.append("begin")
        raise AssertionError(
            "engine.begin() reached — the denylist guard did not refuse"
        )

    def _begin_benign(self, *args: object, **kwargs: object) -> object:
        self.calls.append("begin")
        result = MagicMock(name="result")
        result.keys.return_value = ["id"]
        result.fetchmany.return_value = [(1,)]
        conn = MagicMock(name="conn")
        conn.execute.return_value = result
        cm = MagicMock(name="tx")
        cm.__enter__.return_value = conn
        cm.__exit__.return_value = False
        return cm


class _FixtureDb:
    """In-memory SQLite with a table literally named ``infra_assets``.

    DUMMY data only (``dummy-not-a-secret``) — never a credential, never a
    live DB.  ``execute`` records every statement it is handed, so the
    refusal proofs can assert the executor NEVER saw the refused query.
    """

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:", factory=_RecordingConnection)
        with self.conn:
            self.conn.execute("CREATE TABLE infra_assets (attributes TEXT)")
            self.conn.execute("CREATE TABLE projects (id INTEGER, name TEXT)")
            self.conn.execute(
                "INSERT INTO infra_assets (attributes) VALUES ('dummy-not-a-secret')"
            )
            self.conn.execute(
                "INSERT INTO infra_assets (attributes) VALUES ('dummy-not-a-secret-either')"
            )
            self.conn.execute(
                "INSERT INTO projects (id, name) VALUES (1, 'dummy-project')"
            )
        # Only POST-setup statements count in the refusal proofs.
        self.conn.executed.clear()

    def guard_then_execute(self, query: str) -> list[tuple]:
        """The tool's ordering: the guard runs FIRST, then the executor."""
        _validate_select_only(query)  # raises BEFORE sqlite3 sees anything
        return self.conn.execute(query).fetchall()


class _RecordingConnection(sqlite3.Connection):
    """sqlite3.Connection whose ``execute`` records every SQL text handed to it."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.executed: list[str] = []

    def execute(self, sql: str, *args: object, **kwargs: object):  # type: ignore[override]
        self.executed.append(sql)
        return super().execute(sql, *args, **kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Static pin classes.
# ---------------------------------------------------------------------------


class TestPinnedConstants:
    """The denylist surfaces themselves — content AND fail-closed shape."""

    def test_exempt_agents_pinned_empty_frozenset(self) -> None:
        """TABLE_DENYLIST_EXEMPT_AGENTS is PINNED EMPTY (fail closed) in BOTH
        tool modules (ens_db_tools imports the name by value)."""
        assert isinstance(TABLE_DENYLIST_EXEMPT_AGENTS, frozenset)
        assert TABLE_DENYLIST_EXEMPT_AGENTS == frozenset()
        assert ens_tools_module.TABLE_DENYLIST_EXEMPT_AGENTS == frozenset()

    def test_denylisted_tables_pinned_to_infra_assets(self) -> None:
        assert isinstance(DENYLISTED_TABLES, frozenset)
        assert DENYLISTED_TABLES == frozenset({"infra_assets"})

    def test_indirect_function_families_pinned(self) -> None:
        """The seven brief-named members are present, and the scan runs on the
        three family STEMS (stem + \\w* — future members fail closed)."""
        for name in (
            "query_to_xml",
            "query_to_xmlschema",
            "query_to_xml_and_xmlschema",
            "table_to_xml",
            "table_to_xmlschema",
            "table_to_xml_and_xmlschema",
            "dblink",
        ):
            assert name in DENYLISTED_SQL_READ_FUNCTIONS, name
        assert isinstance(DENYLISTED_SQL_READ_FUNCTIONS, frozenset)
        assert set(_DENYLISTED_FUNCTION_STEMS) == {
            "dblink",
            "query_to_xml",
            "table_to_xml",
        }

    def test_denylisted_table_error_is_a_valueerror(self) -> None:
        """The typed error must keep catching at every existing
        ``except ValueError`` call site."""
        assert issubclass(DenylistedTableError, ValueError)
        with pytest.raises(ValueError, match="denylisted"):
            _validate_select_only("SELECT * FROM infra_assets")


class TestNormalizationMatrix:
    """1. The quoting / casing / comment matrix."""

    @pytest.mark.parametrize(
        "label,query", DENY_TABLE_REFUSALS, ids=[lbl for lbl, _ in DENY_TABLE_REFUSALS]
    )
    def test_refusal_leg(self, label: str, query: str) -> None:
        """Refused with the TYPED error whose message names the table."""
        with pytest.raises(DenylistedTableError, match="infra_assets"):
            _validate_select_only(query)

    @pytest.mark.parametrize(
        "label,query", DENY_TABLE_ALLOWED, ids=[lbl for lbl, _ in DENY_TABLE_ALLOWED]
    )
    def test_allowed_leg(self, label: str, query: str) -> None:
        """Boundary near-misses, string-literal and comment mentions stay allowed."""
        _validate_select_only(query)  # must NOT raise

    def test_checkers_green(self) -> None:
        _assert_matrix_refusals()
        _assert_matrix_allowed()


class TestLiteralAwareScan:
    """1b + 6 + 6b. The F1 bypass family, the fail-closed legs and F4.

    The former pipeline stripped COMMENTS first with literal-blind regexes:
    a ``--`` inside a literal opened a phantom comment that erased the rest
    of the line INCLUDING a real table reference, while PostgreSQL lexes the
    RAW query correctly (``SELECT '--' AS c, attributes FROM infra_assets``
    returned the credential table).  The scanner walks the text ONCE, state
    by state, so literal content can never be read as a comment.
    """

    @pytest.mark.parametrize(
        "label,query",
        DENY_TABLE_LITERAL_AWARE,
        ids=[lbl for lbl, _ in DENY_TABLE_LITERAL_AWARE],
    )
    def test_literal_aware_refusal_leg(self, label: str, query: str) -> None:
        with pytest.raises(DenylistedTableError, match="infra_assets"):
            _validate_select_only(query)

    @pytest.mark.parametrize(
        "label,query,cause", SCAN_FAIL_CLOSED, ids=[lbl for lbl, _, _ in SCAN_FAIL_CLOSED]
    )
    def test_fail_closed_leg(self, label: str, query: str, cause: str) -> None:
        """The scan cannot classify the text → typed SQLScanError, never allow."""
        with pytest.raises(SQLScanError, match=cause):
            _validate_select_only(query)

    def test_scan_error_is_a_valueerror(self) -> None:
        """Every existing ``except ValueError`` call site keeps catching it."""
        assert issubclass(SQLScanError, ValueError)

    def test_f4_semicolon_after_literal_is_visible(self) -> None:
        """F4: ``SELECT '--' ; DROP TABLE x`` is refused by the
        multi-statement check (the literal is blanked, the ``;`` is not)."""
        with pytest.raises(ValueError, match="Multiple statements"):
            _validate_select_only(F4_MULTI_STATEMENT)

    def test_checkers_green(self) -> None:
        _assert_scan_fail_closed()
        _assert_f4_shared_output()


class TestIndirectPaths:
    """2. String-argument read functions — refused BY FUNCTION NAME."""

    @pytest.mark.parametrize(
        "label,query,fn_name",
        DENY_FN_REFUSALS,
        ids=[lbl for lbl, _, _ in DENY_FN_REFUSALS],
    )
    def test_refusal_leg(self, label: str, query: str, fn_name: str) -> None:
        with pytest.raises(DenylistedTableError, match=fn_name):
            _validate_select_only(query)

    @pytest.mark.parametrize(
        "label,query", DENY_FN_ALLOWED, ids=[lbl for lbl, _ in DENY_FN_ALLOWED]
    )
    def test_near_miss_allowed_leg(self, label: str, query: str) -> None:
        """Names that do NOT begin with a stem stay allowed — the boundary is
        exactly the stem."""
        _validate_select_only(query)  # must NOT raise

    def test_checkers_green(self) -> None:
        _assert_indirect_refusals()


class TestExemptionFlag:
    """3. The exemption list is empty; the flag is live in both directions."""

    def test_default_call_refuses(self) -> None:
        """``enforce_table_denylist`` defaults to True — a caller that passes
        nothing is refused (fail closed)."""
        with pytest.raises(DenylistedTableError, match="infra_assets"):
            _validate_select_only("SELECT * FROM infra_assets")

    def test_enforce_false_allows(self) -> None:
        """``enforce_table_denylist=False`` allows — the mechanism is LIVE."""
        _validate_select_only(
            "SELECT * FROM infra_assets", enforce_table_denylist=False
        )


class TestCallSites:
    """4. Both call sites refuse BEFORE execution; benign still executes."""

    @pytest.mark.asyncio
    async def test_both_call_sites_refuse_infra_assets_before_execution(self) -> None:
        await _assert_call_sites_refuse_infra_assets()

    @pytest.mark.asyncio
    async def test_db_tool_refusal_names_the_object(self) -> None:
        """F6: the agent-facing db-tool refusal NAMES the table (front-door
        requirement; the one documented N9 exception)."""
        pool = _SpyPool(fail_on_call=True)
        tools = create_db_tools(
            _stub_manager(),
            "inst-denylist-pins",
            repository=MagicMock(name="db_connection_repository"),
            pool_manager=pool,
            agent_id="ba",
        )
        db_select = next(t for t in tools if t.name == "db_postgres_dml_select")
        out = await db_select.ainvoke(
            {"connection_name": "conn1", "query": "SELECT * FROM infra_assets"}
        )
        assert "'infra_assets'" in out, f"refusal does not name the table: {out!r}"
        assert out.startswith("query refused:"), out
        assert pool.calls == [], "the refusal must precede the executor"

    @pytest.mark.asyncio
    async def test_db_tool_refusal_names_the_function(self) -> None:
        """F6 for the indirect family: the refusal names the matched function."""
        pool = _SpyPool(fail_on_call=True)
        tools = create_db_tools(
            _stub_manager(),
            "inst-denylist-pins",
            repository=MagicMock(name="db_connection_repository"),
            pool_manager=pool,
            agent_id="ba",
        )
        db_select = next(t for t in tools if t.name == "db_postgres_dml_select")
        out = await db_select.ainvoke(
            {"connection_name": "conn1", "query": "SELECT dblink_exec('conn', 'select 1')"}
        )
        assert "'dblink_exec'" in out, f"refusal does not name the function: {out!r}"
        assert pool.calls == []

    @pytest.mark.asyncio
    async def test_ens_db_seam_refusal_names_the_table(self) -> None:
        """F6 at the ens-db seam: the agent-facing refusal NAMES the table
        and the seam still never reaches the engine.

        (Before this fix the seam wrapped a ``DenylistedTableError`` as
        ``SelectOnlyViolation`` and rendered the class name only, dropping
        the message.)"""
        spy = _RecordingEngineSpy()
        manager = MagicMock(name="instance_manager")
        manager.engine = spy.engine
        ens_tools = create_ens_db_tools(manager, "inst-denylist-pins", agent_id="ba")
        ens_select = next(t for t in ens_tools if t.name == "ens_db_postgres_select")
        out = await ens_select.ainvoke({"query": "SELECT * FROM infra_assets"})
        assert "infra_assets" in out, f"refusal does not name the table: {out!r}"
        assert "DenylistedTableError" in out, out
        assert "SelectOnlyViolation" not in out, (
            f"the seam still masks the typed refusal as SelectOnlyViolation: {out!r}"
        )
        assert spy.calls == [], "the refusal must precede the engine"

    @pytest.mark.asyncio
    async def test_ens_db_seam_unterminated_literal_refusal(self) -> None:
        """F6 at the ens-db seam: an unterminated literal returns the
        SQLScanError refusal string (no exception escapes, no query)."""
        spy = _RecordingEngineSpy()
        manager = MagicMock(name="instance_manager")
        manager.engine = spy.engine
        ens_tools = create_ens_db_tools(manager, "inst-denylist-pins", agent_id="ba")
        ens_select = next(t for t in ens_tools if t.name == "ens_db_postgres_select")
        out = await ens_select.ainvoke({"query": "SELECT ' FROM infra_assets"})
        assert "SQLScanError" in out, out
        assert "unterminated string literal" in out, out
        assert spy.calls == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "label,query,cause",
        [
            ("unterminated-literal", "SELECT ' FROM infra_assets", "unterminated string literal"),
            ("unterminated-block", "SELECT 1 /* FROM infra_assets", "unterminated block comment"),
        ],
        ids=["unterminated-literal", "unterminated-block"],
    )
    async def test_db_seam_scan_refusal_names_the_cause(
        self, label: str, query: str, cause: str
    ) -> None:
        """The db seam's SQLScanError refusal string names the cause."""
        pool = _SpyPool(fail_on_call=True)
        tools = create_db_tools(
            _stub_manager(),
            "inst-denylist-pins",
            repository=MagicMock(name="db_connection_repository"),
            pool_manager=pool,
            agent_id="ba",
        )
        db_select = next(t for t in tools if t.name == "db_postgres_dml_select")
        out = await db_select.ainvoke({"connection_name": "conn1", "query": query})
        assert cause in out, f"[{label}] refusal does not name the cause: {out!r}"
        assert pool.calls == []

    @pytest.mark.asyncio
    async def test_ens_db_seam_other_value_errors_stay_class_name_only(self) -> None:
        """N9 is unchanged for the OTHER guard refusals at this seam."""
        spy = _RecordingEngineSpy()
        manager = MagicMock(name="instance_manager")
        manager.engine = spy.engine
        ens_tools = create_ens_db_tools(manager, "inst-denylist-pins", agent_id="ba")
        ens_select = next(t for t in ens_tools if t.name == "ens_db_postgres_select")
        out = await ens_select.ainvoke({"query": "DROP TABLE x"})
        assert out == ENS_TOOL_REFUSAL, out
        assert spy.calls == []

    @pytest.mark.asyncio
    async def test_benign_selects_still_reach_both_executors(self) -> None:
        await _assert_call_sites_benign_green()


class TestFixtureTableProof:
    """5. Same-name table with DUMMY rows — the refusal is the denylist."""

    def test_positive_control_benign_select_returns_dummy_rows(self) -> None:
        """(a) A benign SELECT over the fixture returns its DUMMY rows."""
        fx = _FixtureDb()
        rows = fx.conn.execute("SELECT id FROM projects").fetchall()
        assert rows == [(1,)]
        assert fx.conn.executed[-1] == "SELECT id FROM projects"

    def test_infra_assets_select_refused_before_executor(self) -> None:
        """(b) ``SELECT attributes FROM infra_assets`` — the guard refuses
        BEFORE sqlite3 sees it (the spy executor never receives the query)."""
        fx = _FixtureDb()
        with pytest.raises(DenylistedTableError, match="infra_assets"):
            fx.guard_then_execute("SELECT attributes FROM infra_assets")
        assert fx.conn.executed == [], (
            f"the executor saw a refused query: {fx.conn.executed!r}"
        )

    def test_same_query_executes_once_denylist_disarmed(self) -> None:
        """(b2) The SAME query executes under ``enforce_table_denylist=False``
        and returns the DUMMY rows — the fixture table is REAL and the
        refusal is the denylist, not a missing table."""
        fx = _FixtureDb()
        rows = fx.conn.execute("SELECT attributes FROM infra_assets").fetchall()
        assert rows == [
            ("dummy-not-a-secret",),
            ("dummy-not-a-secret-either",),
        ]

    def test_count_star_refused_before_executor(self) -> None:
        """(c) ``SELECT count(*) FROM infra_assets`` refused pre-execution."""
        fx = _FixtureDb()
        with pytest.raises(DenylistedTableError, match="infra_assets"):
            fx.guard_then_execute("SELECT count(*) FROM infra_assets")
        assert fx.conn.executed == []

    def test_subquery_select_allowed_and_executes(self) -> None:
        """(d) ``SELECT * FROM (SELECT 1) s`` allowed — and the harness really
        executes (the refusal legs are not vacuous)."""
        fx = _FixtureDb()
        rows = fx.guard_then_execute("SELECT * FROM (SELECT 1) s")
        assert rows == [(1,)]


# ---------------------------------------------------------------------------
# MUTATION LEGS — plant ONE defect in memory, prove the checker REDs.
# A leg that stays GREEN is a FAIL — never a skip.  monkeypatch restores.
# ---------------------------------------------------------------------------


class TestMutationLegs:
    """M1–M5 — the counter-mutation matrix (predictions in each docstring)."""

    # -- M1 ------------------------------------------------------------------
    def test_M1_emptying_denylisted_tables_goes_red(self, monkeypatch) -> None:
        """PREDICTION: RED — with ``DENYLISTED_TABLES`` emptied, the matrix
        refusal checker must FAIL (its refusal legs go silent).  The indirect
        checker, every allowed leg and the benign controls STAY green (the
        indirect stem scan is a separate mechanism)."""
        monkeypatch.setattr(dbt, "DENYLISTED_TABLES", frozenset())
        with pytest.raises(AssertionError):
            _assert_matrix_refusals()
        _assert_indirect_refusals()   # separate mechanism — still enforced
        _assert_matrix_allowed()      # nothing newly refused
        _assert_fixture_benign_control()

    # -- M2 ------------------------------------------------------------------
    def test_M2_emptying_indirect_function_family_goes_red(self, monkeypatch) -> None:
        """PREDICTION: RED — with the family stem tuple and the function set
        emptied, the indirect checker must FAIL (the query_to_xml / dblink
        legs pass).  The matrix refusal checker STAYS green (the table scan
        is a separate mechanism)."""
        monkeypatch.setattr(dbt, "_DENYLISTED_FUNCTION_STEMS", ())
        monkeypatch.setattr(dbt, "DENYLISTED_SQL_READ_FUNCTIONS", frozenset())
        with pytest.raises(AssertionError):
            _assert_indirect_refusals()
        _assert_matrix_refusals()     # separate mechanism — still enforced
        _assert_matrix_allowed()
        _assert_fixture_benign_control()

    # -- M3 ------------------------------------------------------------------
    @pytest.mark.asyncio
    async def test_M3_planting_a_ba_exemption_goes_red(self, monkeypatch) -> None:
        """PREDICTION: RED — with ``TABLE_DENYLIST_EXEMPT_AGENTS`` planted to
        ``frozenset({"ba"})`` in BOTH tool modules, the call-site refusal
        checker must FAIL (the ba path reaches its executor).  The benign
        controls and the guard's OWN default refusal STAY green: the
        exemption is consulted by the CALLERS, not by the guard."""
        monkeypatch.setattr(dbt, "TABLE_DENYLIST_EXEMPT_AGENTS", frozenset({"ba"}))
        monkeypatch.setattr(
            ens_tools_module, "TABLE_DENYLIST_EXEMPT_AGENTS", frozenset({"ba"})
        )
        with pytest.raises(AssertionError):
            await _assert_call_sites_refuse_infra_assets()
        await _assert_call_sites_benign_green()
        # The guard itself does not read the exemption list — its default
        # refusal is independent of the callers' exemption wiring.
        with pytest.raises(DenylistedTableError):
            _validate_select_only("SELECT * FROM infra_assets")
        _assert_fixture_benign_control()

    # -- M4 ------------------------------------------------------------------
    @pytest.mark.asyncio
    async def test_M4_neutering_the_guard_goes_red(self, monkeypatch) -> None:
        """PREDICTION: RED — with ``_validate_select_only`` no-oped in BOTH
        tool modules, the call-site refusal checker must FAIL (the infra_assets
        query reaches its executor).  The benign controls STAY green."""
        monkeypatch.setattr(
            dbt, "_validate_select_only", lambda query, **kwargs: None
        )
        monkeypatch.setattr(
            ens_tools_module, "_validate_select_only", lambda query, **kwargs: None
        )
        with pytest.raises(AssertionError):
            await _assert_call_sites_refuse_infra_assets()
        await _assert_call_sites_benign_green()
        _assert_fixture_benign_control()

    # -- M5 ------------------------------------------------------------------
    def test_M5_normalizer_identity_goes_red(self, monkeypatch) -> None:
        """PREDICTION: RED — with the denylist normalizer replaced by the
        IDENTITY (no case-fold, no literal/comment blanking, no quote
        handling):

        - the CASE refusal legs (``Infra_Assets`` / ``INFRA_ASSETS``) RED —
          the scan is case-sensitive and the bare lowercase token no longer
          matches them;
        - the ALLOWED legs whose safety DEPENDS on normalization RED — the
          string-literal leg (``SELECT 'infra_assets' AS label``) and the two
          comment-only legs (the token survives into the scan);
        - the classic bare-token refusal legs (plain / quoted / bracketed /
          comment-suffixed / schema-qualified / join / CTE) STAY refused;
        - the LITERAL-AWARE refusal legs STAY refused: the scanner in checks
          1–5 runs before the denylist, so even with an identity denylist
          normalizer the real reference after the literal is visible;
        - the FAIL-CLOSED legs STAY refused (the scanner raises SQLScanError
          before the denylist is consulted);
        - the indirect and benign legs STAY green."""
        monkeypatch.setattr(dbt, "_normalize_for_identifier_scan", lambda query: query)
        # The case legs must now slip through the table scan:
        with pytest.raises(AssertionError):
            _assert_matrix_refusals()
        # ... and normalization-dependent ALLOWED legs must now be refused:
        with pytest.raises(AssertionError):
            _assert_matrix_allowed()
        # The scanner is untouched by this mutation: every literal-aware
        # refusal leg individually STILL refuses ...
        for label, query in DENY_TABLE_LITERAL_AWARE:
            with pytest.raises(DenylistedTableError, match="infra_assets"):
                _validate_select_only(query)
        # ... and fail-closed still holds:
        _assert_scan_fail_closed()
        # The indirect scan does not depend on the normalizer's case-fold for
        # these lowercase stems — still enforced:
        _assert_indirect_refusals()
        _assert_fixture_benign_control()

    # -- M6 ------------------------------------------------------------------
    def test_M6_legacy_literal_blind_pipeline_goes_red(self, monkeypatch) -> None:
        """PREDICTION: RED — with ``_scan_sql`` replaced by the LEGACY
        literal-blind pipeline (strip comments with the shared regexes
        FIRST, then literals), the F1 bypass returns:

        - the LITERAL-AWARE matrix legs RED (``SELECT '--' ...`` is allowed
          again because the ``--`` in the literal erases the rest of the
          line);
        - the FAIL-CLOSED legs RED (the legacy pipeline never reports an
          unterminated literal/comment);
        - the F4 leg RED (``; DROP`` after the literal is hidden again);
        - the classic matrix legs, the ALLOWED legs, the indirect checker
          and the benign fixture control STAY green (the legacy pipeline is
          only wrong about the ORDER of literal vs comment handling)."""
        from daemon.services.db_sql_utils import (
            _RE_MULTI_LINE_COMMENT,
            _RE_SINGLE_LINE_COMMENT,
            _RE_STRING_LITERAL,
        )

        def _legacy_scan(query: str) -> str:
            text = _RE_SINGLE_LINE_COMMENT.sub("", query)
            text = _RE_MULTI_LINE_COMMENT.sub("", text)
            text = _RE_STRING_LITERAL.sub("''", text)
            text = text.replace('"', " ").replace("[", " ").replace("]", " ")
            return re.sub(r"\s+", " ", text.lower())

        monkeypatch.setattr(dbt, "_scan_sql", _legacy_scan)
        with pytest.raises(AssertionError):
            _assert_scan_fail_closed()
        with pytest.raises(AssertionError):
            _assert_f4_shared_output()
        # The literal-aware refusal legs specifically:
        with pytest.raises(AssertionError):
            _assert_matrix_refusals()
        # The classic contract is unchanged by the mutation:
        _assert_matrix_allowed()
        _assert_indirect_refusals()
        _assert_fixture_benign_control()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(
        __import__("pytest").main([__file__, "-q"])  # type: ignore[attr-defined]
    )
