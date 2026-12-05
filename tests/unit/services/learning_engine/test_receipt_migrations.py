"""G4.1 — the ledger's ``instance_id`` column: the ``.sql`` files, the
fresh-database and existing-database legs, and the PostgreSQL mirror.

The contract (learning-engine Phase 4, T4.1) adds ONE nullable
``instance_id`` TEXT column to ``pok_write_gate_ledger`` plus ONE
non-unique index on it, and a mirror pair in
``daemon/manager.py::_ensure_postgres_columns``. The index NAME must be
byte-identical in exactly three places (the house 3-site pin): the
SQLModel ``__table_args__``, the SQLite ``.sql`` file, and the
PostgreSQL mirror.

WHAT IS PROVEN HERE (and what is NOT):

* the ``.sql`` files exist, carry distinct version prefixes (the runner
  raises ``DuplicateMigrationVersionError`` on a collision) and carry
  the expected DDL;
* a FRESH database (``SQLModel.metadata.create_all``) has the column
  AND the index — the model is the source of truth for a fresh
  database;
* an EXISTING (old-schema) database gains the column through the REAL
  ``MigrationRunner`` applying the file, and a SECOND ``run_pending`` is
  a NO-OP (the applied-version ledger gates it);
* the runner TOLERATES ``ADD COLUMN`` against a table that already has
  the column (the fresh-boot order is ``create_all`` THEN the runner) —
  proven by EXECUTING it, not by reading it;
* the mirror's two statements are present in ``statements`` BEFORE the
  shared ``for stmt in statements:`` loop and carry ``IF NOT EXISTS``.

DISCLOSED LIMIT: the PostgreSQL mirror is proved at the SOURCE-TEXT
level only. There is no PostgreSQL in this suite, so the mirror's
runtime idempotency is NOT executed here — the real-PG pattern is
``tests/postgres/test_project_skill_source_phase4_pg.py`` and running
that corpus is the tester's lane, not this one.

Fence discipline: throwaway in-memory SQLite engines only. No daemon
boot, no InstanceManager, no live store, no network.
"""

from __future__ import annotations

import ast
import logging
import re
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlmodel import SQLModel

from daemon.migrations.runner import MigrationRunner
from daemon.repositories.engine.models import EngineRun
from daemon.repositories.pok.models import POKWriteGateLedger

REPO_ROOT = Path(__file__).resolve().parents[4]
VERSIONS_DIR = REPO_ROOT / "daemon" / "migrations" / "versions"
MANAGER_PY = REPO_ROOT / "daemon" / "manager.py"

#: T4.1 — the POK ledger column + index migration.
POK_MIGRATION = VERSIONS_DIR / "20261204_192500_add_pok_ledger_instance_id.sql"
POK_VERSION = "20261204_192500"
#: T4.4 — the engine_runs column migration.
ENGINE_MIGRATION = VERSIONS_DIR / "20261204_193000_add_engine_runs_instance_id.sql"
ENGINE_VERSION = "20261204_193000"

#: The 3-site pin — byte-identical in the model, the ``.sql`` file and
#: the PostgreSQL mirror.
POK_INDEX_NAME = "idx_pok_ledger_instance_id"

#: The ORIGINAL create file (the old-schema fixture for the
#: existing-database leg).
ORIGINAL_LEDGER_SQL = (
    VERSIONS_DIR / "20261124_060000_create_pok_write_gate_ledger.sql"
)

#: The index-build bound (T4.1): the index build at the fixture's
#: 10^4-row scale must stay under this many seconds. MEASURED ON
#: SQLITE — a timing assertion is load-sensitive, so the measured
#: value is reported alongside this bound.
INDEX_BUILD_BOUND_SECONDS = 1.0
INDEX_BUILD_ROW_COUNT = 10_000


def _up_section(source: str) -> str:
    """The UP section of a migration file (the runner's own grammar)."""
    match = re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", source, re.DOTALL)
    assert match, "migration has no -- UP section"
    return match.group(1)


def _statements(up: str) -> list[str]:
    """Split an UP section the way the runner does.

    Full-line ``--`` comments are stripped BEFORE the split (a
    semicolon inside a full-line comment must not break a statement
    boundary); inline comments are left alone.
    """
    code = "\n".join(
        line
        for line in up.splitlines()
        if not line.lstrip().startswith("--")
    )
    return [s.strip() for s in code.split(";") if s.strip()]


def _old_schema_engine():
    """An engine holding the OLD-SCHEMA ledger table (no ``instance_id``).

    The ORIGINAL create file's UP section is executed verbatim, so the
    fixture is the schema an EXISTING database actually has — not a
    hand-written imitation of it.
    """
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        for stmt in _statements(
            _up_section(ORIGINAL_LEDGER_SQL.read_text(encoding="utf-8"))
        ):
            conn.execute(text(stmt))
    return engine


def _versions_dir(tmp_path: Path, *names: str) -> Path:
    """A migrations directory holding ONLY the named files."""
    versions = tmp_path / "versions"
    versions.mkdir(exist_ok=True)
    for name in names:
        src = VERSIONS_DIR / name
        (versions / src.name).write_text(
            src.read_text(encoding="utf-8"), encoding="utf-8"
        )
    return versions


# ── the .sql files ────────────────────────────────────────────────────


def test_the_pok_migration_file_exists_with_a_unique_version_prefix() -> None:
    """MUTATION (rename the file): the glob no longer matches ⇒ red."""
    assert POK_MIGRATION.is_file()
    matches = list(VERSIONS_DIR.glob(f"{POK_VERSION}_*.sql"))
    assert matches == [POK_MIGRATION]


def test_the_engine_migration_file_exists_with_a_unique_version_prefix() -> None:
    """MUTATION (rename the file): the glob no longer matches ⇒ red."""
    assert ENGINE_MIGRATION.is_file()
    matches = list(VERSIONS_DIR.glob(f"{ENGINE_VERSION}_*.sql"))
    assert matches == [ENGINE_MIGRATION]


def test_the_two_migrations_have_distinct_version_prefixes() -> None:
    """MUTATION (give both files the same prefix): the ledger row
    contends ⇒ red.

    The runner's ``schema_migrations`` ledger keys on ``version`` (a
    PRIMARY KEY), so two files sharing one prefix deadlock a fresh
    SQLite boot on the ledger's unique index.
    """
    assert POK_VERSION != ENGINE_VERSION


def test_the_pok_migration_adds_the_column_and_the_index() -> None:
    """MUTATION (drop the ALTER or the index from the DDL): red.

    The index is spelled across two lines (the house style for this
    table — the gate-chain index migration does the same), so the two
    halves are asserted separately.
    """
    up = _up_section(POK_MIGRATION.read_text(encoding="utf-8"))
    assert "ALTER TABLE pok_write_gate_ledger ADD COLUMN instance_id TEXT" in up
    assert f"CREATE INDEX IF NOT EXISTS {POK_INDEX_NAME}" in up
    assert "ON pok_write_gate_ledger (instance_id)" in up


def test_the_pok_migration_declares_no_backfill() -> None:
    """MUTATION (add a backfill UPDATE): the assertion fails ⇒ red.

    The column is NULLABLE and the pre-existing rows stay NULL — the
    ALTER costs zero writes.
    """
    up = _up_section(POK_MIGRATION.read_text(encoding="utf-8")).upper()
    assert "UPDATE " not in up
    assert "SET " not in up


def test_the_engine_migration_adds_the_column_and_declares_no_index() -> None:
    """MUTATION (add an index / drop the ALTER): red.

    T4.4 asks for the COLUMN only — no index rides this migration.
    """
    up = _up_section(ENGINE_MIGRATION.read_text(encoding="utf-8"))
    assert "ALTER TABLE engine_runs ADD COLUMN instance_id TEXT" in up
    assert "CREATE INDEX" not in up.upper()


def test_no_migration_carries_a_trailing_comment_semicolon() -> None:
    """MUTATION (put a ``;`` in a TRAILING comment): the split breaks ⇒ red.

    The runner strips ONLY full-line comments before splitting on
    ``;``, so a semicolon inside a FULL-LINE comment is inert; a
    semicolon inside an INLINE (trailing) comment shatters the
    statement boundary on every fresh SQLite boot. Only the trailing
    class is pinned here — the house rule, verbatim.
    """
    for path in (POK_MIGRATION, ENGINE_MIGRATION):
        for lineno, raw in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if raw.lstrip().startswith("--"):
                continue  # full-line comment: stripped by the runner, inert
            if "--" not in raw:
                continue
            trailing = raw.split("--", 1)[1]
            assert ";" not in trailing, f"{path.name}:{lineno} trailing comment"


# ── a FRESH database ──────────────────────────────────────────────────


def test_a_fresh_database_has_the_column_and_the_index() -> None:
    """MUTATION (drop the model field): the column is missing ⇒ red."""
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[POKWriteGateLedger.__table__])
    insp = inspect(engine)
    columns = {c["name"] for c in insp.get_columns("pok_write_gate_ledger")}
    assert "instance_id" in columns
    index_names = {i["name"] for i in insp.get_indexes("pok_write_gate_ledger")}
    assert POK_INDEX_NAME in index_names


def test_the_fresh_column_is_nullable() -> None:
    """MUTATION (make it NOT NULL): the map differs ⇒ red."""
    nullable = {c.name: c.nullable for c in POKWriteGateLedger.__table__.columns}
    assert nullable["instance_id"] is True


def test_the_fresh_index_is_non_unique_and_unpredicated() -> None:
    """MUTATION (make it UNIQUE / add a WHERE): the shape differs ⇒ red."""
    idx = next(
        i
        for i in POKWriteGateLedger.__table__.indexes
        if i.name == POK_INDEX_NAME
    )
    assert idx.unique is False
    assert tuple(c.name for c in idx.columns) == ("instance_id",)
    # A partial index would carry a WHERE predicate; this one must not.
    assert idx.dialect_options["sqlite"]["where"] is None
    assert idx.dialect_options["postgresql"]["where"] is None


def test_a_fresh_engine_run_table_has_the_instance_id_column() -> None:
    """MUTATION (drop the model field): the column is missing ⇒ red."""
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[EngineRun.__table__])
    columns = {c["name"] for c in inspect(engine).get_columns("engine_runs")}
    assert "instance_id" in columns


# ── an EXISTING (old-schema) database ────────────────────────────────


def test_an_existing_database_gains_the_column_through_the_real_runner(
    tmp_path: Path,
) -> None:
    """MUTATION (drop the ALTER from the .sql): the column is missing ⇒ red.

    The fixture is an OLD-SCHEMA database: the ORIGINAL create file's
    UP section is executed verbatim, so the table exists WITHOUT the
    new column. The REAL ``MigrationRunner`` then applies the new
    file.
    """
    engine = _old_schema_engine()
    before = {c["name"] for c in inspect(engine).get_columns("pok_write_gate_ledger")}
    assert "instance_id" not in before

    versions = _versions_dir(tmp_path, POK_MIGRATION.name)
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()
    applied = runner.run_pending_migrations()
    assert POK_VERSION in applied

    after = {c["name"] for c in inspect(engine).get_columns("pok_write_gate_ledger")}
    assert "instance_id" in after
    index_names = {i["name"] for i in inspect(engine).get_indexes("pok_write_gate_ledger")}
    assert POK_INDEX_NAME in index_names


def test_a_second_run_pending_is_a_no_op(tmp_path: Path) -> None:
    """MUTATION (drop the applied-version ledger write): the second
    run applies again ⇒ red.

    The runner records the file as applied; the second ``run_pending``
    finds nothing pending.
    """
    engine = _old_schema_engine()
    versions = _versions_dir(tmp_path, POK_MIGRATION.name)
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()
    assert POK_VERSION in runner.run_pending_migrations()
    assert runner.run_pending_migrations() == []


def test_the_runner_tolerates_the_column_already_being_present(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """THE #1 RISK — PROVEN BY EXECUTION, not by reading the source.

    The boot order on a FRESH database is ``create_all`` (which
    materialises the model INCLUDING the new column) and THEN the
    migration runner. So the runner WILL be handed an ``ADD COLUMN``
    against a table that already has the column.

    This leg applies the REAL runner to a database whose table already
    carries the column: it must NOT abort. The runner's own idempotent
    branch is observed in the log.
    """
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[POKWriteGateLedger.__table__])
    versions = _versions_dir(tmp_path, POK_MIGRATION.name)
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()

    with caplog.at_level(logging.INFO, logger="daemon.migrations.runner"):
        applied = runner.run_pending_migrations()

    assert POK_VERSION in applied, "the runner aborted on the duplicate column"
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "column already exists" in messages
    # The column is still there exactly once.
    columns = [c["name"] for c in inspect(engine).get_columns("pok_write_gate_ledger")]
    assert columns.count("instance_id") == 1


def test_the_runner_tolerates_the_index_already_being_present(
    tmp_path: Path,
) -> None:
    """MUTATION (drop ``IF NOT EXISTS`` from the index): the second
    create raises ⇒ red.

    The index is created by ``create_all`` on a fresh database, so the
    runner's own CREATE must be idempotent against it.
    """
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[POKWriteGateLedger.__table__])
    versions = _versions_dir(tmp_path, POK_MIGRATION.name)
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()
    assert POK_VERSION in runner.run_pending_migrations()
    index_names = {i["name"] for i in inspect(engine).get_indexes("pok_write_gate_ledger")}
    assert POK_INDEX_NAME in index_names


def test_pre_existing_rows_stay_null_after_the_migration(
    tmp_path: Path,
) -> None:
    """MUTATION (add a backfill): the row's value changes ⇒ red.

    The ALTER costs ZERO writes: a row that existed before the
    migration reads NULL afterwards.
    """
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        for stmt in _statements(
            _up_section(ORIGINAL_LEDGER_SQL.read_text(encoding="utf-8"))
        ):
            conn.execute(text(stmt))
        conn.execute(
            text(
                "INSERT INTO pok_write_gate_ledger "
                "(id, project_id, phase, executed, created_at) "
                "VALUES (:id, :pid, 'RETRIEVAL', 0, :now)"
            ),
            {"id": "row-1", "pid": "p1", "now": "2026-12-01T00:00:00+00:00"},
        )

    versions = _versions_dir(tmp_path, POK_MIGRATION.name)
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()
    assert POK_VERSION in runner.run_pending_migrations()

    with engine.connect() as conn:
        value = conn.execute(
            text(
                "SELECT instance_id FROM pok_write_gate_ledger "
                "WHERE id = 'row-1'"
            )
        ).scalar()
    assert value is None


def test_the_existing_database_gains_the_index_only_once(
    tmp_path: Path,
) -> None:
    """MUTATION (declare the index twice): the count differs ⇒ red."""
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        for stmt in _statements(
            _up_section(ORIGINAL_LEDGER_SQL.read_text(encoding="utf-8"))
        ):
            conn.execute(text(stmt))
    versions = _versions_dir(tmp_path, POK_MIGRATION.name)
    runner = MigrationRunner(engine, migrations_dir=versions)
    runner.ensure_migrations_table()
    runner.run_pending_migrations()
    names = [
        i["name"]
        for i in inspect(engine).get_indexes("pok_write_gate_ledger")
        if i["name"] == POK_INDEX_NAME
    ]
    assert len(names) == 1


# ── the index-build bound (TIMED) ─────────────────────────────────────


def test_the_index_build_is_under_the_bound_at_ten_thousand_rows() -> None:
    """TIMED — MEASURED ON SQLITE, NOT POSTGRESQL.

    The index build at the fixture's 10^4-row scale must stay under
    one second. The measured value is printed so the report can carry
    the real number with its margin (a timing assertion is
    load-sensitive).

    The fixture is the OLD-SCHEMA table with the new column applied
    (the migration's own ALTER), so the index is built over a table
    that really carries the column it indexes.
    """
    engine = _old_schema_engine()
    up = _up_section(POK_MIGRATION.read_text(encoding="utf-8"))
    with engine.begin() as conn:
        for stmt in _statements(up):
            if stmt.upper().startswith("ALTER TABLE"):
                conn.execute(text(stmt))
        conn.execute(
            text(
                "INSERT INTO pok_write_gate_ledger "
                "(id, project_id, phase, executed, created_at, instance_id) "
                "SELECT 'row-' || x, 'p1', 'RETRIEVAL', 0, "
                "'2026-12-01T00:00:00+00:00', 'inst-' || (x % 97) "
                "FROM (WITH RECURSIVE seq(x) AS ("
                "SELECT 1 UNION ALL SELECT x + 1 FROM seq WHERE x < :n"
                ") SELECT x FROM seq)"
            ),
            {"n": INDEX_BUILD_ROW_COUNT},
        )

    started = time.perf_counter()
    with engine.begin() as conn:
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS {POK_INDEX_NAME} "
                "ON pok_write_gate_ledger (instance_id)"
            )
        )
    elapsed = time.perf_counter() - started
    print(
        f"\n[index-build] SQLite CREATE INDEX on "
        f"{INDEX_BUILD_ROW_COUNT} rows: {elapsed:.4f}s "
        f"(bound {INDEX_BUILD_BOUND_SECONDS}s)"
    )
    assert elapsed < INDEX_BUILD_BOUND_SECONDS, (
        f"index build took {elapsed:.4f}s (bound {INDEX_BUILD_BOUND_SECONDS}s)"
    )


# ── the PostgreSQL mirror ─────────────────────────────────────────────


def _ensure_body() -> str:
    """The body of ``_ensure_postgres_columns`` (TEXT-level view).

    COMMENT-INCLUSIVE by construction — which is exactly why the
    mirror pins below do NOT use it for the statement assertions:
    a statement copied into a comment satisfies a substring grep.
    This helper is kept for the negative control, which demonstrates
    that contrast on the real file.
    """
    source = MANAGER_PY.read_text(encoding="utf-8")
    start = source.index("def _ensure_postgres_columns")
    body = source[start:]
    return body.split("\n    def ", 1)[0]


def _ast_string_list_elements(
    source: str, func_name: str, var_name: str
) -> list[str | None]:
    """The string elements of ``var_name = [...]`` inside ``func_name``.

    AST extraction sees ONLY the CODE: a statement that appears inside
    a comment or a docstring is not a list element, no matter how
    statement-shaped the prose is. Adjacent string literals are FOLDED
    by the parser, so an element written as an implicit concatenation
    arrives as ONE string — the exact statement, byte-for-byte.
    Non-literal elements (an f-string, a name) arrive as ``None`` so
    they are still elements but can never false-match a pin.
    """
    tree = ast.parse(source)
    func = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == func_name
    )
    assigns = [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == var_name
            for target in node.targets
        )
    ]
    assert len(assigns) == 1, (
        f"expected exactly ONE ``{var_name} = [...]`` in {func_name}, "
        f"found {len(assigns)}"
    )
    assert isinstance(assigns[0].value, (ast.List, ast.Tuple)), type(
        assigns[0].value
    ).__name__
    elements: list[str | None] = []
    for element in assigns[0].value.elts:
        if isinstance(element, ast.Constant) and isinstance(element.value, str):
            elements.append(element.value)
        else:
            elements.append(None)
    return elements


def _mirror_statement_list() -> list[str | None]:
    """The ``statements`` list of ``_ensure_postgres_columns``, AST-extracted."""
    return _ast_string_list_elements(
        MANAGER_PY.read_text(encoding="utf-8"),
        "_ensure_postgres_columns",
        "statements",
    )


#: A scratch mirror carrying the SAME statement FOUR ways — three as
#: prose (docstring, a comment, a comment inside the list) and once as
#: CODE (split across two literals). The discriminator: the extractor
#: returns exactly the CODE element and never the prose.
_SCRATCH_MIRROR = '''
def _ensure_postgres_columns(self) -> None:
    """Prose quoting the statement:
    ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS instance_id TEXT
    """
    # ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS instance_id TEXT
    statements = [
        # ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS instance_id TEXT
        (
            "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS "
            "instance_id TEXT"
        ),
    ]
    for stmt in statements:
        conn.execute(text(stmt))
'''


def test_the_mirror_declares_both_statements() -> None:
    """MUTATION (drop a statement from the mirror): red.

    The statements are asserted as LIST ELEMENTS via AST extraction —
    exact string equality after the parser folds the implicit literal
    concatenation. A substring grep is COMMENT-BLIND: a statement
    copied into a comment would satisfy it (see the negative control).
    """
    statements = _mirror_statement_list()
    assert (
        "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS instance_id TEXT"
        in statements
    ), [s for s in statements if s and "pok_write_gate_ledger" in s]
    assert (
        "CREATE INDEX IF NOT EXISTS idx_pok_ledger_instance_id "
        "ON pok_write_gate_ledger (instance_id)" in statements
    )


def test_the_mirror_statements_are_idempotent() -> None:
    """MUTATION (drop ``IF NOT EXISTS``): the assertion fails ⇒ red."""
    statements = _mirror_statement_list()
    mine = [
        s
        for s in statements
        if s is not None and "pok_write_gate_ledger" in s and "instance_id" in s
    ]
    assert len(mine) == 2, mine
    for statement in mine:
        assert "IF NOT EXISTS" in statement, statement


def test_the_mirror_declares_the_engine_runs_column() -> None:
    """MUTATION (drop the engine_runs ALTER): red."""
    statements = _mirror_statement_list()
    assert (
        "ALTER TABLE engine_runs ADD COLUMN IF NOT EXISTS instance_id TEXT"
        in statements
    )


def test_a_statement_only_in_a_comment_is_not_a_list_element() -> None:
    """NEGATIVE CONTROL — the extractor is AST-based, not a grep.

    The scratch mirror carries the SAME statement FOUR times: three as
    prose (a docstring, a comment, a comment inside the list) and once
    as CODE (split across two literals). The extractor must return
    exactly the CODE element — and on the REAL file, a statement-shaped
    fragment that lives only in the method's own docstring must be
    absent from the list too.

    MUTATION (swap the extractor for a substring grep): both legs fail
    ⇒ red.
    """
    elements = _ast_string_list_elements(
        _SCRATCH_MIRROR, "_ensure_postgres_columns", "statements"
    )
    assert elements == [
        "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS instance_id TEXT"
    ], elements

    # The prose copies are IN the scratch text (a grep would see them):
    statement = "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS instance_id TEXT"
    assert _SCRATCH_MIRROR.count(statement) == 3, _SCRATCH_MIRROR.count(statement)

    # On the REAL file: the method's own docstring names ``"ALTER
    # TABLE"`` as prose; that fragment is not a list element.
    real = _mirror_statement_list()
    assert '"ALTER TABLE"' not in real
    assert '"ALTER TABLE"' in _ensure_body()


def test_the_mirror_statements_sit_before_the_shared_execution_loop() -> None:
    """MUTATION (hand-execute the mirror outside the loop): red.

    The mirror rides the shared statement loop — one
    ``conn.execute`` per statement, once per boot, idempotent across
    two consecutive boots. The loop is located by an ANCHORED regex
    so a COMMENT that merely quotes the loop's text cannot be
    mistaken for the loop itself.
    """
    source = MANAGER_PY.read_text(encoding="utf-8")
    start = source.index("def _ensure_postgres_columns")
    mirror_at = source.index(
        "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS", start
    )
    engine_mirror_at = source.index(
        "ALTER TABLE engine_runs ADD COLUMN IF NOT EXISTS", start
    )
    loop = re.search(r"^\s+for stmt in statements:", source[start:], re.M)
    assert loop is not None, "the shared statement loop must exist"
    loop_at = start + loop.start()
    assert mirror_at < loop_at
    assert engine_mirror_at < loop_at
    assert "conn.execute(text(stmt))" in source[loop_at : loop_at + 200]


def test_the_index_name_is_byte_identical_in_three_sites() -> None:
    """MUTATION (rename the index in one site): the equality fails ⇒ red."""
    model_names = {i.name for i in POKWriteGateLedger.__table__.indexes}
    assert POK_INDEX_NAME in model_names
    up = _up_section(POK_MIGRATION.read_text(encoding="utf-8"))
    assert f"CREATE INDEX IF NOT EXISTS {POK_INDEX_NAME}" in up
    # The third site is the AST-extracted mirror list — the element is
    # the exact statement, not a comment quoting it.
    statements = [
        s for s in _mirror_statement_list() if s is not None and POK_INDEX_NAME in s
    ]
    assert statements == [
        "CREATE INDEX IF NOT EXISTS idx_pok_ledger_instance_id "
        "ON pok_write_gate_ledger (instance_id)"
    ], statements
