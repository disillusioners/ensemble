"""Board migration — the REAL ``MigrationRunner`` lifecycle (ari-tools P1).

This file is the RUNNER-lifecycle counterpart to
``tests/migration/test_board_index_parity.py``:

* the parity file pins the THREE index sites (the model
  ``__table_args__`` / the ``.sql`` / the expected set) and applies the
  ``.sql`` VERBATIM as raw SQL;
* THIS file drives the REAL
  :class:`daemon.migrations.runner.MigrationRunner` — a real
  SQLAlchemy engine, the real ``schema_migrations`` ledger, the real
  ``run_pending_migrations`` / ``rollback_migration`` calls. No service
  mocks, no monkeypatching of the runner, no fake ledger.

What it proves:

(a) BOOT-ORDER FIDELITY — ``SQLModel.metadata.create_all`` FIRST and
    the runner AFTER it (the real daemon boot order, pinned in
    ``daemon/manager.py``). The apply must SUCCEED and must leave a
    ledger row for ``20261020_060000``, the three board tables, and
    exactly the six declared board indexes — and no auto-named ``ix_*``
    index on any board table;
(b) IDEMPOTENCY — a second ``run_pending_migrations()`` is a no-op: no
    error, no second ledger row, no index drift;
(c) ROLLBACK — ``rollback_migration('20261020_060000')`` executes the
    ``-- DOWN`` section: the three tables AND the six indexes are gone,
    the ledger row is removed, and the ``schema_migrations`` ledger
    table itself survives;
(d) ROUND-TRIP — a re-apply after the rollback brings every object
    back, and the re-created schema still matches the models
    column-for-column (after the rollback the tables are created BY THE
    ``.sql``, not by ``create_all`` — so this is a real parity proof);
(e) the FULL migration dir cannot reach the board file on SQLite, and
    the reason is PRE-EXISTING, not the board file.
(f) the SEPARATE quick-ref ALTER migration — the apply adds the two
    quick-ref columns to an ALREADY EXISTING ``board_items`` table, the
    runner TOLERATES "duplicate column name" (the real boot order is
    ``create_all`` FIRST, so the ADD COLUMN hits the columns the model
    already created — that must never fail the boot) while "no such
    table" is NOT tolerated for an ALTER, and the ``-- DOWN`` section
    drops them again (only where the SQLite engine can honour
    DROP COLUMN). The board schema is now TWO migrations, so every
    rollback here runs NEWEST-FIRST: a rollback clears only the ledger
    row of the version it rolls back, and a surviving ALTER row would
    make the re-apply skip the ALTER and leave the columns missing.

WHY A SCOPED MIGRATIONS DIR FOR (a)-(d)
---------------------------------------
The apply/rollback lifecycle runs the runner over a migrations dir that
contains ONLY the board ``.sql`` (a byte-identical copy under
``tmp_path``). Reason: the FULL dir cannot reach the board file on
SQLite, because TWO pre-existing defects sit in FRONT of it:

* ``20260714_000001_widen_job_queue_type_constraint.sql`` —
  ``ALTER TABLE ... DROP CONSTRAINT IF EXISTS`` is a SQLite SYNTAX
  error (SQLite has no ``DROP CONSTRAINT``); it aborts the whole run;
* the DUPLICATE version prefix ``20261018_000001`` — two files share
  the prefix and ``schema_migrations.version`` is a PRIMARY KEY, so the
  second INSERT raises ``IntegrityError: UNIQUE constraint failed``.

Both are PRE-EXISTING and are NOT board defects — they reproduce with
the board file absent (see ``TestFullMigrationDirReality``, which
asserts exactly that: the run dies BEFORE the board file is reached and
the board version never lands in the ledger).

``TestFullMigrationDirReality`` additionally proves the POSITIVE case in
the FULL dir: with the two known blockers ledger-pre-marked (the
documented workaround — a ledger row with a ``skip_reason``, which makes
the runner skip that version forever), the board file applies cleanly
inside the real 96-migration sequence.

SAFETY FENCE: every database is a FRESH file directly under pytest's
``tmp_path`` — no HOME-derived, live or service-shaped path is ever
resolved, and no live database is written. The fence is asserted in
:func:`_fresh_engine`, not merely intended.
"""

from __future__ import annotations

import datetime
import shutil
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlmodel import SQLModel

# Importing the board models registers the three board tables (and the
# ``projects`` table the ``project_id`` FK points at) on
# ``SQLModel.metadata`` — the same late-import the daemon boot performs
# in ``daemon/manager.py`` BEFORE ``create_all``.
from daemon.migrations.runner import MigrationError, MigrationRunner
from daemon.models.board import BoardItem, BoardItemTag, BoardNote
from daemon.repositories.project.models import Project  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[2]
BOARD_MIGRATION = (
    REPO_ROOT
    / "daemon/migrations/versions/20261020_060000_create_board_tables.sql"
)
BOARD_VERSION = "20261020_060000"

#: The quick-ref columns arrive through a SEPARATE ALTER migration — a
#: second migration over an ALREADY EXISTING ``board_items`` table.
QUICK_REF_MIGRATION = (
    REPO_ROOT
    / "daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql"
)
QUICK_REF_VERSION = "20270102_120000"

#: The two columns the quick-ref ALTER migration adds.
QUICK_REF_COLUMNS = ("quick_ref_job_id", "quick_ref_instance_id")

#: SQLite gained ``ALTER TABLE ... DROP COLUMN`` in 3.35.0 — the same
#: floor the quick-ref ALTER file declares as its ``PRECONDITION``. The
#: rollback path is asserted only where the engine can honour it.
_SQLITE_VERSION = tuple(
    int(part) for part in sqlite3.sqlite_version.split(".")[:2]
)
SQLITE_SUPPORTS_DROP_COLUMN = _SQLITE_VERSION >= (3, 35)

#: The three board tables of phase1-plan §4.1.
BOARD_TABLES = ("board_items", "board_notes", "board_item_tags")

#: The six declared board indexes — the expectation this file asserts
#: against. The lockstep with the model and with the ``.sql`` is
#: re-verified AT RUNTIME below (not merely assumed), so a drift in
#: either of the other two sites turns this file RED too.
EXPECTED_INDEXES: dict[str, tuple[str, list[str]]] = {
    "idx_board_items_status_updated": (
        "board_items",
        ["status", "updated_at"],
    ),
    "idx_board_items_updated_at": ("board_items", ["updated_at"]),
    "idx_board_items_project_id": ("board_items", ["project_id"]),
    "idx_board_items_due_at": ("board_items", ["due_at"]),
    "idx_board_notes_item_id_ts": ("board_notes", ["item_id", "ts"]),
    "idx_board_item_tags_tag_item": (
        "board_item_tags",
        ["tag", "item_id"],
    ),
}

#: SQLite materialises an implicit index for every PRIMARY KEY that is
#: not an INTEGER rowid alias. Two board tables qualify: ``board_items``
#: (TEXT PK) and ``board_item_tags`` (composite PK ``(item_id, tag)``).
#: These are SQLite INTERNALS, not declared indexes, so they are counted
#: separately from the six — the accounting is explicit rather than a
#: silent filter.
SQLITE_INTERNAL_INDEX_PREFIX = "sqlite_autoindex_"
EXPECTED_SQLITE_INTERNAL_INDEXES = {
    "sqlite_autoindex_board_items_1",
    "sqlite_autoindex_board_item_tags_1",
}

#: The PRE-EXISTING SQLite blockers that sit in front of the board file
#: in the full migration dir. Documented in the module docstring.
KNOWN_SQLITE_BLOCKERS = {
    "20260714_000001": (
        "ALTER TABLE ... DROP CONSTRAINT IF EXISTS is invalid on SQLite"
    ),
    "20261018_000001": (
        "duplicate migration version prefix -> UNIQUE constraint on "
        "schema_migrations.version"
    ),
}


# ── helpers ──────────────────────────────────────────────────────────────


def _fresh_engine(tmp_path: Path, name: str) -> Engine:
    """Create an engine on a FRESH sqlite file directly under ``tmp_path``.

    The fence is ASSERTED, not merely intended: the file must not exist
    yet and must sit directly in the pytest tmp dir (never a HOME-derived
    or live-shaped path).
    """
    tmp_root = tmp_path.resolve()
    db_path = tmp_root / name
    assert db_path.parent == tmp_root, f"fence violation: {db_path}"
    assert db_path.suffix == ".db", f"fence violation: {db_path}"
    assert not db_path.exists(), f"fence violation: {db_path} already exists"
    return create_engine(f"sqlite:///{db_path}")


def _board_table_names(conn) -> set[str]:
    rows = conn.execute(
        text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('board_items','board_notes','board_item_tags')"
        )
    ).fetchall()
    return {row[0] for row in rows}


def _board_index_names(conn) -> set[str]:
    """Every index row in ``sqlite_master`` that belongs to a board table.

    ``tbl_name`` is the OWNING TABLE, so this picks up both the six
    declared ``idx_*`` indexes AND SQLite's internal ``sqlite_autoindex_*``
    primary-key indexes.
    """
    rows = conn.execute(
        text(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name IN "
            "('board_items','board_notes','board_item_tags')"
        )
    ).fetchall()
    return {row[0] for row in rows}


def _split_board_indexes(names: set[str]) -> tuple[set[str], set[str]]:
    """Split board index names into (declared, sqlite_internal)."""
    declared = {n for n in names if not n.startswith(SQLITE_INTERNAL_INDEX_PREFIX)}
    internal = {n for n in names if n.startswith(SQLITE_INTERNAL_INDEX_PREFIX)}
    return declared, internal


def _ledger_versions(conn) -> list[str]:
    rows = conn.execute(
        text("SELECT version FROM schema_migrations ORDER BY version")
    ).fetchall()
    return [row[0] for row in rows]


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        text(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=:n"
        ),
        {"n": table_name},
    ).fetchone()
    return bool(row[0])


def _table_columns(conn, table_name: str) -> list[str]:
    rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    return [row[1] for row in rows]


def _rollback_board_newest_first(runner: MigrationRunner) -> None:
    """Roll the board migrations back NEWEST-FIRST.

    The quick-ref ALTER must go FIRST: a rollback clears only the ledger
    row of the version being rolled back, so a surviving ALTER row would
    make the next ``run_pending_migrations()`` skip it — and the
    re-created table would never get the two columns back.
    """
    runner.rollback_migration(QUICK_REF_VERSION)
    runner.rollback_migration(BOARD_VERSION)


def _model_indexes() -> dict[str, tuple[str, list[str]]]:
    declared: dict[str, tuple[str, list[str]]] = {}
    for model in (BoardItem, BoardNote, BoardItemTag):
        table = model.__table__
        for index in table.indexes:
            declared[index.name] = (
                table.name,
                [col.name for col in index.columns],
            )
    return declared


def _sql_declared_indexes() -> dict[str, tuple[str, list[str]]]:
    """Parse the ``CREATE INDEX`` statements out of the ``.sql`` UP section.

    Split the way the RUNNER splits (strip full-line ``--`` comments,
    then split on ``;``) so the parse reflects what the runner executes.
    """
    import re

    content = BOARD_MIGRATION.read_text(encoding="utf-8")
    up_match = re.search(
        r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", content, re.DOTALL
    )
    assert up_match, "the board migration has no -- UP section"
    code = "\n".join(
        line
        for line in up_match.group(1).splitlines()
        if not line.lstrip().startswith("--")
    )
    declared: dict[str, tuple[str, list[str]]] = {}
    for stmt in (s.strip() for s in code.split(";") if s.strip()):
        match = re.match(
            r"CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+(\S+)\s+ON\s+(\S+)\s*\(([^)]*)\)",
            stmt,
            re.IGNORECASE,
        )
        if not match:
            continue
        name, table, columns = match.groups()
        declared[name] = (table, [c.strip() for c in columns.split(",")])
    return declared


def _premark_known_blockers(engine: Engine) -> None:
    """Ledger-pre-mark the TWO known pre-existing SQLite blockers.

    The documented workaround for them is a ledger row carrying a
    ``skip_reason``: the runner then never re-fires that version. This
    is scaffolding AROUND the board file — it changes nothing in the
    board migration itself.
    """
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with engine.begin() as conn:
        for version, reason in KNOWN_SQLITE_BLOCKERS.items():
            conn.execute(
                text(
                    "INSERT INTO schema_migrations "
                    "(version, name, applied_at, execution_time_ms, checksum, "
                    " precondition, skip_reason) "
                    "VALUES (:v, :n, :a, 0, NULL, NULL, :s)"
                ),
                {
                    "v": version,
                    "n": f"pre-marked {version}",
                    "a": stamp,
                    "s": f"pre-marked (known pre-existing blocker): {reason}",
                },
            )


# ── fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture
def scoped_migrations_dir(tmp_path: Path) -> Path:
    """A migrations dir holding the board ``.sql`` files (byte-identical copies).

    BOTH board migrations live here: the CREATE file and the quick-ref
    ALTER file. The runner applies them in VERSION order (the base
    first, then the ALTER), so the ALTER always lands on a table the
    CREATE already made.

    The ALTER file arrives with the schema module — on a branch that
    does not carry it yet the file is simply absent from the dir, and
    the assertions that need it fail loudly (never a silent skip).
    """
    target = tmp_path / "migrations"
    target.mkdir()
    shutil.copy2(BOARD_MIGRATION, target / BOARD_MIGRATION.name)
    if QUICK_REF_MIGRATION.exists():
        shutil.copy2(QUICK_REF_MIGRATION, target / QUICK_REF_MIGRATION.name)
    return target


@pytest.fixture
def booted_engine(tmp_path: Path) -> Engine:
    """A sqlite engine whose schema was built by ``create_all`` (boot order)."""
    engine = _fresh_engine(tmp_path, "board_boot.db")
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def scratch_engine(tmp_path: Path) -> Engine:
    """A sqlite engine with NO schema at all (no ``create_all``)."""
    return _fresh_engine(tmp_path, "board_scratch.db")


@pytest.fixture
def scoped_runner(booted_engine: Engine, scoped_migrations_dir: Path) -> MigrationRunner:
    """A runner over the REAL engine, discovering only the board ``.sql``."""
    return MigrationRunner(booted_engine, migrations_dir=scoped_migrations_dir)


def _scoped_quick_ref_migrations_dir(tmp_path: Path) -> Path:
    """A migrations dir holding ONLY the quick-ref ALTER ``.sql``.

    The file is copied byte-identically (as the board file is) so the
    runner parses the REAL file. The helper is called from the test
    BODY: the file belongs to the schema module, so its ABSENCE is a
    FAILURE of the test that needs it (never a silent skip, never a
    fixture-setup error).
    """
    if not QUICK_REF_MIGRATION.exists():
        pytest.fail(
            f"the quick-ref ALTER migration is missing: {QUICK_REF_MIGRATION}"
        )
    target = tmp_path / "migrations_quick_ref"
    target.mkdir()
    shutil.copy2(QUICK_REF_MIGRATION, target / QUICK_REF_MIGRATION.name)
    return target


@pytest.fixture
def board_schema_engine(tmp_path: Path) -> Engine:
    """An engine whose board tables were created BY THE CREATE ``.sql``.

    ``create_all`` is deliberately NOT used here: once the MODEL
    carries the two quick-ref columns, ``create_all`` would create
    them and the ALTER would have nothing left to add. Building the
    schema from the CREATE ``.sql`` keeps the ADD COLUMN path real —
    and it is the same schema the ALTER migration is designed for.
    """
    engine = _fresh_engine(tmp_path, "board_quick_ref_target.db")
    create_only_dir = tmp_path / "migrations_create_only"
    create_only_dir.mkdir()
    shutil.copy2(BOARD_MIGRATION, create_only_dir / BOARD_MIGRATION.name)
    MigrationRunner(
        engine, migrations_dir=create_only_dir
    ).run_pending_migrations()
    return engine


# ── the 3-site lockstep, re-verified at runtime ─────────────────────────


class TestRuntimeLockstep:
    """The expectation this file asserts against must still agree with
    the OTHER two index sites — the models (the canonical PG source) and
    the ``.sql`` (the SQLite persistent record)."""

    def test_the_models_still_declare_exactly_the_six_indexes(self):
        assert _model_indexes() == EXPECTED_INDEXES

    def test_the_sql_still_declares_exactly_the_six_indexes(self):
        assert _sql_declared_indexes() == EXPECTED_INDEXES


# ── (a) apply in the real boot order ─────────────────────────────────────


class TestBoardMigrationApply:
    def test_apply_records_the_ledger_row(self, scoped_runner: MigrationRunner):
        applied = scoped_runner.run_pending_migrations()
        assert applied == [BOARD_VERSION, QUICK_REF_VERSION]

        with scoped_runner.engine.connect() as conn:
            versions = _ledger_versions(conn)
        assert BOARD_VERSION in versions
        assert versions.count(BOARD_VERSION) == 1
        assert QUICK_REF_VERSION in versions
        assert versions.count(QUICK_REF_VERSION) == 1

    def test_apply_leaves_the_three_board_tables(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        scoped_runner.run_pending_migrations()
        with booted_engine.connect() as conn:
            assert _board_table_names(conn) == set(BOARD_TABLES)

    def test_apply_leaves_exactly_the_six_declared_board_indexes(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        scoped_runner.run_pending_migrations()
        with booted_engine.connect() as conn:
            declared, internal = _split_board_indexes(_board_index_names(conn))

        assert declared == set(EXPECTED_INDEXES)
        assert len(declared) == 6
        # No auto-named (``ix_*``) index on any board table.
        assert not any(name.startswith("ix_") for name in declared | internal)
        # The two extra sqlite_master rows are SQLite's INTERNAL
        # primary-key indexes (TEXT PK on board_items, composite PK on
        # board_item_tags) — counted separately, never silently dropped.
        assert internal == EXPECTED_SQLITE_INTERNAL_INDEXES

    def test_the_sql_creates_the_schema_on_its_own_without_create_all(
        self, scoped_migrations_dir: Path, scratch_engine: Engine
    ):
        """The file is NOT a no-op: with no ``create_all`` it creates the
        three tables and the six indexes from nothing."""
        runner = MigrationRunner(scratch_engine, migrations_dir=scoped_migrations_dir)
        applied = runner.run_pending_migrations()
        assert applied == [BOARD_VERSION, QUICK_REF_VERSION]

        with scratch_engine.connect() as conn:
            assert _board_table_names(conn) == set(BOARD_TABLES)
            declared, internal = _split_board_indexes(_board_index_names(conn))
        assert declared == set(EXPECTED_INDEXES)
        assert internal == EXPECTED_SQLITE_INTERNAL_INDEXES


# ── (b) idempotency ──────────────────────────────────────────────────────


class TestBoardMigrationIdempotency:
    def test_a_second_run_is_a_no_op(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        scoped_runner.run_pending_migrations()
        second = scoped_runner.run_pending_migrations()
        assert second == [], "the second run re-applied the migration"

        with booted_engine.connect() as conn:
            versions = _ledger_versions(conn)
            declared, _ = _split_board_indexes(_board_index_names(conn))

        assert versions.count(BOARD_VERSION) == 1
        assert declared == set(EXPECTED_INDEXES)


# ── (c) rollback ─────────────────────────────────────────────────────────


class TestBoardMigrationRollback:
    def test_rollback_drops_every_board_object_and_the_ledger_row(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        """The board schema is TWO migrations — the CREATE and the
        quick-ref ALTER — so it is rolled back as a unit, NEWEST-FIRST
        (the ALTER's DOWN drops the two columns while the table still
        exists; the base's DOWN then drops the tables and indexes)."""
        scoped_runner.run_pending_migrations()
        _rollback_board_newest_first(scoped_runner)

        with booted_engine.connect() as conn:
            assert _board_table_names(conn) == set(), (
                "the rollback left board tables behind"
            )
            assert _board_index_names(conn) == set(), (
                "the rollback left board indexes behind"
            )
            versions = _ledger_versions(conn)
            assert BOARD_VERSION not in versions
            assert QUICK_REF_VERSION not in versions
            # The ledger TABLE itself survives the rollback.
            assert _table_exists(conn, "schema_migrations")

    def test_rolling_back_the_base_alone_leaves_the_alter_ledger_row(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        """WHY newest-first is REQUIRED: a rollback clears only the
        ledger row of the version it rolls back. Rolling back the base
        alone leaves the ALTER's row behind — and the next run would
        then SKIP the ALTER, so the re-created table would never get the
        two columns back."""
        scoped_runner.run_pending_migrations()
        scoped_runner.rollback_migration(BOARD_VERSION)

        with booted_engine.connect() as conn:
            versions = _ledger_versions(conn)
            assert BOARD_VERSION not in versions
            assert QUICK_REF_VERSION in versions, (
                "the ALTER's ledger row survived the base's rollback — "
                "that is exactly why the board schema is rolled back "
                "newest-first"
            )

    def test_rollback_of_an_unknown_version_raises(
        self, scoped_runner: MigrationRunner
    ):
        with pytest.raises(MigrationError):
            scoped_runner.rollback_migration("19700101_000000")


# ── (d) round-trip ───────────────────────────────────────────────────────


class TestBoardMigrationRoundTrip:
    def test_reapply_after_rollback_restores_every_object(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        scoped_runner.run_pending_migrations()
        _rollback_board_newest_first(scoped_runner)

        applied = scoped_runner.run_pending_migrations()
        assert applied == [BOARD_VERSION, QUICK_REF_VERSION]

        with booted_engine.connect() as conn:
            assert _board_table_names(conn) == set(BOARD_TABLES)
            declared, internal = _split_board_indexes(_board_index_names(conn))
            versions = _ledger_versions(conn)

        assert declared == set(EXPECTED_INDEXES)
        assert internal == EXPECTED_SQLITE_INTERNAL_INDEXES
        assert versions.count(BOARD_VERSION) == 1
        assert versions.count(QUICK_REF_VERSION) == 1

    def test_the_reapplied_schema_still_matches_the_models(
        self, scoped_runner: MigrationRunner, booted_engine: Engine
    ):
        """After the rollback the tables are created BY the ``.sql`` (not
        by ``create_all``), so their columns must still match the models
        column-for-column — INCLUDING the two quick-ref columns.

        That is exactly why the rollback is NEWEST-FIRST: it clears the
        ALTER's ledger row, so the re-apply re-runs the CREATE and then
        the ALTER, and the two columns come back. A base-only rollback
        would leave the ALTER row behind, the re-apply would skip it,
        and this parity assertion would be red (see
        ``test_rolling_back_the_base_alone_leaves_the_alter_ledger_row``).
        """
        scoped_runner.run_pending_migrations()
        _rollback_board_newest_first(scoped_runner)
        scoped_runner.run_pending_migrations()

        with booted_engine.connect() as conn:
            for model in (BoardItem, BoardNote, BoardItemTag):
                table = model.__table__
                expected = {col.name for col in table.columns}
                actual = set(_table_columns(conn, table.name))
                assert actual == expected, (
                    f"{table.name} was re-created by the .sql with a "
                    f"different column set: {sorted(actual)} != "
                    f"{sorted(expected)}"
                )


# ── (f) the quick-ref ALTER migration ────────────────────────────────────


class TestQuickRefAlterMigration:
    """The SEPARATE ALTER migration that adds the two quick-ref columns.

    The two columns arrive through their own ``.sql`` file, so the
    runner lifecycle has to survive a SECOND migration over an
    ALREADY EXISTING ``board_items`` table:

    * the apply brings BOTH columns onto the table;
    * the runner TOLERATES "duplicate column name" — the real boot
      order is ``create_all`` FIRST (which creates the columns from
      the model) and the runner AFTER it, so the ADD COLUMN hits an
      existing column and must NOT fail the boot;
    * the ``-- DOWN`` section drops them again.
    """

    def test_the_alter_migration_file_exists(self):
        assert QUICK_REF_MIGRATION.exists(), (
            f"the quick-ref ALTER migration is missing: {QUICK_REF_MIGRATION}"
        )

    def test_apply_adds_both_columns_to_an_existing_board_items_table(
        self,
        tmp_path: Path,
        board_schema_engine: Engine,
    ):
        runner = MigrationRunner(
            board_schema_engine,
            migrations_dir=_scoped_quick_ref_migrations_dir(tmp_path),
        )
        with board_schema_engine.connect() as conn:
            before = _table_columns(conn, "board_items")
        assert not set(QUICK_REF_COLUMNS) & set(before), (
            "the fixture table already carries the quick-ref columns — "
            "the ADD COLUMN path would not be exercised"
        )

        applied = runner.run_pending_migrations()
        assert applied == [QUICK_REF_VERSION]

        with board_schema_engine.connect() as conn:
            after = _table_columns(conn, "board_items")
            versions = _ledger_versions(conn)
        assert set(QUICK_REF_COLUMNS) <= set(after), (
            f"the ALTER did not add the quick-ref columns: {after}"
        )
        assert QUICK_REF_VERSION in versions

    def test_the_runner_tolerates_a_duplicate_column(
        self,
        tmp_path: Path,
        board_schema_engine: Engine,
    ):
        """The columns already exist (as ``create_all`` would have
        created them from the model) and the ledger carries NO row for
        the ALTER version: the ADD COLUMN raises "duplicate column
        name" — an idempotent scenario the runner MUST swallow, never
        a boot failure."""
        with board_schema_engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE board_items ADD COLUMN "
                    "quick_ref_job_id TEXT"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE board_items ADD COLUMN "
                    "quick_ref_instance_id TEXT"
                )
            )

        runner = MigrationRunner(
            board_schema_engine,
            migrations_dir=_scoped_quick_ref_migrations_dir(tmp_path),
        )
        applied = runner.run_pending_migrations()  # must NOT raise
        assert applied == [QUICK_REF_VERSION]

        with board_schema_engine.connect() as conn:
            after = _table_columns(conn, "board_items")
            versions = _ledger_versions(conn)
        assert set(QUICK_REF_COLUMNS) <= set(after)
        assert QUICK_REF_VERSION in versions

    def test_the_real_boot_order_tolerates_the_duplicate_column(
        self, tmp_path: Path
    ):
        """``create_all`` FIRST (the real boot order) and the runner
        AFTER it: when the model already carries the two columns, the
        ADD COLUMN is a DUPLICATE — the boot must still succeed."""
        engine = _fresh_engine(tmp_path, "board_quick_ref_boot.db")
        SQLModel.metadata.create_all(engine)
        runner = MigrationRunner(
            engine, migrations_dir=_scoped_quick_ref_migrations_dir(tmp_path)
        )
        applied = runner.run_pending_migrations()  # must NOT raise
        assert applied == [QUICK_REF_VERSION]
        with engine.connect() as conn:
            columns = _table_columns(conn, "board_items")
        assert set(QUICK_REF_COLUMNS) <= set(columns)

    @pytest.mark.skipif(
        not SQLITE_SUPPORTS_DROP_COLUMN,
        reason=(
            "ALTER TABLE ... DROP COLUMN needs SQLite >= 3.35.0 (the same "
            "floor the quick-ref ALTER file declares as its PRECONDITION)"
        ),
    )
    def test_the_down_section_drops_the_columns(
        self,
        tmp_path: Path,
        board_schema_engine: Engine,
    ):
        """The ALTER's DOWN section drops BOTH columns — and the board
        tables still EXIST when it runs (the rollback is newest-first:
        the ALTER goes before the base, never after it)."""
        runner = MigrationRunner(
            board_schema_engine,
            migrations_dir=_scoped_quick_ref_migrations_dir(tmp_path),
        )
        runner.run_pending_migrations()
        elapsed_ms = runner.rollback_migration(QUICK_REF_VERSION)
        assert elapsed_ms >= 0

        with board_schema_engine.connect() as conn:
            after = _table_columns(conn, "board_items")
            versions = _ledger_versions(conn)
            assert not set(QUICK_REF_COLUMNS) & set(after), (
                f"the DOWN section left the quick-ref columns behind: {after}"
            )
            assert QUICK_REF_VERSION not in versions
            # The ledger TABLE itself survives the rollback.
            assert _table_exists(conn, "schema_migrations")

    def test_the_alter_migration_raises_when_board_items_is_missing(
        self, tmp_path: Path
    ):
        """The runner's idempotency tolerance is NOT uniform.

        "duplicate column name" IS swallowed, but "no such table" is
        treated as a REAL error for ALTER statements (only CREATE is
        idempotent there) — so the ALTER must never run before the
        board schema exists. This pins that asymmetry.
        """
        runner = MigrationRunner(
            _fresh_engine(tmp_path, "board_quick_ref_missing_table.db"),
            migrations_dir=_scoped_quick_ref_migrations_dir(tmp_path),
        )
        with pytest.raises(MigrationError) as excinfo:
            runner.run_pending_migrations()
        assert "no such table" in str(excinfo.value), str(excinfo.value)

# ── (e) the full migration dir: the board file is NOT the blocker ────────


class TestFullMigrationDirReality:
    def test_the_full_dir_run_dies_at_the_preexisting_blocker(
        self, tmp_path: Path
    ):
        """A fresh sqlite DB (schema built by ``create_all``, the real boot
        order) + the REAL migrations dir: the run aborts at the
        PRE-EXISTING ``20260714_000001`` blocker — BEFORE the board file
        is reached."""
        engine = _fresh_engine(tmp_path, "board_full_dir_blocker.db")
        SQLModel.metadata.create_all(engine)
        runner = MigrationRunner(engine)

        with pytest.raises(MigrationError) as excinfo:
            runner.run_pending_migrations()

        message = str(excinfo.value)
        assert "20260714_000001" in message, message
        assert "DROP CONSTRAINT" in message, message

        with engine.connect() as conn:
            versions = _ledger_versions(conn)
        # The board file was never reached — it is NOT the blocker.
        assert BOARD_VERSION not in versions

    def test_the_full_dir_run_without_create_all_also_dies_before_the_board_file(
        self, tmp_path: Path
    ):
        """No ``create_all`` at all: the run dies even EARLIER (the very
        first ALTER hits a table that does not exist yet) — still before
        the board file, still on a pre-existing defect."""
        engine = _fresh_engine(tmp_path, "board_full_dir_noboot.db")
        runner = MigrationRunner(engine)

        with pytest.raises(MigrationError) as excinfo:
            runner.run_pending_migrations()

        message = str(excinfo.value)
        assert "failed" in message, message

        with engine.connect() as conn:
            versions = _ledger_versions(conn)
        assert BOARD_VERSION not in versions

    def test_the_board_migration_applies_in_the_full_dir_once_the_known_blockers_are_pre_marked(
        self, tmp_path: Path
    ):
        """The POSITIVE case in the REAL migrations dir: with the two
        known pre-existing blockers ledger-pre-marked (the documented
        workaround), the board file applies cleanly inside the real
        96-migration sequence."""
        engine = _fresh_engine(tmp_path, "board_full_dir_ok.db")
        SQLModel.metadata.create_all(engine)
        runner = MigrationRunner(engine)
        runner.ensure_migrations_table()
        _premark_known_blockers(engine)

        applied = runner.run_pending_migrations()
        assert BOARD_VERSION in applied

        with engine.connect() as conn:
            versions = _ledger_versions(conn)
            assert _board_table_names(conn) == set(BOARD_TABLES)
            declared, internal = _split_board_indexes(_board_index_names(conn))

        assert versions.count(BOARD_VERSION) == 1
        assert declared == set(EXPECTED_INDEXES)
        assert internal == EXPECTED_SQLITE_INTERNAL_INDEXES
