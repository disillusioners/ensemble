"""Seam A2 — the inbound spool on ``processed_external_messages``.

Covers AC-A2.1/2/3/4/5/6/8/9/10 and the AC-A3.6 byte-identity pins.
Fakes + SQLite only; the PostgreSQL leg of AC-A2.8 is DEFERRED to the
tester (no live DB contact from this lane).
"""

from __future__ import annotations

import ast
import hashlib
import inspect as py_inspect
import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlmodel import Session, SQLModel

from daemon.repositories.source.models import ProcessedMessage
from daemon.repositories.source.repository import SQLModelSourceRepository

ROOT = Path(__file__).resolve().parents[3]
REPOSITORY_PY = ROOT / "daemon" / "repositories" / "source" / "repository.py"
MAPPER_PY = ROOT / "daemon" / "sources" / "mapper.py"
MIGRATION = (
    ROOT
    / "daemon"
    / "migrations"
    / "versions"
    / "20261128_142000_add_processed_message_payload.sql"
)
VERSION = "20261128_142000"
PAYLOAD = {"content": "SECRET-PAYLOAD-MARKER-42", "external_user_id": "u-1"}


@pytest.fixture()
def repo():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[ProcessedMessage.__table__])
    return SQLModelSourceRepository(engine), engine


# ── AC-A2.1 / A2.2 / A2.3 ──────────────────────────────────────────────


def test_spool_state_machine_new_redrive_dedup(repo):
    r, engine = repo
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD) == "new"
    with Session(engine) as s:
        row = s.get(ProcessedMessage, ("s1", "m1"))
        assert row.state == "marked"
        assert row.payload == PAYLOAD
    # Still marked ⇒ a prior attempt died before a delivery commit.
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD) == "redrive"
    r.mark_enqueued("s1", "m1", instance_id="i-1")
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD) == "dedup"


def test_mark_enqueued_clears_payload_in_one_update(repo):
    """M-A2-a (keep the payload) must RED here."""
    r, engine = repo
    r.spool_inbound("s1", "m1", payload=PAYLOAD)
    r.mark_enqueued("s1", "m1", instance_id="i-1")
    with Session(engine) as s:
        row = s.get(ProcessedMessage, ("s1", "m1"))
        assert row.state == "enqueued"
        assert row.payload is None
        assert row.instance_id == "i-1"
        assert row.updated_at is not None


def test_mark_lost_keeps_payload(repo):
    r, engine = repo
    r.spool_inbound("s1", "m1", payload=PAYLOAD)
    r.mark_lost("s1", "m1", instance_id="i-1", error_class="TimeoutError")
    with Session(engine) as s:
        row = s.get(ProcessedMessage, ("s1", "m1"))
        assert row.state == "lost"
        assert row.payload == PAYLOAD
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD) == "redrive"


# ── AC-A2.4 — no payload in NEW log lines ──────────────────────────────


def test_no_payload_text_in_new_code_logs(repo, caplog):
    r, _engine = repo
    with caplog.at_level("DEBUG"):
        r.spool_inbound("s1", "m1", payload=PAYLOAD)
        r.mark_enqueued("s1", "m1", instance_id="i-1")
        r.mark_lost("s1", "m1", instance_id="i-1", error_class="TimeoutError")
    text = "\n".join(rec.getMessage() for rec in caplog.records)
    assert PAYLOAD["content"] not in text
    assert "SECRET-PAYLOAD-MARKER-42" not in text


# ── AC-A2.5 — retention unchanged ──────────────────────────────────────


def test_cleanup_prunes_old_spool_rows(repo):
    r, engine = repo
    with Session(engine) as s:
        s.add(
            ProcessedMessage(
                source_id="s1",
                external_message_id="old",
                processed_at="2020-01-01T00:00:00+00:00",
                state="marked",
                payload=PAYLOAD,
            )
        )
        s.add(
            ProcessedMessage(
                source_id="s1",
                external_message_id="new",
                processed_at="2099-01-01T00:00:00+00:00",
                state="marked",
                payload=PAYLOAD,
            )
        )
        s.commit()
    assert r.cleanup_old_processed_messages(max_age_hours=24) == 1
    with Session(engine) as s:
        assert s.get(ProcessedMessage, ("s1", "old")) is None
        assert s.get(ProcessedMessage, ("s1", "new")) is not None


# ── 0c — PG column materialization (the production gap) ───────────────


def _pg_hook_statements() -> list[str]:
    """The literal ``statements = [...]`` list from the real boot hook."""
    import ast
    import textwrap

    from daemon.manager import InstanceManager

    src = textwrap.dedent(py_inspect.getsource(InstanceManager._ensure_postgres_columns))
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Assign) or not any(
            getattr(target, "id", None) == "statements" for target in node.targets
        ):
            continue
        if not isinstance(node.value, ast.List):
            continue
        # One f-string statement elsewhere in the list makes a whole-list
        # literal_eval fail; evaluate element-by-element and skip it.
        found = []
        for elt in node.value.elts:
            try:
                found.append(ast.literal_eval(elt))
            except ValueError:
                continue
        if any("processed_external_messages" in s for s in found):
            return found
    pytest.fail("no processed_external_messages DDL list in _ensure_postgres_columns")


def test_pg_boot_hook_materializes_exactly_the_five_spool_columns():
    """0c: an ADDED column on an existing table needs the boot mirror.

    The .sql runner is SQLite-only; without this entry ``spool_inbound``
    hits a missing column on PG at promote (inbound blackout).
    """
    spool_ddl = [
        s for s in _pg_hook_statements() if "processed_external_messages" in s
    ]
    assert spool_ddl == [
        "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS payload JSONB",
        "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'enqueued'",
        "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS instance_id TEXT",
        "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS updated_at TEXT",
        "ALTER TABLE processed_external_messages ADD COLUMN IF NOT EXISTS edit_token TEXT",
    ]


# ── 0d — DOWN marker hygiene ──────────────────────────────────────────


def test_only_the_marker_line_begins_with_down():
    for line in MIGRATION.read_text(encoding="utf-8").splitlines():
        if re.match(r"^--\s*DOWN", line):
            assert line.strip() == "-- DOWN", f"stray DOWN-prefixed line: {line!r}"


# ── AC-A2.6 — migration idempotent UP / scoped DOWN ────────────────────


def _up_statements() -> list[str]:
    sql = MIGRATION.read_text(encoding="utf-8")
    # Split on the STANDALONE marker line — the header also mentions
    # "-- DOWN" in prose, which a naive substring split would cut on.
    up = sql.split("\n-- DOWN\n", 1)[0]
    code = "\n".join(ln for ln in up.splitlines() if not ln.lstrip().startswith("--"))
    return [s.strip() for s in code.split(";") if s.strip()]


def _pre_migration_engine(tmp_path):
    """A scratch SQLite engine with the PRE-A2 table shape."""
    from daemon.migrations.runner import MigrationRunner

    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    (migrations_dir / MIGRATION.name).write_text(
        MIGRATION.read_text(encoding="utf-8"), encoding="utf-8"
    )
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE processed_external_messages ("
                "source_id TEXT NOT NULL, external_message_id TEXT NOT NULL, "
                "processed_at TEXT NOT NULL, "
                "PRIMARY KEY (source_id, external_message_id))"
            )
        )
    runner = MigrationRunner(engine, migrations_dir=migrations_dir)
    runner.ensure_migrations_table()
    return runner, engine


def test_migration_up_twice_and_down_drops_only_its_columns(tmp_path):
    runner, engine = _pre_migration_engine(tmp_path)
    migration = runner.discover_migrations()[0]
    runner.apply_migration(migration)
    cols = {c["name"] for c in inspect(engine).get_columns("processed_external_messages")}
    assert {"payload", "state", "instance_id", "updated_at", "edit_token"} <= cols
    # Second UP on an already-migrated schema: the runner skips duplicate
    # column names; clear the ledger row so it really re-executes.
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM schema_migrations WHERE version = :v"), {"v": VERSION})
    runner.apply_migration(migration)
    # DOWN drops the 5 columns, keeps the identity columns.
    runner.rollback_migration(VERSION)
    cols = {c["name"] for c in inspect(engine).get_columns("processed_external_messages")}
    assert {"source_id", "external_message_id", "processed_at"} <= cols
    assert not (
        {"payload", "state", "instance_id", "updated_at", "edit_token"} & cols
    )


def test_no_semicolon_before_inline_comment():
    for line in MIGRATION.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("--"):
            continue
        assert not re.search(r";.*--", line), f"trailing-comment semicolon: {line!r}"


# ── AC-A2.8 — the two defaults (W-3) ───────────────────────────────────


def test_two_state_defaults_orm_marked_db_enqueued(tmp_path):
    """SQLite half. The PG half is DEFERRED to the tester (no live DB here).

    M-A2-b (remove the ORM default) and M-A2-c (migration default
    'marked') must each RED here.
    """
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[ProcessedMessage.__table__])
    with Session(engine) as s:
        s.add(
            ProcessedMessage(
                source_id="s1",
                external_message_id="orm-row",
                processed_at="2026-11-28T00:00:00+00:00",
            )
        )
        s.commit()
    with Session(engine) as s:
        assert s.get(ProcessedMessage, ("s1", "orm-row")).state == "marked"

    runner, legacy_engine = _pre_migration_engine(tmp_path)
    for statement in _up_statements():
        with legacy_engine.begin() as conn:
            conn.execute(text(statement))
    with legacy_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO processed_external_messages "
                "(source_id, external_message_id, processed_at) "
                "VALUES ('s1', 'legacy-row', '2020-01-01T00:00:00+00:00')"
            )
        )
    with Session(legacy_engine) as s:
        assert s.get(ProcessedMessage, ("s1", "legacy-row")).state == "enqueued"


# ── AC-A2.9 — edits are dispatched (W-8) ───────────────────────────────


def test_edit_token_new_token_redrives_same_token_dedups(repo):
    """M-A2-d (new token ⇒ dedup) must RED here."""
    r, _engine = repo
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD, edit_token="v1") == "new"
    r.mark_enqueued("s1", "m1", instance_id="i-1")
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD, edit_token="v1") == "dedup"
    assert r.spool_inbound("s1", "m1", payload=PAYLOAD, edit_token="v2") == "redrive"
    with Session(repo[1]) as s:
        row = s.get(ProcessedMessage, ("s1", "m1"))
        assert row.state == "marked"
        assert row.edit_token == "v2"
        assert row.payload == PAYLOAD


# ── AC-A2.10 — single INSERT on an absent row ──────────────────────────


def test_absent_row_is_one_insert(repo):
    """SQLite half (PG half deferred to the tester). No insert-then-update."""
    r, engine = repo
    statements: list[str] = []

    def _before(conn, cursor, statement, params, context, executemany):
        statements.append(statement.strip().upper())

    event.listen(engine, "before_cursor_execute", _before)
    try:
        assert r.spool_inbound("s1", "m1", payload=PAYLOAD) == "new"
    finally:
        event.remove(engine, "before_cursor_execute", _before)
    inserts = [s for s in statements if s.startswith("INSERT")]
    assert len(inserts) == 1, inserts
    assert not [s for s in statements if s.startswith("UPDATE")]


# ── Seam C selector smoke ──────────────────────────────────────────────


def test_find_spool_rows_is_a_read_only_selector(repo):
    r, _engine = repo
    r.spool_inbound("s1", "m1", payload=PAYLOAD)
    r.spool_inbound("s1", "m2", payload=PAYLOAD)
    r.mark_enqueued("s1", "m2")
    rows = r.find_spool_rows(
        ["marked", "lost"], "2099-01-01T00:00:00+00:00", 10
    )
    assert [(x.source_id, x.external_message_id) for x in rows] == [("s1", "m1")]


# ── AC-A3.6 — the untouched bool contract ─────────────────────────────


def test_check_and_mark_processed_byte_identical():
    """M-A3-d (one character changed) must RED here."""
    src = REPOSITORY_PY.read_text(encoding="utf-8")
    node = next(
        n
        for n in ast.walk(ast.parse(src))
        if isinstance(n, ast.FunctionDef) and n.name == "check_and_mark_processed"
    )
    segment = ast.get_source_segment(src, node)
    assert hashlib.sha256(segment.encode()).hexdigest() == (
        "f25df673a267df24229280740f321008a4eae49dd5224dafb8bb8ba678d0dfdf"
    )


def test_mapper_true_equals_duplicate_wrapper_byte_identical():
    """The mapper's True=duplicate wrapper (mapper.py:337-357) is untouched."""
    lines = MAPPER_PY.read_text(encoding="utf-8").splitlines()
    segment = "\n".join(lines[336:357])
    assert hashlib.sha256(segment.encode()).hexdigest() == (
        "5f3971e0dd8393d2befa941a5ffd17483ffe38699d8771dea1c9453523f9b4a4"
    )
