"""Unit tests for the ``maintenance_task_ledger`` — the durable proof store.

Covers the four legs the module brief pins:

1. **upsert** — inserts, then updates; the unspecified columns KEEP
   their stored value; the composite-PK upsert is idempotent (no
   duplicate row).
2. **latest_success** — the greatest ``completed_at`` among the
   ``status='done'`` rows; the ``failed`` / ``unverified`` / ``pending``
   rows are IGNORED; ``None`` when the task never succeeded.
3. **prune** — removes the old check-config windows, keeps the newest
   ``keep_windows``, keeps EVERY run-once row, and never deletes the
   newest successful check-config row; ``count()`` reflects the rows.
4. **migration / mirror sanity** — the ``.sql`` exists, names the
   table, every CREATE carries ``IF NOT EXISTS``, and the index names
   match the model's ``__table_args__`` byte-for-byte (the house
   index-parity contract).

Fence discipline: throwaway in-memory SQLite engines only. No daemon
boot, no PostgreSQL, no live store, no network, no service mutation.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlmodel import SQLModel

import daemon.repositories  # noqa: F401  — registers the model pre-create_all
from daemon.repositories.factory import create_maintenance_task_ledger_repository
from daemon.repositories.maintenance_task_ledger.models import (
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_UNVERIFIED,
    TASK_TYPE_CHECK_CONFIG,
    TASK_TYPE_RUN_ONCE,
    WINDOW_ONCE,
    MaintenanceTaskLedger,
)
from daemon.repositories.maintenance_task_ledger.repository import (
    MaintenanceTaskLedgerRepository,
)

from daemon.migrations import MigrationRunner

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATION = (
    REPO_ROOT
    / "daemon"
    / "migrations"
    / "versions"
    / "20261206_013000_create_maintenance_task_ledger.sql"
)

#: The index names are the CONTRACT — byte-identical in the model's
#: ``__table_args__`` and in the .sql migration.
EXPECTED_INDEX_NAMES = frozenset(
    {
        "ix_maintenance_task_ledger_task_status",
        "ix_maintenance_task_ledger_status",
        "ix_maintenance_task_ledger_window",
    }
)

#: The pinned column set (the .sql and the model must agree).
EXPECTED_COLUMNS = frozenset(
    {
        "task_id",
        "window_key",
        "task_type",
        "status",
        "attempts",
        "first_attempted_at",
        "last_attempted_at",
        "completed_at",
        "last_error",
        "evidence_json",
        "created_at",
        "updated_at",
    }
)


# ── fixtures ────────────────────────────────────────────────────────


@pytest.fixture()
def engine() -> Engine:
    """Throwaway in-memory SQLite engine with ONLY this table created."""
    eng = create_engine("sqlite://")
    SQLModel.metadata.create_all(eng, tables=[MaintenanceTaskLedger.__table__])
    return eng


@pytest.fixture()
def repo(engine: Engine) -> MaintenanceTaskLedgerRepository:
    """A repository bound to the throwaway engine."""
    return MaintenanceTaskLedgerRepository(engine)


def _up_section(text: str) -> str:
    """The UP section of a migration file (between ``-- UP`` and ``-- DOWN``)."""
    return text.split("-- UP", 1)[1].split("-- DOWN", 1)[0]


# ── leg 1 — upsert ──────────────────────────────────────────────────


def test_upsert_inserts_then_updates_and_keeps_unspecified_columns(repo):
    """An unspecified argument KEEPS the stored value; specified ones land."""
    repo.upsert(
        task_id="t-alpha",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_UNVERIFIED,
        attempts=1,
        first_attempted_at="2026-12-01T00:00:00+00:00",
        last_attempted_at="2026-12-01T00:00:00+00:00",
        last_error="probe timed out",
        evidence={"probe": "read-only"},
        now_iso="2026-12-01T00:00:00+00:00",
    )

    inserted = repo.get_row("t-alpha", WINDOW_ONCE)
    assert inserted is not None
    assert inserted["status"] == STATUS_UNVERIFIED
    assert inserted["attempts"] == 1
    assert inserted["evidence"] == {"probe": "read-only"}
    assert inserted["evidence_json"] == {"probe": "read-only"}
    assert inserted["completed_at"] is None
    assert inserted["created_at"] == "2026-12-01T00:00:00+00:00"

    # Second write: only status / attempts / completed_at are specified.
    repo.upsert(
        task_id="t-alpha",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_DONE,
        attempts=2,
        completed_at="2026-12-02T00:00:00+00:00",
        now_iso="2026-12-02T00:00:00+00:00",
    )

    updated = repo.get_row("t-alpha", WINDOW_ONCE)
    assert updated is not None
    assert updated["status"] == STATUS_DONE
    assert updated["attempts"] == 2
    assert updated["completed_at"] == "2026-12-02T00:00:00+00:00"
    # The unspecified columns KEPT their stored value.
    assert updated["first_attempted_at"] == "2026-12-01T00:00:00+00:00"
    assert updated["last_attempted_at"] == "2026-12-01T00:00:00+00:00"
    assert updated["last_error"] == "probe timed out"
    assert updated["evidence"] == {"probe": "read-only"}
    # created_at is stamped on INSERT only; updated_at on every write.
    assert updated["created_at"] == "2026-12-01T00:00:00+00:00"
    assert updated["updated_at"] == "2026-12-02T00:00:00+00:00"

    # The composite-PK upsert is idempotent — no duplicate row.
    assert repo.count() == 1


def test_upsert_is_idempotent_for_an_identical_write(repo):
    """Re-writing the same row never creates a second one."""
    for _ in range(3):
        repo.upsert(
            task_id="t-repeat",
            window_key="2026-12",
            task_type=TASK_TYPE_CHECK_CONFIG,
            status=STATUS_FAILED,
            last_error="boom",
            now_iso="2026-12-01T00:00:00+00:00",
        )
    assert repo.count() == 1
    assert repo.get_row("t-repeat", "2026-12")["last_error"] == "boom"


def test_upsert_defaults_attempts_to_zero_on_a_fresh_row(repo):
    """An unspecified attempt count starts at zero (the schema default)."""
    repo.upsert(
        task_id="t-fresh",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_PENDING,
        now_iso="2026-12-01T00:00:00+00:00",
    )
    assert repo.get_row("t-fresh", WINDOW_ONCE)["attempts"] == 0


def test_get_row_returns_none_for_an_unknown_row(repo):
    assert repo.get_row("t-missing", WINDOW_ONCE) is None


def test_list_rows_filters_by_task_and_orders_deterministically(repo):
    repo.upsert(
        task_id="t-list",
        window_key="2026-11",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_DONE,
        completed_at="2026-11-30T00:00:00+00:00",
        now_iso="2026-11-30T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-list",
        window_key="2026-10",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_DONE,
        completed_at="2026-10-31T00:00:00+00:00",
        now_iso="2026-10-31T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-other",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_DONE,
        completed_at="2026-12-01T00:00:00+00:00",
        now_iso="2026-12-01T00:00:00+00:00",
    )

    everything = repo.list_rows()
    assert len(everything) == 3
    windows = [row["window_key"] for row in repo.list_rows(task_id="t-list")]
    assert windows == ["2026-10", "2026-11"]
    assert repo.list_rows(task_id="t-nobody") == []


# ── leg 2 — latest_success ──────────────────────────────────────────


def test_latest_success_returns_the_greatest_completed_at_among_done_rows(repo):
    repo.upsert(
        task_id="t-beta",
        window_key="2026-10",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_DONE,
        completed_at="2026-10-31T00:00:00+00:00",
        now_iso="2026-10-31T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-beta",
        window_key="2026-11",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_DONE,
        completed_at="2026-11-30T00:00:00+00:00",
        now_iso="2026-11-30T00:00:00+00:00",
    )
    # A 'failed' row that carries a LATER completed_at must still be
    # ignored — only status='done' is a success.
    repo.upsert(
        task_id="t-beta",
        window_key="2026-12",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_FAILED,
        completed_at="2026-12-31T00:00:00+00:00",
        last_error="boom",
        now_iso="2026-12-31T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-beta",
        window_key="2026-09",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_UNVERIFIED,
        completed_at="2026-09-30T00:00:00+00:00",
        now_iso="2026-09-30T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-beta",
        window_key="2026-08",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_PENDING,
        completed_at="2026-08-31T00:00:00+00:00",
        now_iso="2026-08-31T00:00:00+00:00",
    )

    latest = repo.latest_success("t-beta")
    assert latest is not None
    assert latest["window_key"] == "2026-11"
    assert latest["completed_at"] == "2026-11-30T00:00:00+00:00"
    assert latest["status"] == STATUS_DONE


def test_latest_success_is_none_when_the_task_never_succeeded(repo):
    repo.upsert(
        task_id="t-gamma",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_FAILED,
        last_error="boom",
        now_iso="2026-12-01T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-gamma",
        window_key="2026-12",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_UNVERIFIED,
        now_iso="2026-12-02T00:00:00+00:00",
    )
    assert repo.latest_success("t-gamma") is None
    assert repo.latest_success("t-unknown") is None


def test_latest_success_skips_a_done_row_without_a_completed_at(repo):
    """A malformed 'done' row (no stamp) is not a proof."""
    repo.upsert(
        task_id="t-delta",
        window_key="2026-12",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_DONE,
        now_iso="2026-12-01T00:00:00+00:00",
    )
    assert repo.get_row("t-delta", "2026-12")["completed_at"] is None
    assert repo.latest_success("t-delta") is None


# ── leg 3 — prune ───────────────────────────────────────────────────


def test_prune_keeps_the_newest_windows_every_run_once_row_and_the_newest_success(
    repo,
):
    # A run-once row — NEVER pruned.
    repo.upsert(
        task_id="t-once",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_DONE,
        completed_at="2026-01-05T00:00:00+00:00",
        now_iso="2026-01-05T00:00:00+00:00",
    )
    # A check-config task with four windows, none of them successful.
    for window, day in (
        ("2026-01", "15"),
        ("2026-02", "15"),
        ("2026-03", "15"),
        ("2026-04", "15"),
    ):
        repo.upsert(
            task_id="t-cc",
            window_key=window,
            task_type=TASK_TYPE_CHECK_CONFIG,
            status=STATUS_FAILED,
            last_error="boom",
            now_iso=f"{window}-{day}T00:00:00+00:00",
        )
    # A check-config task whose newest SUCCESS is in its OLDEST window.
    repo.upsert(
        task_id="t-cc-success",
        window_key="2026-01",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_DONE,
        completed_at="2026-01-31T00:00:00+00:00",
        now_iso="2026-01-31T00:00:00+00:00",
    )
    for window in ("2026-02", "2026-03"):
        repo.upsert(
            task_id="t-cc-success",
            window_key=window,
            task_type=TASK_TYPE_CHECK_CONFIG,
            status=STATUS_FAILED,
            last_error="boom",
            now_iso=f"{window}-15T00:00:00+00:00",
        )

    assert repo.count() == 8

    deleted = repo.prune(keep_windows=2, now_iso="2026-05-01T00:00:00+00:00")

    # The two oldest windows of 't-cc' are gone.
    assert deleted == 3
    assert repo.get_row("t-cc", "2026-01") is None
    assert repo.get_row("t-cc", "2026-02") is None
    # The newest two survive.
    assert repo.get_row("t-cc", "2026-03") is not None
    assert repo.get_row("t-cc", "2026-04") is not None
    # The newest SUCCESSFUL row of a check-config task is never deleted,
    # even though its window fell out of the retained set.
    assert repo.get_row("t-cc-success", "2026-01") is not None
    # ... but its OTHER stale window is pruned (the protection covers
    # the newest success only).
    assert repo.get_row("t-cc-success", "2026-02") is None
    assert repo.get_row("t-cc-success", "2026-03") is not None
    # EVERY run-once row survives.
    assert repo.get_row("t-once", WINDOW_ONCE) is not None
    # count() reflects the rows.
    assert repo.count() == 5

    # A second prune with nothing left to do deletes nothing.
    assert repo.prune(keep_windows=2, now_iso="2026-05-02T00:00:00+00:00") == 0
    assert repo.count() == 5


def test_prune_never_touches_a_run_once_row_even_when_it_looks_old(repo):
    """A run-once row is spared no matter how old it is."""
    repo.upsert(
        task_id="t-old-once",
        window_key=WINDOW_ONCE,
        task_type=TASK_TYPE_RUN_ONCE,
        status=STATUS_DONE,
        completed_at="2020-01-01T00:00:00+00:00",
        now_iso="2020-01-01T00:00:00+00:00",
    )
    assert repo.prune(keep_windows=0, now_iso="2026-05-01T00:00:00+00:00") == 0
    assert repo.get_row("t-old-once", WINDOW_ONCE) is not None
    assert repo.count() == 1


def test_prune_spares_a_row_written_after_the_reference_instant(repo):
    """A row written AFTER now_iso is not pruned (concurrent writer)."""
    repo.upsert(
        task_id="t-future",
        window_key="2026-01",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_FAILED,
        last_error="boom",
        now_iso="2026-05-01T00:00:00+00:00",
    )
    repo.upsert(
        task_id="t-future",
        window_key="2026-02",
        task_type=TASK_TYPE_CHECK_CONFIG,
        status=STATUS_FAILED,
        last_error="boom",
        now_iso="2026-05-01T00:00:00+00:00",
    )
    # The reference instant is OLDER than the rows -> both are spared.
    assert repo.prune(keep_windows=1, now_iso="2026-04-01T00:00:00+00:00") == 0
    assert repo.count() == 2


# ── leg 4 — migration / mirror sanity ───────────────────────────────


def test_migration_file_exists_and_names_the_table():
    assert MIGRATION.is_file()
    text = MIGRATION.read_text(encoding="utf-8")
    assert "maintenance_task_ledger" in text
    # The file name carries the YYYYMMDD_HHMMSS prefix the runner parses.
    assert re.match(r"^\d{8}_\d{6}_create_maintenance_task_ledger\.sql$", MIGRATION.name)


def test_every_create_in_the_migration_carries_if_not_exists():
    """A bare CREATE raises 'already exists' and the runner swallows it."""
    up = _up_section(MIGRATION.read_text(encoding="utf-8"))
    creates = [
        line.strip()
        for line in up.splitlines()
        if line.strip().upper().startswith("CREATE ")
    ]
    assert creates, "the UP section declares no CREATE statement"
    for statement in creates:
        assert "IF NOT EXISTS" in statement.upper(), statement


def test_index_names_match_the_model_byte_for_byte():
    """The house index-parity contract (3-site lockstep)."""
    model_indexes = {index.name for index in MaintenanceTaskLedger.__table__.indexes}
    assert model_indexes == EXPECTED_INDEX_NAMES

    up = _up_section(MIGRATION.read_text(encoding="utf-8"))
    sql_indexes = set(
        re.findall(r"CREATE INDEX IF NOT EXISTS\s+(\w+)", up, re.IGNORECASE)
    )
    assert sql_indexes == EXPECTED_INDEX_NAMES


def test_migration_columns_match_the_model():
    """Column parity between the .sql record and the model."""
    up = _up_section(MIGRATION.read_text(encoding="utf-8"))
    create = re.search(
        r"CREATE TABLE IF NOT EXISTS maintenance_task_ledger\s*\((.*?)\);",
        up,
        re.DOTALL | re.IGNORECASE,
    )
    assert create, "could not parse the CREATE TABLE statement"
    body = create.group(1)
    sql_columns = {
        match.group(1)
        for match in re.finditer(r"^\s{4}(\w+)\s+(TEXT|INTEGER|JSON)\b", body, re.MULTILINE)
    }
    assert sql_columns == EXPECTED_COLUMNS

    model_columns = {column.name for column in MaintenanceTaskLedger.__table__.columns}
    assert model_columns == EXPECTED_COLUMNS


def test_migration_has_a_down_section_and_no_trailing_comment_semicolon():
    text = MIGRATION.read_text(encoding="utf-8")
    assert "-- UP" in text
    assert "-- DOWN" in text
    down = text.split("-- DOWN", 1)[1]
    assert "DROP TABLE IF EXISTS maintenance_task_ledger" in down
    # The runner splits on ';' AFTER stripping full-line comments — a
    # semicolon inside an INLINE (trailing) comment corrupts the split.
    for line in text.splitlines():
        if line.lstrip().startswith("--"):
            continue
        assert not re.search(r";.*--", line), f"trailing-comment semicolon: {line!r}"


def test_model_is_registered_before_create_all():
    """The registration seam — a missing import means no table on PG."""
    import daemon.repositories  # noqa: F401

    assert "maintenance_task_ledger" in SQLModel.metadata.tables

    init_source = (REPO_ROOT / "daemon" / "repositories" / "__init__.py").read_text(
        encoding="utf-8"
    )
    assert (
        "from .maintenance_task_ledger.models import MaintenanceTaskLedger"
        in init_source
    )
    assert "MaintenanceTaskLedgerRepository" in init_source


def test_factory_builds_the_repository_from_an_engine():
    engine = create_engine("sqlite://")
    repo = create_maintenance_task_ledger_repository(
        engine=engine, create_tables=False
    )
    assert isinstance(repo, MaintenanceTaskLedgerRepository)
    assert repo.engine is engine


def test_created_table_carries_the_composite_primary_key(engine):
    inspector = inspect(engine)
    assert "maintenance_task_ledger" in inspector.get_table_names()
    pk = inspector.get_pk_constraint("maintenance_task_ledger")
    assert set(pk["constrained_columns"]) == {"task_id", "window_key"}
    index_names = {
        index["name"]
        for index in inspector.get_indexes("maintenance_task_ledger")
    }
    assert index_names == EXPECTED_INDEX_NAMES


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        text(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=:n"
        ),
        {"n": table_name},
    ).fetchone()
    return bool(row[0])


# ── leg 5 — real MigrationRunner round-trip ──────────────────────────


def test_migration_round_trips_through_the_real_runner(tmp_path):
    """The .sql is a real migration: apply → idempotent re-apply →
    rollback → re-apply, all through the real MigrationRunner."""
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    shutil.copy2(MIGRATION, migrations_dir / MIGRATION.name)

    engine = create_engine(f"sqlite:///{tmp_path / 'scratch.db'}")
    try:
        runner = MigrationRunner(engine, migrations_dir=migrations_dir)
        version = "20261206_013000"

        # (1) before apply the table is absent
        with engine.connect() as conn:
            assert not _table_exists(conn, "maintenance_task_ledger")

        # (2) apply => table exists (and the 3 named indexes)
        applied = runner.run_pending_migrations()
        assert applied == [version]
        with engine.connect() as conn:
            assert _table_exists(conn, "maintenance_task_ledger")
            index_names = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT name FROM sqlite_master WHERE type='index' "
                        "AND tbl_name='maintenance_task_ledger'"
                    )
                ).fetchall()
            }
            assert EXPECTED_INDEX_NAMES.issubset(index_names)

        # (3) second apply is idempotent
        second = runner.run_pending_migrations()
        assert second == []
        with engine.connect() as conn:
            assert _table_exists(conn, "maintenance_task_ledger")
            rows = conn.execute(
                text(
                    "SELECT count(*) FROM schema_migrations WHERE version=:v"
                ),
                {"v": version},
            ).fetchone()
            assert rows[0] == 1

        # (4) rollback => table gone
        runner.rollback_migration(version)
        with engine.connect() as conn:
            assert not _table_exists(conn, "maintenance_task_ledger")

        # (5) re-apply => table back
        applied_again = runner.run_pending_migrations()
        assert applied_again == [version]
        with engine.connect() as conn:
            assert _table_exists(conn, "maintenance_task_ledger")
    finally:
        engine.dispose()
