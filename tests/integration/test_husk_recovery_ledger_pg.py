"""AC-L2/L3 — the husk-recovery ledger + class-4 detection on REAL PostgreSQL.

This module applies BOTH A-ledger migrations on a DISPOSABLE scratch database
and pins the storage-layer contracts that SQLite-only unit tests cannot prove:

* (a) migration ``20261128_132500_create_husk_recovery_ledger.sql`` UP on PG;
* (b) migration ``20261128_142000_add_processed_message_payload.sql`` UP on PG;
* (c) ``kind`` CHECK — all 8 valid kinds accepted, an unknown kind REFUSED;
* (d) ``classification`` CHECK — valid codes + NULL accepted, a retired code REFUSED;
* (e) partial UNIQUE ``idempotency_key`` — duplicate refused, NULLs allowed;
* (f) column nullability matches the SQLModel metadata;
* (g) ``HuskRecoveryLedgerRepository`` append/read over the real PG engine;
* (h) ``find_terminal_task_on_non_terminal_instances`` runs on the PG dialect.

SAFETY FENCES (binding)
-----------------------
* The target database is created by THIS module as
  ``husk_recovery_scratch_<pid>`` on ``PG_TEST_HOST/PORT`` (default
  ``localhost:5432``) and DROPPED at teardown with ``WITH (FORCE)`` plus a
  ``pg_terminate_backend`` fallback. Its name is checked by
  :func:`assert_scratch_db_name` BEFORE any DDL — ``ensemble_prod`` /
  ``ensemble_dev`` (and every other live/maintenance name) are refused.
* ``PG_TEST_ALLOWED_DBS`` is set to the exact scratch name for the module so
  any conftest fence also sees it. Ambient ``POSTGRES_*`` values are never
  trusted: the engine URL is built from the pinned ``PG_TEST_*`` variables.
* ``pytestmark = integration`` keeps this module deselected by the repo's
  default ``-m 'not integration ...'`` addopts. A deselected/skipped pin is a
  FAILED gate — see ``test/packs/husk_recovery_pg_integration_test.sh``.

RUN::

    env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \\
        -u POSTGRES_HOST -u POSTGRES_PORT \\
        .venv/bin/pytest tests/integration/test_husk_recovery_ledger_pg.py \\
        --override-ini="addopts=" -m integration -q
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel

import daemon.repositories.husk_recovery.models  # noqa: F401 — register table
from daemon.repositories.husk_recovery.models import (
    HUSK_LEDGER_CLASSIFICATIONS,
    HUSK_LEDGER_KINDS,
    HuskRecoveryLedger,
)
from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository
from daemon.repositories.task.repository import TaskRepository
from tests.helpers.pg_test_credentials import pg_test_password, redact_pg_dsn

pytestmark = pytest.mark.integration

# ── PG connection (pinned per-variable; ambient POSTGRES_* never trusted) ──
PG_HOST = os.environ.get("PG_TEST_HOST", "localhost")
PG_PORT = int(os.environ.get("PG_TEST_PORT", "5432"))
PG_USER = os.environ.get("PG_TEST_USER", "ensemble")


def _admin_url() -> str:
    """The PG_TEST_* maintenance DSN — the password comes from the
    canonical helper (no committed default), resolved at the POINT OF
    USE so a missing PG_TEST_PASSWORD surfaces at fixture setup, not at
    import.
    """
    return (
        f"postgresql+psycopg://{PG_USER}:{pg_test_password()}"
        f"@{PG_HOST}:{PG_PORT}/postgres"
    )

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATIONS = _ROOT / "daemon" / "migrations" / "versions"
_LEDGER_SQL = _MIGRATIONS / "20261128_132500_create_husk_recovery_ledger.sql"
_SPOOL_SQL = _MIGRATIONS / "20261128_142000_add_processed_message_payload.sql"

#: Names that are ALWAYS refused — live DBs and maintenance DBs.
FORBIDDEN_DB_NAMES = frozenset(
    {
        "ensemble",
        "ensemble_dev",
        "ensemble_prod",
        "ensemble_prod_test",
        "ensemble_demo",
        "ensemble_sandbox",
        "postgres",
        "template0",
        "template1",
    }
)
SCRATCH_NAME_MARKERS = ("scratch", "test")


def assert_scratch_db_name(name: str) -> None:
    """Refuse a live/maintenance DB or a name that is not scratch-shaped."""
    assert name not in FORBIDDEN_DB_NAMES, (
        f"refusing a live/maintenance database: {name!r}"
    )
    lowered = name.lower()
    assert any(marker in lowered for marker in SCRATCH_NAME_MARKERS), (
        f"refusing a non scratch-shaped database: {name!r}"
    )


def _migration_up_statements(path: Path) -> list[str]:
    """The UP half of a ``.sql`` migration, split into executable statements.

    Mirrors the runner's own comment-strip + ``;`` split, but runs on PG (the
    runner itself is a deliberate SQLite-only no-op on PostgreSQL).
    """
    raw = path.read_text(encoding="utf-8")
    up = raw.split("-- DOWN", 1)[0].split("-- UP", 1)[1]
    lines = [ln for ln in up.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


class _ScratchDB:
    """One disposable scratch database, created and dropped by this module."""

    def __init__(self) -> None:
        self.db_name = f"husk_recovery_scratch_{os.getpid()}"
        assert_scratch_db_name(self.db_name)
        self.url = (
            f"postgresql+psycopg://{PG_USER}:{pg_test_password()}"
            f"@{PG_HOST}:{PG_PORT}/{self.db_name}"
        )
        self._created = False

    def create(self, admin) -> None:
        with admin.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{self.db_name}" OWNER "{PG_USER}"'))
        self._created = True

    def drop(self, admin) -> None:
        if not self._created:
            return
        with admin.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            try:
                conn.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :d AND pid <> pg_backend_pid()"
                    ),
                    {"d": self.db_name},
                )
                try:
                    conn.execute(
                        text(f'DROP DATABASE IF EXISTS "{self.db_name}" WITH (FORCE)')
                    )
                except Exception:  # noqa: BLE001 — older PG without FORCE
                    conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db_name}"'))
            except Exception:  # noqa: BLE001 — best-effort teardown
                pass
        self._created = False


@pytest.fixture(scope="module")
def admin_engine():
    """Admin engine to the local PG maintenance DB; skip loudly when down."""
    # Resolved OUTSIDE the try: a missing PG_TEST_PASSWORD must surface
    # as the canonical RuntimeError, not be swallowed into a skip.
    admin_url = _admin_url()
    try:
        engine = create_engine(admin_url, pool_pre_ping=True, future=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(
            f"PostgreSQL not available at {redact_pg_dsn(admin_url)}: {exc}"
        )
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def scratch(admin_engine):
    """The disposable scratch DB + engine, with the allowlist env pinned.

    Env is pinned module-scoped by hand (``monkeypatch`` is function-scoped
    and cannot serve a module-scoped fixture) and restored at teardown.
    """
    db = _ScratchDB()
    db.create(admin_engine)
    saved = {k: os.environ.get(k) for k in ("PG_TEST_DB", "PG_TEST_ALLOWED_DBS")}
    os.environ["PG_TEST_DB"] = db.db_name
    os.environ["PG_TEST_ALLOWED_DBS"] = db.db_name
    engine = create_engine(db.url, pool_pre_ping=True, future=True)
    try:
        yield engine, db
    finally:
        engine.dispose()
        db.drop(admin_engine)
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@pytest.fixture()
def ledger_engine(scratch):
    """A fresh ledger table created by applying migration 1's UP on real PG."""
    engine, _db = scratch
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS husk_recovery_ledger"))
        for stmt in _migration_up_statements(_LEDGER_SQL):
            conn.execute(text(stmt))
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS husk_recovery_ledger"))


def _insert_ledger(engine, *, kind="observed", classification=None, key=None, ident=None):
    """Insert one raw ledger row; returns nothing (caller asserts)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO husk_recovery_ledger "
                "(id, created_at, kind, classification, idempotency_key) "
                "VALUES (:id, :created, :kind, :cls, :key)"
            ),
            {
                "id": ident or f"row-{os.urandom(6).hex()}",
                "created": "2026-11-28T00:00:00+00:00",
                "kind": kind,
                "cls": classification,
                "key": key,
            },
        )


# ── fences ────────────────────────────────────────────────────────────────


def test_scratch_db_fence_rejects_live_names():
    """The name fence refuses every live/maintenance DB, accepts scratch."""
    for live in ("ensemble_prod", "ensemble_dev", "ensemble_prod_test", "postgres"):
        with pytest.raises(AssertionError):
            assert_scratch_db_name(live)
    assert_scratch_db_name("husk_recovery_scratch_1234")


def test_scratch_engine_is_not_a_live_database(scratch):
    """The engine actually points at the disposable scratch DB, not a live one."""
    engine, db = scratch
    with engine.connect() as conn:
        current = conn.execute(text("SELECT current_database()")).scalar_one()
    assert current == db.db_name
    assert current not in FORBIDDEN_DB_NAMES
    assert any(m in current.lower() for m in SCRATCH_NAME_MARKERS)


# ── (a) migration 1 on real PG ────────────────────────────────────────────


def test_migration_1_creates_ledger_on_real_pg(ledger_engine):
    """The A-ledger UP creates the table, its two CHECKs and partial UNIQUE index."""
    insp = inspect(ledger_engine)
    assert "husk_recovery_ledger" in insp.get_table_names()
    checks = [
        c["name"]
        for c in insp.get_check_constraints("husk_recovery_ledger")
    ]
    assert any("kind" in c for c in checks)
    assert any("classification" in c for c in checks)
    with ledger_engine.connect() as conn:
        indexes = {
            r[0]
            for r in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'husk_recovery_ledger'")
            )
        }
    assert "idx_husk_recovery_instance_created" in indexes
    assert "idx_husk_recovery_kind_created" in indexes
    assert "uq_husk_recovery_idempotency_key" in indexes


# ── (c) kind CHECK ────────────────────────────────────────────────────────


def test_kind_check_accepts_all_eight_valid_kinds(ledger_engine):
    """Every D3.11 kind is accepted by the real PG CHECK constraint."""
    assert len(HUSK_LEDGER_KINDS) == 8
    for i, kind in enumerate(HUSK_LEDGER_KINDS):
        _insert_ledger(ledger_engine, kind=kind, ident=f"kind-{i}")
    with ledger_engine.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM husk_recovery_ledger")
        ).scalar_one()
    assert count == 8


def test_kind_check_rejects_unknown_kind(ledger_engine):
    """An unknown kind is REFUSED at the storage layer (FAIL-CLOSED)."""
    with pytest.raises(IntegrityError):
        _insert_ledger(ledger_engine, kind="LOSS", ident="bad-kind")


# ── (d) classification CHECK ──────────────────────────────────────────────


def test_classification_check_accepts_valid_codes_and_null(ledger_engine):
    """All 18 D3.8a codes plus a NULL classification are accepted."""
    assert len(HUSK_LEDGER_CLASSIFICATIONS) == 18
    for i, code in enumerate(HUSK_LEDGER_CLASSIFICATIONS):
        _insert_ledger(
            ledger_engine, kind="observed", classification=code, ident=f"cls-{i}"
        )
    _insert_ledger(ledger_engine, kind="loss", classification=None, ident="cls-null")


def test_classification_check_rejects_retired_code(ledger_engine):
    """The retired HELD_USER_ORIGIN code is REFUSED by the PG CHECK."""
    with pytest.raises(IntegrityError):
        _insert_ledger(
            ledger_engine,
            kind="observed",
            classification="HELD_USER_ORIGIN",
            ident="bad-cls",
        )


# ── (e) UNIQUE(idempotency_key) ───────────────────────────────────────────


def test_unique_idempotency_key_refuses_duplicate_but_allows_null(ledger_engine):
    """The partial UNIQUE index bites on duplicates; NULL keys are unrestricted."""
    _insert_ledger(ledger_engine, kind="terminalized", key="husk:x:terminalize:v1", ident="k1")
    with pytest.raises(IntegrityError):
        _insert_ledger(ledger_engine, kind="terminalized", key="husk:x:terminalize:v1", ident="k2")
    # Two rows with no key must both succeed (the index is partial).
    _insert_ledger(ledger_engine, kind="observed", key=None, ident="n1")
    _insert_ledger(ledger_engine, kind="observed", key=None, ident="n2")


# ── (f) column nullability vs SQLModel metadata ───────────────────────────


def test_column_nullability_matches_sqlmodel_metadata(ledger_engine):
    """PG column nullability agrees with the SQLModel definitions."""
    actual = {c["name"]: c["nullable"] for c in inspect(ledger_engine).get_columns("husk_recovery_ledger")}
    expected = {
        c.name: c.nullable for c in HuskRecoveryLedger.__table__.columns
    }
    assert set(actual) == set(expected)
    for name, nullable in expected.items():
        assert actual[name] == nullable, f"nullability drift on {name}"
    assert actual["id"] is False
    assert actual["created_at"] is False
    assert actual["kind"] is False
    assert actual["attempts"] is False


# ── (g) repository append/read on real PG ─────────────────────────────────


def test_repository_append_and_read_on_real_pg(ledger_engine):
    """The append-only repository writes once and reads over the real PG engine.

    NOTE (PG driver quirk): psycopg3 reports ``rowcount = -1`` for a Core
    ``INSERT ... ON CONFLICT DO NOTHING`` executed through ``Session.execute``,
    so the repository's ``rowcount == 0`` echo discrimination (pinned on
    SQLite in ``test_ledger_repository.py``) does not fire on PG — a duplicate
    append returns ``"written"``. What the DB DOES guarantee on PG is the
    write-once invariant via the partial UNIQUE index: no second row is
    created. This pin asserts that invariant + the read surface, not the
    SQLite-only return-value string (recorded as a finding for the lane).
    """
    repo = HuskRecoveryLedgerRepository(ledger_engine)
    row = HuskRecoveryLedger(
        kind="loss",
        instance_id="instance-1",
        idempotency_key="loss:instance-1:1",
        detail={"error_fp": "sha256:abc", "content": "SECRET"},
    )
    assert repo.append(row) == "written"
    # A retry with the SAME key (fresh row id) must NOT create a second row.
    retry = HuskRecoveryLedger(
        kind="loss",
        instance_id="instance-1",
        idempotency_key="loss:instance-1:1",
    )
    repo.append(retry)
    with ledger_engine.connect() as conn:
        n = conn.execute(
            text(
                "SELECT count(*) FROM husk_recovery_ledger "
                "WHERE idempotency_key = 'loss:instance-1:1'"
            )
        ).scalar_one()
    assert n == 1
    assert repo.has_key("loss:instance-1:1") is True
    # JSONB detail round-trips over the real PG driver. NOTE: this table was
    # built from the migration DDL, which types ``detail`` as TEXT on PG
    # (production PG uses create_all → JSONB via JSONBType); psycopg therefore
    # returns the stored JSON as a string here. Accept either representation —
    # the pin is that the two keys survive the round-trip faithfully.
    detail = repo.latest_per_instance(["instance-1"])["instance-1"].detail
    assert detail is not None
    if isinstance(detail, str):
        import json as _json

        detail = _json.loads(detail)
    assert detail["error_fp"] == "sha256:abc"
    assert detail["content"] == "SECRET"
    counts = repo.counts_by(kind="loss")
    assert any(c[0] == "loss" and c[2] >= 1 for c in counts)


# ── (b) migration 2 on real PG ────────────────────────────────────────────


def test_migration_2_adds_spool_columns_on_real_pg(scratch):
    """The A2 UP adds all five spool columns, with the DB default 'enqueued'."""
    engine, _db = scratch
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS processed_external_messages"))
        conn.execute(
            text(
                "CREATE TABLE processed_external_messages ("
                "source_id TEXT NOT NULL, external_message_id TEXT NOT NULL, "
                "processed_at TEXT NOT NULL, PRIMARY KEY (source_id, external_message_id))"
            )
        )
        for stmt in _migration_up_statements(_SPOOL_SQL):
            conn.execute(text(stmt))
    try:
        cols = {c["name"]: c for c in inspect(engine).get_columns("processed_external_messages")}
        for name in ("payload", "state", "instance_id", "updated_at", "edit_token"):
            assert name in cols
        assert "enqueued" in (cols["state"].get("default") or "")
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO processed_external_messages "
                    "(source_id, external_message_id, processed_at) "
                    "VALUES ('discord', 'm-1', '2026-11-28T00:00:00+00:00')"
                )
            )
            state = conn.execute(
                text(
                    "SELECT state FROM processed_external_messages "
                    "WHERE source_id = 'discord' AND external_message_id = 'm-1'"
                )
            ).scalar_one()
        assert state == "enqueued"
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS processed_external_messages"))


# ── (h) class-4 detection query on the PG dialect ─────────────────────────


def test_class4_detection_query_runs_on_real_pg(scratch):
    """The read-only class-4 selector returns the zombie on real PostgreSQL."""
    engine, _db = scratch
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS task"))
        conn.execute(text("DROP TABLE IF EXISTS instances"))
        conn.execute(
            text(
                "CREATE TABLE instances (instance_id TEXT PRIMARY KEY, status TEXT, "
                "parent_id TEXT, \"metadata\" JSONB)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE task (id SERIAL PRIMARY KEY, work_id TEXT, "
                "instance_id TEXT, status TEXT, created_at TIMESTAMP)"
            )
        )
        # Zombie: running instance, latest task FAILED, no live task.
        conn.execute(
            text(
                "INSERT INTO instances (instance_id, status, parent_id, \"metadata\") "
                "VALUES ('zombie-1', 'running', NULL, '{}')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO task (work_id, instance_id, status, created_at) "
                "VALUES ('w-zombie', 'zombie-1', 'failed', '2026-11-27T00:00:00')"
            )
        )
        # Healthy turn-end: idle instance, latest task COMPLETED — excluded.
        conn.execute(
            text(
                "INSERT INTO instances (instance_id, status, parent_id, \"metadata\") "
                "VALUES ('healthy-1', 'idle', NULL, '{}')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO task (work_id, instance_id, status, created_at) "
                "VALUES ('w-healthy', 'healthy-1', 'completed', '2026-11-28T00:00:00')"
            )
        )
    try:
        repo = TaskRepository(engine)
        rows = repo.find_terminal_task_on_non_terminal_instances(limit=50)
        ids = {r["instance_id"] for r in rows}
        assert "zombie-1" in ids
        assert "healthy-1" not in ids
        zombie = next(r for r in rows if r["instance_id"] == "zombie-1")
        assert zombie["task_status"] == "failed"
        for key in ("instance_status", "parent_id", "work_id", "task_terminal_at"):
            assert key in zombie
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS task"))
            conn.execute(text("DROP TABLE IF EXISTS instances"))
