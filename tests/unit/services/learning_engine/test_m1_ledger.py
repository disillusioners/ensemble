"""G3.1 — the M1 token ledger exists under the house migration rule.

The M1 table (learning-engine Phase 3, T3.1) is ONE new table for the
cost spine. G3.1 asks for three things and this module proves all
three:

1. the ``.sql`` file exists in ``daemon/migrations/versions/`` and
   declares the PINNED schema contract (the column names the rollup
   lane is written against);
2. a FRESH database has the table — proven through the MODEL METADATA
   (``SQLModel.metadata.create_all`` is the PG source-of-truth; the
   model is registered before ``create_all`` in ``daemon/manager.py``);
3. an EXISTING database gains it via the PostgreSQL mirror in
   ``daemon/manager.py::_ensure_postgres_columns`` — asserted
   STATICALLY (there is no PG in this test suite; the mirror is
   idempotent text, ``IF NOT EXISTS``, executed once per boot).

HERMETIC SUBSTRATE — DISCLOSED: this module opens THREE kinds of
SQLite connections, all in-process and all throwaway:

* ``create_engine("sqlite://")`` — an IN-MEMORY SQLite used by the
  migration-runner leg (the real ``MigrationRunner`` against a
  ``tmp_path`` migrations directory holding ONLY this migration);
* ``create_engine("sqlite://", connect_args={"check_same_thread":
  False}, poolclass=StaticPool)`` — an IN-MEMORY SQLite used by the
  repository legs (the drainer writes from another thread);
* ``_ExplodingEngine`` — a fake engine whose ``connect()`` raises; it
  is never connected to (it proves the empty-batch path touches no
  database).

No live database, no daemon, no network.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, select

from daemon.migrations.runner import MigrationRunner
from daemon.repositories.llm_token_ledger.models import (
    M1,
    M1_INDEX_NAME,
    M1_TABLE_NAME,
)
from daemon.repositories.llm_token_ledger.repository import M1Repository
from daemon.services.learning_engine.m1_schema import (
    M1_COLUMNS,
    M1_ROW_COLUMNS,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
MIGRATION_PATH = (
    REPO_ROOT
    / "daemon"
    / "migrations"
    / "versions"
    / "20261203_224715_create_llm_token_ledger.sql"
)
MIGRATION_VERSION = "20261203_224715"
MANAGER_PY = REPO_ROOT / "daemon" / "manager.py"

#: The PINNED schema contract (T3.1) — column → (type, nullable).
PINNED_COLUMNS: dict[str, tuple[str, bool]] = {
    "id": ("int", False),
    "instance_id": ("str", True),
    "site": ("str", False),
    "call_ordinal": ("int", False),
    "model": ("str", True),
    "input_tokens": ("int", True),
    "output_tokens": ("int", True),
    "total_tokens": ("int", True),
    "attempt": ("int", False),
    "usage_missing": ("bool", False),
    "created_at": ("datetime", False),
}


class _ExplodingEngine:
    """A fake engine whose ``connect()`` raises (the DB is never touched)."""

    def connect(self, *args, **kwargs):  # noqa: ANN002, ANN003, D102
        raise AssertionError("the empty-batch path must not touch the database")


def _mem_engine():
    """An in-memory SQLite engine usable from the drainer's thread."""
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def _row(site: str = "dispatch", ordinal: int = 1) -> dict:
    """One M1 row dict (the shape the drainer queues)."""
    from datetime import datetime, timezone

    return {
        "instance_id": "inst-1",
        "site": site,
        "call_ordinal": ordinal,
        "model": "test-model",
        "input_tokens": 10,
        "output_tokens": 5,
        "total_tokens": 15,
        "attempt": 1,
        "usage_missing": False,
        "created_at": datetime.now(timezone.utc),
    }


# ── the model ─────────────────────────────────────────────────────────


def test_model_table_name_is_pinned():
    """MUTATION (rename the table): the equality fails ⇒ red."""
    assert M1_TABLE_NAME == "llm_token_ledger"
    assert M1.__tablename__ == "llm_token_ledger"


def test_model_columns_match_the_pinned_contract_exactly():
    """MUTATION (add/rename a column): the set differs ⇒ red."""
    assert tuple(c.name for c in M1.__table__.columns) == tuple(PINNED_COLUMNS)


def test_model_nullability_matches_the_pinned_contract():
    """MUTATION (make ``instance_id`` NOT NULL): the map differs ⇒ red."""
    actual = {c.name: c.nullable for c in M1.__table__.columns}
    expected = {name: nullable for name, (_, nullable) in PINNED_COLUMNS.items()}
    assert actual == expected


def test_model_token_columns_are_nullable_and_site_is_not():
    """MUTATION (make ``site`` nullable): the assertion fails ⇒ red."""
    nullable = {c.name: c.nullable for c in M1.__table__.columns}
    for column in ("input_tokens", "output_tokens", "total_tokens", "instance_id"):
        assert nullable[column] is True, column
    for column in ("site", "call_ordinal", "attempt", "usage_missing", "created_at"):
        assert nullable[column] is False, column


def test_model_declares_the_instance_id_index():
    """MUTATION (drop the index): the name set differs ⇒ red."""
    assert {idx.name for idx in M1.__table__.indexes} == {M1_INDEX_NAME}
    assert M1_INDEX_NAME == "idx_llm_token_ledger_instance_id"


def test_schema_vocabulary_columns_match_the_model_columns():
    """MUTATION (add a column to the model): the sets differ ⇒ red."""
    assert M1_COLUMNS == tuple(PINNED_COLUMNS)
    assert M1_ROW_COLUMNS == tuple(
        name for name in PINNED_COLUMNS if name != "id"
    )


# ── the repository ────────────────────────────────────────────────────


def test_insert_batch_writes_every_row_and_returns_the_count():
    """MUTATION (return 1 instead of ``len(rows)``): the count differs ⇒ red."""
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    rows = [_row(ordinal=i) for i in range(3)]
    assert repo.insert_batch(rows) == 3
    with Session(engine) as session:
        stored = session.exec(select(M1)).all()
    assert len(stored) == 3
    assert {r.call_ordinal for r in stored} == {0, 1, 2}
    assert all(r.site == "dispatch" for r in stored)


def test_insert_batch_with_an_empty_list_returns_zero_without_touching_the_db():
    """MUTATION (open the session before the empty check): the exploding
    engine raises ⇒ red."""
    repo = M1Repository(_ExplodingEngine())
    assert repo.insert_batch([]) == 0


def test_insert_batch_propagates_the_database_error():
    """MUTATION (swallow the exception): ``pytest.raises`` fails ⇒ red.

    This is the PAIRED NEGATIVE of the empty-batch leg: the repository
    NEVER swallows a write failure — the drainer's DROP-and-COUNT is
    the catcher, never the model call.
    """
    repo = M1Repository(_ExplodingEngine())
    with pytest.raises(AssertionError):
        repo.insert_batch([_row()])


def test_insert_batch_writes_nothing_when_the_row_shape_is_invalid():
    """MUTATION (commit before the execute): the row survives ⇒ red.

    The raised error is pinned to the DRIVER's family (``SQLAlchemyError``)
    and to the offending column name — a bare ``pytest.raises(Exception)``
    would also be satisfied by a typo in THIS test's own fixture (a
    ``TypeError`` / ``NameError``), which is why the narrower bound is
    used: the error must come from the WRITE, not from the test.
    """
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)

    bad = dict(_row())
    bad["not_a_column"] = 1
    with pytest.raises(SQLAlchemyError, match="not_a_column"):
        repo.insert_batch([bad])
    with Session(engine) as session:
        assert session.exec(select(M1)).all() == []


# ── the migration file ────────────────────────────────────────────────


def test_migration_file_exists_with_a_unique_timestamp_prefix():
    """MUTATION (rename the file): the glob no longer matches ⇒ red."""
    assert MIGRATION_PATH.is_file()
    matches = list(MIGRATION_PATH.parent.glob(f"{MIGRATION_VERSION}_*.sql"))
    assert matches == [MIGRATION_PATH]


def test_migration_names_the_table_and_every_contract_column():
    """MUTATION (drop a column from the DDL): the set differs ⇒ red."""
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "llm_token_ledger" in sql
    body = sql.split("-- UP", 1)[1]
    for column in PINNED_COLUMNS:
        assert re.search(rf"\b{column}\b", body), column


def test_migration_declares_the_index_with_the_pinned_name():
    """MUTATION (rename the index in the DDL): the equality fails ⇒ red."""
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert f"CREATE INDEX IF NOT EXISTS {M1_INDEX_NAME}" in sql
    assert "ON llm_token_ledger (instance_id)" in sql


def test_migration_is_idempotent_text():
    """MUTATION (drop ``IF NOT EXISTS``): the assertion fails ⇒ red."""
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS llm_token_ledger" in sql
    assert sql.count("IF NOT EXISTS") >= 2


def test_migration_applies_twice_on_a_scratch_sqlite(tmp_path):
    """MUTATION (drop ``IF NOT EXISTS``): the second apply raises ⇒ red.

    The REAL ``MigrationRunner`` runs against an IN-MEMORY SQLite with
    ONLY this migration present in a ``tmp_path`` directory.
    """
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / MIGRATION_PATH.name).write_text(
        MIGRATION_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )
    engine = create_engine("sqlite://")
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()
    migration = runner.discover_migrations()[0]
    runner.apply_migration(migration)
    # Clear the ledger row so the second apply really executes the
    # UP SQL again against an already-migrated schema.
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM schema_migrations WHERE version = :v"),
            {"v": MIGRATION_VERSION},
        )
    runner.apply_migration(migration)

    inspector = inspect(engine)
    assert "llm_token_ledger" in inspector.get_table_names()
    index_names = {
        index["name"]
        for index in inspector.get_indexes("llm_token_ledger")
    }
    assert M1_INDEX_NAME in index_names
    columns = {c["name"] for c in inspector.get_columns("llm_token_ledger")}
    assert columns == set(PINNED_COLUMNS)


def test_model_metadata_creates_the_table_on_a_fresh_database():
    """MUTATION (remove the model registration): the table is missing ⇒ red.

    This is the "a FRESH database has the table" leg: the PG path gets
    the table from ``SQLModel.metadata.create_all``, so the MODEL is
    the source of truth for a fresh database.
    """
    engine = _mem_engine()
    SQLModel.metadata.create_all(engine, tables=[M1.__table__])
    inspector = inspect(engine)
    assert "llm_token_ledger" in inspector.get_table_names()
    columns = {c["name"] for c in inspector.get_columns("llm_token_ledger")}
    assert columns == set(PINNED_COLUMNS)


def test_manager_registers_the_model_before_create_all():
    """MUTATION (move the import after ``create_all``): the order fails ⇒ red."""
    manager = MANAGER_PY.read_text(encoding="utf-8")
    registration = manager.index(
        "from .repositories.llm_token_ledger.models import"
    )
    create_all = manager.index("SQLModel.metadata.create_all(self._engine)")
    assert registration < create_all


# ── the PostgreSQL mirror ─────────────────────────────────────────────


def _mirror_block() -> str:
    """The M1 mirror source block inside ``_ensure_postgres_columns``.

    The statements are written as multi-line Python string
    concatenations, so the block is read as SOURCE (the mirror is
    static text; there is no PG in this suite).
    """
    manager = MANAGER_PY.read_text(encoding="utf-8")
    start = manager.index("def _ensure_postgres_columns")
    at = manager.index("CREATE TABLE IF NOT EXISTS llm_token_ledger", start)
    end = manager.index("maintenance_runs.expected_bytes int4", at)
    return manager[at:end]


def test_postgres_mirror_creates_the_table_idempotently():
    """MUTATION (drop ``IF NOT EXISTS``): the assertion fails ⇒ red."""
    assert "CREATE TABLE IF NOT EXISTS llm_token_ledger" in _mirror_block()


def test_postgres_mirror_creates_the_index_idempotently():
    """MUTATION (drop the index statement): the assertion fails ⇒ red."""
    block = _mirror_block()
    assert f"CREATE INDEX IF NOT EXISTS {M1_INDEX_NAME}" in block
    assert "ON llm_token_ledger (instance_id)" in block


def test_postgres_mirror_declares_every_contract_column():
    """MUTATION (drop a column from the mirror DDL): the set differs ⇒ red."""
    block = _mirror_block()
    for column in PINNED_COLUMNS:
        assert re.search(rf"\b{column}\b", block), column


def test_postgres_mirror_runs_inside_the_shared_statement_loop():
    """MUTATION (hand-execute the mirror outside the loop): the order fails.

    The mirror is ONE statement in the ``statements`` list, executed by
    the shared ``for stmt in statements: conn.execute(text(stmt))`` loop
    — once per boot, idempotent across two consecutive boots.
    """
    manager = MANAGER_PY.read_text(encoding="utf-8")
    start = manager.index("def _ensure_postgres_columns")
    mirror_at = manager.index("llm_token_ledger", start)
    loop_at = manager.index("for stmt in statements:", start)
    assert mirror_at < loop_at
    assert "conn.execute(text(stmt))" in manager[loop_at : loop_at + 200]
