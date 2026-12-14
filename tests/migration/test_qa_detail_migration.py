"""Migration parity tests for the qa-detail sidecar tables (P0).

Covers:
  * file-shape asserts on the two owned ``.sql`` migration files
    (``test_migration_file_shape``),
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
_MIG_1 = _REPO_ROOT / "daemon/migrations/versions/20261214_000001_add_live_view_interactive_qa_detail.sql"
_MIG_2 = _REPO_ROOT / "daemon/migrations/versions/20261214_000002_create_live_view_interactive_question_embeds.sql"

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
    for path in (_MIG_1, _MIG_2):
        assert path.exists(), f"missing migration file {path}"
        content = path.read_text(encoding="utf-8")
        assert "-- Migration:" in content
        assert "-- Created:" in content
        assert "-- UP" in content
        assert "-- DOWN" in content
        assert "CREATE TABLE IF NOT EXISTS" in content
        assert "DROP TABLE IF EXISTS" in content

    c1 = _MIG_1.read_text(encoding="utf-8")
    assert "live_view_interactive_question_details" in c1
    assert "live_view_interactive_view_notify_state" in c1

    c2 = _MIG_2.read_text(encoding="utf-8")
    assert "live_view_interactive_question_embeds" in c2


def test_metadata_registration():
    for t in _TABLES:
        assert t in SQLModel.metadata.tables, f"{t} not registered"


def test_q2_schema_model_equivalence():
    # DB A: create_all from SQLModel.metadata
    eng_a = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng_a)
    insp_a = inspect(eng_a)

    # DB B: execute each migration UP section
    eng_b = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng_b.connect() as conn:
        for path in (_MIG_1, _MIG_2):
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
