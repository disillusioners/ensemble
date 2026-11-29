"""AC-L2 — the A-ledger create migration is idempotent and lint-clean.

Uses the REAL :class:`MigrationRunner` against a scratch SQLite engine
with ONLY this migration present in a temporary migrations directory —
no live DB and no ambient ``POSTGRES_*`` variables.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from daemon.migrations.runner import MigrationRunner
from daemon.repositories.husk_recovery.models import (
    HUSK_LEDGER_CLASSIFICATIONS,
    HUSK_LEDGER_KINDS,
)

MIGRATION_PATH = (
    Path(__file__).resolve().parents[4]
    / "daemon"
    / "migrations"
    / "versions"
    / "20261128_132500_create_husk_recovery_ledger.sql"
)
VERSION = "20261128_132500"


@pytest.fixture()
def scratch_runner(tmp_path):
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    (migrations_dir / MIGRATION_PATH.name).write_text(
        MIGRATION_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )
    engine = create_engine("sqlite://")
    runner = MigrationRunner(engine, migrations_dir=migrations_dir)
    runner.ensure_migrations_table()
    return runner, engine


def _parse_check_set(sql: str, column: str) -> frozenset[str]:
    match = re.search(
        rf"CHECK\s*\(\s*{column}\s+IN\s*\(([^)]*)\)\s*\)", sql, re.IGNORECASE
    )
    assert match, f"no table-level CHECK for {column}"
    return frozenset(re.findall(r"'([^']+)'", match.group(1)))


def test_migration_file_exists_with_unique_timestamp_prefix():
    assert MIGRATION_PATH.is_file()
    matches = list(MIGRATION_PATH.parent.glob(f"{VERSION}_*.sql"))
    assert matches == [MIGRATION_PATH]


def test_up_applies_on_empty_schema_and_again(scratch_runner):
    runner, engine = scratch_runner
    migration = runner.discover_migrations()[0]
    runner.apply_migration(migration)
    # Clear the runner's ledger row so the second apply actually
    # executes the UP SQL again on an already-migrated schema.
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM schema_migrations WHERE version = :v"), {"v": VERSION})
    runner.apply_migration(migration)
    inspector = inspect(engine)
    assert "husk_recovery_ledger" in inspector.get_table_names()
    index_names = {index["name"] for index in inspector.get_indexes("husk_recovery_ledger")}
    assert {
        "idx_husk_recovery_instance_created",
        "idx_husk_recovery_kind_created",
        "uq_husk_recovery_idempotency_key",
    } <= index_names
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO husk_recovery_ledger "
                "(id, created_at, kind, actor) VALUES ('row-1', '2026-11-28T00:00:00+00:00', 'loss', 'intake')"
            )
        )


def test_raw_up_sql_is_idempotent_without_runner_swallow():
    """Execute UP SQL directly — the runner swallows 'already exists'.

    M-L2 (drop ``IF NOT EXISTS`` from the CREATE) must RED here: the
    runner's idempotent-skip branch would otherwise mask it.
    """
    from daemon.migrations.runner import MigrationFile

    up_sql = MigrationFile.parse(MIGRATION_PATH).up_sql
    statements = [
        line
        for line in (
            statement.strip()
            for statement in "\n".join(
                ln for ln in up_sql.splitlines() if not ln.lstrip().startswith("--")
            ).split(";")
        )
        if line
    ]
    engine = create_engine("sqlite://")
    for _ in range(2):
        with engine.begin() as conn:
            for statement in statements:
                conn.execute(text(statement))


def test_down_drops_indexes_then_table_and_up_reapplies(scratch_runner):
    runner, engine = scratch_runner
    migration = runner.discover_migrations()[0]
    runner.apply_migration(migration)
    runner.rollback_migration(VERSION)
    assert "husk_recovery_ledger" not in inspect(engine).get_table_names()
    runner.apply_migration(migration)
    assert "husk_recovery_ledger" in inspect(engine).get_table_names()


def test_only_the_marker_line_begins_with_down():
    for line in MIGRATION_PATH.read_text(encoding="utf-8").splitlines():
        if re.match(r"^--\s*DOWN", line):
            assert line.strip() == "-- DOWN", f"stray DOWN-prefixed line: {line!r}"


def test_no_semicolon_before_inline_comment():
    for line in MIGRATION_PATH.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("--"):
            continue
        assert not re.search(r";.*--", line), f"trailing-comment semicolon: {line!r}"


def test_check_vocabularies_match_the_model_constants():
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert _parse_check_set(sql, "kind") == frozenset(HUSK_LEDGER_KINDS)
    assert _parse_check_set(sql, "classification") == frozenset(
        HUSK_LEDGER_CLASSIFICATIONS
    )
    assert len(HUSK_LEDGER_KINDS) == 8
    assert len(HUSK_LEDGER_CLASSIFICATIONS) == 18
    assert "HELD_USER_ORIGIN" not in HUSK_LEDGER_CLASSIFICATIONS


def test_model_table_args_checks_match_the_migration_sets():
    """Extend the .sql-equality pin to the MODEL surface (PG create_all).

    A drift between the module constants and the model's declared
    CHECKs would otherwise escape the pin above — the constants are
    what this test reads, but ``create_all`` emits the model's
    ``__table_args__``. Pin both against the migration's sets.
    """
    import re

    from sqlalchemy import CheckConstraint

    from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    model_checks = {
        c.name: str(c.sqltext)
        for c in HuskRecoveryLedger.__table__.constraints
        if isinstance(c, CheckConstraint)
    }
    assert set(model_checks) == {
        "ck_husk_recovery_kind",
        "ck_husk_recovery_classification",
    }
    for column in ("kind", "classification"):
        m = re.search(
            rf"{column}\s+IN\s*\(([^)]*)\)", model_checks[f"ck_husk_recovery_{column}"]
        )
        assert m, f"model CHECK for {column} has no IN list"
        assert frozenset(re.findall(r"'([^']+)'", m.group(1))) == _parse_check_set(
            sql, column
        )


def test_unknown_kind_and_classification_refused_by_migration_schema(scratch_runner):
    runner, engine = scratch_runner
    runner.apply_migration(runner.discover_migrations()[0])
    base = (
        "INSERT INTO husk_recovery_ledger (id, created_at, kind, classification) "
        "VALUES ('{id}', '2026-11-28T00:00:00+00:00', '{kind}', {classification})"
    )
    for row_id, kind, classification in (
        ("bad-kind", "unknown", "NULL"),
        ("retired-class", "observed", "'HELD_USER_ORIGIN'"),
    ):
        with pytest.raises(Exception):
            with engine.begin() as conn:
                conn.execute(
                    text(base.format(id=row_id, kind=kind, classification=classification))
                )
    with engine.begin() as conn:
        conn.execute(
            text(
                base.format(
                    id="null-class-ok", kind="loss", classification="NULL"
                )
            )
        )
