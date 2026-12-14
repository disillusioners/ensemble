"""PHASE 8 — the model ↔ DDL equivalence pins (plan §8.5, §10.4).

Assignment (§10.4): the ``status`` CHECK mirrored BYTE-IDENTICALLY, the
partial unique index on pending tombstones, and the three indexes.

Plus ONE ``-m postgres``-marked test — the JSONB round-trip of
``released_handles`` (plan §10.1's "SQLite vs PG note for THIS lane": the
record is JSONB-on-PG / JSON-on-SQLite, so the PG lane is where the JSONB
round-trip is proven; the SQLite lane proves the rest). It is EXCLUDED by
the default ``addopts``.

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT (the PG test is
opt-in via ``-m postgres``).
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from tests.unit._supersession_testkit import make_engine

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION = (
    REPO_ROOT
    / "daemon/migrations/versions/20261213_171634_create_instance_supersessions.sql"
)


def _ddl_text() -> str:
    return MIGRATION.read_text()


class TestTheCheckConstraintIsMirrored:
    def test_the_status_check_is_byte_identical(self):
        from daemon.repositories.supersession.models import (
            INSTANCE_SUPERSESSION_STATUSES,
            InstanceSupersession,
        )

        model_checks = [
            str(constraint.sqltext)
            for constraint in InstanceSupersession.__table__.constraints
            if constraint.__class__.__name__ == "CheckConstraint"
        ]
        assert len(model_checks) == 1
        model_expr = model_checks[0]

        ddl = _ddl_text()
        match = re.search(r"CHECK \((status IN \([^)]*\))\)", ddl)
        assert match, "the migration must carry the status CHECK"
        ddl_expr = match.group(1)

        assert model_expr == ddl_expr, (
            f"model={model_expr!r} ddl={ddl_expr!r} — the mirror must be "
            "BYTE-IDENTICAL (no spaces after the commas)"
        )
        # and the vocabulary the expression renders from is the closed three
        assert INSTANCE_SUPERSESSION_STATUSES == ("pending", "committed", "error")
        assert ddl_expr == "status IN ('pending','committed','error')"

    def test_the_check_rejects_a_value_outside_the_vocabulary(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        engine = make_engine()
        with Session(engine) as session:
            session.add(
                InstanceSupersession(
                    predecessor_instance_id="p1",
                    successor_instance_id="s1",
                    binding_source_id="src",
                    binding_external_user_id="user",
                    status="refused",  # a LEDGER outcome, never a record status
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()


class TestTheIndexes:
    def test_the_three_indexes_exist_on_both_sides(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        model_indexes = {index.name: index for index in InstanceSupersession.__table__.indexes}
        assert set(model_indexes) == {
            "idx_instance_supersessions_pred",
            "uq_instance_supersessions_pred_pending",
            "idx_instance_supersessions_pending",
        }

        ddl = _ddl_text()
        for name in model_indexes:
            assert f"CREATE INDEX IF NOT EXISTS {name}" in ddl or (
                f"CREATE UNIQUE INDEX IF NOT EXISTS {name}" in ddl
            ), f"{name} is missing from the migration"

    def test_the_partial_unique_index_has_the_same_predicate(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        index = next(
            i
            for i in InstanceSupersession.__table__.indexes
            if i.name == "uq_instance_supersessions_pred_pending"
        )
        assert index.unique is True
        assert [c.name for c in index.columns] == ["predecessor_instance_id"]
        assert str(index.dialect_options["sqlite"]["where"]) == "status='pending'"
        assert str(index.dialect_options["postgresql"]["where"]) == "status='pending'"

        ddl = _ddl_text()
        assert (
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_instance_supersessions_pred_pending\n"
            "    ON instance_supersessions (predecessor_instance_id) WHERE status='pending';"
            in ddl
        )

    def test_the_pending_index_is_status_then_created_at(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        index = next(
            i
            for i in InstanceSupersession.__table__.indexes
            if i.name == "idx_instance_supersessions_pending"
        )
        assert [c.name for c in index.columns] == ["status", "created_at"]

    def test_two_pending_tombstones_for_one_predecessor_are_impossible(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        engine = make_engine()
        with Session(engine) as session:
            session.add(
                InstanceSupersession(
                    predecessor_instance_id="p1",
                    successor_instance_id="s1",
                    binding_source_id="src",
                    binding_external_user_id="user",
                    status="pending",
                )
            )
            session.commit()
            session.add(
                InstanceSupersession(
                    predecessor_instance_id="p1",
                    successor_instance_id="s2",
                    binding_source_id="src",
                    binding_external_user_id="user",
                    status="pending",
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

    def test_a_settled_row_does_not_block_a_later_pending_one(self):
        """The partial index is PENDING-ONLY: a committed predecessor can be
        superseded again by a later act (N successive /new)."""
        from daemon.repositories.supersession.models import InstanceSupersession

        engine = make_engine()
        with Session(engine) as session:
            session.add(
                InstanceSupersession(
                    predecessor_instance_id="p1",
                    successor_instance_id="s1",
                    binding_source_id="src",
                    binding_external_user_id="user",
                    status="committed",
                )
            )
            session.add(
                InstanceSupersession(
                    predecessor_instance_id="p1",
                    successor_instance_id="s2",
                    binding_source_id="src",
                    binding_external_user_id="user",
                    status="pending",
                )
            )
            session.commit()


class TestTheColumnShape:
    def test_the_model_and_the_ddl_carry_the_same_columns(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        model_columns = {c.name for c in InstanceSupersession.__table__.columns}
        ddl = _ddl_text()
        create = re.search(
            r"CREATE TABLE IF NOT EXISTS instance_supersessions \((.*?)\);", ddl, re.S
        )
        assert create
        ddl_columns = set()
        for line in create.group(1).splitlines():
            line = line.strip().rstrip(",")
            if not line or line.startswith("--") or line.upper().startswith("CHECK"):
                continue
            ddl_columns.add(line.split()[0])
        assert model_columns == ddl_columns, (model_columns ^ ddl_columns)

    def test_the_not_null_columns_match(self):
        from daemon.repositories.supersession.models import InstanceSupersession

        ddl = _ddl_text()
        create = re.search(
            r"CREATE TABLE IF NOT EXISTS instance_supersessions \((.*?)\);", ddl, re.S
        ).group(1)
        ddl_not_null = set()
        for line in create.splitlines():
            line = line.strip().rstrip(",")
            if line.upper().startswith("CHECK"):
                continue
            if "NOT NULL" in line or "PRIMARY KEY" in line.upper():
                ddl_not_null.add(line.split()[0])

        model_not_null = {
            c.name for c in InstanceSupersession.__table__.columns if not c.nullable
        }
        assert model_not_null == ddl_not_null, (model_not_null ^ ddl_not_null)

    def test_the_migration_is_additive_and_idempotent(self):
        ddl = _ddl_text()
        assert "CREATE TABLE IF NOT EXISTS" in ddl
        creates = [
            line
            for line in ddl.splitlines()
            if line.strip().upper().startswith("CREATE ")
        ]
        assert len(creates) == 4  # the table + three indexes
        assert all("IF NOT EXISTS" in line for line in creates)
        assert "DROP TABLE IF EXISTS instance_supersessions;" in ddl
        # no FOREIGN KEY anywhere in the STATEMENTS — rollback-inert
        statements = "\n".join(
            line for line in ddl.splitlines() if not line.strip().startswith("--")
        )
        assert "FOREIGN KEY" not in statements.upper()


@pytest.mark.postgres
class TestPostgresJsonbRoundTrip:
    """The PG lane (opt-in via ``-m postgres``) — where the JSONB
    round-trip of ``released_handles`` is proven (§10.1)."""

    def test_the_released_handles_jsonb_round_trips(self):
        import os

        from sqlalchemy import create_engine
        from sqlmodel import SQLModel

        from daemon.repositories.supersession.models import InstanceSupersession

        url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_DSN")
        if not url:
            host = os.environ.get("POSTGRES_HOST")
            port = os.environ.get("POSTGRES_PORT", "5432")
            user = os.environ.get("POSTGRES_USER")
            password = os.environ.get("POSTGRES_PASSWORD")
            db = os.environ.get("POSTGRES_DB")
            if not (host and user and db):
                pytest.skip("no PostgreSQL connection parameters in the environment")
            url = f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"

        engine = create_engine(url, future=True)
        # the pin is PG-ONLY by construction — otherwise the JSONB round-trip
        # would pass vacuously against a SQLite URL (JSON degrades to TEXT).
        assert engine.dialect.name == "postgresql", (
            f"the PG lane must run against PostgreSQL, not {engine.dialect.name}"
        )
        table = InstanceSupersession.__table__
        try:
            with engine.connect() as conn:
                trans = conn.begin()
                try:
                    SQLModel.metadata.create_all(conn, tables=[table])
                    receipt = [
                        {
                            "handle": "message_queue",
                            "storage": "message_queue",
                            "list_fn": "message_queue.instance_id",
                            "release_fn": "release_band_effect",
                            "count": 2,
                            "status": "released",
                            "at": "2026-12-13T00:00:00+00:00",
                        }
                    ]
                    conn.execute(
                        table.insert().values(
                            id="pg-round-trip-1",
                            created_at="2026-12-13T00:00:00+00:00",
                            settled_at=None,
                            predecessor_instance_id="pg-pred",
                            successor_instance_id="pg-succ",
                            binding_source_id="src",
                            binding_external_user_id="user",
                            released_handles=receipt,
                            forwarded_chat_rows=2,
                            status="committed",
                        )
                    )
                    row = conn.execute(
                        table.select().where(table.c.id == "pg-round-trip-1")
                    ).first()
                    assert row is not None
                    assert row.released_handles == receipt
                    assert row.forwarded_chat_rows == 2
                finally:
                    trans.rollback()
        finally:
            engine.dispose()
