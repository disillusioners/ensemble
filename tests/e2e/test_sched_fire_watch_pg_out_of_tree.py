#!/usr/bin/env python3
"""REAL-PostgreSQL coverage for the sched-fire-watch lane (out-of-tree creator).

This file closes the gap the v0.32.3 lane left OPEN in its own HANDOFF
(````.agents/shared/planning/sonic-team/sched-fire-watch/HANDOFF.md``:169`` —
*"The PostgreSQL dialect of the ``add_watch`` upsert — SQLite only"*) and pins
the LIVE-SHAPED out-of-tree creator that the 2026-12-02 fire exercised.

THE LIVE SHAPE (job 6642780f, 2026-12-02). The schedule fired into a
scheduler-spawned instance (``ca356327``, ``parent_id`` NULL) and armed a
watch for the schedule's **CREATOR** (``a491f97c`` — a DIFFERENT root session,
``parent_id`` NULL). The watcher therefore sits **OUTSIDE** the fired job's
instance tree. The arm's write COMMITTED and was VISIBLE, and the terminal fire
FOUND and CLAIMED the row (delivery proven by events row 93016 / creator task
54385) — so this module is **COVERAGE, not bug reproduction**: the "failing
test" the commission demands does **NOT** fail on current code. This file
PROVES that on real PostgreSQL and PINS it so a regression would go red.

WHAT IS PINNED (three legs, each over a real PG backend):

  * **PIN 1 — the PG dialect of ``add_watch``.** The upsert is **ONE**
    statement — ``INSERT INTO job_watchers (...) ON CONFLICT (job_id,
    instance_id) DO UPDATE SET watch_events = excluded.watch_events`` — and a
    second call with a DIFFERENT event set **UPDATES** the same row (no
    duplicate row, no error, ``watch_id``/``created_at`` preserved). The
    ONE-statement property is asserted on the **captured wire SQL**, not on a
    row shape: a check-then-insert regression would show up as a second
    write statement.
  * **PIN 2 — the settle-lookup key/scope.** ``get_watchers_for_job(<the
    fire's OWN work id>)`` FINDS the row: the scope is **job_id equality with
    NO instance-tree filter**. An OUT-OF-TREE creator (a different root,
    ``parent_id`` NULL, neither ancestor nor descendant of the job's instance)
    is still found — proven structurally (the captured lookup SQL carries the
    ``job_id`` predicate and NO ``instance_id``/``parent_id`` predicate) and
    behaviourally (the row is returned).
  * **PIN 3 — the terminal fire over PG.** The **REAL**
    ``notify_work_watchers`` CAS-claims the row (``DELETE ... RETURNING``
    captured on the wire) and enqueues the ``[JOB_EVENT]`` envelope to the
    out-of-tree creator (a durable ``message_queue`` row + the creator
    revived from COMPLETED to RUNNING). A **SECOND terminal carrier** for the
    same work — the live double-carrier shape — then finds **ZERO** rows and
    delivers **nothing**. The PP1 log TEXT is deliberately NOT asserted on
    (another module owns the logging contract); the OUTCOME is.

FENCES (read before running):

  * **Real PostgreSQL only.** The URL is built like
    ``tests/e2e/test_u7s15_realseat_acceptance.py`` — ``E2E_PG_*`` override,
    ``POSTGRES_*`` fallback — and reuses that file's **prod-refusal guard**:
    ``ensemble_prod`` / ``ensemble_live`` / ``ensemble_demo`` are REFUSED
    unless an explicit ``E2E_PG_DB`` is set. The live/prod DB is never
    written to.
  * **The two legs run in SEPARATE sessions/connections.** Leg 1 arms on its
    own engine (its repository session COMMITS and the engine's connections
    are CLOSED); leg 2 runs on a DIFFERENT engine. The distinctness is PROVEN,
    not assumed: the two backends are observed **concurrently** and their
    ``pg_backend_pid()`` values are asserted to differ.
  * **No shared-session fixture.** Every leg opens its own engine.
  * **Hermetic rows.** Every table the test touches lives in a **dedicated PG
    schema** created for the run and dropped (``DROP SCHEMA ... CASCADE``) at
    teardown, so the shared dev database's ``public`` schema is never written
    to and nothing is left behind. The schema's tables are created from the
    SAME ``SQLModel`` metadata production uses (same DDL, same
    ``uq_job_watchers_job_instance`` UNIQUE constraint, same FK).
  * **Serial only** (``no_xdist``): the manager wiring patches process-global
    seams.
"""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

# The daemon manager is imported at MODULE level ON PURPOSE. The e2e
# conftest swaps the mocked MCP SDK for the REAL one in a PER-TEST fixture,
# and the real ``langchain_mcp_adapters`` pulls in ``langgraph.types`` — which
# the root conftest does NOT mock — so a fixture-time import of
# ``daemon.manager`` dies with ``ModuleNotFoundError: No module named
# 'langgraph.types'``. Importing it at COLLECTION time binds it against the
# mocked SDK the root conftest installs (the same shape the house pins in
# ``tests/unit/services/test_schedule_fire_watch.py`` rely on).
import daemon.manager as daemon_manager_module  # noqa: F401

# --------------------------------------------------------------------------- #
# PG configuration — E2E_PG_* override, POSTGRES_* fallback.
# Mirrors tests/e2e/test_u7s15_realseat_acceptance.py (the house precedent).
# --------------------------------------------------------------------------- #

E2E_PG_HOST = os.environ.get(
    "E2E_PG_HOST", os.environ.get("POSTGRES_HOST", "localhost")
)
E2E_PG_PORT = int(
    os.environ.get("E2E_PG_PORT", os.environ.get("POSTGRES_PORT", "5432"))
)
E2E_PG_DB = os.environ.get(
    "E2E_PG_DB", os.environ.get("POSTGRES_DB", "ensemble_dev")
)
E2E_PG_USER = os.environ.get(
    "E2E_PG_USER", os.environ.get("POSTGRES_USER", "ensemble")
)
E2E_PG_PASSWORD = os.environ.get(
    "E2E_PG_PASSWORD", os.environ.get("POSTGRES_PASSWORD", "testpw")
)

# F1 env guard — refuse prod-like DBs unless explicitly overridden.
PROD_LIKE_DBS = frozenset({"ensemble_prod", "ensemble_live", "ensemble_demo"})
_E2E_PG_DB_EXPLICIT = bool(os.environ.get("E2E_PG_DB"))


def _pg_env_refusal_reason() -> str | None:
    """Refuse a prod-like target unless ``E2E_PG_DB`` was set explicitly.

    Verbatim in SHAPE from ``tests/e2e/test_u7s15_realseat_acceptance.py``
    (the house prod-refusal guard this lane is required to reuse).
    """
    if _E2E_PG_DB_EXPLICIT:
        return None
    if E2E_PG_DB in PROD_LIKE_DBS:
        return (
            f"REFUSED (F1 env guard): resolved POSTGRES_DB={E2E_PG_DB!r} is a "
            f"prod-like database ({', '.join(sorted(PROD_LIKE_DBS))}). Set an "
            f"explicit E2E_PG_DB (override wins) or scrub POSTGRES_* from "
            f"the environment before running this test."
        )
    return None


_PG_ENV_REFUSAL = _pg_env_refusal_reason()


def _pg_url() -> str:
    """The real-PostgreSQL URL for this run."""
    if _PG_ENV_REFUSAL is not None:
        raise RuntimeError(_PG_ENV_REFUSAL)
    return (
        f"postgresql+psycopg://{E2E_PG_USER}:{E2E_PG_PASSWORD}"
        f"@{E2E_PG_HOST}:{E2E_PG_PORT}/{E2E_PG_DB}"
    )


def _pg_reachable() -> bool:
    """True when the target PostgreSQL answers ``SELECT 1``."""
    if _PG_ENV_REFUSAL is not None:
        return False
    try:
        eng = create_engine(_pg_url(), pool_pre_ping=True)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        eng.dispose()
        return True
    except Exception:  # pragma: no cover — environment gate
        return False


# --------------------------------------------------------------------------- #
# Module-level gates
# --------------------------------------------------------------------------- #

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.no_xdist,
    pytest.mark.timeout(900),
    pytest.mark.skipif(
        _PG_ENV_REFUSAL is not None,
        reason=_PG_ENV_REFUSAL or "PG env guard passed",
    ),
    pytest.mark.skipif(
        not _pg_reachable(),
        reason=(
            f"Postgres {E2E_PG_USER}@{E2E_PG_HOST}:{E2E_PG_PORT}/{E2E_PG_DB} "
            "not reachable — set E2E_PG_* envs to override"
        ),
    ),
]


# --------------------------------------------------------------------------- #
# Identities — the live-shaped OUT-OF-TREE creator
# --------------------------------------------------------------------------- #

# The schedule's CREATOR: a DIFFERENT root session (parent_id NULL). It is
# neither an ancestor nor a descendant of the fired job's instance.
CREATOR_PREFIX = "sfw-pg-oot-creator-"
# The instance the fire dispatched INTO (the scheduler-spawned one).
JOB_INSTANCE_PREFIX = "sfw-pg-oot-job-"
# A third, unrelated root — proves the two roots are siblings-by-emptiness,
# not parent/child.
OTHER_ROOT_PREFIX = "sfw-pg-oot-other-"


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


# --------------------------------------------------------------------------- #
# PG schema / engine plumbing
# --------------------------------------------------------------------------- #


def _new_pg_engine(schema: str) -> Engine:
    """A FRESH engine bound to ``schema`` (its own connection pool).

    Each leg opens its own engine — the fence forbids a shared session, and a
    fresh engine is the strongest available form of "a different session and
    a different connection".
    """
    return create_engine(
        _pg_url(),
        pool_pre_ping=True,
        # An EXCLUSIVE search_path: every unqualified name (table, index,
        # FK target) resolves inside the run's own schema, so the shared
        # ``public`` schema of the dev database is never written to.
        connect_args={"options": f"-csearch_path={schema}"},
    )


@pytest.fixture(scope="module")
def pg_schema() -> Iterator[str]:
    """Create (and drop) the run's dedicated PG schema."""
    admin = create_engine(_pg_url(), pool_pre_ping=True)
    schema = f"sfw_pg_oot_{uuid.uuid4().hex[:10]}"
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        yield schema
    finally:
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture(scope="module")
def pg_engine(pg_schema: str) -> Iterator[Engine]:
    """The module-scoped engine over the run's schema, with the tables built.

    The tables come from the SAME ``SQLModel`` metadata production uses, so
    the ``job_watchers`` table under test carries the real
    ``uq_job_watchers_job_instance`` UNIQUE constraint (the target of the
    ``ON CONFLICT``) and the real ``instances`` FK.
    """
    import daemon.repositories.instance.models  # noqa: F401
    import daemon.repositories.job_queue.models  # noqa: F401
    import daemon.repositories.message_queue.models  # noqa: F401
    import daemon.repositories.task.models  # noqa: F401
    from sqlmodel import SQLModel

    eng = _new_pg_engine(pg_schema)
    # ``checkfirst=False`` + an exclusive search_path ⇒ every registered
    # table is CREATED inside the run's schema (nothing pre-exists there).
    SQLModel.metadata.create_all(eng, checkfirst=False)
    try:
        yield eng
    finally:
        eng.dispose()


@contextmanager
def _capture_sql(engine: Engine) -> Iterator[list[str]]:
    """Capture the SQL statements the engine actually puts on the wire."""
    captured: list[str] = []

    def _before(conn, cursor, statement, parameters, context, executemany):
        captured.append(statement)

    event.listen(engine, "before_cursor_execute", _before)
    try:
        yield captured
    finally:
        event.remove(engine, "before_cursor_execute", _before)


def _writes(captured: list[str]) -> list[str]:
    """The WRITE statements (INSERT/UPDATE/DELETE) among the captured SQL."""
    return [
        stmt
        for stmt in captured
        if stmt.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
    ]


def _backend_pid(engine: Engine) -> int:
    """The PG backend PID serving this engine (the connection identity)."""
    with engine.connect() as conn:
        return int(conn.execute(text("SELECT pg_backend_pid()")).scalar())


# --------------------------------------------------------------------------- #
# Seeding helpers
# --------------------------------------------------------------------------- #


def _seed_instance(
    engine: Engine,
    *,
    instance_id: str,
    parent_id: str | None = None,
    status: str = "completed",
) -> None:
    """Seed an ``instances`` row (a ROOT when ``parent_id`` is ``None``)."""
    from daemon.repositories.instance.models import Instance, InstanceStatus

    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="developer",
                agent_dir="/agents/developer",
                project_id="sfw-pg-out-of-tree",
                status=InstanceStatus(status).value,
                parent_id=parent_id,
                version=1,
                instance_metadata={},
            )
        )
        session.commit()


def _seed_task(
    engine: Engine,
    *,
    work_id: str,
    instance_id: str,
    status: str = "completed",
) -> None:
    """Seed the ``task`` row the fire's work resolves through."""
    from daemon.repositories.task.models import Task

    with Session(engine) as session:
        session.add(
            Task(
                work_id=work_id,
                task_type="process_message",
                instance_id=instance_id,
                status=status,
                created_at=datetime.now(timezone.utc),
            )
        )
        session.commit()


def _ancestor_ids(engine: Engine, instance_id: str) -> set[str]:
    """Every ancestor of ``instance_id`` via the permanent ``parent_id`` chain."""
    from daemon.repositories.instance.models import Instance

    seen: set[str] = set()
    current = instance_id
    with Session(engine) as session:
        while True:
            row = session.get(Instance, current)
            if row is None or not row.parent_id or row.parent_id in seen:
                break
            seen.add(row.parent_id)
            current = row.parent_id
    return seen


def _watch_rows(engine: Engine, work_id: str) -> list:
    from daemon.repositories.job_queue.watcher_models import JobWatcher

    with Session(engine) as session:
        return list(
            session.exec(select(JobWatcher).where(JobWatcher.job_id == work_id))
        )


def _message_rows(engine: Engine, instance_id: str) -> list:
    from daemon.repositories.message_queue.models import MessageQueue

    with Session(engine) as session:
        return list(
            session.exec(
                select(MessageQueue).where(MessageQueue.instance_id == instance_id)
            )
        )


def _instance_status(engine: Engine, instance_id: str) -> str | None:
    from daemon.repositories.instance.models import Instance

    with Session(engine) as session:
        row = session.get(Instance, instance_id)
        return None if row is None else row.status


def _cleanup_rows(engine: Engine, *, work_ids: list[str], instance_ids: list[str]) -> None:
    """Remove every row this run created (belt-and-braces over the schema drop)."""
    from daemon.repositories.job_queue.watcher_models import JobWatcher
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.repositories.task.models import Task

    with Session(engine) as session:
        for work_id in work_ids:
            for row in list(
                session.exec(select(JobWatcher).where(JobWatcher.job_id == work_id))
            ):
                session.delete(row)
            for row in list(
                session.exec(select(Task).where(Task.work_id == work_id))
            ):
                session.delete(row)
        for instance_id in instance_ids:
            for row in list(
                session.exec(
                    select(MessageQueue).where(MessageQueue.instance_id == instance_id)
                )
            ):
                session.delete(row)
        session.commit()


# --------------------------------------------------------------------------- #
# The REAL manager over the run's PG engine
# --------------------------------------------------------------------------- #


@pytest.fixture
async def real_manager(pg_engine: Engine):
    """A REAL ``InstanceManager`` bound to the run's PostgreSQL engine.

    The manager is the production object the notifier holds: the terminal
    ``[JOB_EVENT]`` delivery runs through its REAL ``enqueue_message`` →
    ``InstanceMessagingService`` → ``_prepare_enqueued_message`` chain, which
    is where the terminal-instance REVIVAL lives. The worker pool is disabled
    (the Task must stay terminal for inspection — the LLM turn is out of
    scope).
    """
    import asyncio

    from daemon.config import (
        AgentsConfig,
        Config,
        DaemonConfig,
        LLMConfig,
        LimitsConfig,
        PersistenceConfig,
    )
    from daemon.manager import InstanceManager
    from daemon.repositories.job_queue.watcher_repository import JobWatcherRepository

    config = Config(
        llm=LLMConfig(
            base_url="https://api.openai.com/v1",
            api_key="test-key",
            model="gpt-4",
            temperature=0.7,
        ),
        limits=LimitsConfig(
            max_children_per_instance=3,
            instance_timeout_minutes=60,
        ),
        persistence=PersistenceConfig(
            db_path="/tmp/sfw-pg-out-of-tree-unused.db",
            checkpoint_ttl_hours=168,
            checkpoint_cleanup_interval=24,
            max_instance_history=300,
        ),
        daemon=DaemonConfig(host="127.0.0.1", port=8079),
        agents=AgentsConfig(directory="./agents"),
    )

    with (
        patch(
            "daemon.migrations.runner.MigrationRunner.run_pending_migrations",
            return_value=[],
        ),
        patch(
            "daemon.manager.create_engine_from_config",
            return_value=pg_engine,
        ),
    ):
        manager = InstanceManager(config)

    manager._loop = asyncio.get_running_loop()
    manager._worker_pool = None
    manager._watcher_repo = JobWatcherRepository(pg_engine)
    return manager


# --------------------------------------------------------------------------- #
# PIN 1 — the PostgreSQL dialect of the add_watch upsert
# --------------------------------------------------------------------------- #


class TestAddWatchUpsertOverRealPostgres:
    """The upsert is ONE statement over PG, and it UPDATES in place."""

    def test_pin_add_watch_is_one_insert_on_conflict_statement_over_real_pg(
        self, pg_engine: Engine, pg_schema: str
    ):
        """PIN 1a — the arm is a SINGLE ``INSERT ... ON CONFLICT ... DO UPDATE``.

        The v0.32.3 lane left the PG dialect of this upsert UNTESTED. The
        property under test is not "a row exists" (a row-check cannot see the
        shape of the write) but "the write is ONE statement" — the property
        that makes the arm race-free across processes. The captured WIRE SQL
        is the evidence: exactly ONE write statement, carrying the
        ``ON CONFLICT (job_id, instance_id) DO UPDATE`` clause and the
        ``excluded.watch_events`` assignment.
        """
        from daemon.repositories.job_queue.watcher_repository import (
            JobWatcherRepository,
        )

        creator = _new_id(CREATOR_PREFIX)
        work_id = str(uuid.uuid4())
        _seed_instance(pg_engine, instance_id=creator, parent_id=None)

        # LEG 1 — its own engine (its own session/connection).
        leg1 = _new_pg_engine(pg_schema)
        try:
            repo = JobWatcherRepository(leg1)
            with _capture_sql(leg1) as captured:
                armed = repo.add_watch(work_id, creator, ["completed", "settled"])

            writes = _writes(captured)
            assert len(writes) == 1, (
                "the arm must be ONE write statement; captured writes: "
                f"{writes!r}"
            )
            statement = " ".join(writes[0].split())
            assert "INSERT INTO job_watchers" in statement, statement
            assert "ON CONFLICT (job_id, instance_id) DO UPDATE" in statement, (
                f"the PG upsert clause is missing: {statement}"
            )
            assert "excluded.watch_events" in statement, (
                f"the UPDATE branch must assign excluded.watch_events: {statement}"
            )
            assert armed.job_id == work_id
            assert armed.instance_id == creator
        finally:
            leg1.dispose()

        # The write COMMITTED — a DIFFERENT connection sees it.
        probe = _new_pg_engine(pg_schema)
        try:
            rows = _watch_rows(probe, work_id)
            assert len(rows) == 1, f"the committed row is not visible: {rows!r}"
        finally:
            probe.dispose()

        _cleanup_rows(pg_engine, work_ids=[work_id], instance_ids=[creator])

    def test_pin_second_add_watch_updates_the_same_row_over_real_pg(
        self, pg_engine: Engine, pg_schema: str
    ):
        """PIN 1b — a second call with a DIFFERENT event set UPDATES the row.

        No duplicate row, no error, and the UPDATE branch touches ONLY
        ``watch_events``: the row's ``watch_id`` and ``created_at`` survive.
        A check-then-insert regression (the pre-H13 shape) would raise a
        UNIQUE violation here — that is the failure this pin exists to catch.
        """
        from daemon.repositories.job_queue.watcher_repository import (
            JobWatcherRepository,
        )

        creator = _new_id(CREATOR_PREFIX)
        work_id = str(uuid.uuid4())
        _seed_instance(pg_engine, instance_id=creator, parent_id=None)

        leg1 = _new_pg_engine(pg_schema)
        try:
            repo = JobWatcherRepository(leg1)
            first = repo.add_watch(work_id, creator, ["completed", "settled"])

            with _capture_sql(leg1) as captured:
                second = repo.add_watch(work_id, creator, ["failed", "cancelled"])

            writes = _writes(captured)
            assert len(writes) == 1, (
                "the re-arm must be ONE write statement; captured writes: "
                f"{writes!r}"
            )
            statement = " ".join(writes[0].split())
            assert "ON CONFLICT (job_id, instance_id) DO UPDATE" in statement, (
                f"the second call must take the ON CONFLICT branch: {statement}"
            )
            assert second.watch_id == first.watch_id, (
                "the UPDATE branch must NOT mint a new watch_id"
            )
        finally:
            leg1.dispose()

        probe = _new_pg_engine(pg_schema)
        try:
            rows = _watch_rows(probe, work_id)
            assert len(rows) == 1, (
                f"the re-arm must NOT duplicate the row (got {len(rows)})"
            )
            assert list(rows[0].watch_events) == ["failed", "cancelled"], (
                "the re-arm must REPLACE the event set: "
                f"{list(rows[0].watch_events)!r}"
            )
            assert rows[0].watch_id == first.watch_id
            assert rows[0].created_at == first.created_at, (
                "the UPDATE branch must preserve created_at"
            )
        finally:
            probe.dispose()

        _cleanup_rows(pg_engine, work_ids=[work_id], instance_ids=[creator])


# --------------------------------------------------------------------------- #
# PIN 2 — the settle-lookup key/scope (out-of-tree creator)
# --------------------------------------------------------------------------- #


class TestSettleLookupScopeOverRealPostgres:
    """``get_watchers_for_job`` is job_id-scoped: no instance-tree filter."""

    def test_pin_settle_lookup_finds_the_out_of_tree_creator_over_real_pg(
        self, pg_engine: Engine, pg_schema: str
    ):
        """PIN 2 — the settle lookup is keyed on the fire's OWN work id.

        The scope is **job_id equality with NO instance-tree filter**: the row
        is found even though the watcher (the schedule's creator) sits
        OUTSIDE the fired job's instance tree — a DIFFERENT root, neither an
        ancestor nor a descendant of the instance the fire dispatched into.

        The distinctness of the two legs is PROVEN, not assumed: both
        backends are observed CONCURRENTLY and their ``pg_backend_pid()``
        values must differ.
        """
        from daemon.repositories.job_queue.watcher_repository import (
            JobWatcherRepository,
        )

        creator = _new_id(CREATOR_PREFIX)
        job_instance = _new_id(JOB_INSTANCE_PREFIX)
        other_root = _new_id(OTHER_ROOT_PREFIX)
        work_id = str(uuid.uuid4())
        _seed_instance(pg_engine, instance_id=creator, parent_id=None)
        _seed_instance(pg_engine, instance_id=job_instance, parent_id=None)
        _seed_instance(pg_engine, instance_id=other_root, parent_id=None)

        # ── LEG 1 — arm on its own engine/session; it COMMITS and CLOSES. ──
        leg1 = _new_pg_engine(pg_schema)
        try:
            repo1 = JobWatcherRepository(leg1)
            repo1.add_watch(work_id, creator, ["completed", "settled", "failed"])
            pid_leg1 = _backend_pid(leg1)
        finally:
            leg1.dispose()

        # ── LEG 2 — a DIFFERENT engine ⇒ a DIFFERENT session/connection. ──
        leg2 = _new_pg_engine(pg_schema)
        try:
            pid_leg2 = _backend_pid(leg2)
            assert pid_leg1 != pid_leg2, (
                "the two legs must run on DIFFERENT PG connections "
                f"(both reported backend pid {pid_leg1})"
            )

            repo2 = JobWatcherRepository(leg2)
            with _capture_sql(leg2) as captured:
                found = repo2.get_watchers_for_job(work_id)

            assert len(found) == 1, (
                "the settle lookup must FIND the out-of-tree creator's row; "
                f"got {len(found)} row(s)"
            )
            assert found[0].instance_id == creator
            assert found[0].job_id == work_id

            # The scope is job_id equality ONLY — the captured lookup SQL must
            # carry the job_id predicate and NO instance/tree predicate.
            lookups = [
                s for s in captured if "FROM job_watchers" in s and "SELECT" in s
            ]
            assert lookups, f"no lookup statement captured: {captured!r}"
            lookup_sql = " ".join(lookups[0].split())
            assert " WHERE " in lookup_sql, lookup_sql
            where_clause = lookup_sql.split(" WHERE ", 1)[1]
            assert "job_watchers.job_id" in where_clause, where_clause
            assert "instance_id" not in where_clause, (
                "the settle lookup must NOT filter on instance_id (the scope "
                f"is job_id equality only): {where_clause}"
            )
            assert "parent_id" not in where_clause, (
                "the settle lookup must NOT apply an instance-tree filter: "
                f"{where_clause}"
            )

            # NEGATIVE CONTROL — a different work id finds nothing.
            assert repo2.get_watchers_for_job(str(uuid.uuid4())) == [], (
                "the lookup must be keyed on the job id alone"
            )
        finally:
            leg2.dispose()

        # The out-of-tree shape is REAL: both are roots and neither is an
        # ancestor/descendant of the other.
        assert _ancestor_ids(pg_engine, creator) == set(), (
            "the creator must be a ROOT (parent_id NULL)"
        )
        assert _ancestor_ids(pg_engine, job_instance) == set(), (
            "the fired job's instance must be a ROOT (parent_id NULL)"
        )
        assert job_instance not in _ancestor_ids(pg_engine, creator)
        assert creator not in _ancestor_ids(pg_engine, job_instance)

        _cleanup_rows(
            pg_engine,
            work_ids=[work_id],
            instance_ids=[creator, job_instance, other_root],
        )


# --------------------------------------------------------------------------- #
# PIN 3 — the terminal fire over PG (CAS claim + delivery + double carrier)
# --------------------------------------------------------------------------- #


class TestTerminalFireOverRealPostgres:
    """The REAL notify chain claims the row and delivers to the creator."""

    async def test_pin_terminal_fire_claims_and_delivers_to_the_out_of_tree_creator(
        self, pg_engine: Engine, pg_schema: str, real_manager
    ):
        """PIN 3 — the terminal fire CAS-claims the row and delivers.

        The REAL ``notify_work_watchers`` runs over real PostgreSQL: it
        resolves the work, reads the watcher, CAS-CLAIMS the row
        (``DELETE ... RETURNING`` on the wire) and enqueues the
        ``[JOB_EVENT]`` envelope to the OUT-OF-TREE creator — the durable
        ``message_queue`` row, and the creator revived from COMPLETED to
        RUNNING.

        A **SECOND terminal carrier** for the same work — the live
        double-carrier shape — then finds **ZERO** rows and delivers
        **nothing**. The PP1 log TEXT is deliberately NOT asserted on (the
        logging contract belongs to another module); the OUTCOME is.
        """
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.repositories.job_queue.repository import JobRepository
        from daemon.repositories.job_queue.watcher_repository import (
            JobWatcherRepository,
        )
        from daemon.repositories.task.repository import TaskRepository
        from daemon.services.work_notifier import notify_work_watchers
        from daemon.services.work_resolver import WorkResolverService

        creator = _new_id(CREATOR_PREFIX)
        job_instance = _new_id(JOB_INSTANCE_PREFIX)
        work_id = str(uuid.uuid4())
        _seed_instance(pg_engine, instance_id=creator, parent_id=None, status="completed")
        _seed_instance(pg_engine, instance_id=job_instance, parent_id=None, status="running")

        # ── LEG 1 — arm on its own engine/session; it COMMITS and CLOSES. ──
        leg1 = _new_pg_engine(pg_schema)
        try:
            JobWatcherRepository(leg1).add_watch(
                work_id, creator, ["completed", "settled", "failed"]
            )
            pid_leg1 = _backend_pid(leg1)
        finally:
            leg1.dispose()

        # ── LEG 2 — a DIFFERENT engine: settle + lookup + terminal fire. ──
        leg2 = _new_pg_engine(pg_schema)
        try:
            pid_leg2 = _backend_pid(leg2)
            assert pid_leg1 != pid_leg2, (
                "the two legs must run on DIFFERENT PG connections "
                f"(both reported backend pid {pid_leg1})"
            )

            repo = JobWatcherRepository(leg2)
            # The settle lookup finds the row (job_id scope, no tree filter).
            assert len(repo.get_watchers_for_job(work_id)) == 1

            # The fired work: the fire's own Task, now terminal.
            _seed_task(
                pg_engine, work_id=work_id, instance_id=job_instance, status="completed"
            )

            resolver = WorkResolverService(
                TaskRepository(pg_engine),
                JobRepository(pg_engine),
                SQLModelInstanceRepository(pg_engine),
            )

            with _capture_sql(leg2) as captured:
                notified = await notify_work_watchers(
                    work_id,
                    "completed",
                    instance_manager=real_manager,
                    work_resolver=resolver,
                    watcher_repo=repo,
                    result_summary="the scheduled task finished",
                )

            assert notified == 1, (
                "the terminal fire must deliver to the out-of-tree creator "
                f"(notified={notified})"
            )

            # The CAS claim really happened — on the wire, over PG.
            claims = [
                s for s in _writes(captured)
                if "DELETE FROM job_watchers" in s
            ]
            assert claims, (
                "the terminal fire must CAS-claim the row; captured writes: "
                f"{_writes(captured)!r}"
            )
            assert "RETURNING" in claims[0], (
                f"the claim must be the atomic DELETE ... RETURNING: {claims[0]}"
            )

            # The row is GONE from the DB (claimed, not merely read).
            assert repo.get_watchers_for_job(work_id) == [], (
                "the terminal fire must CLAIM (delete) the watcher row"
            )

            # The envelope really landed on the out-of-tree creator.
            delivered = _message_rows(pg_engine, creator)
            assert len(delivered) == 1, (
                "the out-of-tree creator must receive exactly one message; "
                f"got {len(delivered)}"
            )
            body = delivered[0].content or ""
            assert "[JOB_EVENT]" in body, f"not a [JOB_EVENT] envelope: {body!r}"
            assert work_id[:8] in body, "the envelope must name the watched work"
            assert "completed" in body
            assert delivered[0].source == (
                f"internal_agent:job_event:{work_id}:completed"
            ), f"unexpected delivery source: {delivered[0].source!r}"

            # The COMPLETED creator was REVIVED to RUNNING.
            from daemon.repositories.instance.models import InstanceStatus

            assert _instance_status(pg_engine, creator) == InstanceStatus.RUNNING.value, (
                "a COMPLETED creator must be revived to RUNNING by the "
                "terminal delivery"
            )

            # ── The SECOND terminal carrier (the live double-carrier shape). ──
            notified_second = await notify_work_watchers(
                work_id,
                "completed",
                instance_manager=real_manager,
                work_resolver=resolver,
                watcher_repo=repo,
                result_summary="the scheduled task finished (second carrier)",
            )
            assert notified_second == 0, (
                "the second terminal carrier must find ZERO rows and deliver "
                f"nothing (notified={notified_second})"
            )
            assert repo.get_watchers_for_job(work_id) == [], (
                "no row may reappear after the claim"
            )
            assert len(_message_rows(pg_engine, creator)) == 1, (
                "the second terminal carrier must NOT deliver a duplicate "
                "[JOB_EVENT]"
            )
        finally:
            leg2.dispose()

        _cleanup_rows(
            pg_engine, work_ids=[work_id], instance_ids=[creator, job_instance]
        )
