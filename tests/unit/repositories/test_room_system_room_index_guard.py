"""The GUARDED system-room index creation — SYSTEM-LEVEL COMMISSION #2.

Phase 1 (T1.9) — the proof that the boot NEVER BRICKS while the DB-level
invariant is being established (leader ruling D2 / D-XR-14, amended by
R-W3: *"non-bricking" means ANY ``sqlalchemy.exc.DBAPIError``*).

THE CONTRACT UNDER TEST:

* the helper runs in its OWN transaction with a SAVEPOINT, so a failed
  DDL cannot poison the boot or any other lane's schema;
* a database holding N >= 2 ACTIVE ``system_kind`` rows (today's
  per-tree materializer produces one per Ari-bearing tree) CANNOT get
  the index ⇒ the failure is CONTAINED: ``created=False`` is returned,
  a loud structured warning carries the conflicting-row count and the
  literal ``reconcile required``, and NO exception escapes;
* the CONNECTION STAYS USABLE after a caught failure (R-W3's second
  P-17 assertion) — a helper that returned cleanly while leaving the
  transaction poisoned would brick the NEXT caller instead of the boot;
* the happy path creates the index (with its PARTIAL predicate) and is
  idempotent (``IF NOT EXISTS``).

S9 — the P-17 fixture builds the ``chatrooms`` table ITSELF (raw DDL,
WITHOUT the model mirror's index) ⇒ what is under test is the GUARDED
creation, not ``SQLModel.metadata.create_all``. ``create_all`` skips
an existing table (indexes included), so the raw table survives the
manager's boot unchanged.

W3 — the PostgreSQL BRANCH (the bottom section of this file). The legs
above are SQLite: pysqlite runs the DDL outside a transaction unless a
SAVEPOINT says otherwise. PostgreSQL is the OTHER driver — and it is
the one that POISONS the transaction on a failed statement, so the
``ROLLBACK TO SAVEPOINT`` is load-bearing there. That path had never
been exercised against a real PostgreSQL server; the PG legs at the
bottom do exactly that, against the dev database.
"""

from __future__ import annotations

import logging
import os
import uuid
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from sqlalchemy import URL, create_engine, text
from sqlalchemy.pool import NullPool

from daemon.manager import InstanceManager

INDEX_NAME = "uq_chatrooms_system_kind_active"
PREDICATE = "system_kind IS NOT NULL AND state = 'active'"

_CHATROOMS_DDL = (
    "CREATE TABLE chatrooms ("
    "room_id TEXT PRIMARY KEY, "
    "name TEXT NOT NULL, "
    "tree_root_id TEXT NOT NULL, "
    "owner_instance_id TEXT NOT NULL, "
    "state TEXT NOT NULL, "
    "closed_at TEXT, "
    "last_post_at TEXT, "
    "message_count INTEGER NOT NULL DEFAULT 0, "
    "created_at TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, "
    "system_kind TEXT)"
)
#: The same table WITHOUT the ``system_kind`` column — the fixture for
#: the "any OTHER database fault" class (R-W3's class 2: a DDL that
#: fails for a reason that is NOT a uniqueness conflict).
_CHATROOMS_DDL_NO_KIND = (
    "CREATE TABLE chatrooms ("
    "room_id TEXT PRIMARY KEY, "
    "name TEXT NOT NULL, "
    "tree_root_id TEXT NOT NULL, "
    "owner_instance_id TEXT NOT NULL, "
    "state TEXT NOT NULL, "
    "closed_at TEXT, "
    "last_post_at TEXT, "
    "message_count INTEGER NOT NULL DEFAULT 0, "
    "created_at TEXT NOT NULL, "
    "updated_at TEXT NOT NULL)"
)


def _manager_config():
    from daemon.config import (
        AgentsConfig,
        Config,
        DaemonConfig,
        LLMConfig,
        LimitsConfig,
        PersistenceConfig,
    )

    return Config(
        llm=LLMConfig(
            base_url="https://api.openai.com/v1",
            api_key="test-key",
            model="gpt-4",
            temperature=0.7,
        ),
        limits=LimitsConfig(
            max_children_per_instance=3,
            instance_timeout_minutes=60,
        ),
        persistence=PersistenceConfig(
            db_path="/tmp/system-room-index-guard-unused.db",
            checkpoint_ttl_hours=168,
            checkpoint_cleanup_interval=24,
            max_instance_history=300,
        ),
        daemon=DaemonConfig(host="127.0.0.1", port=8079),
        agents=AgentsConfig(directory="./agents"),
    )


def _raw_engine(tmp_path, name: str, ddl: str = _CHATROOMS_DDL):
    """A file-backed SQLite engine whose ``chatrooms`` table is built
    by RAW DDL (S9 — no model mirror, hence no index)."""
    eng = create_engine(
        f"sqlite:///{tmp_path / name}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    with eng.begin() as conn:
        conn.execute(text(ddl))
    return eng


def _seed_active_system_room(eng, room_id: str, system_kind: str = "ari_room") -> None:
    """One ACTIVE system-kind room row."""
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO chatrooms (room_id, name, tree_root_id, "
                "owner_instance_id, state, message_count, created_at, "
                "updated_at, system_kind) VALUES (:r, 'ari-room', :t, :o, "
                "'active', 0, '2026-12-04T00:00:00+00:00', "
                "'2026-12-04T00:00:00+00:00', :k)"
            ),
            {"r": room_id, "t": f"tree-{room_id}", "o": f"owner-{room_id}", "k": system_kind},
        )


def _index_present(eng) -> bool:
    with eng.connect() as conn:
        row = conn.execute(
            text(
                "SELECT count(*) FROM sqlite_master "
                "WHERE type='index' AND name=:n"
            ),
            {"n": INDEX_NAME},
        ).first()
    return bool(row[0])


def _index_sql(eng) -> str | None:
    with eng.connect() as conn:
        row = conn.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type='index' AND name=:n"
            ),
            {"n": INDEX_NAME},
        ).first()
    return row[0] if row is not None else None


def _build_manager(eng):
    """A REAL ``InstanceManager`` over the given engine — the boot path
    (migration runner stubbed, engine factory redirected) so the
    UNCONDITIONAL call site is exercised for real."""
    with (
        patch(
            "daemon.migrations.runner.MigrationRunner.run_pending_migrations",
            return_value=[],
        ),
        patch(
            "daemon.manager.create_engine_from_config",
            return_value=eng,
        ),
    ):
        return InstanceManager(_manager_config())


# ---------------------------------------------------------------------------
# P-17 — the duplicate-rows case: the failure is CONTAINED
# ---------------------------------------------------------------------------


class TestDuplicateRowsAreContained:
    def test_the_boot_survives_two_conflicting_active_rows(
        self, tmp_path, caplog
    ):
        """P-17 (the headline): a database holding TWO ACTIVE
        ``ari_room`` rows cannot get the index — the boot MUST survive.
        No exception escapes the helper."""
        eng = _raw_engine(tmp_path, "duplicate_rows.db")
        try:
            _seed_active_system_room(eng, "r1")
            _seed_active_system_room(eng, "r2")

            with caplog.at_level(logging.WARNING, logger="daemon.manager"):
                manager = _build_manager(eng)  # the BOOT — must not raise
                # and the helper's own return value:
                result = manager._ensure_system_room_unique_index()

            assert result["created"] is False, result
            assert result["index"] == INDEX_NAME, result
            assert result["conflicting_active_system_kind_rows"] == 2, result
            # The index was NOT created (the invariant is still absent —
            # the window G1.10 reports).
            assert not _index_present(eng), "the index must not exist"
        finally:
            eng.dispose()

    def test_the_conflict_warning_carries_the_count_and_the_operator_signal(
        self, tmp_path, caplog
    ):
        """The structured warning payload (leg iii): the count of
        conflicting ACTIVE ``system_kind`` rows AND the literal
        ``reconcile required``."""
        eng = _raw_engine(tmp_path, "warning_payload.db")
        try:
            _seed_active_system_room(eng, "r1")
            _seed_active_system_room(eng, "r2")
            _seed_active_system_room(eng, "r3")

            with caplog.at_level(logging.WARNING, logger="daemon.manager"):
                manager = _build_manager(eng)
                result = manager._ensure_system_room_unique_index()

            assert result["conflicting_active_system_kind_rows"] == 3, result
            messages = [rec.getMessage() for rec in caplog.records]
            conflict = [
                m for m in messages
                if "conflicting_active_system_kind_rows" in m
            ]
            assert conflict, messages
            assert any(
                "conflicting_active_system_kind_rows=3" in m and
                "reconcile required" in m
                for m in conflict
            ), conflict
        finally:
            eng.dispose()

    def test_the_connection_stays_usable_after_a_caught_failure(
        self, tmp_path
    ):
        """R-W3's second P-17 assertion: the transaction was RECOVERED,
        not poisoned — a subsequent statement on the SAME engine
        succeeds (a helper that returned cleanly while leaving the
        connection unusable would brick the NEXT caller)."""
        eng = _raw_engine(tmp_path, "connection_usable.db")
        try:
            _seed_active_system_room(eng, "r1")
            _seed_active_system_room(eng, "r2")

            manager = _build_manager(eng)
            assert manager._ensure_system_room_unique_index()["created"] is False

            # The SAME engine still answers queries…
            with eng.connect() as conn:
                count = conn.execute(
                    text(
                        "SELECT count(*) FROM chatrooms "
                        "WHERE system_kind IS NOT NULL AND state = 'active'"
                    )
                ).scalar()
            assert count == 2, count
            # …and still accepts writes.
            _seed_active_system_room(eng, "r3")
            with eng.connect() as conn:
                rows = conn.execute(
                    text("SELECT count(*) FROM chatrooms")
                ).scalar()
            assert rows == 3, rows
        finally:
            eng.dispose()

    def test_any_other_database_fault_is_contained_and_never_reads_like_a_conflict(
        self, tmp_path, caplog
    ):
        """R-W3's class 2: a NON-integrity DB fault (here: the
        ``system_kind`` column is missing ⇒ the DDL cannot run) is
        caught too, and it emits a DISTINCT warning — it must never
        read like the uniqueness conflict."""
        eng = _raw_engine(tmp_path, "other_fault.db", _CHATROOMS_DDL_NO_KIND)
        try:
            with caplog.at_level(logging.WARNING, logger="daemon.manager"):
                manager = _build_manager(eng)
                result = manager._ensure_system_room_unique_index()

            assert result["created"] is False, result
            messages = [rec.getMessage() for rec in caplog.records]
            failures = [
                m for m in messages
                if "system-room unique index creation failed" in m
            ]
            assert failures, messages
            # The class-2 payload carries the error class and a DIFFERENT
            # tail — no conflicting-row count.
            assert any(
                "error_class=" in m and "reconcile may be required" in m
                for m in failures
            ), failures
            assert not any(
                "conflicting_active_system_kind_rows" in m
                for m in failures
            ), failures
        finally:
            eng.dispose()


# ---------------------------------------------------------------------------
# The happy path
# ---------------------------------------------------------------------------


class TestHappyPath:
    def test_the_index_is_created_with_its_partial_predicate(self, tmp_path):
        """No conflicting rows ⇒ the index lands, with the PARTIAL
        predicate (an unconditional index would brick post-GC
        re-materialization)."""
        eng = _raw_engine(tmp_path, "happy_path.db")
        try:
            manager = _build_manager(eng)
            result = manager._ensure_system_room_unique_index()

            assert result["created"] is True, result
            assert result["conflicting_active_system_kind_rows"] == 0, result
            assert _index_present(eng)
            sql = _index_sql(eng)
            assert sql is not None
            assert "UNIQUE" in sql.upper(), sql
            assert f"WHERE {PREDICATE}" in sql, sql
        finally:
            eng.dispose()

    def test_the_creation_is_idempotent(self, tmp_path):
        """``IF NOT EXISTS`` — the helper is re-runnable on every boot."""
        eng = _raw_engine(tmp_path, "idempotent.db")
        try:
            manager = _build_manager(eng)
            first = manager._ensure_system_room_unique_index()
            second = manager._ensure_system_room_unique_index()
            assert first["created"] is True, first
            assert second["created"] is True, second
            assert _index_present(eng)
        finally:
            eng.dispose()

    def test_a_closed_system_row_does_not_block_the_index(self, tmp_path):
        """The predicate is partial on ``state='active'`` — a CLOSED
        system row holds no slot, so the index still lands (and a
        post-GC re-materialization stays possible)."""
        eng = _raw_engine(tmp_path, "closed_row.db")
        try:
            with eng.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO chatrooms (room_id, name, tree_root_id, "
                        "owner_instance_id, state, message_count, created_at, "
                        "updated_at, system_kind) VALUES ('r1', 'ari-room', "
                        "'tree-r1', 'owner-r1', 'closed', 0, 't0', 't0', "
                        "'ari_room')"
                    )
                )
            manager = _build_manager(eng)
            result = manager._ensure_system_room_unique_index()
            assert result["created"] is True, result
            assert _index_present(eng)
        finally:
            eng.dispose()


# ---------------------------------------------------------------------------
# W3 — the PostgreSQL BRANCH of the guarded creation (the REAL PG path)
# ---------------------------------------------------------------------------
#
# WHY THIS SECTION EXISTS: the legs above are SQLite. On SQLite the DDL
# runs in AUTOCOMMIT-ish mode (pysqlite's legacy ``isolation_level=""``
# opens a transaction only before DML) ⇒ the explicit SAVEPOINT is what
# puts the DDL inside a transaction THERE. PostgreSQL is the other
# driver, and it is the one that POISONS the transaction on a failed
# statement ⇒ the ``ROLLBACK TO SAVEPOINT`` is load-bearing THERE. That
# path had never been exercised against a real PostgreSQL server; these
# legs do exactly that.
#
# THE FENCE (read it before running this file against a live database):
#
#   * it does NOT use ``tests/postgres/conftest.py``'s ``pg_engine`` —
#     that fixture runs ``SQLModel.metadata.drop_all`` on its target at
#     session setup ⇒ catastrophic against a dev/production database.
#     This file builds its OWN engine and never drops a table.
#   * EVERY statement runs inside a uniquely-named SCRATCH SCHEMA that
#     the fixture DROPs (CASCADE) in its ``finally`` ⇒ the target
#     database is left EXACTLY as found: the ``public`` schema is never
#     touched (no table, no index, no row).
#   * the PRODUCTION database is REFUSED outright.
#   * the helper is driven through a REAL ``InstanceManager`` instance
#     built WITHOUT the boot (``__new__`` + ``_engine``): the boot runs
#     ``SQLModel.metadata.create_all`` and the Postgres column ensures
#     against the TARGET database, which would MUTATE it (and could
#     leave new tables behind). The method under test is the real,
#     unbound one; it touches ``self._engine`` and nothing else.
#   * xdist-SAFE: every leg creates its OWN uniquely-named scratch
#     schema and mutates nothing shared ⇒ no ``no_xdist`` marker (the
#     PG lane's xdist guard exists for the shared ``create_all`` race,
#     which does not apply here).
#
# RUN IT: ``pytest <file> --override-ini="addopts=" -m postgres`` (the
# default addopts exclude ``-m postgres``). The DSN comes from the
# repo's ``PG_TEST_*`` convention first and the daemon's own
# ``POSTGRES_*`` second (the worktree's ``.env``); with neither, the
# legs SKIP.

#: The databases these legs refuse to touch, whatever the env says.
_PG_FORBIDDEN_DATABASES = frozenset({"ensemble_prod", "ensemble_prod_test"})


def _pg_dsn() -> URL | None:
    """The DSN the PG legs run against — ``None`` when unconfigured.

    ``PG_TEST_*`` (the repo's PG lane convention) wins; ``POSTGRES_*``
    (the daemon's own env — the worktree's ``.env``) is the fallback.
    """
    host = os.environ.get("PG_TEST_HOST") or os.environ.get("POSTGRES_HOST")
    port = os.environ.get("PG_TEST_PORT") or os.environ.get("POSTGRES_PORT")
    database = os.environ.get("PG_TEST_DB") or os.environ.get("POSTGRES_DB")
    user = os.environ.get("PG_TEST_USER") or os.environ.get("POSTGRES_USER")
    password = os.environ.get("PG_TEST_PASSWORD") or os.environ.get(
        "POSTGRES_PASSWORD"
    )
    if not (host and database and user and password):
        return None
    return URL.create(
        drivername="postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=int(port or 5432),
        database=database,
    )


def _pg_dsn_or_skip() -> URL:
    url = _pg_dsn()
    if url is None:
        pytest.skip(
            "no PostgreSQL DSN configured — set PG_TEST_HOST/PORT/DB/USER/"
            "PASSWORD (the repo's PG lane convention) or POSTGRES_* (the "
            "daemon's own env)"
        )
    if url.database in _PG_FORBIDDEN_DATABASES:
        raise RuntimeError(
            f"refusing to run the PG guard legs against {url.database!r} — "
            "that is a live database"
        )
    return url


@contextmanager
def _pg_scratch_engine(url: URL, ddl: str = _CHATROOMS_DDL):
    """A SCRATCH SCHEMA holding a raw-DDL ``chatrooms`` table.

    Yields ``(engine, schema_name)``. The engine's ``search_path`` is
    the scratch schema (via the libpq ``options`` channel), so the
    helper's UNQUALIFIED DDL lands INSIDE the scratch schema and can
    never touch ``public``. The schema is DROPPED (CASCADE) in the
    ``finally`` ⇒ the target database is left exactly as found.
    """
    schema = f"ens_xr_guard_{uuid.uuid4().hex[:12]}"
    admin = create_engine(url, poolclass=NullPool, future=True)
    scoped = None
    try:
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        scoped = create_engine(
            url,
            poolclass=NullPool,
            future=True,
            connect_args={"options": f"-csearch_path={schema}"},
        )
        with scoped.begin() as conn:
            conn.execute(text(ddl))
        yield scoped, schema
    finally:
        if scoped is not None:
            scoped.dispose()
        try:
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        finally:
            admin.dispose()


def _pg_index_present(eng, schema: str) -> bool:
    """Is the guarded index present IN THE SCRATCH SCHEMA?"""
    with eng.connect() as conn:
        count = conn.execute(
            text(
                "SELECT count(*) FROM pg_indexes "
                "WHERE schemaname = :s AND indexname = :n"
            ),
            {"s": schema, "n": INDEX_NAME},
        ).scalar()
    return bool(count)


def _pg_index_sql(eng, schema: str) -> str | None:
    with eng.connect() as conn:
        row = conn.execute(
            text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE schemaname = :s AND indexname = :n"
            ),
            {"s": schema, "n": INDEX_NAME},
        ).first()
    return row[0] if row is not None else None


def _pg_manager(eng):
    """A REAL ``InstanceManager`` bound to the PG engine — WITHOUT the boot.

    ``InstanceManager.__init__`` runs ``SQLModel.metadata.create_all``
    and the Postgres column ensures against the TARGET database ⇒
    against a live dev database that would MUTATE it. The helper under
    test touches ``self._engine`` and nothing else ⇒ the instance is
    built without the boot; the METHOD is the real, unbound one.
    """
    manager = InstanceManager.__new__(InstanceManager)
    manager._engine = eng
    return manager


def _pg_public_state(eng) -> dict:
    """A READ-ONLY fingerprint of the ``public`` schema — the
    post-run restoration proof."""
    with eng.connect() as conn:
        indexes = conn.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
                "ORDER BY indexname"
            )
        ).scalars().all()
        has_table = conn.execute(
            text("SELECT to_regclass('public.chatrooms')")
        ).scalar()
        rows = active = None
        if has_table is not None:
            rows = conn.execute(
                text("SELECT count(*) FROM public.chatrooms")
            ).scalar()
            active = conn.execute(
                text(
                    "SELECT count(*) FROM public.chatrooms "
                    "WHERE system_kind IS NOT NULL AND state = 'active'"
                )
            ).scalar()
        schemas = conn.execute(
            text(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name LIKE 'ens_xr_guard_%' ORDER BY 1"
            )
        ).scalars().all()
    return {
        "public_indexes": list(indexes),
        "public_chatrooms_rows": None if rows is None else int(rows),
        "public_chatrooms_active_system_rows": (
            None if active is None else int(active)
        ),
        "leftover_scratch_schemas": list(schemas),
    }


def _pg_public_fingerprint(url: URL) -> dict:
    """The ``public``-schema fingerprint read over its OWN connection (no
    scratch ``search_path``) — the before/after restoration proof."""
    eng = create_engine(url, poolclass=NullPool, future=True)
    try:
        return _pg_public_state(eng)
    finally:
        eng.dispose()


@pytest.mark.postgres
def test_pg_two_active_rows_are_contained_and_the_connection_survives(caplog):
    """W3 (a) — the REAL PostgreSQL duplicate-rows case.

    Two ACTIVE ``ari_room`` rows ⇒ the DDL fails with a uniqueness
    violation ⇒ the guard CONTAINS it: ``created=False``, the CONFLICT
    warning carries the row count and the literal ``reconcile required``,
    NO exception escapes, and the CONNECTION STAYS USABLE (the
    transaction was RECOVERED by the ``ROLLBACK TO SAVEPOINT``, not
    poisoned — on PostgreSQL a failed statement aborts the transaction
    until the rollback, so this is the leg that proves the recovery
    works on the driver where it matters).
    """
    from daemon.services import joined_room_context

    url = _pg_dsn_or_skip()
    before = _pg_public_fingerprint(url)
    with _pg_scratch_engine(url) as (eng, schema):
        _seed_active_system_room(eng, "r1")
        _seed_active_system_room(eng, "r2")
        flag_before = joined_room_context._SYSTEM_INDEX_CREATED

        with caplog.at_level(logging.WARNING, logger="daemon.manager"):
            manager = _pg_manager(eng)
            result = manager._ensure_system_room_unique_index()

        assert result["created"] is False, result
        assert result["index"] == INDEX_NAME, result
        assert result["conflicting_active_system_kind_rows"] == 2, result
        messages = [rec.getMessage() for rec in caplog.records]
        conflicts = [
            m for m in messages if "conflicting_active_system_kind_rows" in m
        ]
        assert conflicts, messages
        assert any(
            "conflicting_active_system_kind_rows=2" in m
            and "reconcile required" in m
            for m in conflicts
        ), conflicts
        # the OTHER class' warning must NOT be present — the two classes
        # never read alike (R-W3).
        assert not any(
            "error_class=" in m and "reconcile may be required" in m
            for m in messages
        ), messages
        # the index did NOT land (the invariant is still absent).
        assert not _pg_index_present(eng, schema)
        # the CONNECTION STAYS USABLE — the transaction was recovered.
        with eng.connect() as conn:
            count = conn.execute(
                text(
                    "SELECT count(*) FROM chatrooms "
                    "WHERE system_kind IS NOT NULL AND state = 'active'"
                )
            ).scalar()
        assert count == 2, count
        # …and it still accepts writes.
        _seed_active_system_room(eng, "r3")
        with eng.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM chatrooms")).scalar() == 3
        # the process-local "index known to exist" flag was NOT touched by
        # the helper (the reconcile owns it, not the guarded creation).
        assert joined_room_context._SYSTEM_INDEX_CREATED == flag_before

    # the PUBLIC schema is untouched by the whole leg — and the scratch
    # schema is gone (the fixture dropped it).
    after = _pg_public_fingerprint(url)
    assert after["public_indexes"] == before["public_indexes"], (before, after)
    assert after["public_chatrooms_rows"] == before["public_chatrooms_rows"], (
        before,
        after,
    )
    assert (
        after["public_chatrooms_active_system_rows"]
        == before["public_chatrooms_active_system_rows"]
    ), (before, after)
    assert after["leftover_scratch_schemas"] == [], after


@pytest.mark.postgres
def test_pg_after_dedupe_the_index_lands():
    """W3 (b) — after the duplicates are gone the index LANDS.

    This is the PostgreSQL half of the reconcile's re-attempt (Phase 3
    STEP 4): the legacy rows are retired, the slot is free, and the
    guarded creation succeeds — with the PARTIAL predicate intact.
    """
    url = _pg_dsn_or_skip()
    with _pg_scratch_engine(url) as (eng, schema):
        _seed_active_system_room(eng, "r1")
        _seed_active_system_room(eng, "r2")
        manager = _pg_manager(eng)

        first = manager._ensure_system_room_unique_index()
        assert first["created"] is False, first
        assert not _pg_index_present(eng, schema)

        # DEDUPE — retire the extra row. The predicate is PARTIAL on
        # ``state = 'active'``, so a closed row holds no slot.
        with eng.begin() as conn:
            conn.execute(
                text("UPDATE chatrooms SET state = 'closed' WHERE room_id = 'r2'")
            )

        second = manager._ensure_system_room_unique_index()
        assert second["created"] is True, second
        assert second["conflicting_active_system_kind_rows"] == 0, second
        assert _pg_index_present(eng, schema)
        sql = _pg_index_sql(eng, schema)
        assert sql is not None
        assert "UNIQUE" in sql.upper(), sql
        # ⚠️ PostgreSQL RENDERS THE PREDICATE ITS OWN WAY: the WHERE
        # clause comes back parenthesized and with an explicit cast
        # (``WHERE ((system_kind IS NOT NULL) AND (state = 'active'::text))``)
        # ⇒ the SQLite-rendered literal (``PREDICATE``) does not match
        # byte-for-byte. The assertion is on the two SEMANTIC conjuncts.
        assert "system_kind IS NOT NULL" in sql, sql
        assert "state = 'active'" in sql, sql
        # idempotent — the second attempt is a no-op that still reports
        # the index as created (``IF NOT EXISTS``).
        third = manager._ensure_system_room_unique_index()
        assert third["created"] is True, third


@pytest.mark.postgres
def test_pg_a_non_uniqueness_fault_is_contained_with_its_own_warning(caplog):
    """W3 (c) — the OTHER fault class on PostgreSQL.

    The ``system_kind`` column is MISSING ⇒ the DDL fails for a reason
    that is NOT a uniqueness conflict ⇒ the guard catches it too and
    emits the DISTINCT warning (the error class, never the conflicting
    row count). The connection stays usable and no exception escapes.
    """
    url = _pg_dsn_or_skip()
    with _pg_scratch_engine(url, _CHATROOMS_DDL_NO_KIND) as (eng, schema):
        with caplog.at_level(logging.WARNING, logger="daemon.manager"):
            manager = _pg_manager(eng)
            result = manager._ensure_system_room_unique_index()

        assert result["created"] is False, result
        messages = [rec.getMessage() for rec in caplog.records]
        failures = [
            m for m in messages
            if "system-room unique index creation failed" in m
        ]
        assert failures, messages
        # the class-2 payload carries the error class and a DIFFERENT
        # tail — no conflicting-row count.
        assert any(
            "error_class=" in m and "reconcile may be required" in m
            for m in failures
        ), failures
        assert not any(
            "conflicting_active_system_kind_rows" in m for m in failures
        ), failures
        # the index is absent and the connection still answers.
        assert not _pg_index_present(eng, schema)
        with eng.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar() == 1

