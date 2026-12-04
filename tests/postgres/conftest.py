"""PostgreSQL test fixtures — opt-in test infrastructure.

This conftest lives in ``tests/postgres/`` so its autouse TRUNCATE fixture
does NOT cascade to the 8000+ SQLite tests in the rest of the suite.
Tests under this directory are opt-in via ``pytest -m postgres`` (see
``addopts`` in ``pyproject.toml``).
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Optional

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlmodel import Session, SQLModel

from tests.helpers.pg_test_credentials import pg_test_dsn, redact_pg_dsn

try:
    import psycopg.errors as pgerrs
except ImportError:  # pragma: no cover - psycopg3 is always a project dep
    pgerrs = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# --- xdist guard ---------------------------------------------------------
# PostgreSQL tests cannot run under pytest-xdist parallelism: every worker
# would call ``SQLModel.metadata.create_all()`` on the shared test database,
# and concurrent ``create_all`` calls race on shared tables (e.g.
# ``infra_asset_types``), producing ``UniqueViolation`` errors.
#
# xdist sets ``PYTEST_XDIST_WORKER`` per-worker (e.g. ``gw0``). When set, we
# apply a skip marker to every postgres test at collection time (via the
# existing ``pytest_collection_modifyitems`` hook below).
#
# Correct invocations:
#   # Serial (recommended for postgres tests):
#   pytest tests/postgres/ --override-ini="addopts=" -m postgres
#
#   # Parallel for the rest of the suite (postgres is excluded automatically
#   # by the -m 'not postgres' default and by this guard):
#   pytest -n auto -m 'not postgres'
_XDIST_WORKER_ENV = "PYTEST_XDIST_WORKER"
_RUNNING_UNDER_XDIST = _XDIST_WORKER_ENV in os.environ

# Ensure all SQLModel table classes are registered in metadata before
# ``pg_engine`` calls ``SQLModel.metadata.create_all``. Without these
# imports, ``create_all`` produces an empty schema and the autouse
# ``_pg_truncate_tables`` fixture below fails on
# ``UndefinedTable: relation "..." does not exist`` for any model
# registered by test-file imports after the session-scoped engine is built.
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401
import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.db_connection.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.job_queue.watcher_models  # noqa: F401
import daemon.repositories.mcp_server.models  # noqa: F401
import daemon.repositories.infra.models  # noqa: F401
import daemon.repositories.project.models  # noqa: F401
import daemon.repositories.source.models  # noqa: F401
import daemon.migrations.models  # noqa: F401

# Default PG connection — overridable via env vars for CI / Docker setups.
# Matches ``docker-compose.test.yml`` (user/pass: ensemble/ensemble_<dev>).
PG_HOST = os.environ.get("PG_TEST_HOST", "localhost")
PG_PORT = int(os.environ.get("PG_TEST_PORT", "5432"))
PG_DB = os.environ.get("PG_TEST_DB", "ensemble_test")
PG_USER = os.environ.get("PG_TEST_USER", "ensemble")

# The PASSWORD is NOT a module constant: it is read AT USE TIME by the
# canonical credential helper (``tests/helpers/pg_test_credentials.py``).
# That keeps the LAZY contract — an unset ``PG_TEST_PASSWORD`` surfaces
# as a RuntimeError when a PG leg sets its fixtures up, NEVER at
# import/collection time (the lane must COLLECT cleanly without the
# variable; the SQLite legs run without it).


def _pg_url(db: str | None = None) -> str:
    """The lane's PG URL — built LAZILY (the password is read HERE).

    The database name resolves exactly like the scratch-DB fence does
    (``_effective_pg_test_db``), so the URL can never point at a
    different database than the one the fence just approved.
    """
    target = db if db is not None else (os.environ.get("PG_TEST_DB") or PG_DB).strip()
    return pg_test_dsn(target, driver="postgresql+psycopg")


def __getattr__(name: str) -> str:
    """``PG_URL`` — resolved on access, never at import time.

    The historical module-level ``PG_URL`` was a plain string built at
    import; it is now a LAZY attribute, so a lane that reads it gets
    the current environment's coordinates (and the canonical RuntimeError
    when ``PG_TEST_PASSWORD`` is unset) at the moment it asks.
    """
    if name == "PG_URL":
        return _pg_url()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ─────────────────────────────────────────────────────────────────────────
# The scratch-DB fence (G5 — moved here from the resource-monitor module)
# ─────────────────────────────────────────────────────────────────────────
#
# WHY THIS FENCE LIVES IN THE SHARED CONFTEST: the shared
# ``pg_engine`` fixture runs ``SQLModel.metadata.drop_all(engine)`` on
# the TARGET database at session setup (see below). A fence that only
# existed inside ONE module left every OTHER module of this lane
# unguarded — an ad-hoc ``pytest tests/postgres/`` run dropped every
# table of the conftest's default target (``ensemble_test``) with no
# guard at all. The fence is now a session-scoped DEPENDENCY of the
# shared ``pg_engine``, so it runs BEFORE the engine exists, i.e.
# before any SQL (and before the ``drop_all``) can reach the target.
#
# THE RULES (in order — the first refusal wins):
#
#   1. FORBIDDEN NAMES — refused unconditionally. ``ensemble_prod``,
#      ``ensemble_dev`` and ``ensemble_prod_test`` are LIVE databases
#      (or live-shaped); nothing can add them to the allowlist.
#   2. ALLOWLIST — the target name must be an EXACT member of
#      ``ALLOWED_SCRATCH_DBS`` (or of the exact names a pack declared
#      through ``PG_TEST_ALLOWED_DBS``). EXACT-name membership only:
#      NEVER a substring / prefix / pattern heuristic — a name like
#      ``ensemble_prod_test`` is NOT scratch.
#   3. OWNERSHIP — a REJECTION-side signal only, never an acceptance
#      rule. A scratch database whose owner role ALSO owns a live
#      database is refused (it is co-owned with production). ACCEPTING
#      A DATABASE BY OWNERSHIP IS FORBIDDEN: in this deployment the
#      ``ensemble`` role owns ``ensemble_prod`` / ``ensemble_dev``, so
#      an ownership-based acceptance rule would ADMIT PRODUCTION.

#: The EXACT set of database names the PostgreSQL lane may touch.
ALLOWED_SCRATCH_DBS = frozenset(
    {
        # The conftest's own default — the existing lane's sanctioned
        # throwaway (``admittable_work_pg_test.sh``,
        # ``pg_pending_watchers_probe_test.sh``,
        # ``wanderer_completion_pg_test.sh``,
        # ``c2_pg_manager_unit_test.sh`` and the attestation lane all
        # export ``PG_TEST_DB=ensemble_test``).
        "ensemble_test",
        "ensemble_dev_test_only",
        "ensemble_test_only",
        # The resource-monitor flusher pack's OWN throwaway database
        # (created and dropped by the pack script).
        "ensemble_test_only_rmflusher",
        # The throwaway names the repo's own PG packs create (the
        # ladder pack's private cluster and the stage-2 / stage-3
        # attestation packs' clusters). All are created by a pack and
        # dropped with it; they are here because the shared fixture —
        # and therefore this fence — runs against them.
        "ensemble_rl_p1",
        "ensemble_test_stage2",
        "ensemble_test_stage3",
    }
)

#: The names that are ALWAYS refused — whatever else is declared.
FORBIDDEN_DB_NAMES = frozenset(
    {
        "ensemble_prod",
        "ensemble_dev",
        "ensemble_prod_test",
    }
)

#: The shared legacy throwaways whose owner role ALSO owns a live
#: database in this deployment (the ``ensemble`` role owns
#: ``ensemble_prod`` / ``ensemble_dev`` and the legacy scratch DBs).
#: They are allowlisted BY EXACT NAME and are the ONLY exemption from
#: the ownership rejection — the rejection exists to catch a
#: PRODUCTION-OWNED database smuggled into the allowlist, not to
#: second-guess the repo's own sanctioned throwaways.
CO_OWNED_LEGACY_THROW_AWAYS = frozenset({"ensemble_test", "ensemble_test_only"})

#: The env var a pack uses to declare the EXACT name of a throwaway
#: database it created itself (the name cannot be hardcoded when the
#: pack generates a random one). EXACT names only — a comma-separated
#: list of database names, never a pattern. A declared name can never
#: widen the set past ``FORBIDDEN_DB_NAMES`` (checked below).
ALLOWED_DBS_ENV = "PG_TEST_ALLOWED_DBS"


def _effective_pg_test_db() -> str:
    """The database the shared ``pg_engine`` will touch."""
    return (os.environ.get("PG_TEST_DB") or PG_DB).strip()


def _env_declared_dbs() -> set[str]:
    """The exact database names a pack declared via ``PG_TEST_ALLOWED_DBS``."""
    raw = os.environ.get(ALLOWED_DBS_ENV) or ""
    return {part.strip() for part in raw.split(",") if part.strip()}


def _database_owner(db_name: str) -> Optional[str]:
    """The owner role of ``db_name`` (None when unknown).

    ``None`` means UNKNOWN — the database does not exist, or the
    catalog could not be read (an unreachable server, a missing
    privilege). The ownership rejection treats "unknown" as
    "cannot refuse" (it never accepts on ownership, so an unknown
    owner cannot widen the allowlist).
    """
    # The admin URL is built OUTSIDE the try: a missing
    # ``PG_TEST_PASSWORD`` must raise the canonical RuntimeError, never
    # be swallowed by the broad except below (which would silently skip
    # the ownership rejection — a REJECTION-side signal we must not
    # lose).
    url = pg_test_dsn("postgres", driver="postgresql+psycopg")
    try:
        engine = create_engine(url, pool_pre_ping=True, future=True)
        try:
            with engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT pg_get_userbyid(datdba) FROM pg_database "
                        "WHERE datname = :n"
                    ),
                    {"n": db_name},
                ).first()
        finally:
            engine.dispose()
    except Exception as exc:  # pragma: no cover - environment-dependent
        logger.warning(
            "PG fence: could not read the owner of %r (%s: %s) — the "
            "ownership rejection is skipped for this run",
            db_name,
            type(exc).__name__,
            str(exc)[:120],
        )
        return None
    return None if row is None else str(row[0])


def _refuse(message: str) -> None:
    raise RuntimeError(f"refused: {message}")


def check_scratch_db_fence() -> None:
    """THE FENCE — fail-closed, and it runs BEFORE the target is touched.

    Raises ``RuntimeError`` when the target database is not a
    sanctioned scratch database. Called by the session-scoped
    ``pg_scratch_db_fence`` fixture, which the shared ``pg_engine``
    depends on — so the ordering is a property of the fixture graph,
    not of fixture-resolution luck.
    """
    db = _effective_pg_test_db()
    if db in FORBIDDEN_DB_NAMES:
        _refuse(
            f"PG_TEST_DB={db!r} is a LIVE database "
            f"(forbidden set: {sorted(FORBIDDEN_DB_NAMES)}) — the shared "
            "pg_engine drops every table of the target at session setup, "
            "so it only ever runs against a sanctioned scratch database"
        )
    declared = _env_declared_dbs()
    forbidden_declared = declared & FORBIDDEN_DB_NAMES
    if forbidden_declared:
        _refuse(
            f"{ALLOWED_DBS_ENV} declares the live database(s) "
            f"{sorted(forbidden_declared)} — a live database can never be "
            "declared into the allowlist"
        )
    allowed = set(ALLOWED_SCRATCH_DBS) | declared
    if db not in allowed:
        _refuse(
            f"PG_TEST_DB={db!r} is not in the hard scratch allowlist "
            f"{sorted(allowed)} (EXACT-name membership — no substring "
            "heuristic)"
        )
    # OWNERSHIP — a REJECTION-side signal only.
    if db in CO_OWNED_LEGACY_THROW_AWAYS:
        return
    owner = _database_owner(db)
    if owner is None:
        return
    for live in sorted(FORBIDDEN_DB_NAMES):
        if _database_owner(live) == owner:
            _refuse(
                f"the owner role {owner!r} of the scratch database "
                f"{db!r} also owns the live database {live!r} — a "
                "scratch database must not be co-owned with production"
            )


# Auto-apply the ``postgres`` marker to every test collected in this
# directory so ``pytest -m postgres`` selects them and the default
# ``-m 'not integration and not postgres'`` addopts skips them.
# Also skip every postgres test when running under xdist (see xdist guard
# above).
def pytest_collection_modifyitems(config, items):
    postgres_marker = pytest.mark.postgres
    xdist_skip_marker = pytest.mark.skip(
        reason="PostgreSQL tests cannot run under xdist (schema conflicts). "
        "Run serially: pytest tests/postgres/ --override-ini=\"addopts=\" -m postgres"
    )
    for item in items:
        # Restrict to tests under tests/postgres/ — anything else that
        # happens to import this conftest via parent-directory inheritance
        # is left alone.
        if "tests/postgres/" in str(item.fspath):
            item.add_marker(postgres_marker)
            if _RUNNING_UNDER_XDIST:
                item.add_marker(xdist_skip_marker)


# PostgreSQL SQLSTATE codes that indicate an authentication failure (as
# opposed to "PG is down"). Surfacing these distinctly helps users tell
# "wrong password" from "service not running" without flipping a server.
_AUTH_SQLSTATES = {"28000", "28P01"}
_AUTH_MESSAGE_HINTS = (
    "password authentication failed",
    "authentication failed",
)


def _is_auth_failure(exc: BaseException) -> bool:
    """True if the given DBAPI/OperationalError is a PG auth failure."""
    orig = getattr(exc, "orig", exc)
    # psycopg3-native class check (most reliable)
    if pgerrs is not None and isinstance(
        orig, (pgerrs.InvalidPassword, pgerrs.InvalidAuthorizationSpecification)
    ):
        return True
    # Fallback: SQLSTATE on the diag object or direct attribute
    sqlstate = getattr(getattr(orig, "diag", None), "sqlstate", None) or getattr(
        orig, "sqlstate", None
    )
    if sqlstate in _AUTH_SQLSTATES:
        return True
    # Last-resort string match
    msg = str(exc).lower()
    return any(hint in msg for hint in _AUTH_MESSAGE_HINTS)


def _probe_postgres(url: str) -> Engine | None:
    """Return a connected Engine, or None if PostgreSQL is unreachable.

    Skips the whole test session cleanly when PG is unavailable — never
    errors. Distinguishes authentication failures from "PG is down" so
    the skip message is diagnostic instead of misleading.
    """
    try:
        engine = create_engine(url, pool_pre_ping=True, future=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return engine
    except OperationalError as exc:
        # Connection-level failure. Could be "PG not running" or "wrong
        # password" — split them so the user gets a useful skip reason.
        # The URL is REDACTED (the password component masked): the DSN
        # carries the operator's real password, and a warning is exactly
        # what lands in CI output.
        safe_url = redact_pg_dsn(url)
        if _is_auth_failure(exc):
            logger.warning(
                "PostgreSQL auth failed for %s: %s "
                "(check PG_TEST_USER / PG_TEST_PASSWORD)",
                safe_url, exc,
            )
            return None
        logger.warning("PostgreSQL unreachable at %s: %s", safe_url, exc)
        return None
    except DBAPIError as exc:
        logger.warning(
            "PostgreSQL DBAPI error for %s: %s", redact_pg_dsn(url), exc
        )
        return None
    except Exception as exc:  # pragma: no cover - environment-dependent
        logger.warning(
            "PostgreSQL probe failed unexpectedly for %s: %s",
            redact_pg_dsn(url),
            exc,
        )
        return None


@pytest.fixture(scope="session", autouse=True)
def pg_scratch_db_fence():
    """The scratch-DB fence — the FIRST thing that runs in this lane.

    It is an explicit DEPENDENCY of the shared ``pg_engine`` fixture,
    so pytest creates it BEFORE the engine exists — i.e. before any
    SQL (and before the session-scoped ``drop_all``) can reach the
    target database. See :func:`check_scratch_db_fence` for the rules.
    It is ALSO autouse, so a module that shadows ``pg_engine`` cannot opt out.
    """
    check_scratch_db_fence()
    return True


@pytest.fixture(scope="session")
def pg_engine(pg_scratch_db_fence):
    """Session-scoped PostgreSQL engine.

    Skips the entire module if PostgreSQL is unreachable. Creates the full
    SQLModel schema on setup and drops it on teardown so the test database
    is left clean.

    The ``pg_scratch_db_fence`` dependency is what makes the
    ``drop_all`` below safe: the fence refuses a live (or
    non-allowlisted) target BEFORE the engine — and therefore the
    ``drop_all`` — exists.
    """
    # LAZY: the password is read HERE (fixture setup), so an unset
    # PG_TEST_PASSWORD fails the PG leg with the canonical message
    # instead of breaking collection.
    url = _pg_url()
    engine = _probe_postgres(url)
    if engine is None:
        # The URL is REDACTED (password component masked) — a skip
        # reason lands in CI output and must never carry the operator's
        # real password.
        pytest.skip(f"PostgreSQL not available at {redact_pg_dsn(url)}")

    # F-1 (durability-f1-f2 / phase1, branch defect fix): the
    # PG test database is session-scoped and shared. If a prior
    # session crashed before teardown, the database may hold a
    # STALE schema (tables from a prior model set, missing
    # columns added in later branches — e.g. the F-1
    # ``auto_continued_at`` column on ``task``). The
    # ``SQLModel.metadata.create_all`` call is a CREATE-only
    # operation: it does NOT ALTER existing tables to add new
    # columns. So a stale schema would silently miss the new
    # columns, and tests that INSERT into the new column would
    # fail with ``UndefinedColumn``.
    #
    # The fix: ``drop_all`` BEFORE ``create_all`` at session
    # setup. This ensures a clean slate regardless of the prior
    # session's teardown state. The teardown-time ``drop_all``
    # remains for the normal-path cleanup.
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    try:
        yield engine
    finally:
        try:
            SQLModel.metadata.drop_all(engine)
        finally:
            engine.dispose()


@pytest.fixture
def pg_session_factory(pg_engine):
    """Function-scoped factory returning a SQLModel ``Session``.

    SQLModel's ``Session`` exposes the ``.exec()`` convenience API used
    throughout the daemon's repositories, so callers can do
    ``session.exec(select(...)).all()`` directly. Each ``with`` block
    opens and closes a session on the shared engine.
    """

    @contextmanager
    def _create():
        session = Session(pg_engine)
        try:
            yield session
        finally:
            session.close()

    return _create


@pytest.fixture
def pg_repository_factory(pg_engine):
    """Factory for repository instances bound to the PG engine.

    Repositories take ``engine`` positionally (verified against
    ``daemon/repositories/factory.py`` and every ``__init__`` signature in
    ``daemon/repositories/**/repository.py``). Example::

        job_repo = pg_repository_factory(JobRepository)
        project_repo = pg_repository_factory(SQLModelProjectRepository)

    For repositories that need extra kwargs (e.g. ``TaskRepository`` takes
    ``on_pending_task``), pass them positionally / by keyword after the
    factory's first arg.
    """
    def _create(repo_cls, *args, **kwargs):
        return repo_cls(pg_engine, *args, **kwargs)

    return _create


@pytest.fixture(autouse=True)
def _pg_truncate_tables(pg_engine):
    """TRUNCATE every SQLModel table before each PG test.

    ``TRUNCATE ... RESTART IDENTITY CASCADE`` handles foreign-key cascades
    automatically and resets auto-increment sequences, so we don't need to
    disable FK triggers (which requires a superuser-set
    ``session_replication_role``). Truncating in reverse metadata order is
    a belt-and-braces measure for any FK cycles that survive CASCADE.
    """
    tables = [t.name for t in reversed(SQLModel.metadata.sorted_tables)]
    if not tables:
        yield
        return

    with pg_engine.begin() as conn:
        joined = ", ".join(f'"{name}"' for name in tables)
        conn.execute(text(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def pg_two_connections(pg_engine):
    """Yield two independent connections for Phase 3 concurrency tests.

    Each call opens a fresh pair from the shared engine pool so the two
    connections have separate transaction state. Use to simulate two
    competing workers racing on the same row::

        with pg_two_connections() as (conn_a, conn_b):
            ...
    """
    @contextmanager
    def _create():
        conn1 = pg_engine.connect()
        conn2 = pg_engine.connect()
        try:
            yield conn1, conn2
        finally:
            conn1.close()
            conn2.close()

    return _create


@pytest.fixture
def pg_url() -> str:
    """Expose the PG connection URL for tests that build their own engine."""
    return _pg_url()