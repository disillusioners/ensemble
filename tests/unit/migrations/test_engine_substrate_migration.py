"""Migration pins for the engine substrate (Engine Arc P1 — T1.1/T1.2/T1.3).

Covers acceptance gates AC1 (two files, distinct prefixes, throwaway
SQLite apply, IF NOT EXISTS, DOWN section, TEXT strings), AC2 (model
~/migration index lockstep, no ``_ensure_postgres_columns`` mirror) and
the migration-DELTA half of AC8 (+2 unique prefixes — asserted as a
DELTA, never an absolute count).

Fence discipline: throwaway in-memory SQLite engines only; no daemon
boot; no PostgreSQL connection; no filesystem writes outside tmp.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import Float, Integer, String, Text, create_engine, inspect
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.types import TypeDecorator

from daemon.repositories.engine.models import EngineJob, EngineRun
from daemon.repositories.infra.types import JSONBType

REPO_ROOT = Path(__file__).resolve().parents[3]
VERSIONS_DIR = REPO_ROOT / "daemon" / "migrations" / "versions"

ENGINE_JOBS_SQL = VERSIONS_DIR / "20261121_120000_create_engine_jobs.sql"
ENGINE_RUNS_SQL = VERSIONS_DIR / "20261121_120001_create_engine_runs.sql"
#: Learning-engine Phase 4 (T4.4) — the ``instance_id`` column rides
#: its OWN migration file (the house rule: every schema change gets
#: its own ``.sql``). The column-parity tests below read it too, so
#: the model↔``.sql`` contract is the UNION of the CREATE file and the
#: later ALTER file.
ENGINE_RUNS_INSTANCE_ID_SQL = (
    VERSIONS_DIR / "20261204_193000_add_engine_runs_instance_id.sql"
)

MANAGER_PY = REPO_ROOT / "daemon" / "manager.py"

MODEL_INDEX_NAMES = {
    "engine_jobs": {
        "uq_engine_jobs_service_tag",
        "idx_engine_jobs_category",
        "idx_engine_jobs_trigger",
    },
    "engine_runs": {
        "idx_engine_runs_job_started",
        "idx_engine_runs_outcome",
    },
}


def _up_section(sql: str) -> str:
    return sql.split("-- UP", 1)[1].split("-- DOWN", 1)[0]


def _down_section(sql: str) -> str:
    return sql.split("-- DOWN", 1)[1]


def _statements(up: str) -> list[str]:
    out: list[str] = []
    for chunk in up.split(";"):
        body = "\n".join(
            line
            for line in chunk.splitlines()
            if line.strip() and not line.strip().startswith("--")
        ).strip()
        if body:
            out.append(body)
    return out


def _apply(sql_path: Path, engine) -> None:
    with engine.begin() as conn:
        for stmt in _statements(_up_section(sql_path.read_text())):
            conn.exec_driver_sql(stmt)


#: The 14 columns the stage review found rendering VARCHAR on BOTH dialects
#: (SQLModel's untyped ``str | None`` Field default lowers to ``AutoString``
#: → VARCHAR) while the ``.sql`` contracts say TEXT. Named explicitly so the
#: review's finding stays auditable: the generic loop below covers them, and
#: this tuple proves the named set did not silently shrink.
ENGINE_JOB_TEXT_FIELDS = (
    "service_name",
    "module_info",
    "description",
    "first_tick_kind",
    "event_kind",
    "kill_switch_key",
    "last_run_at",
    "last_outcome",
    "last_skip_reason",
)
ENGINE_RUN_TEXT_FIELDS = (
    "service_tag",
    "finished_at",
    "skip_reason",
    "error_class",
    "boot_id",
)

#: The sanctioned DUAL-DRIVER pairings — the ONLY places a model type
#: deliberately differs from the ``.sql`` token.
#:
#: * ``JSONBType`` is the house TypeDecorator that resolves to JSONB on
#:   PostgreSQL and JSON on SQLite; the ``.sql`` file is SQLite-valid DDL,
#:   so its token is TEXT. Pairing them is the design, not drift.
#: * ``Float`` compiles to ``FLOAT`` on both SQLAlchemy dialects while the
#:   SQLite-valid DDL spells the same storage class ``REAL``.
#:
#: Every OTHER model type must match the ``.sql`` token exactly.
_SQL_TOKEN_BY_MODEL_KIND = {
    "text": "TEXT",
    "jsonb": "TEXT",
    "integer": "INTEGER",
    "float": "REAL",
}


def _sql_table_columns(sql_path: Path, table: str) -> dict[str, dict[str, object]]:
    """Parse the ``.sql`` UP section's CREATE TABLE into a column contract.

    Returns ``{name: {"type": token, "not_null": bool, "primary_key": bool}}``
    for every column line of the table body.
    """
    up = _up_section(sql_path.read_text())
    match = re.search(
        rf"CREATE TABLE IF NOT EXISTS {re.escape(table)}\s*\((.*?)\)\s*;",
        up,
        re.IGNORECASE | re.DOTALL,
    )
    assert match, f"could not parse CREATE TABLE for {table} in {sql_path.name}"
    columns: dict[str, dict[str, object]] = {}
    for raw in match.group(1).splitlines():
        line = raw.split("--", 1)[0].strip().rstrip(",")
        if not line:
            continue
        tokens = line.split()
        upper = line.upper()
        columns[tokens[0]] = {
            "type": tokens[1].upper(),
            "not_null": "NOT NULL" in upper,
            "primary_key": "PRIMARY KEY" in upper,
        }
    return columns


def _sql_alter_columns(sql_path: Path, table: str) -> dict[str, dict[str, object]]:
    """The columns a migration ADDS via ``ALTER TABLE ... ADD COLUMN``.

    Each schema change rides its OWN ``.sql`` file (the house rule),
    so the model↔``.sql`` parity is the UNION of the CREATE file and
    the later ALTER file.
    """
    up = _up_section(sql_path.read_text())
    columns: dict[str, dict[str, object]] = {}
    for match in re.finditer(
        rf"ALTER\s+TABLE\s+{re.escape(table)}\s+ADD\s+COLUMN\s+(\w+)\s+(\w+)",
        up,
        re.IGNORECASE,
    ):
        columns[match.group(1)] = {
            "type": match.group(2).upper(),
            "not_null": False,
            "primary_key": False,
        }
    return columns


def _model_kind(column) -> str:
    """Classify a model column into one of the sanctioned kinds.

    ``str | None`` fields WITHOUT an ``sa_column`` annotation lower to
    SQLModel's ``AutoString`` — a ``TypeDecorator`` whose ``impl`` is
    ``String``, rendering VARCHAR on BOTH dialects. It is classified as
    ``varchar`` (deliberately NOT ``text``) so an untyped string field is
    reported as the exact model↔``.sql`` type mismatch it is instead of
    hiding behind the same kind as a correct ``Text`` column.
    """
    type_ = column.type
    if isinstance(type_, JSONBType):
        return "jsonb"
    if isinstance(type_, Text):
        return "text"
    if isinstance(type_, Integer):
        return "integer"
    if isinstance(type_, Float):
        return "float"
    if isinstance(type_, TypeDecorator):
        impl = type_.impl
        if isinstance(impl, Text):
            return "text"
        if isinstance(impl, String):
            return "varchar"
        if isinstance(impl, Integer):
            return "integer"
        if isinstance(impl, Float):
            return "float"
    if isinstance(type_, String):
        return "varchar"
    raise AssertionError(
        f"{column.name}: unmapped model column type {type_!r} — the parity "
        f"contract knows only Text / JSONBType / Integer / Float, with "
        f"TypeDecorator impls resolving to those same four (add a sanctioned "
        f"pairing before landing a new column type)"
    )


def _compiled(column, dialect) -> str:
    return column.type.compile(dialect=dialect).upper()


# ── AC1: file shape ────────────────────────────────────────────────────


class TestMigrationFiles:
    def test_both_files_exist_with_distinct_prefixes(self):
        assert ENGINE_JOBS_SQL.is_file()
        assert ENGINE_RUNS_SQL.is_file()
        p1 = ENGINE_JOBS_SQL.name.split("_create_")[0]
        p2 = ENGINE_RUNS_SQL.name.split("_create_")[0]
        assert p1 != p2
        assert p1 == "20261121_120000"
        assert p2 == "20261121_120001"

    def test_engine_prefixes_are_unique_in_the_versions_dir(self):
        """DELTA assertion (never an absolute file count).

        The two engine prefixes must appear exactly once each across the
        whole versions directory, and no OTHER file may share them.
        """
        for prefix in ("20261121_120000", "20261121_120001"):
            hits = [p.name for p in VERSIONS_DIR.glob(f"{prefix}_*.sql")]
            assert len(hits) == 1, f"prefix {prefix} is not unique: {hits}"

    @pytest.mark.parametrize("sql_path", [ENGINE_JOBS_SQL, ENGINE_RUNS_SQL])
    def test_every_create_carries_if_not_exists(self, sql_path):
        up = _up_section(sql_path.read_text())
        creates = re.findall(r"^\s*CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\s+.*$", up, re.M)
        assert creates, "no CREATE statements found"
        for stmt in creates:
            assert "IF NOT EXISTS" in stmt.upper(), stmt

    @pytest.mark.parametrize("sql_path", [ENGINE_JOBS_SQL, ENGINE_RUNS_SQL])
    def test_down_section_drops_the_table(self, sql_path):
        down = _down_section(sql_path.read_text())
        assert "DROP TABLE IF EXISTS" in down
        up = _up_section(sql_path.read_text())
        assert "DROP TABLE" not in up.upper()

    @pytest.mark.parametrize("sql_path", [ENGINE_JOBS_SQL, ENGINE_RUNS_SQL])
    def test_no_trailing_comment_semicolon(self, sql_path):
        """The SHATTER class only.

        The runner strips FULL-LINE ``--`` comments before splitting on
        ``;`` (house probe ``tests/migration/test_migration_comment_semicolon.py``
        documents the class split), so a semicolon inside a full-line
        comment is inert. A TRAILING (inline) comment is NOT stripped —
        a semicolon there shatters the statement split on every fresh
        SQLite boot. Only the trailing class is pinned here.
        """
        for lineno, raw in enumerate(sql_path.read_text().splitlines(), start=1):
            stripped = raw.lstrip()
            if stripped.startswith("--"):
                continue  # full-line comment: stripped by the runner, inert
            if "--" not in raw:
                continue
            trailing = raw.split("--", 1)[1]
            assert ";" not in trailing, (
                f"{sql_path.name}:{lineno} trailing comment contains ';'"
            )

    @pytest.mark.parametrize("sql_path", [ENGINE_JOBS_SQL, ENGINE_RUNS_SQL])
    def test_no_varchar_in_the_up_section(self, sql_path):
        up = _up_section(sql_path.read_text()).upper()
        assert "VARCHAR" not in up

    def test_engine_jobs_string_columns_are_text(self):
        up = _up_section(ENGINE_JOBS_SQL.read_text())
        string_cols = (
            "id", "service_tag", "service_name", "category", "module_info",
            "description", "metadata", "trigger_kind", "first_tick_kind",
            "event_kind", "event_filter", "timeout_policy",
            "concurrency_class", "kill_switch_key", "last_run_at",
            "last_outcome", "last_skip_reason", "registered_at", "updated_at",
        )
        for col in string_cols:
            m = re.search(rf"^\s*{col}\s+(\w+)", up, re.M)
            assert m, f"column {col} not found in {ENGINE_JOBS_SQL.name}"
            assert m.group(1).upper() == "TEXT", f"{col} typed {m.group(1)}"

    def test_engine_runs_string_columns_are_text(self):
        up = _up_section(ENGINE_RUNS_SQL.read_text())
        string_cols = (
            "job_id", "service_tag", "started_at", "finished_at", "outcome",
            "skip_reason", "error_class", "error_digest", "boot_id",
        )
        for col in string_cols:
            m = re.search(rf"^\s*{col}\s+(\w+)", up, re.M)
            assert m, f"column {col} not found in {ENGINE_RUNS_SQL.name}"
            assert m.group(1).upper() == "TEXT", f"{col} typed {m.group(1)}"


# ── AC1/AC3: throwaway SQLite apply ────────────────────────────────────


class TestThrowawayApply:
    def test_engine_jobs_applies_and_is_idempotent(self):
        engine = create_engine("sqlite://")
        _apply(ENGINE_JOBS_SQL, engine)
        _apply(ENGINE_JOBS_SQL, engine)  # second application must be a no-op
        insp = inspect(engine)
        assert "engine_jobs" in insp.get_table_names()
        assert {i["name"] for i in insp.get_indexes("engine_jobs")} == (
            MODEL_INDEX_NAMES["engine_jobs"]
        )

    def test_engine_runs_applies_and_is_idempotent(self):
        engine = create_engine("sqlite://")
        _apply(ENGINE_RUNS_SQL, engine)
        _apply(ENGINE_RUNS_SQL, engine)
        insp = inspect(engine)
        assert "engine_runs" in insp.get_table_names()
        assert {i["name"] for i in insp.get_indexes("engine_runs")} == (
            MODEL_INDEX_NAMES["engine_runs"]
        )

    def test_both_tables_together(self):
        engine = create_engine("sqlite://")
        _apply(ENGINE_JOBS_SQL, engine)
        _apply(ENGINE_RUNS_SQL, engine)
        names = set(inspect(engine).get_table_names())
        assert names == {"engine_jobs", "engine_runs"}


# ── AC2: 3-site index lockstep (model ↔ migration) ─────────────────────


class TestIndexLockstep:
    def test_engine_jobs_model_indexes_match_migration_byte_exactly(self):
        sql = ENGINE_JOBS_SQL.read_text()
        for index in EngineJob.__table__.indexes:
            assert index.name in sql, f"migration missing index {index.name}"
            m = re.search(
                rf"CREATE\s+(UNIQUE\s+)?INDEX IF NOT EXISTS {re.escape(index.name)}\s+"
                rf"ON\s+engine_jobs\s*\(([^)]*)\)",
                sql,
                re.IGNORECASE,
            )
            assert m, f"could not parse index {index.name} in the migration"
            cols = tuple(c.strip() for c in m.group(2).split(","))
            model_cols = tuple(c.name for c in index.columns)
            assert cols == model_cols, f"{index.name}: {cols} != {model_cols}"
            assert bool(m.group(1)) is bool(index.unique), (
                f"{index.name}: uniqueness differs (migration "
                f"{bool(m.group(1))} vs model {bool(index.unique)})"
            )

    def test_engine_runs_model_indexes_match_migration_byte_exactly(self):
        sql = ENGINE_RUNS_SQL.read_text()
        for index in EngineRun.__table__.indexes:
            assert index.name in sql, f"migration missing index {index.name}"
            m = re.search(
                rf"CREATE\s+(UNIQUE\s+)?INDEX IF NOT EXISTS {re.escape(index.name)}\s+"
                rf"ON\s+engine_runs\s*\(([^)]*)\)",
                sql,
                re.IGNORECASE,
            )
            assert m, f"could not parse index {index.name} in the migration"
            cols = tuple(c.strip() for c in m.group(2).split(","))
            model_cols = tuple(c.name for c in index.columns)
            assert cols == model_cols, f"{index.name}: {cols} != {model_cols}"

    def test_service_tag_is_unique_in_both_sites(self):
        """AMD-7: service_tag UNIQUE from day one, in model AND migration."""
        uniq = {i.name for i in EngineJob.__table__.indexes if i.unique}
        assert "uq_engine_jobs_service_tag" in uniq
        assert (
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_engine_jobs_service_tag"
            in ENGINE_JOBS_SQL.read_text()
        )

    def test_no_plain_service_tag_index_survives(self):
        """The AMD-7 swap REPLACED the plain index — no redundant duplicate.

        Scoped to CREATE INDEX statements (the migration's prose explains
        the swap and legitimately names the old index id).
        """
        up = _up_section(ENGINE_JOBS_SQL.read_text())
        assert "idx_engine_jobs_service_tag" not in up
        assert "idx_engine_jobs_service_tag" not in {
            i.name for i in EngineJob.__table__.indexes
        }

    def test_no_ensure_postgres_columns_mirror(self):
        """Brand-new tables: create_all OWNS them; no ensure CREATE.

        NARROWED (learning-engine Phase 4, T4.4): the rule is about
        the TABLE, not about every statement that names it. A column
        ADDED to an EXISTING table can only arrive through the mirror
        — ``create_all`` never adds a column to a table that already
        exists — so Phase 4 adds the FIRST ``engine_runs`` mirror
        statement (an ALTER, not a CREATE). The CREATE TABLE for
        either engine table must still be absent from the mirror.
        """
        manager = MANAGER_PY.read_text()
        assert "def _ensure_postgres_columns" in manager
        body = manager.split("def _ensure_postgres_columns", 1)[1]
        # The next method definition bounds the ensure body.
        body = body.split("\n    def ", 1)[0]
        assert "engine_jobs" not in body
        assert "CREATE TABLE IF NOT EXISTS engine_runs" not in body
        assert "CREATE TABLE IF NOT EXISTS engine_jobs" not in body

    def test_the_engine_runs_instance_id_mirror_is_present_and_idempotent(self):
        """Phase 4 (T4.4) — the FIRST ``engine_runs`` mirror statement.

        MUTATION (drop the ALTER): the assertion fails ⇒ red.
        """
        manager = MANAGER_PY.read_text()
        assert "def _ensure_postgres_columns" in manager
        body = manager.split("def _ensure_postgres_columns", 1)[1]
        body = body.split("\n    def ", 1)[0]
        assert (
            "ALTER TABLE engine_runs ADD COLUMN IF NOT EXISTS instance_id TEXT"
            in body
        )
        # The companion .sql file (the house rule: every schema change
        # rides its own file) — the 2-site pin.
        assert ENGINE_RUNS_INSTANCE_ID_SQL.is_file()
        assert (
            "ALTER TABLE engine_runs ADD COLUMN instance_id TEXT"
            in ENGINE_RUNS_INSTANCE_ID_SQL.read_text()
        )


# ── AC2: COLUMN-LEVEL parity — name + type + nullability ───────────────


class TestColumnTypeParity:
    """Model ↔ ``.sql`` parity at the COLUMN level (name, type, nullability).

    The name-only lockstep tests above are structurally blind to a type
    divergence: SQLModel lowers an untyped ``str | None`` field to
    ``AutoString`` (VARCHAR on BOTH dialects) while the ``.sql`` contract
    says TEXT, and a VARCHAR container silently truncates/collates
    differently from TEXT on PostgreSQL. This class closes that hole for
    both tables:

    * TYPE is asserted via the column's COMPILED type on the sqlite AND
      postgresql dialects (not a string-match on one rendered DDL), so a
      dialect-specific regression cannot hide behind the other dialect;
    * the two sanctioned dual-driver pairings are asserted EXPLICITLY
      rather than being false-RED: ``JSONBType`` columns pair with the
      ``.sql`` file's TEXT token (the file must stay SQLite-valid), and
      ``Float`` pairs with the SQLite-valid DDL's REAL token;
    * NULLABILITY is compared per column, with a PRIMARY KEY counted as
      NOT NULL (the ``engine_runs.id`` DDL omits the explicit keyword —
      SQLite implies it, and the model must agree);
    * ``engine_runs.id`` is pinned as the autoincrement INTEGER PK it is
      (D1.6). Its ``sa_column`` exists because the SQLModel autoincrement
      rendering artifact would otherwise report ``nullable=True``.
    """

    @pytest.mark.parametrize(
        "model, sql_path, table, named_text_fields, alter_sql_path",
        [
            (
                EngineJob,
                ENGINE_JOBS_SQL,
                "engine_jobs",
                ENGINE_JOB_TEXT_FIELDS,
                None,
            ),
            (
                EngineRun,
                ENGINE_RUNS_SQL,
                "engine_runs",
                ENGINE_RUN_TEXT_FIELDS,
                ENGINE_RUNS_INSTANCE_ID_SQL,
            ),
        ],
    )
    def test_column_names_match_the_migration(
        self, model, sql_path, table, named_text_fields, alter_sql_path
    ):
        sql_columns = _sql_table_columns(sql_path, table)
        if alter_sql_path is not None:
            # Each schema change rides its OWN ``.sql`` file (the house
            # rule), so the parity is the UNION of the CREATE file and
            # the later ALTER file.
            sql_columns.update(_sql_alter_columns(alter_sql_path, table))
        model_columns = {c.name for c in model.__table__.columns}
        assert model_columns == set(sql_columns), (
            f"{table}: model columns {sorted(model_columns)} != "
            f"migration columns {sorted(sql_columns)}"
        )
        # The stage-review's named findings must all be present (a silent
        # shrink of that set would weaken every assertion below).
        assert set(named_text_fields) <= model_columns

    @pytest.mark.parametrize(
        "model, sql_path, table, named_text_fields, alter_sql_path",
        [
            (
                EngineJob,
                ENGINE_JOBS_SQL,
                "engine_jobs",
                ENGINE_JOB_TEXT_FIELDS,
                None,
            ),
            (
                EngineRun,
                ENGINE_RUNS_SQL,
                "engine_runs",
                ENGINE_RUN_TEXT_FIELDS,
                ENGINE_RUNS_INSTANCE_ID_SQL,
            ),
        ],
    )
    def test_column_types_match_the_migration(
        self, model, sql_path, table, named_text_fields, alter_sql_path
    ):
        sql_columns = _sql_table_columns(sql_path, table)
        if alter_sql_path is not None:
            sql_columns.update(_sql_alter_columns(alter_sql_path, table))
        for column in model.__table__.columns:
            kind = _model_kind(column)
            expected = _SQL_TOKEN_BY_MODEL_KIND.get(kind)
            assert expected is not None, (
                f"{table}.{column.name}: model kind {kind!r} has no sanctioned "
                f"pairing with a `.sql` token"
            )
            assert sql_columns[column.name]["type"] == expected, (
                f"{table}.{column.name}: model {kind} expects {expected} in the "
                f"migration, found {sql_columns[column.name]['type']}"
            )

    @pytest.mark.parametrize(
        "model, sql_path, table, named_text_fields, alter_sql_path",
        [
            (
                EngineJob,
                ENGINE_JOBS_SQL,
                "engine_jobs",
                ENGINE_JOB_TEXT_FIELDS,
                None,
            ),
            (
                EngineRun,
                ENGINE_RUNS_SQL,
                "engine_runs",
                ENGINE_RUN_TEXT_FIELDS,
                ENGINE_RUNS_INSTANCE_ID_SQL,
            ),
        ],
    )
    def test_column_nullability_matches_the_migration(
        self, model, sql_path, table, named_text_fields, alter_sql_path
    ):
        sql_columns = _sql_table_columns(sql_path, table)
        if alter_sql_path is not None:
            sql_columns.update(_sql_alter_columns(alter_sql_path, table))
        for column in model.__table__.columns:
            spec = sql_columns[column.name]
            sql_not_null = bool(spec["not_null"]) or bool(spec["primary_key"])
            assert column.nullable is (not sql_not_null), (
                f"{table}.{column.name}: model nullable={column.nullable} but "
                f"the migration says {'NOT NULL' if sql_not_null else 'NULL'}"
            )

    @pytest.mark.parametrize(
        "model, named_text_fields, table",
        [
            (EngineJob, ENGINE_JOB_TEXT_FIELDS, "engine_jobs"),
            (EngineRun, ENGINE_RUN_TEXT_FIELDS, "engine_runs"),
        ],
    )
    def test_named_text_columns_compile_to_text_on_both_dialects(
        self, model, named_text_fields, table
    ):
        """The stage review's 14 fields: Text on sqlite AND postgresql.

        Compiled-type assertion (not a DDL string match): the column's
        type must render TEXT under each dialect's own compiler, which is
        what ``create_all`` would actually emit.
        """
        columns = model.__table__.columns
        for name in named_text_fields:
            column = columns[name]
            assert _model_kind(column) == "text", (
                f"{table}.{name}: expected a Text column, got "
                f"{type(column.type)!r} (an untyped str field renders VARCHAR)"
            )
            assert _compiled(column, sqlite.dialect()) == "TEXT", (
                f"{table}.{name}: compiles to "
                f"{_compiled(column, sqlite.dialect())} on sqlite, not TEXT"
            )
            assert _compiled(column, postgresql.dialect()) == "TEXT", (
                f"{table}.{name}: compiles to "
                f"{_compiled(column, postgresql.dialect())} on postgresql, "
                f"not TEXT"
            )

    def test_jsonb_columns_are_the_sanctioned_text_pairing(self):
        """JSONBType ↔ ``.sql`` TEXT is the DESIGN, not drift.

        The migration files must stay SQLite-valid, so the JSON payloads
        are declared TEXT there while the model types them with the house
        dual-driver decorator (JSONB on PostgreSQL, JSON on SQLite). This
        pin asserts the pairing explicitly so a future "make the types
        match" sweep cannot rewrite the ``.sql`` to JSONB (PG-only DDL)
        without REDing here.
        """
        pairs = (
            (EngineJob, ENGINE_JOBS_SQL, "engine_jobs", "job_metadata", "metadata"),
            (EngineJob, ENGINE_JOBS_SQL, "engine_jobs", "event_filter", "event_filter"),
            (EngineRun, ENGINE_RUNS_SQL, "engine_runs", "error_digest", "error_digest"),
        )
        for model, sql_path, table, attr, column_name in pairs:
            column = model.__table__.columns[column_name]
            assert isinstance(column.type, JSONBType), (
                f"{table}.{column_name}: expected JSONBType, got {column.type!r}"
            )
            sql_columns = _sql_table_columns(sql_path, table)
            assert sql_columns[column_name]["type"] == "TEXT", (
                f"{table}.{column_name}: the SQLite-valid migration must spell "
                f"the JSON payload TEXT, found "
                f"{sql_columns[column_name]['type']}"
            )
            # And the decorator really is dual-driver.
            assert _compiled(column, postgresql.dialect()) == "JSONB"
            assert _compiled(column, sqlite.dialect()) == "JSON"

    def test_engine_runs_id_is_the_autoincrement_integer_pk(self):
        """D1.6: append-only audit keyed by an autoincrement INTEGER PK.

        Pinned at the COLUMN level (not just the reflection-level DDL
        tests) because the SQLModel autoincrement rendering artifact would
        report ``nullable=True`` for a bare ``primary_key=True`` Field —
        which the nullability leg above would false-RED.
        """
        column = EngineRun.__table__.columns["id"]
        assert _model_kind(column) == "integer"
        assert column.primary_key is True
        assert column.autoincrement is True
        assert column.nullable is False
        assert _compiled(column, sqlite.dialect()) == "INTEGER"
        assert _compiled(column, postgresql.dialect()) == "INTEGER"
        sql_columns = _sql_table_columns(ENGINE_RUNS_SQL, "engine_runs")
        assert sql_columns["id"]["type"] == "INTEGER"
        assert sql_columns["id"]["primary_key"] is True


# ── AC2: manager registration ordering ─────────────────────────────────


class TestManagerRegistration:
    def test_engine_models_imported_before_create_all(self):
        manager = MANAGER_PY.read_text()
        reg = manager.index("from .repositories.engine.models import")
        create = manager.index("SQLModel.metadata.create_all(self._engine)")
        assert reg < create, "engine models must be registered before create_all"

    def test_registration_block_sits_beside_the_room_block(self):
        manager = MANAGER_PY.read_text()
        room = manager.index("from .repositories.room.models import")
        engine = manager.index("from .repositories.engine.models import")
        create = manager.index("SQLModel.metadata.create_all(self._engine)")
        assert room < engine < create

    def test_models_register_both_tables_on_metadata(self):
        from sqlmodel import SQLModel

        assert "engine_jobs" in SQLModel.metadata.tables
        assert "engine_runs" in SQLModel.metadata.tables
