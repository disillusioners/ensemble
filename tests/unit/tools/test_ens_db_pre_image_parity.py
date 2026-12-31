"""Pre-image parity + tx-safety pins for ``ens_db_repair_execute`` (fix1).

Four groups, mirroring the fix1 commission (branch
``sonic/fix1-ens-db-returning``):

* **(i) parity** — the SAME DML statement driven through the tool as a
  dry-run AND as a commit must invoke the SAME pre-image helper
  (:func:`daemon.tools.ens_db_tools._capture_pre_image_sqlite_safe`) on
  BOTH paths (the commit path called it; the dry-run previously never
  did — why a preview passed while the commit died).
* **(ii) tx-usable** — a PG-abort-semantics stub session (a failed
  execute marks the tx ABORTED; every later statement would raise
  ``InFailedSqlTransaction`` until a rollback) shows the helper's
  failure path uses ``begin_nested()`` (SAVEPOINT), rolls back to it,
  returns ``None``, logs a WARNING, and leaves the outer tx usable.
* **(iii) parse** — a TRAILING ``RETURNING`` clause is NOT captured
  into the WHERE predicate: ``UPDATE t SET x=1 WHERE id=2 RETURNING *``
  builds the shadow SELECT ``SELECT * FROM t WHERE id=1 LIMIT 100`` —
  never ``... WHERE id=1 RETURNING * LIMIT 100`` (PG rejects
  ``RETURNING`` inside a plain SELECT). A ``RETURNING`` token inside a
  quoted literal is left alone.
* **(iv) preview** — the dry-run output carries an honest
  ``PRE-IMAGE:`` line (``N row(s) captured`` / ``unavailable`` + why);
  ``None`` (capture failed/unparsed) is never reported as ``0 rows``.
* **(v) LIMIT immunity (fix1-r2)** — the shadow SELECT's LIMIT must not
  be swallowable by the captured WHERE tail: a same-line ``--`` comment
  (or a ``/* ... */`` block, or an unterminated ``/*``) used to put the
  LIMIT inside a comment, leaving the shadow SELECT UNBOUNDED. The
  LIMIT is on its OWN line, the comment text is not interpolated, and
  the bound is proven where it lives — the DB returns the capped rows,
  not every matching row.
* **(vi) dollar-quote immunity (fix2/v0.33.6)** — a ``$tag$``/``$$``
  literal is a quoted literal END TO END: a ``--`` inside one is not a
  comment (the tail survives verbatim), a ``;`` inside one does not
  terminate the statement (the tail runs to the FINAL ``;`` — the same
  cure covers a ``;`` inside a ``'``-quoted literal, a deliberate
  disclosed consequence), an UNTERMINATED dollar literal truncates the
  tail at the literal's start (the analogue of the unterminated ``/*``
  pin — no dangling ``$tag$`` reaches the shadow SELECT), and the
  ``$$`` empty-tag form is recognised.

Engine: file-backed SQLite at ``tmp_path`` (WAL + busy_timeout),
mirroring ``test_ens_db_repair_idempotent.py`` — the pins are
engine-portable and run on SQLite BY DEFAULT. No live-DB contact:
``ENSEMBLE_TEST_PG_URL`` is never consulted here.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel

import daemon.tools.ens_db_tools as ens_db_tools
from daemon.repositories.ens_db.models import RepairLog
from daemon.tools.ens_db_tools import (
    _capture_pre_image_sqlite_safe,
    _dollar_quote_opener,
    _scan_where_tail_end,
    _strip_sql_comments,
    create_ens_db_tools,
)


# ── fixtures / helpers ───────────────────────────────────────────────────


def _sqlite_engine(tmp_path: Path) -> Engine:
    """File-backed SQLite engine (tmp_path + NullPool + WAL + busy_timeout)."""
    db_path = tmp_path / "ens_db_preimg_parity.db"
    eng = create_engine(
        f"sqlite:///{db_path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(eng, "connect")
    def _set_pragma(dbapi_conn, connection_record):  # noqa: ANN001
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    return eng


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    """Repair-capable SQLite engine: ``repair_log`` + fixture table
    ``preimg_t`` seeded with two rows."""
    eng = _sqlite_engine(tmp_path)
    # The commit-path audit write is fail-closed and needs repair_log.
    SQLModel.metadata.create_all(eng, tables=[RepairLog.__table__])
    with eng.begin() as conn:
        conn.execute(text(
            "CREATE TABLE preimg_t ("
            "id INTEGER PRIMARY KEY, n INTEGER, note TEXT)"
        ))
        conn.execute(text(
            "INSERT INTO preimg_t (id, n, note) VALUES (1, 10, 'keep')"
        ))
        conn.execute(text(
            "INSERT INTO preimg_t (id, n, note) VALUES (2, 20, 'drop-me')"
        ))
    try:
        yield eng
    finally:
        eng.dispose()


def _manager_with(engine: Engine) -> MagicMock:
    mgr = MagicMock()
    mgr.engine = engine
    return mgr


def _repair_tool(engine: Engine) -> Any:
    """Build the 4-tool surface exactly like the idempotent suite."""
    tools = create_ens_db_tools(_manager_with(engine), "inst-parity", agent_id="maintenancer")
    return next(t for t in tools if t.name == "ens_db_repair_execute")


def _extract_nonce(output: str) -> str | None:
    for line in output.splitlines():
        if line.startswith("CONFIRM NONCE:"):
            return line.split(":", 1)[1].strip().split()[0]
    return None


class _SqlRecordingSession(Session):
    """Session that records the SQL text of every execute (parse pins)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.executed_sql: list[str] = []

    def execute(self, statement: Any, *args: Any, **kwargs: Any):  # noqa: ANN002, ANN003
        self.executed_sql.append(str(statement))
        return super().execute(statement, *args, **kwargs)


# ── (ii) stubs — PG abort semantics ──────────────────────────────────────


class _UndefinedTable(Exception):
    """PG 42P01 stand-in (``relation "preimg_t" does not exist``)."""


class _InFailedSqlTransaction(Exception):
    """PG 25P02 stand-in (``current transaction is aborted``)."""


class _StubResult:
    """Minimal ``Result`` stand-in for :func:`_rows_to_dicts`."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def keys(self) -> list[str]:
        return list(self._rows[0].keys()) if self._rows else []

    def mappings(self) -> list[dict[str, Any]]:
        return self._rows


class _StubSavepoint:
    """``SessionTransaction`` stand-in: rollback = ROLLBACK TO SAVEPOINT."""

    def __init__(self, session: "_PgAbortStubSession") -> None:
        self._session = session
        self.released = False

    def commit(self) -> None:
        self.released = True

    def rollback(self) -> None:
        # ROLLBACK TO SAVEPOINT restores tx usability on PG.
        self._session.savepoint_rolled_back = True
        self._session.aborted = False


class _PgAbortStubSession:
    """PG-abort-semantics session stub.

    * The FIRST ``execute`` (``fail_next``) raises and marks the whole
      tx ABORTED — exactly PG's behavior after a failed statement:
      every later statement raises ``InFailedSqlTransaction`` until a
      rollback (savepoint or full) restores it.
    * ``begin_nested()`` returns a savepoint whose ``rollback()`` clears
      the aborted flag (ROLLBACK TO SAVEPOINT semantics).
    """

    def __init__(self) -> None:
        self.aborted = False
        self.fail_next = True
        self.begin_nested_calls = 0
        self.savepoint_rolled_back = False
        self.executed: list[str] = []
        self.shadow_rows: list[dict[str, Any]] = [{"id": 1, "n": 10}]

    def begin_nested(self) -> _StubSavepoint:
        self.begin_nested_calls += 1
        return _StubSavepoint(self)

    def execute(self, statement: Any) -> _StubResult:
        sql_text = str(statement)
        self.executed.append(sql_text)
        if self.aborted:
            raise _InFailedSqlTransaction(
                "InFailedSqlTransaction: current transaction is aborted, "
                "commands ignored until end of transaction block"
            )
        if self.fail_next:
            self.fail_next = False
            self.aborted = True  # PG marks the whole tx aborted on error
            raise _UndefinedTable(
                'UndefinedTable: relation "preimg_t" does not exist'
            )
        return _StubResult(self.shadow_rows)


class _NoSavepointSession:
    """Session whose ``begin_nested`` raises (driver without savepoints).

    Pins the fail-open-to-None leg: the capture is skipped with a
    WARNING and the shadow SELECT is never executed.
    """

    def __init__(self) -> None:
        self.executed: list[str] = []

    def begin_nested(self) -> Any:
        raise NotImplementedError("savepoints not supported by this driver")

    def execute(self, statement: Any) -> _StubResult:
        self.executed.append(str(statement))
        return _StubResult([{"id": 1}])


# ── (i) parity — same statement, helper on both paths ────────────────────


class TestParityHelperInvokedOnBothPaths:
    """The commit path and the dry-run path must BOTH exercise
    :func:`_capture_pre_image_sqlite_safe` for the same statement.

    Plantable mutation: remove the helper call from the dry-run DML
    branch (the pre-fix1 shape) ⇒ the dry-run leg of the parity pin REDs.
    """

    @pytest.mark.asyncio
    async def test_same_statement_invokes_helper_on_dry_run_and_commit(
        self, engine: Engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repair_tool = _repair_tool(engine)
        sql = "UPDATE preimg_t SET n = 42 WHERE id = 1 RETURNING id"

        calls: list[tuple[str, str]] = []
        phase = {"name": ""}
        real = ens_db_tools._capture_pre_image_sqlite_safe

        def _spy(session: Any, sql_arg: str, eng: Engine) -> Any:
            calls.append((phase["name"], sql_arg))
            return real(session, sql_arg, eng)

        monkeypatch.setattr(
            ens_db_tools, "_capture_pre_image_sqlite_safe", _spy
        )

        # Leg A — dry-run: the helper MUST be invoked on the same sql.
        phase["name"] = "dry-run"
        out_dry = await repair_tool.ainvoke({
            "sql": sql,
            "target_label": "preimg_t:returning",
            "dry_run": True,
        })
        assert calls == [("dry-run", sql)], calls
        assert "PRE-IMAGE:" in out_dry, out_dry
        assert "1 row(s) captured" in out_dry, out_dry

        nonce = _extract_nonce(out_dry)
        assert nonce is not None, out_dry

        # Leg B — commit: the SAME statement invokes the helper again.
        calls.clear()
        phase["name"] = "commit"
        out_commit = await repair_tool.ainvoke({
            "sql": sql,
            "target_label": "preimg_t:returning",
            "confirm": True,
            "nonce": nonce,
            "dry_run": False,
        })
        assert calls == [("commit", sql)], calls
        assert "REPAIR COMMITTED" in out_commit, out_commit

    @pytest.mark.asyncio
    async def test_ddl_paths_never_invoke_the_helper(
        self, engine: Engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Scope pin: the pre-image helper stays DML-only (the DDL
        dry-run branch and the DDL commit path must not touch it)."""
        repair_tool = _repair_tool(engine)

        calls: list[tuple[str, str]] = []

        def _spy(session: Any, sql_arg: str, eng: Engine) -> Any:  # pragma: no cover
            calls.append(("unexpected", sql_arg))
            pytest.fail("pre-image helper invoked on a DDL statement")

        monkeypatch.setattr(
            ens_db_tools, "_capture_pre_image_sqlite_safe", _spy
        )

        out = await repair_tool.ainvoke({
            "sql": "CREATE TABLE IF NOT EXISTS preimg_ddl_probe (id INTEGER PRIMARY KEY)",
            "target_label": "preimg_ddl_probe:create",
            "dry_run": True,
        })
        assert calls == [], calls
        assert "DRY-RUN DDL EXECUTED" in out, out


# ── (ii) tx-usable — savepoint guard ─────────────────────────────────────


class TestTxSafetySavepoint:
    """A failed shadow SELECT must NOT poison the caller's transaction.

    Plantable mutation: drop the ``begin_nested()`` guard (the pre-fix1
    bare-execute shape) ⇒ the savepoint pins RED (the stub stays aborted
    and the next execute raises ``InFailedSqlTransaction``).
    """

    def test_failed_shadow_select_uses_savepoint_and_leaves_tx_usable(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        stub = _PgAbortStubSession()
        # ``engine`` is unused by the helper body — None asserts it stays
        # that way (the capture must ride the session's tx, not a new one).
        with caplog.at_level(logging.WARNING, logger="daemon.tools.ens_db_tools"):
            result = _capture_pre_image_sqlite_safe(
                stub,
                "UPDATE preimg_t SET n = 42 WHERE id = 1 RETURNING id",
                None,  # type: ignore[arg-type]
            )

        # Best-effort contract: the capture failure returns None.
        assert result is None
        # The guard was used: exactly one savepoint, rolled back.
        assert stub.begin_nested_calls == 1
        assert stub.savepoint_rolled_back is True
        # The failure is surfaced in the log — no silent swallow.
        assert "pre-image shadow SELECT failed" in caplog.text, caplog.text
        # The OUTER tx is usable again: the real UPDATE (the commit
        # path's L1116 statement) does NOT raise InFailedSqlTransaction.
        result2 = stub.execute(text("UPDATE preimg_t SET n = 42 WHERE id = 1"))
        assert isinstance(result2, _StubResult)
        assert "UPDATE preimg_t" in stub.executed[-1]
        assert stub.aborted is False

    def test_pg_abort_semantics_control(self) -> None:
        """Control leg — WHY the savepoint guard matters: without a
        rollback, the stub's tx stays ABORTED and the next statement
        dies with the 25P02 class (the pre-fix1 failure shape on PG)."""
        stub = _PgAbortStubSession()
        stub.fail_next = True
        with pytest.raises(_UndefinedTable):
            stub.execute(text("SELECT * FROM preimg_t WHERE id = 1"))
        assert stub.aborted is True
        with pytest.raises(_InFailedSqlTransaction):
            stub.execute(text("UPDATE preimg_t SET n = 42 WHERE id = 1"))

    def test_begin_nested_unavailable_degrades_to_none_with_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        stub = _NoSavepointSession()
        with caplog.at_level(logging.WARNING, logger="daemon.tools.ens_db_tools"):
            result = _capture_pre_image_sqlite_safe(
                stub,
                "UPDATE preimg_t SET n = 42 WHERE id = 1",
                None,  # type: ignore[arg-type]
            )
        assert result is None
        # The shadow SELECT was never executed — the skip happened at
        # the savepoint step.
        assert stub.executed == []
        assert "begin_nested" in caplog.text, caplog.text


# ── (iii) parse — trailing RETURNING not in WHERE ────────────────────────


class TestParseTrailingReturning:
    """The shadow SELECT's WHERE must stop at a trailing RETURNING.

    Plantable mutation: revert to the pre-fix1 WHERE regex
    (``\\bWHERE\\b(.*?)(?:;|$)`` swallowing ``RETURNING *``) ⇒ every pin
    in this class REDs — the recorded shadow SELECT carries the
    ``RETURNING`` clause and (on a real session) fails.

    Table-name case note: the shadow SELECT's table comes from the
    PRE-EXISTING verb parse, which extracts it from ``sql.upper()``
    — so the pinned text carries ``PREIMG_T``. That case folding is
    pre-existing, correct on PG (unquoted identifiers fold to
    lowercase) and on SQLite (ASCII identifiers are case-insensitive
    — the capture itself executes and returns rows). Only the table
    name is uppercased: the WHERE tail is captured from the ORIGINAL
    statement text and keeps its case.
    """

    def test_update_returning_not_captured_into_where(self, engine: Engine) -> None:
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_t SET n = 5 WHERE id = 1 RETURNING id, n",
                engine,
            )
        # The capture SUCCEEDS (pre-fix1 it built an invalid SELECT and
        # returned None) with exactly the pre-image row.
        assert rows is not None, rows
        assert len(rows) == 1
        assert rows[0]["id"] == 1
        assert rows[0]["n"] == 10
        # The shadow SELECT text: WHERE stops at RETURNING, LIMIT kept
        # (table uppercased by the pre-existing verb parse — see the
        # class docstring).
        assert session.executed_sql == [
            "SELECT * FROM PREIMG_T WHERE id = 1\nLIMIT 100"
        ], session.executed_sql

    def test_delete_from_returning_with_semicolon(self, engine: Engine) -> None:
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "DELETE FROM preimg_t WHERE note = 'drop-me' RETURNING id;",
                engine,
            )
        assert rows is not None and len(rows) == 1
        assert rows[0]["note"] == "drop-me"
        assert session.executed_sql == [
            "SELECT * FROM PREIMG_T WHERE note = 'drop-me'\nLIMIT 100"
        ], session.executed_sql

    def test_no_where_with_returning_scans_table_only(self, engine: Engine) -> None:
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_t SET n = 7 RETURNING id",
                engine,
            )
        assert rows is not None and len(rows) == 2
        assert session.executed_sql == [
            "SELECT * FROM PREIMG_T\nLIMIT 100"
        ], session.executed_sql

    def test_returning_inside_quoted_literal_is_left_alone(self, engine: Engine) -> None:
        """A ``RETURNING`` token inside a string literal is NOT treated
        as the trailing clause (quote-parity heuristic)."""
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_t SET n = 9 WHERE note = 'returning soon' RETURNING id",
                engine,
            )
        assert rows is not None and rows == [], rows  # captured EMPTY match — not None
        assert session.executed_sql == [
            "SELECT * FROM PREIMG_T WHERE note = 'returning soon'\nLIMIT 100"
        ], session.executed_sql

    def test_plain_update_without_returning_unchanged(self, engine: Engine) -> None:
        """Baseline (pre-existing shape) must not regress: a plain
        UPDATE with a WHERE and no RETURNING captures as before."""
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_t SET n = 11 WHERE id = 2",
                engine,
            )
        assert rows is not None and len(rows) == 1
        assert rows[0]["id"] == 2
        assert session.executed_sql == [
            "SELECT * FROM PREIMG_T WHERE id = 2\nLIMIT 100"
        ], session.executed_sql


# ── (v) fix1-r2 — the LIMIT must be immune to the captured tail ──────────


class TestLimitImmunityToCommentTail:
    """The shadow SELECT's LIMIT must not be swallowable by the tail.

    The pre-fix1-r2 builder put ``... WHERE {w} LIMIT n`` on ONE line:
    a same-line ``--`` comment in the captured tail swallowed the LIMIT
    (``SELECT * FROM t WHERE id=2 -- trailing note LIMIT 100``), the
    shadow SELECT ran UNBOUNDED, and ``_rows_to_dicts`` materialised
    EVERY matching row before slicing it to 100.

    Plantable mutation: revert the builder to the single-line shape ⇒
    the structural pin REDs (the LIMIT is not on its own line) and the
    EFFECTIVENESS pin REDs (the DB returns every matching row — 150 —
    instead of the bounded 100).
    """

    #: Rows seeded in the wide table — strictly MORE than the preview cap,
    #: so an unbounded shadow SELECT is observable at the DB.
    WIDE_ROWS = 150

    @staticmethod
    def _seed_wide_table(engine: Engine, name: str = "preimg_big") -> None:
        """Seed a table with more rows than ``DRY_RUN_PREVIEW_ROWS``.

        Deliberately NOT part of the shared ``engine`` fixture — the other
        pins pin exact row counts on ``preimg_t``.
        """
        with engine.begin() as conn:
            conn.execute(text(
                f"CREATE TABLE {name} (id INTEGER PRIMARY KEY, n INTEGER)"
            ))
            for i in range(1, TestLimitImmunityToCommentTail.WIDE_ROWS + 1):
                conn.execute(text(f"INSERT INTO {name} (id, n) VALUES ({i}, {i})"))

    @staticmethod
    def _db_row_count(session: Any, shadow_sql: str) -> int:
        """Re-run the shadow SELECT and count what the DB actually returns.

        The helper's RETURN value cannot show unboundedness —
        ``_rows_to_dicts`` slices to ``DRY_RUN_PREVIEW_ROWS`` either way —
        so the bound is proven where it actually lives: in the statement
        the DB ran.
        """
        result = session.execute(text(shadow_sql))
        return len(result.fetchall())

    def test_same_line_line_comment_cannot_swallow_the_limit(
        self, engine: Engine
    ) -> None:
        self._seed_wide_table(engine)
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_big SET n = 5 WHERE id <= 150 -- trailing note",
                engine,
            )
            shadow = session.executed_sql[-1]
            # The comment text is NOT interpolated — it cannot smuggle
            # SQL into the shadow SELECT.
            assert "trailing note" not in shadow, shadow
            # The LIMIT is on its OWN line — not inside a comment.
            lines = shadow.splitlines()
            assert lines[-1].strip() == "LIMIT 100", shadow
            assert "--" not in lines[-1], shadow
            # The LIMIT is EFFECTIVE: the DB returned the bounded 100
            # rows, not all 150 matching rows.
            assert self._db_row_count(session, shadow) == 100, shadow
        assert rows is not None and len(rows) == 100

    def test_same_line_block_comment_cannot_swallow_the_limit(
        self, engine: Engine
    ) -> None:
        self._seed_wide_table(engine)
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_big SET n = 5 WHERE id <= 150 /* trailing note */",
                engine,
            )
            shadow = session.executed_sql[-1]
            assert "trailing note" not in shadow, shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
            assert self._db_row_count(session, shadow) == 100, shadow
        assert rows is not None and len(rows) == 100

    def test_unterminated_block_comment_truncates_tail_but_keeps_limit(
        self, engine: Engine
    ) -> None:
        """An unterminated ``/*`` truncates the tail at the comment start
        — a dangling opener would otherwise swallow the LIMIT line and
        make the shadow SELECT fail (or, unterminated, run unbounded)."""
        self._seed_wide_table(engine)
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_big SET n = 5 WHERE id <= 150 /* unterminated",
                engine,
            )
            shadow = session.executed_sql[-1]
            assert "/*" not in shadow, shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
            assert self._db_row_count(session, shadow) == 100, shadow
        assert rows is not None and len(rows) == 100

    def test_comment_text_cannot_smuggle_sql_into_the_shadow_select(
        self, engine: Engine
    ) -> None:
        """A comment tail never contributes SQL to the shadow SELECT."""
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_t SET n = 5 WHERE id = 1 -- DROP TABLE preimg_t",
                engine,
            )
            shadow = session.executed_sql[-1]
            assert "DROP" not in shadow.upper(), shadow
            assert "--" not in shadow.splitlines()[0], shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
        # The table is intact and the capture is the pre-image of id=1.
        assert rows is not None and len(rows) == 1
        assert rows[0]["id"] == 1
        with engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM preimg_t")).scalar() == 2


# ── (vi) fix2 — dollar-quoted literals are quoted literals end to end ────


class TestDollarQuoteLiteralImmunity:
    """A ``$tag$``/``$$`` literal is a quoted literal END TO END (fix2).

    Pre-fix2 holes, both in the pre-image builder of
    ``ens_db_repair_execute``:

    * HOLE A — ``_strip_sql_comments`` was quote-aware for ``'``/``"``
      only, so a ``--`` INSIDE a dollar literal was treated as a line
      comment: ``WHERE note = $note$ a -- b $note$ AND id=2`` captured
      the truncated tail ``note = $note$ a`` — an UNTERMINATED literal
      interpolated into the shadow SELECT, which failed, rolled back to
      the savepoint, and reported ``PRE-IMAGE: unavailable``.
    * HOLE B — the WHERE boundary came from the non-greedy
      ``(?:;|$)`` regex, so a ``;`` INSIDE a literal (dollar-quoted or
      ``'``-quoted) terminated the statement early and the predicate
      was truncated mid-literal.

    Both are cured by recognising the literal end to end: the opener
    (``$$`` or ``$tag$``, tag ``[A-Za-z_][A-Za-z0-9_]*``) and every
    byte through the matching closer are copied VERBATIM
    (:func:`daemon.tools.ens_db_tools._dollar_quote_opener` is the ONE
    shared scanner), and the boundary scan stops only at a ``;``
    OUTSIDE any literal
    (:func:`daemon.tools.ens_db_tools._scan_where_tail_end`).

    Engine note (honest): SQLite has NO dollar-quoted strings, so a
    shadow SELECT that carries a (surviving) dollar literal cannot
    execute here — the helper's outcome on SQLite is the fail-closed
    ``None`` (the savepoint-guarded shape), and the REGRESSION PIN is
    STRUCTURAL: the recorded shadow SQL must carry the tail verbatim,
    end to end. On PostgreSQL the same tail parses as ONE statement.
    The UNTERMINATED pin is effective on SQLite: the truncated tail is
    plain SQLite-parseable SQL, so the capture actually runs and the
    row bound is proven at the DB — and the ``;``-inside-a-single-quote
    leg runs too (SQLite parses it), capturing an EMPTY match rather
    than the pre-fix2 ``None``.

    Plantable mutation: drop the dollar branch in
    ``_strip_sql_comments`` (or revert the boundary scan to the
    ``(?:;|$)`` regex) ⇒ every pin in this class REDs.
    """

    def test_line_comment_inside_dollar_literal_is_not_a_comment(
        self, engine: Engine
    ) -> None:
        """HOLE A — a ``--`` inside a dollar literal is literal text:
        the tail survives verbatim, end to end."""
        sql = "UPDATE preimg_t SET n = 5 WHERE note = $note$ a -- b $note$ AND id = 2"
        # Direct pin — the stripper recognises the literal end to end
        # (pre-fix2 it truncated at the ``--``: ' note = $note$ a ').
        assert ens_db_tools._strip_sql_comments(
            " note = $note$ a -- b $note$ AND id=2"
        ) == " note = $note$ a -- b $note$ AND id=2"
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1]
            assert shadow == (
                "SELECT * FROM PREIMG_T WHERE note = $note$ a -- b $note$"
                " AND id = 2\nLIMIT 100"
            ), shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
        # Honest SQLite outcome — the dollar-literal shadow SELECT
        # cannot parse on SQLite (no dollar-quoted strings): fail-closed
        # None (savepoint-guarded; the structural pin above is the
        # regression pin).
        assert rows is None

    def test_semicolon_inside_dollar_literal_does_not_terminate_the_statement(
        self, engine: Engine
    ) -> None:
        """HOLE B — a ``;`` inside a dollar literal does NOT terminate
        the statement: the captured tail runs to the FINAL ``;``."""
        sql = "UPDATE preimg_t SET n = 5 WHERE note = $t$ a; b $t$ AND id = 2;"
        # Direct pin — the boundary scan ends the tail AT the final
        # ``;`` (pre-fix2 the non-greedy ``(?:;|$)`` regex stopped at
        # the first one, inside the literal).
        assert _scan_where_tail_end(sql, sql.index("WHERE") + 5) == sql.rfind(";")
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1]
            assert shadow == (
                "SELECT * FROM PREIMG_T WHERE note = $t$ a; b $t$"
                " AND id = 2\nLIMIT 100"
            ), shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
        # Honest SQLite outcome — see the class docstring: the
        # dollar-literal shadow SELECT cannot parse on SQLite.
        assert rows is None

    def test_semicolon_inside_single_quoted_literal_also_runs_to_the_final_one(
        self, engine: Engine
    ) -> None:
        """The disclosed consequence of the same scan — a ``;`` inside a
        ``'``-quoted literal no longer truncates the predicate
        mid-literal. DB-effective on SQLite: the capture runs and
        reports the EMPTY match (``[]``, not ``None``)."""
        sql = "UPDATE preimg_t SET n = 5 WHERE note = 'a; b' AND id = 2;"
        assert _scan_where_tail_end(sql, sql.index("WHERE") + 5) == sql.rfind(";")
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1]
            assert shadow == (
                "SELECT * FROM PREIMG_T WHERE note = 'a; b' AND id = 2\nLIMIT 100"
            ), shadow
        assert rows == [], rows  # captured EMPTY match — not None

    def test_unterminated_dollar_literal_truncates_tail_and_keeps_limit(
        self, engine: Engine
    ) -> None:
        """An UNTERMINATED dollar literal truncates the tail at the
        literal's START — the analogue of
        ``test_unterminated_block_comment_truncates_tail_but_keeps_limit``.
        No dangling ``$tag$`` reaches the shadow SELECT and the LIMIT
        stays on its own line (the capture is DB-effective here)."""
        TestLimitImmunityToCommentTail._seed_wide_table(engine)
        sql = (
            "UPDATE preimg_big SET n = 5 WHERE id <= 150 "
            "$note$ unterminated dollar literal never closes"
        )
        # Direct pin — truncation happens at the literal's START.
        assert ens_db_tools._strip_sql_comments(
            " id <= 150 $note$ unterminated"
        ) == " id <= 150 "
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1]
            assert "$" not in shadow, shadow
            assert shadow == (
                "SELECT * FROM PREIMG_BIG WHERE id <= 150\nLIMIT 100"
            ), shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
            # The LIMIT is EFFECTIVE — the DB returned the bounded 100
            # rows, not all 150 matching rows.
            assert TestLimitImmunityToCommentTail._db_row_count(
                session, shadow
            ) == 100, shadow
        assert rows is not None and len(rows) == 100

    def test_empty_tag_dollar_quote_form_is_recognised(
        self, engine: Engine
    ) -> None:
        """The ``$$`` (empty tag) form is recognised too — scanner
        contract pins plus the capture-level structural pin."""
        # Scanner contract: ``$$`` empty tag; ``$tag$`` tagged; a bare
        # ``$`` (the ``$1`` parameter placeholder) is NOT an opener.
        assert ens_db_tools._dollar_quote_opener("$$ x $$", 0) == ("", 2)
        assert ens_db_tools._dollar_quote_opener("$note$ x $note$", 0) == (
            "note",
            6,
        )
        assert ens_db_tools._dollar_quote_opener("$1$", 0) is None
        assert ens_db_tools._dollar_quote_opener("id = 2", 0) is None
        # Direct pin — a ``--`` inside a ``$$`` literal is literal text.
        assert ens_db_tools._strip_sql_comments(
            " note = $$ a -- b $$ AND id=2"
        ) == " note = $$ a -- b $$ AND id=2"
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(
                session,
                "UPDATE preimg_t SET n = 5 WHERE note = $$ a -- b $$ AND id = 2",
                engine,
            )
            shadow = session.executed_sql[-1]
            assert shadow == (
                "SELECT * FROM PREIMG_T WHERE note = $$ a -- b $$"
                " AND id = 2\nLIMIT 100"
            ), shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
        # Honest SQLite outcome — see the class docstring.
        assert rows is None


# ── (iv) preview — honest PRE-IMAGE line in dry-run output ───────────────


class TestPreviewCarriesPreImageLine:
    """The dry-run output must report the pre-image capture outcome.

    Plantable mutation: make the dry-run pass silently (no
    ``PRE-IMAGE:`` line) or conflate ``None`` with ``[]`` ⇒ RED.
    """

    @pytest.mark.asyncio
    async def test_dry_run_reports_captured_rows(self, engine: Engine) -> None:
        repair_tool = _repair_tool(engine)
        out = await repair_tool.ainvoke({
            "sql": "UPDATE preimg_t SET n = 42 WHERE id = 1 RETURNING id",
            "target_label": "preimg_t:returning",
            "dry_run": True,
        })
        assert "PRE-IMAGE: 1 row(s) captured" in out, out
        # None is not []: the captured line must not be the unavailable one.
        assert "PRE-IMAGE: unavailable" not in out, out
        # The DML preview itself still runs and the nonce is minted.
        assert "DRY-RUN DML EXECUTED" in out, out
        assert "CONFIRM NONCE:" in out, out

    @pytest.mark.asyncio
    async def test_dry_run_reports_unavailable_when_parse_finds_no_table(
        self, engine: Engine
    ) -> None:
        """INSERT has no UPDATE/DELETE-FROM table to parse → the helper
        returns None → the preview must SAY unavailable (not 0 rows),
        while the statement preview itself still runs."""
        repair_tool = _repair_tool(engine)
        out = await repair_tool.ainvoke({
            "sql": (
                "INSERT INTO preimg_t (id, n, note) VALUES (3, 30, 'c') "
                "ON CONFLICT (id) DO NOTHING"
            ),
            "target_label": "preimg_t:insert",
            "dry_run": True,
        })
        assert "PRE-IMAGE: unavailable" in out, out
        assert "PRE-IMAGE: 0 row(s) captured" not in out, out
        assert "DRY-RUN DML EXECUTED" in out, out
        assert "CONFIRM NONCE:" in out, out

    @pytest.mark.asyncio
    async def test_dry_run_survives_failed_shadow_select(
        self, engine: Engine
    ) -> None:
        """A shadow SELECT that fails at preview time (missing table)
        must not poison the dry-run tx: the PRE-IMAGE line reports
        unavailable and the DML preview leg still completes with its
        own honest failure line."""
        repair_tool = _repair_tool(engine)
        out = await repair_tool.ainvoke({
            "sql": "UPDATE preimg_missing_t SET n = 1 WHERE id = 1",
            "target_label": "preimg_missing_t:update",
            "dry_run": True,
        })
        assert "PRE-IMAGE: unavailable" in out, out
        assert "PRE-IMAGE: 0 row(s) captured" not in out, out
        assert "DRY-RUN DML FAILED" in out, out
        # The dry-run as a whole still completes (nonce minted).
        assert "CONFIRM NONCE:" in out, out
# -- (vii) fix3 -- the WHERE-boundary scan is COMMENT-AWARE ---------------


#: The ASCII characters a dollar-quote TAG may start with and continue
#: with -- the same charset the production opener recognises
#: (``[A-Za-z_][A-Za-z0-9_]*``), written out here so the test-side
#: helper below stays INDEPENDENT of the production scanner.
_TAG_START = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
_TAG_BODY = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
)


def _dollar_opener_at(sql: str, i: int) -> str | None:
    """The dollar-quote OPENER at ``i`` (``$$`` or ``$tag$``), or None.

    Test-side and deliberately INDEPENDENT of
    :func:`daemon.tools.ens_db_tools._dollar_quote_opener`: it is
    written from the SQL grammar, so a pin built on it is a genuine
    cross-check rather than a tautology.
    """
    if sql[i] != "$":
        return None
    if sql[i + 1: i + 2] == "$":
        return "$$"
    j = i + 1
    if j < len(sql) and sql[j] in _TAG_START:
        j += 1
        while j < len(sql) and sql[j] in _TAG_BODY:
            j += 1
        if sql[j: j + 1] == "$":
            return sql[i: j + 1]
    return None


def _top_level_semicolons(sql: str) -> list[int]:
    """The positions of the ``;`` characters OUTSIDE every quoted literal.

    Test-side and INDEPENDENT of the production region scanner: a
    ``'``/``"`` literal (a doubled quote is an escaped quote) and a
    ``$tag$``/``$$`` dollar-quoted literal are skipped end to end, so
    what is left is exactly the statement TERMINATORS.

    This is the PROPERTY the fix3 pins assert on the rendered preview:
    a preview with no top-level ``;`` cannot carry a second statement.
    """
    out: list[int] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch == "$":
            opener = _dollar_opener_at(sql, i)
            if opener is not None:
                i += len(opener)
                while i < n:
                    if sql.startswith(opener, i):
                        i += len(opener)
                        break
                    i += 1
                continue
            i += 1
            continue
        if ch == ";":
            out.append(i)
        i += 1
    return out


class TestCommentAwareWhereBoundary:
    """The WHERE-boundary scan is COMMENT-AWARE (fix3).

    The F1 defect the v0.33.6 code review raised, in
    :func:`daemon.tools.ens_db_tools._scan_where_tail_end`: the scan
    tracked only ``quote``/``dollar_tag`` -- it had NO comment state --
    while :func:`daemon.tools.ens_db_tools._strip_sql_comments` skipped
    comment text inline. The two scanners therefore decided "where does
    a literal end" DIFFERENTLY, and the shape

        UPDATE t SET a=1 WHERE id=2 -- don't
        ; INSERT INTO log SELECT 1

    opened a quote state at the ``'`` inside the ``--`` comment that
    never closed: the scan skipped the REAL ``;``, the captured tail
    spanned the statement boundary, and the RENDERED shadow SELECT
    carried TWO statements. psycopg3 runs a statement with no bind
    parameters through the SIMPLE query protocol, so on PostgreSQL the
    whole batch executes -- the smuggled statement mutates inside the
    repair's transaction, and the tool's own execution then runs it
    AGAIN.

    These pins assert the PROPERTY on the RENDERED PREVIEW STRING, not
    the mechanism: SQLite's ``cursor.execute`` refuses multiple
    statements, so an execution-based test cannot tell a safe
    fail-closed ``None`` from an unsafe multi-statement preview.

    Plantable mutation: make the boundary scan comment-blind again (or
    drop the single-statement gate) => the preview pins RED.
    """

    #: The comment/literal shapes the stripper and the boundary scan
    #: must AGREE on. Each entry is a WHERE-tail shape.
    CORPUS = (
        "id = 2 -- don't\n; SELECT 1",
        "id = 2 /* don't */ ; SELECT 1",
        "id = 2 -- c1\n/* c2 */ ; SELECT 1",
        "id = 2 /* c1 -- c2 */ ; SELECT 1",
        "note = 'a -- b' ; SELECT 1",
        "note = 'a /* b */ c' ; SELECT 1",
        "note = $t$ a -- b ; c $t$ ; SELECT 1",
        "note = $$ a /* b */ c $$ ; SELECT 1",
        "id = 2 /* unterminated",
        "note = $t$ unterminated",
        "id = 2 -- trailing",
        "id = 2",
    )

    def test_a_line_comment_cannot_smuggle_a_second_statement(
        self, engine: Engine
    ) -> None:
        """A ``'`` inside a ``--`` comment never opens a quote state:
        the rendered preview carries NO top-level ``;``."""
        sql = (
            "UPDATE preimg_t SET n = 5 WHERE id = 2 -- don't\n"
            "; INSERT INTO log SELECT 1"
        )
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1] if session.executed_sql else None
        assert shadow is not None, "the preview must be rendered"
        # THE PROPERTY: no ';' outside a quoted literal -- a second
        # statement can never ride into the shadow SELECT.
        assert _top_level_semicolons(shadow) == [], shadow
        # The LIMIT is still on its OWN line (LIMIT immunity intact).
        assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
        # Parity with the BASE: the pre-image of id=2 was captured.
        assert rows is not None, rows
        assert [r["id"] for r in rows] == [2], rows

    def test_a_trailing_terminator_after_a_comment_still_captures(
        self, engine: Engine
    ) -> None:
        """A trailing ``;`` AFTER a comment: the capture yields a
        single-statement preview (never a multi-statement one), and it
        does NOT fall back to the honest ``None`` where the base
        captured rows."""
        sql = "UPDATE preimg_t SET n = 5 WHERE id = 2 -- don't\n;"
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1] if session.executed_sql else None
        if shadow is not None:
            assert _top_level_semicolons(shadow) == [], shadow
            assert shadow.splitlines()[-1].strip() == "LIMIT 100", shadow
        # The BASE captured rows for this shape (its tail was ``id=2``),
        # so the fix must not degrade it to the honest ``None``.
        assert rows is not None, rows
        assert [r["id"] for r in rows] == [2], rows

    def test_the_control_without_the_comment_is_unchanged(
        self, engine: Engine
    ) -> None:
        """The SAME SQL WITHOUT the comment behaves exactly as the
        base: the rendered preview is the base shape and the rows are
        the base rows."""
        sql = "UPDATE preimg_t SET n = 5 WHERE id = 2\n; INSERT INTO log SELECT 1"
        with _SqlRecordingSession(engine) as session:
            rows = _capture_pre_image_sqlite_safe(session, sql, engine)
            shadow = session.executed_sql[-1] if session.executed_sql else None
        assert shadow is not None, "the preview must be rendered"
        assert _top_level_semicolons(shadow) == [], shadow
        assert shadow == "SELECT * FROM PREIMG_T WHERE id = 2\nLIMIT 100", shadow
        assert rows is not None, rows
        assert [r["id"] for r in rows] == [2], rows

    def test_the_stripper_and_the_boundary_scan_agree_on_the_corpus(self) -> None:
        """The stripper and the boundary scan classify the SAME string
        the SAME way: for every corpus shape, the tail the stripper
        produces carries NO top-level ``;``.

        This is the differential pin that keeps the two call sites from
        drifting -- they now share ONE region scanner, and this pin
        proves the shared classification is the one the preview is
        built from.
        """
        for shape in self.CORPUS:
            sql = "UPDATE preimg_t SET n = 5 WHERE " + shape
            start = sql.index("WHERE") + len("WHERE")
            end = _scan_where_tail_end(sql, start)
            tail = _strip_sql_comments(sql[start:end])
            assert _top_level_semicolons(tail) == [], (shape, tail)
