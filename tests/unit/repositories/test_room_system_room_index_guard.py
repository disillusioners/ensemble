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
"""

from __future__ import annotations

import logging
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text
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
