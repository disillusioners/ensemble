"""Migration parity tests for the qa-detail sidecar tables (P0).

Covers:
  * file-shape asserts on the three owned ``.sql`` migration files
    (``test_migration_file_shape``) — ONE ``.sql`` per table (the
    project rule: every new SQLModel table gets its own ordered,
    checksummed ``*.sql`` audit file; zero exceptions),
  * the split's own shape: the superseded two-file set is GONE and the
    three new prefixes are UNIQUE (``test_the_superseded_pair_is_gone``,
    ``test_the_three_migration_prefixes_are_unique``),
  * metadata-registration assert (three ``__tablename__`` values present in
    ``SQLModel.metadata.tables``),
  * the Q2 equivalence test: schema (``create_all``) ≡ model (executing each
    migration's ``UP`` section) for the three sidecar tables.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

# Register the three sidecar (and core) tables on SQLModel.metadata.
import daemon.repositories.live_view_interactive.models  # noqa: F401

_REPO_ROOT = Path(__file__).resolve().parents[2]
_VERSIONS = _REPO_ROOT / "daemon/migrations/versions"

#: The THREE owned files — one per table (the split).
_MIG_DETAILS = _VERSIONS / "20261214_000001_create_live_view_interactive_question_details.sql"
_MIG_NOTIFY_STATE = _VERSIONS / "20261214_000002_create_live_view_interactive_view_notify_state.sql"
_MIG_EMBEDS = _VERSIONS / "20261214_000003_create_live_view_interactive_question_embeds.sql"

_MIGRATIONS = (_MIG_DETAILS, _MIG_NOTIFY_STATE, _MIG_EMBEDS)

#: The table each file OWNS — the file must create exactly this table.
_TABLE_BY_MIGRATION = {
    _MIG_DETAILS: "live_view_interactive_question_details",
    _MIG_NOTIFY_STATE: "live_view_interactive_view_notify_state",
    _MIG_EMBEDS: "live_view_interactive_question_embeds",
}

#: The superseded two-file set (a single file carrying TWO tables) —
#: retired by the 2026-12-14 split to one file per table.
_SUPERSEDED = (
    _VERSIONS / "20261214_000001_add_live_view_interactive_qa_detail.sql",
    _VERSIONS / "20261214_000002_create_live_view_interactive_question_embeds.sql",
)

_TABLES = (
    "live_view_interactive_question_details",
    "live_view_interactive_view_notify_state",
    "live_view_interactive_question_embeds",
)


def _up_section(path: Path) -> str:
    content = path.read_text(encoding="utf-8")
    match = re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", content, re.DOTALL)
    assert match, f"failed to parse UP section in {path}"
    return match.group(1)


def _split_statements(sql: str) -> list[str]:
    stmts = []
    for part in sql.split(";"):
        s = part.strip()
        if s:
            stmts.append(s)
    return stmts


def test_migration_file_shape():
    """Per-file shape: header markers, ONE create + ONE matching drop."""
    for path in _MIGRATIONS:
        assert path.exists(), f"missing migration file {path}"
        content = path.read_text(encoding="utf-8")
        assert "-- Migration:" in content
        assert "-- Created:" in content
        assert "-- UP" in content
        assert "-- DOWN" in content
        # ONE table per file — the split's whole point.
        assert content.count("CREATE TABLE IF NOT EXISTS") == 1, (
            f"{path.name} must carry exactly ONE CREATE TABLE IF NOT EXISTS"
        )
        assert content.count("DROP TABLE IF EXISTS") == 1, (
            f"{path.name} must carry exactly ONE DROP TABLE IF EXISTS"
        )

    for path, table in _TABLE_BY_MIGRATION.items():
        content = path.read_text(encoding="utf-8")
        assert f"CREATE TABLE IF NOT EXISTS {table} (" in content, (
            f"{path.name} must create {table}"
        )
        assert f"DROP TABLE IF EXISTS {table};" in content, (
            f"{path.name} must drop {table}"
        )


def test_each_table_is_owned_by_exactly_one_file():
    """No table is created twice, and no table is orphaned."""
    seen: list[str] = []
    for path in _MIGRATIONS:
        content = path.read_text(encoding="utf-8")
        for table in re.findall(
            r"CREATE TABLE IF NOT EXISTS (\w+)", content
        ):
            seen.append(table)
    assert sorted(seen) == sorted(_TABLES)
    assert len(seen) == len(set(seen)), "a table is created by two files"


def test_the_superseded_pair_is_gone():
    """The retired two-file set must not linger in the versions dir."""
    for path in _SUPERSEDED:
        assert not path.exists(), (
            f"superseded migration file still present: {path}"
        )


def test_the_three_migration_prefixes_are_unique():
    """The runner's duplicate-prefix guard: each file owns its prefix.

    The prefix is extracted with the RUNNER's own rule
    (``daemon/migrations/runner.py`` — ``^(\\d{8}_\\d{6})``), not a
    hand-rolled split, so this test measures the same thing the
    guard measures.
    """
    def _prefix(path: Path) -> str:
        match = re.match(r"^(\d{8}_\d{6})", path.stem)
        assert match, f"{path.name} carries no runner-parseable version prefix"
        return match.group(1)

    prefixes = [_prefix(path) for path in _MIGRATIONS]
    assert len(prefixes) == len(set(prefixes)), f"duplicate prefix: {prefixes}"
    # …and they are unique across the WHOLE versions dir (the runner's
    # own guard reads the real directory).
    all_prefixes = [_prefix(p) for p in _VERSIONS.glob("*.sql")]
    duplicates = {p for p in all_prefixes if all_prefixes.count(p) > 1}
    assert not duplicates, f"duplicate migration prefixes: {sorted(duplicates)}"


def test_metadata_registration():
    for t in _TABLES:
        assert t in SQLModel.metadata.tables, f"{t} not registered"


def test_q2_schema_model_equivalence():
    # DB A: create_all from SQLModel.metadata
    eng_a = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng_a)
    insp_a = inspect(eng_a)

    # DB B: execute EACH migration's UP section (all three files)
    eng_b = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng_b.connect() as conn:
        for path in _MIGRATIONS:
            for stmt in _split_statements(_up_section(path)):
                conn.execute(text(stmt))
        conn.commit()
    insp_b = inspect(eng_b)

    for table in _TABLES:
        # table presence
        assert table in insp_a.get_table_names()
        assert table in insp_b.get_table_names()

        cols_a = insp_a.get_columns(table)
        cols_b = insp_b.get_columns(table)

        # compare name, type string, nullable — and D5: the column
        # DEFAULT (normalized), so a ``detail_visibility DEFAULT
        # 'collapsed'`` drift between the model and the owned .sql
        # cannot pass.
        def _norm_default(raw):
            """Normalized ``c["default"]``: strip whitespace and the DDL
            quoting, so ``'0'`` (create_all's rendering of
            ``server_default="0"``) and ``0`` (a hand-written .sql
            DEFAULT) compare equal while a real drift cannot."""
            if raw is None:
                return None
            s = str(raw).strip()
            if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
                s = s[1:-1]
            return s

        def _norm(cols):
            return [
                (
                    c["name"],
                    str(c["type"]),
                    bool(c["nullable"]),
                    _norm_default(c.get("default")),
                )
                for c in cols
            ]
        assert _norm(cols_a) == _norm(cols_b), (
            f"column mismatch for {table}: {_norm(cols_a)} vs {_norm(cols_b)}"
        )

        pk_a = insp_a.get_pk_constraint(table)["constrained_columns"]
        pk_b = insp_b.get_pk_constraint(table)["constrained_columns"]
        assert pk_a == pk_b, f"pk mismatch for {table}: {pk_a} vs {pk_b}"

    eng_a.dispose()
    eng_b.dispose()
