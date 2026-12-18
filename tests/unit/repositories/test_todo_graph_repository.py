"""Unit tests for ``daemon.repositories.todo_graph`` (todo-store-core module).

In-memory SQLite (``StaticPool``) engine — the same pattern as the
house repository tests. Covers:

  1. **Load** — absent row → ``(None, 0)``.
  2. **CAS save** — first write (expected 0 → 1), guarded update
     (expected v → v+1), stale expected → ``TodoGraphConflictError``
     with the stored graph UNCHANGED (no lost update).
  3. **CAS delete** — version-matched delete, idempotent absent
     delete, stale-version delete → conflict with the row intact.
  4. **JSON roundtrip** — all seven frozen keys, including subtasks,
     survive the JSONBType column verbatim.
  5. **.sql DDL parity** — the audit migration under
     ``daemon/migrations/versions/`` declares exactly the SQLModel
     table's column set/constraints, carries the ``-- DOWN`` drop, and
     touches NO other table (additive-only posture).

No PG, no network: pure SQLite + filesystem assertions.
"""

from __future__ import annotations

import pathlib

import pytest
from sqlalchemy import JSON
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from daemon.repositories.infra.types import JSONBType
from daemon.repositories.todo_graph.models import InstanceTodoGraph
from daemon.repositories.todo_graph.repository import (
    TodoGraphConflictError,
    TodoGraphRepository,
)

SQL_PATH = (
    "daemon/migrations/versions/20261218_120000_create_instance_todo_graphs.sql"
)


@pytest.fixture()
def engine():
    """A fresh in-memory SQLite engine with the todo-graph table built."""
    eng = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    # Importing the model (module import above) registers it in
    # SQLModel.metadata so create_all builds the table.
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def repo(engine):
    return TodoGraphRepository(engine)


def _seven_key_nodes() -> list[dict]:
    """A frozen-schema node list exercising ALL seven keys + subtasks."""
    return [
        {
            "id": "n-a1b2c3d4",
            "index": 0,
            "text": "Explore the source",
            "status": "done",
            "comment": "read todo_manager.py first",
            "next_ids": ["n-e5f6a7b8"],
            "subtasks": [
                {"id": "s-11111111", "text": "read models", "status": "done"},
                {"id": "s-22222222", "text": "read repository", "status": "pending"},
            ],
        },
        {
            "id": "n-e5f6a7b8",
            "index": 1,
            "text": "Land the store",
            "status": "in_progress",
            "comment": "",
            "next_ids": [],
            "subtasks": [],
        },
    ]


# =============================================================================
# Load
# =============================================================================


class TestTodoGraphRepositoryLoad:
    def test_load_absent_returns_none_zero(self, repo):
        """An unknown instance loads as ``(None, 0)`` — no row."""
        assert repo.load("inst-absent") == (None, 0)

    def test_load_returns_the_stored_graph_and_version(self, repo):
        """A committed row loads as ``(graph, version)``."""
        nodes = _seven_key_nodes()
        assert repo.save("inst-1", nodes, 0) == 1
        loaded, version = repo.load("inst-1")
        assert loaded == nodes
        assert version == 1

    def test_load_returns_a_private_copy(self, repo):
        """The loaded list must not alias session-owned state: mutating
        the caller's copy must not corrupt the stored graph."""
        repo.save("inst-1", _seven_key_nodes(), 0)
        loaded, _ = repo.load("inst-1")
        loaded[0]["text"] = "MUTATED"
        loaded[0]["subtasks"].clear()
        again, _ = repo.load("inst-1")
        assert again[0]["text"] == "Explore the source"
        assert len(again[0]["subtasks"]) == 2


# =============================================================================
# CAS save
# =============================================================================


class TestTodoGraphRepositorySave:
    def test_first_write_expected_zero_lands_version_one(self, repo):
        """``expected_version=0`` INSERTs the row with version=1."""
        out = repo.save("inst-1", [{"id": "n-1", "text": "A", "status": "pending"}], 0)
        assert out == 1
        loaded, version = repo.load("inst-1")
        assert version == 1
        assert loaded[0]["id"] == "n-1"

    def test_second_write_expected_version_zero_conflicts(self, repo):
        """A second ``expected_version=0`` save is a conflict (row exists),
        never a silent overwrite."""
        repo.save("inst-1", [{"id": "n-1", "text": "A", "status": "pending"}], 0)
        with pytest.raises(TodoGraphConflictError):
            repo.save("inst-1", [{"id": "n-2", "text": "B", "status": "pending"}], 0)
        loaded, version = repo.load("inst-1")
        assert version == 1
        assert loaded[0]["id"] == "n-1"

    def test_guarded_update_bumps_version(self, repo):
        """``expected_version=v`` CAS-updates to ``v+1``."""
        repo.save("inst-1", [{"id": "n-1", "text": "A", "status": "pending"}], 0)
        out = repo.save(
            "inst-1",
            [
                {"id": "n-1", "text": "A", "status": "done"},
                {"id": "n-2", "text": "B", "status": "pending"},
            ],
            1,
        )
        assert out == 2
        loaded, version = repo.load("inst-1")
        assert version == 2
        assert [n["status"] for n in loaded] == ["done", "pending"]

    def test_stale_expected_version_conflicts_and_stored_graph_unchanged(self, repo):
        """No lost update: a stale CAS raises and the committed graph is
        exactly what the winning writer committed."""
        graph_a = [{"id": "n-1", "text": "A", "status": "pending"}]
        graph_b = [{"id": "n-1", "text": "A", "status": "done"}]
        assert repo.save("inst-1", graph_a, 0) == 1
        assert repo.save("inst-1", graph_b, 1) == 2
        # A writer that still believes version==1 (stale) must lose:
        with pytest.raises(TodoGraphConflictError):
            repo.save("inst-1", [{"id": "n-9", "text": "C", "status": "pending"}], 1)
        loaded, version = repo.load("inst-1")
        assert version == 2
        assert loaded == graph_b


# =============================================================================
# CAS delete
# =============================================================================


class TestTodoGraphRepositoryDelete:
    def test_version_matched_delete_removes_the_row(self, repo):
        repo.save("inst-1", _seven_key_nodes(), 0)
        repo.delete("inst-1", 1)
        assert repo.load("inst-1") == (None, 0)

    def test_delete_absent_row_is_idempotent(self, repo):
        """Deleting a row that does not exist is done, not an error."""
        repo.delete("inst-never-existed", 0)
        assert repo.load("inst-never-existed") == (None, 0)

    def test_stale_version_delete_conflicts_and_row_survives(self, repo):
        repo.save("inst-1", _seven_key_nodes(), 0)
        repo.save("inst-1", _seven_key_nodes(), 1)  # now at version 2
        with pytest.raises(TodoGraphConflictError):
            repo.delete("inst-1", 1)
        loaded, version = repo.load("inst-1")
        assert version == 2
        assert loaded  # the row survived the losing delete


# =============================================================================
# JSON roundtrip (frozen seven-key schema)
# =============================================================================


class TestTodoGraphJsonRoundtrip:
    def test_all_seven_keys_roundtrip_including_subtasks(self, repo):
        """Every frozen key — id, index, text, status, comment,
        next_ids, subtasks — survives the JSONBType column verbatim."""
        nodes = _seven_key_nodes()
        repo.save("inst-1", nodes, 0)
        loaded, _ = repo.load("inst-1")
        assert loaded == nodes
        first = loaded[0]
        assert set(first) == {
            "id",
            "index",
            "text",
            "status",
            "comment",
            "next_ids",
            "subtasks",
        }
        assert first["next_ids"] == ["n-e5f6a7b8"]
        assert first["subtasks"] == [
            {"id": "s-11111111", "text": "read models", "status": "done"},
            {"id": "s-22222222", "text": "read repository", "status": "pending"},
        ]

    def test_empty_graph_list_roundtrips(self, repo):
        """An empty node list is a valid committed state (not absent)."""
        repo.save("inst-1", [], 0)
        loaded, version = repo.load("inst-1")
        assert loaded == []
        assert version == 1


# =============================================================================
# .sql audit DDL parity (two-artifact rule)
# ==============================================================================


def _sql_type_token(model_type: object) -> str:
    """The .sql token for a SQLModel column type (SQLite canonical DDL)."""
    impl = getattr(model_type, "impl", None)
    if isinstance(model_type, JSONBType) or (impl is not None and isinstance(impl, JSON)):
        return "JSON"
    name = model_type.__class__.__name__
    mapping = {"String": "TEXT", "Integer": "INTEGER"}
    if name not in mapping:
        raise AssertionError(f"unexpected model column type: {name}")
    return mapping[name]


def _sql_up_body(sql_text: str) -> str:
    """The UP section of the migration file."""
    return sql_text.split("-- UP", 1)[1].split("-- DOWN", 1)[0]


def _parse_sql_columns(sql_text: str) -> dict[str, str]:
    """``column name -> raw declaration line`` from the CREATE TABLE body."""
    body = _sql_up_body(sql_text)
    start = body.index("(", body.index("CREATE TABLE"))
    depth = 0
    end = -1
    for i in range(start, len(body)):
        if body[i] == "(":
            depth += 1
        elif body[i] == ")":
            depth -= 1
            if depth == 0:
                end = i
                break
    cols: dict[str, str] = {}
    for raw_line in body[start + 1 : end].splitlines():
        line = raw_line.strip().rstrip(",")
        if not line or line.startswith("--"):
            continue
        name = line.split()[0]
        cols[name] = line
    return cols


class TestSqlAuditDdlParity:
    def test_exactly_one_create_table_for_the_table(self):
        sql_text = pathlib.Path(SQL_PATH).read_text(encoding="utf-8")
        occurrences = sql_text.count(
            "CREATE TABLE IF NOT EXISTS instance_todo_graphs"
        )
        assert occurrences == 1, (
            f"expected exactly ONE CREATE TABLE IF NOT EXISTS for "
            f"instance_todo_graphs, found {occurrences}"
        )

    def test_sql_column_set_matches_the_sqlmodel_table(self):
        sql_text = pathlib.Path(SQL_PATH).read_text(encoding="utf-8")
        sql_cols = _parse_sql_columns(sql_text)
        model_cols = {c.name: c for c in InstanceTodoGraph.__table__.columns}
        assert set(sql_cols) == set(model_cols), (
            f"column drift: sql-only={set(sql_cols) - set(model_cols)} "
            f"model-only={set(model_cols) - set(sql_cols)}"
        )
        for name, col in model_cols.items():
            line = sql_cols[name]
            expected_token = _sql_type_token(col.type)
            assert f" {expected_token} " in f" {line} ", (
                f".sql type drift for {name!r}: want {expected_token} in {line!r}"
            )

    def test_sql_primary_key_and_not_null_constraints_match_the_model(self):
        sql_text = pathlib.Path(SQL_PATH).read_text(encoding="utf-8")
        sql_cols = _parse_sql_columns(sql_text)
        for col in InstanceTodoGraph.__table__.columns:
            line = sql_cols[col.name].upper()
            if col.primary_key:
                assert "PRIMARY KEY" in line, (
                    f".sql missing PRIMARY KEY on {col.name!r}: {sql_cols[col.name]!r}"
                )
            elif not col.nullable:
                assert "NOT NULL" in line, (
                    f".sql missing NOT NULL on {col.name!r}: {sql_cols[col.name]!r}"
                )

    def test_sql_carries_a_down_drop_and_no_other_table_touches(self):
        """The additive-only posture: a ``-- DOWN`` block with the one
        drop, no ALTER anywhere, and no DROP of any other table."""
        sql_text = pathlib.Path(SQL_PATH).read_text(encoding="utf-8")
        assert "-- DOWN" in sql_text
        assert "DROP TABLE IF EXISTS instance_todo_graphs" in sql_text
        assert "ALTER TABLE" not in sql_text, "additive-only: no ALTER statements"
        drop_lines = [
            line.strip()
            for line in sql_text.splitlines()
            if "DROP TABLE" in line.upper()
        ]
        assert drop_lines, "expected at least one DROP TABLE (the DOWN block)"
        for line in drop_lines:
            assert "instance_todo_graphs" in line, (
                f"additive-only: a DROP touching another table: {line!r}"
            )
