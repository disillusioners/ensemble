"""Real-PostgreSQL integration proof for the durable todo store
(todo-store-core module).

PG MATERIALIZATION: a scratch/dev-PG boot materializes the
``instance_todo_graphs`` table. The operative fresh-PG artifact is the
pre-create_all model registration in ``daemon/manager.py`` — proven
here at the same seam the manager uses (``SQLModel.metadata.create_all``
over a registered model set), on the allowlist-fenced scratch database
(the shared ``pg_engine`` fixture: drop_all + create_all at session
setup, drop_all at teardown — throwaway by construction).

Legs:

* **materialization** — ``instance_todo_graphs`` exists in the created
  schema with the exact 4-column set.
* **two-artifact rule** — the SQLite-side ``.sql`` CREATE TABLE text
  and the ``create_all``-built PG table agree column-for-column
  (house rule: the .sql files are the SQLite canonical DDL, the
  models are the PG source-of-truth; drift between them is a defect).
* **NO-FK posture** — the table carries NO foreign key
  (rollback-inert adjudication, materialized).
* **model-registration seam** — the manager's late import is present
  BEFORE ``create_all`` in ``daemon/manager.py``, and the model is in
  ``SQLModel.metadata`` (the registry the manager's pre-create_all
  block feeds).
* **functional CAS roundtrip** — the materialized table is USABLE:
  the real repository's first-write/second-write/CAS-loss sequence
  round-trips the frozen seven-key graph through the PG JSONB column.

Run (serial; xdist skip-all enforced by the shared conftest):
``pytest tests/postgres/test_todo_graph_tables_pg.py --override-ini="addopts=" -m postgres``
"""

from __future__ import annotations

import pathlib
import re

import pytest
from sqlalchemy import text
from sqlmodel import SQLModel

# Module-level import so the lane's model is registered in
# SQLModel.metadata BEFORE the session-scoped pg_engine fixture runs
# create_all (collection-time imports precede session fixtures).
import daemon.repositories.todo_graph.models  # noqa: F401

from daemon.repositories.todo_graph.models import InstanceTodoGraph
from daemon.repositories.todo_graph.repository import (
    TodoGraphConflictError,
    TodoGraphRepository,
)

TODO_TABLE = "instance_todo_graphs"

#: The exact column set (frozen 7-key graph payload + CAS counter +
#: timestamp + owning instance row id).
TODO_EXPECTED_COLUMNS = {
    "instance_id",
    "graph",
    "version",
    "updated_at",
}

#: information_schema data_type per column on PG (JSONBType → jsonb).
TODO_EXPECTED_PG_TYPES = {
    "instance_id": "text",
    "graph": "jsonb",
    "version": "integer",
    "updated_at": "text",
}

#: The lane's .sql file (the SQLite-side canonical DDL).
TODO_SQL_FILE = (
    "daemon/migrations/versions/20261218_120000_create_instance_todo_graphs.sql"
)

#: The manager registration seam: this import line MUST appear in
#: daemon/manager.py BEFORE the create_all call (the B7/POK AC9 idea:
#: the pre-create_all model registration is the operative fresh-PG
#: artifact).
TODO_SEAM_IMPORT = (
    "from .repositories.todo_graph.models import InstanceTodoGraph"
)


def _pg_columns(engine, table: str) -> dict[str, str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = :t ORDER BY ordinal_position"
            ),
            {"t": table},
        ).fetchall()
    return {name: dtype for name, dtype in rows}


def _pg_foreign_keys(engine, table: str) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT constraint_name FROM information_schema.table_constraints "
                "WHERE table_name = :t AND constraint_type = 'FOREIGN KEY'"
            ),
            {"t": table},
        ).fetchall()
    return [r[0] for r in rows]


def _sql_create_columns(path: str) -> dict[str, str]:
    """``column -> type token`` from the .sql CREATE TABLE body (UP section).

    Parses ONLY the first CREATE TABLE's balanced parenthesized body.
    """
    text_src = pathlib.Path(path).read_text(encoding="utf-8")
    up = text_src.split("-- UP", 1)[1].split("-- DOWN", 1)[0]
    start = up.index("(", up.index("CREATE TABLE"))
    depth = 0
    end = -1
    for i in range(start, len(up)):
        if up[i] == "(":
            depth += 1
        elif up[i] == ")":
            depth -= 1
            if depth == 0:
                end = i
                break
    body = up[start + 1 : end]
    cols: dict[str, str] = {}
    for raw_line in body.splitlines():
        line = raw_line.strip().rstrip(",")
        if not line or line.startswith("--"):
            continue
        if line.upper().startswith(
            ("PRIMARY KEY", "UNIQUE ", "CHECK ", "FOREIGN ", "CONSTRAINT ")
        ):
            continue
        parts = line.split()
        cols[parts[0]] = parts[1].upper()
    return cols


class TestTodoGraphPgMaterialization:
    def test_table_materializes_with_the_exact_column_set(self, pg_engine) -> None:
        """The scratch-PG boot (create_all) lands the table with the
        exact 4-column set."""
        cols = _pg_columns(pg_engine, TODO_TABLE)
        assert set(cols) == TODO_EXPECTED_COLUMNS, (
            f"column drift: missing={TODO_EXPECTED_COLUMNS - set(cols)} "
            f"extra={set(cols) - TODO_EXPECTED_COLUMNS}"
        )

    def test_pg_column_types_match_the_frozen_shape(self, pg_engine) -> None:
        """JSONBType resolves to jsonb on PG; the identity columns to
        their integer/text family.

        Parity is LOGICAL per the frozen design (TEXT<->String): the
        model's ``Column(String, ...)`` resolves to SQLAlchemy's PG
        ``VARCHAR`` (``character varying``), while the .sql audit
        artifact is the SQLite canonical DDL and says ``TEXT``. Both
        are the same logical column; ``jsonb`` (vs json) and
        ``integer`` (vs bigint) are pinned exactly."""
        cols = _pg_columns(pg_engine, TODO_TABLE)
        string_family = {"text", "character varying"}
        for name, expected_type in TODO_EXPECTED_PG_TYPES.items():
            if expected_type == "text":
                assert cols[name] in string_family, (
                    f"{name}: want a text-family type, got {cols[name]}"
                )
            else:
                assert cols[name] == expected_type, (
                    f"{name}: want {expected_type}, got {cols[name]}"
                )

    def test_sql_and_pg_agree_column_for_column(self, pg_engine) -> None:
        """Two-artifact rule: the .sql canonical DDL and the PG
        create_all agree on the column set AND the logical type mapping
        (drift = defect). Type parity is LOGICAL per the frozen design
        (TEXT<->String): the .sql is the SQLite canonical DDL (TEXT)
        while the PG model resolves ``String`` to ``character
        varying``; ``JSON`` must land as ``jsonb`` and ``INTEGER`` as
        ``integer`` exactly."""
        sql_cols = _sql_create_columns(TODO_SQL_FILE)
        pg_cols = _pg_columns(pg_engine, TODO_TABLE)
        assert set(sql_cols) == set(pg_cols), (
            f"column drift: sql-only={set(sql_cols) - set(pg_cols)} "
            f"pg-only={set(pg_cols) - set(sql_cols)}"
        )
        string_family = {"text", "character varying"}
        sql_to_pg_exact = {"JSON": "jsonb", "INTEGER": "integer"}
        for name, sql_type in sql_cols.items():
            if sql_type == "TEXT":
                assert pg_cols[name] in string_family, (
                    f"type drift on {name}: .sql={sql_type} pg={pg_cols[name]}"
                )
            else:
                assert sql_to_pg_exact[sql_type] == pg_cols[name], (
                    f"type drift on {name}: .sql={sql_type} pg={pg_cols[name]}"
                )

    def test_no_foreign_keys(self, pg_engine) -> None:
        """The rollback-inert posture, materialized: zero FKs (the
        instance_id is a plain text row id, never a reference)."""
        assert _pg_foreign_keys(pg_engine, TODO_TABLE) == []

    def test_model_registration_seam_present_before_create_all(self) -> None:
        """The manager's late import exists in daemon/manager.py and is
        positioned BEFORE the ``SQLModel.metadata.create_all`` call —
        the operative fresh-PG artifact.

        NOTE: this leg reads the manager SOURCE as a file (via the
        light ``daemon`` package handle) and never IMPORTS
        ``daemon.manager`` — importing it would register ~100 extra
        models into ``SQLModel.metadata`` AFTER the session-scoped
        ``create_all`` ran, and the autouse per-test truncate fixture
        would then fail on those un-materialized tables (the
        UndefinedTable failure mode the postgres conftest documents)."""
        import daemon

        manager_path = pathlib.Path(daemon.__file__).parent / "manager.py"
        source = manager_path.read_text(encoding="utf-8")
        assert TODO_SEAM_IMPORT in source, (
            "daemon/manager.py carries no todo-graph registration import — "
            "a fresh PG boot would NOT materialize instance_todo_graphs"
        )
        import_pos = source.index(TODO_SEAM_IMPORT)
        create_all_pos = source.index("SQLModel.metadata.create_all(self._engine)")
        assert import_pos < create_all_pos, (
            "the todo-graph registration import must precede create_all"
        )
        assert "instance_todo_graphs" in SQLModel.metadata.tables

    def test_functional_cas_roundtrip_on_pg(self, pg_engine) -> None:
        """The materialized table is USABLE: the real repository's
        first-write / guarded-update / CAS-loss sequence round-trips
        the frozen seven-key graph through the PG JSONB column."""
        repo = TodoGraphRepository(pg_engine)
        inst = "pg-todo-roundtrip-probe"
        # Teardown of this leg's rows (the autouse truncate also runs).
        nodes_v1 = [
            {
                "id": "n-11111111",
                "index": 0,
                "text": "seed",
                "status": "pending",
                "comment": "",
                "next_ids": ["n-22222222"],
                "subtasks": [
                    {"id": "s-33333333", "text": "check", "status": "pending"},
                ],
            },
            {
                "id": "n-22222222",
                "index": 1,
                "text": "done later",
                "status": "pending",
                "comment": "",
                "next_ids": [],
                "subtasks": [],
            },
        ]
        try:
            assert repo.save(inst, nodes_v1, 0) == 1
            loaded, version = repo.load(inst)
            assert version == 1
            assert loaded == nodes_v1
            # Guarded update bumps the version.
            nodes_v2 = [dict(nodes_v1[0], status="done"), nodes_v1[1]]
            assert repo.save(inst, nodes_v2, 1) == 2
            loaded, version = repo.load(inst)
            assert version == 2
            assert loaded[0]["status"] == "done"
            # A stale CAS loses and leaves the committed graph intact.
            with pytest.raises(TodoGraphConflictError):
                repo.save(inst, [dict(nodes_v1[0], status="pending")], 1)
            loaded, version = repo.load(inst)
            assert version == 2
            assert loaded == nodes_v2
            # CAS delete clears the row; a second delete is idempotent.
            repo.delete(inst, 2)
            assert repo.load(inst) == (None, 0)
            repo.delete(inst, 2)
        finally:
            with pg_engine.begin() as conn:
                conn.execute(
                    text("DELETE FROM instance_todo_graphs WHERE instance_id = :i"),
                    {"i": inst},
                )
