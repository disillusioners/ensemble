"""Simple factory for creating repository instances."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL
from sqlmodel import Session, SQLModel

from daemon.constants import (
    BOOT_DB_TIMEOUT_S,
    MANAGER_ENGINE_APPLICATION_NAME,
    MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS,
    MANAGER_ENGINE_POOL_RECYCLE_S,
    MANAGER_ENGINE_POOL_TIMEOUT_S,
    MANAGER_POOL_SIZE_DEFAULT,
)

from .project.repository import SQLModelProjectRepository
from .instance.repository import SQLModelInstanceRepository
from .message_queue.repository import SQLModelMessageQueueRepository
from .source.repository import SQLModelSourceRepository
from .job_queue.repository import JobRepository
from .job_queue.queue_repository import JobQueueRepository
from .mcp_server.repository import SQLModelMcpServerRepository
from .db_connection.repository import DbConnectionRepository
from .infra.repository import SQLModelInfraRepository
from .shared_meta_kv.repository import SharedMetaKVRepository
from .shared_meta_kv.models import SharedMetaKV
from .skill.repository import (
    SkillABTestRepository,
    SkillEmbeddingRepository,
    SkillLineageRepository,
    SkillRepository,
    SkillTriggerRepository,
    SkillUsageRepository,
)
from .skill.skill_bank_repository import SkillBankRepository
from .message_metadata.repository import MessageMetadataRepository
from .blueprint.repository import BlueprintRepository
from .blueprint.embedding_repository import (
    BlueprintEmbeddingRepository,
    create_blueprint_embedding_repository as _create_blueprint_embedding_repository,
)
from .blueprint.pending_repository import (
    BlueprintPendingRepository,
    create_blueprint_pending_repository as _create_blueprint_pending_repository,
)

# Prompt-version repository (Phase A of the agent-prompt-immutability
# commission). Imported here so SQLModel.metadata.create_all() (called
# from daemon/manager.py) registers the prompt_versions +
# prompt_audit_events tables on fresh PostgreSQL databases. Fresh
# SQLite databases pick the tables up from the MigrationRunner via
# the 20261013_214000_create_prompt_versions.sql migration. Brand-
# new tables — no _ensure_postgres_columns needed.
from .prompt_version.repository import PromptVersionRepository

# Custom-agent config repository (Phase C of the agent-prompt-
# immutability commission, User Directive #5A, 2026-10-14,
# overnight). Imported here so ``SQLModel.metadata.create_all()``
# (called from daemon/manager.py) registers the
# ``custom_agent_configs`` table on fresh PostgreSQL databases.
# Fresh SQLite databases pick the table up from the
# MigrationRunner via the 20261014_040000 migration. Brand-new
# table — no _ensure_postgres_columns needed (same
# stored_watches / prompt_versions precedent).
from .custom_agent_configs import (
    CustomAgentConfig,
    CustomAgentConfigRepository,
)

# Instance-ops audit ledger (nest-ops, 2026-10-21). Imported here so
# ``SQLModel.metadata.create_all()`` (called from daemon/manager.py)
# registers the ``instance_ops_audit`` table on fresh PostgreSQL
# databases. Fresh SQLite databases pick the table up from the
# MigrationRunner via the 20261021_120000 migration. Brand-new table —
# no _ensure_postgres_columns needed (same secrets_audit / prompt_
# versions precedent).
from .instance_ops.models import InstanceOpsAudit

# Notify audit ledger (ari-voice, 2026-10-25). Imported here so
# ``SQLModel.metadata.create_all()`` (called from daemon/manager.py)
# registers the ``notify_audit`` table on fresh PostgreSQL databases —
# the N1 REQUIRED seam: the table is the notify_user rate-limit budget
# source, so a missed import means no table on PG, which means every
# budget INSERT fails (fail-closed refusals, a dead tool). Fresh SQLite
# databases pick the table up from the MigrationRunner via the
# 20261025_000001 migration. Brand-new table — no
# _ensure_postgres_columns needed (same instance_ops_audit precedent).
from .notify_audit.models import NotifyAudit

# Prompt-assent token store (2026-11-10). Imported here so
# ``SQLModel.metadata.create_all()`` (called from daemon/manager.py)
# registers the ``prompt_assent_tokens`` table on fresh PostgreSQL
# databases — the N1 REQUIRED seam: the table is the durable leg of the
# conversational approval lane, so a missed import means no table on PG,
# which means every token INSERT fails. Fresh SQLite databases pick the
# table up from the MigrationRunner via the 20261110_221500 migration.
# Brand-new table — NO _ensure_postgres_columns entry (the ensure list
# is one transaction; a failure there aborts boot — the create_all seam
# in daemon/api.py is the PG path).
from .prompt_assent.models import PromptAssentToken

# Maintenance-task ledger (one-time-task-ledger commission, 2026-12-06).
# Imported here so ``SQLModel.metadata.create_all()`` (called from
# daemon/manager.py) registers the ``maintenance_task_ledger`` table on
# fresh PostgreSQL databases — the ledger is the ONLY source of truth
# for a task's done-ness, so a missing table would void every proof.
# Fresh SQLite databases pick the table up from the MigrationRunner via
# the 20261206_013000 migration. Brand-new table — no
# _ensure_postgres_columns needed (the project_future / stored_watches
# precedent).
from .maintenance_task_ledger.models import MaintenanceTaskLedger
from .maintenance_task_ledger.repository import MaintenanceTaskLedgerRepository

if TYPE_CHECKING:
    from daemon.ensemble_config import EnsembleConfig

logger = logging.getLogger(__name__)


def create_mcp_server_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SQLModelMcpServerRepository:
    """Create an McpServerRepository from configuration or shared engine.
    
    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.
    
    Returns:
        Configured SQLModelMcpServerRepository instance.
    
    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)
    
    if create_tables:
        SQLModel.metadata.create_all(engine)
    
    return SQLModelMcpServerRepository(engine)


@dataclass
class DatabaseConfig:
    """Simple database configuration.
    
    Works with both SQLite and PostgreSQL via connection string.
    """
    connection_string: str
    echo: bool = False
    
    # PostgreSQL-specific (ignored for SQLite)
    pool_size: int = 5
    max_overflow: int = 10
    
    @classmethod
    def sqlite(cls, db_path: str = "data.db", echo: bool = False) -> "DatabaseConfig":
        """Create SQLite configuration."""
        return cls(connection_string=f"sqlite:///{db_path}", echo=echo)
    
    @classmethod
    def postgresql(
        cls,
        url: str,
        pool_size: int = 5,
        max_overflow: int = 10,
        echo: bool = False,
    ) -> "DatabaseConfig":
        """Create PostgreSQL configuration."""
        return cls(
            connection_string=url,
            echo=echo,
            pool_size=pool_size,
            max_overflow=max_overflow,
        )


def create_engine_from_config(config: DatabaseConfig) -> Engine:
    """Create a database engine from configuration.
    
    This is the recommended way to create an engine. Create ONE engine
    and share it across all repositories to avoid database lock contention.
    
    Args:
        config: Database configuration.
    
    Returns:
        SQLAlchemy Engine instance configured for the database.
    
    Example:
        config = DatabaseConfig.sqlite("data.db")
        engine = create_engine_from_config(config)
        
        # Share engine across all repositories
        queue_repo = create_message_queue_repository(engine=engine)
        instance_repo = create_instance_repository(engine=engine)
    """
    is_sqlite = "sqlite" in config.connection_string.lower()
    
    if is_sqlite:
        engine = create_engine(
            config.connection_string,
            echo=config.echo,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )
        
        # Configure SQLite for better concurrency
        @event.listens_for(engine, "connect")
        def set_sqlite_pragma(dbapi_conn, connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    else:
        # Dialect-agnostic branch. In the daemon runtime this path
        # only ever sees SQLite (``DatabaseConfig.postgres`` has zero
        # callers — the canonical PG engine is ``create_postgres_engine``
        # below). Guard the latent trap anyway: when the URL IS
        # PostgreSQL, apply the same libpq session options as the
        # canonical engine so SQL-side ``now()`` readers stay aligned
        # with the naive-UTC digit writers (B2/B3). Non-PG dialects
        # never receive libpq-specific options — an empty
        # ``connect_args`` is a SQLAlchemy no-op.
        pg_connect_args = (
            dict(PG_SESSION_CONNECT_ARGS)
            if "postgres" in config.connection_string.lower()
            else {}
        )
        engine = create_engine(
            config.connection_string,
            echo=config.echo,
            pool_size=config.pool_size,
            max_overflow=config.max_overflow,
            pool_pre_ping=True,
            connect_args=pg_connect_args,
        )

    return engine


# libpq session options applied to EVERY connection created by the
# PostgreSQL engine factory (B2/B3 class-closing fix,
# feature/fix-job-queue-timestamps-tz).
#
# Why: the naive-column writers (task.completed_at,
# task.last_heartbeat_at, instances.last_activity_at, ...) stamp
# naive-UTC DIGITS (``now_utc_naive()``), but SQL-side age readers —
# the readiness heartbeat max-age (``daemon/services/readiness.py``)
# and the hung-children watchdog
# (``daemon/repositories/instance/repository.py::
# _build_hung_children_sql``) — evaluate ``now()`` in the PostgreSQL
# SESSION TimeZone. On a non-UTC session (+07 in production) the ages
# inflate by the session offset (~7h vs the 120s/3600s thresholds):
# /readyz would be permanently degraded from the first post-activation
# heartbeat and every non-terminal child would be falsely flagged
# hung (auto-revive storm risk). Forcing the session clock to UTC
# aligns every SQL-side reader with the naive-UTC digit writers at
# once — not just the two flagged sites.
#
# libpq semantics: ``options`` is the standard libpq connection
# parameter carrying server command-line options; ``-c timezone=UTC``
# is the connect-time equivalent of ``SET timezone='UTC'`` and takes
# precedence over server/database/role timezone defaults. psycopg3
# merges SQLAlchemy ``connect_args`` kwargs into the conninfo, so the
# option reaches libpq verbatim.
PG_SESSION_CONNECT_ARGS: dict[str, str] = {"options": "-c timezone=UTC"}


# ── Manager-engine session-options TEMPLATE (db-pool-idle-txn, F2) ────────
# D-47: the engine-level idle-in-txn backstop ships DEFINED BUT NOT
# APPLIED. While disabled, the rendered options string is EXACTLY the
# UTC clause — the ``idle_in_transaction_session_timeout`` clause is
# appended (UTC FIRST, idle-in-txn SECOND, value taken from the
# imported constant) IFF enablement fires: applied iff BASELINE.md
# (or a successor measurement) records a trustworthy measurement of
# the manager engine's legitimate hold (the post-F8 re-measurement is
# the candidate figure — DR-11). Enablement is a ONE-EDIT change:
# flip the flag below. The F2 pins assert the STRUCTURE (clause
# present ⇒ value equals the imported constant; option order pinned),
# so enablement does not rewrite them. NO ``statement_timeout`` —
# ever (D-31/C-3: ``manager.py::_ensure_postgres_columns`` runs FULL
# TABLE REWRITEs under ACCESS EXCLUSIVE locks in ONE transaction; a
# 30 s cap there means the daemon does not boot on a steady-state
# no-op path).
MANAGER_ENGINE_IDLE_IN_TXN_BACKSTOP_ENABLED = False


def _manager_pg_session_options() -> str:
    """Render the manager engine's libpq ``options`` string (D-47)."""
    parts = ["-c timezone=UTC"]
    if MANAGER_ENGINE_IDLE_IN_TXN_BACKSTOP_ENABLED:
        parts.append(
            "-c idle_in_transaction_session_timeout="
            f"{MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS}"
        )
    return " ".join(parts)


#: The manager engine's OWN connect args — rendered from the D-47
#: template (NOT the shared ``PG_SESSION_CONNECT_ARGS``, which stays
#: byte-identical and is embedded LAST into the repair engine's
#: options string — extending it would silently retune that engine,
#: D-17). The manager engine's ``application_name`` does NOT ride
#: here: attribution goes through the URL query dict (the CONNINFO
#: channel — D-49; see ``create_postgres_engine``).
MANAGER_PG_SESSION_CONNECT_ARGS: dict[str, str] = {
    "options": _manager_pg_session_options()
}


def create_postgres_engine(
    config: "EnsembleConfig",
    manager_pool_size: int = MANAGER_POOL_SIZE_DEFAULT,
) -> Engine:
    """Create a SQLAlchemy **sync** engine for PostgreSQL.

    Uses the psycopg (sync) driver so the returned engine works with the
    existing sync ``Session(engine)`` consumer pattern used everywhere in
    the repository layer. Phase 2 of the migration plan introduces async
    sessions; for Phase 1 the sync engine is intentional.

    Connection URL is constructed inline (rather than calling
    ``config.get_postgres_url()``) because the latter returns the
    ``postgresql+asyncpg://`` URL used by the future async path. Both DSN
    construction sites route through the SAME provenance-aware resolver
    (``daemon.ensemble_config.resolve_postgres_settings``) so the
    resolved db name is identical to the prod-fence's view.

    Args:
        config: EnsembleConfig containing PostgreSQL connection details.
                Precedence (g8-precedence): an EXPLICIT config value (not
                the pydantic default AND not empty) is never overridden by
                an ambient ``POSTGRES_*`` env var; an absent/defaulted/empty
                field falls back to the ambient env. Credential rotation
                without rewriting ensemble.json is done via
                ``ENSEMBLE_POSTGRES_ENV_OVERRIDE`` (comma-separated field
                names the environment owns).
                NOTE: ``EnsembleConfig`` is the ensemble.json DB-backend
                config and carries NO ``.limits`` — the managed-key ladder
                lives on the YAML app ``Config``, so the resolved pool size
                CANNOT be read off ``config`` here (that defensive read was
                the severed-knob defect this kwarg fixes).
        manager_pool_size: The ladder-resolved ``limits.manager_pool_size``
                value, threaded EXPLICITLY by callers that hold the
                boot-applied YAML Config (the manager engine path:
                ``daemon/manager.py`` passes
                ``self.config.limits.manager_pool_size`` — the same shape
                ``pool_orchestrator.py`` uses for the worker pools).
                Defaults to the registry default tier (the constant), which
                is the correct value for callers with no boot-applied
                Config (auth CLI, settings bootstrap throwaway,
                migration worker).

    Returns:
        SQLAlchemy Engine instance ready for ``with engine.connect()`` /
        ``Session(engine)``.
    """
    from daemon.ensemble_config import resolve_postgres_settings

    r = resolve_postgres_settings(config)
    host = r.host
    port = r.port
    db = r.db
    user = r.user
    password = r.password

    # G6: bound the libpq connect phase so a firewall-DROP host fails
    # inside BOOT_DB_TIMEOUT_S instead of hanging on the OS TCP timeout
    # (~75-130s). libpq takes ``connect_timeout`` as a conninfo
    # parameter, so it rides the URL query — NOT a top-level
    # ``create_engine(connect_timeout=...)`` kwarg (the psycopg dialect
    # rejects unknown engine kwargs) and NOT ``connect_args`` (that
    # dict is the B2/B3 UTC-session contract, pinned byte-for-byte by
    # tests/unit/repositories/test_pg_engine_utc_session.py).
    # SAME BOUND, DIFFERENT MECHANISM: the boot preflight
    # (daemon/__main__.py::_boot_db_preflight) pins the SAME
    # ``BOOT_DB_TIMEOUT_S`` budget, but through ``connect_args`` on its
    # own locally-built probe engine — that path is deliberately
    # untouched here (the factory's ``connect_args`` stays the B2/B3
    # UTC-session contract). The two timeouts are complementary, not
    # duplicated.
    #
    # URL.create(...) — NOT an f-string. The string form put the RAW
    # password into the URL: a password containing '?' made the
    # connect_timeout fall out of the query (silently defeating the
    # bound above) and a password containing '@' re-parsed into a
    # DIFFERENT host. URL.create escapes the password and carries the
    # bound in the query dict, so both stay correct. It is rendered
    # back to a STRING (the shape create_engine has always received
    # here — see tests/unit/repositories/test_pg_engine_utc_session.py).
    url = URL.create(
        drivername="postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=port,
        database=db,
        query={
            # D-49 (db-pool-idle-txn F2): attribution rides the
            # CONNINFO channel — the URL query dict — NOT the ``-c
            # options`` string. Measured (BASELINE.md T3): the
            # conninfo parameter BEATS ``options=-c``, so a future
            # edit appending the shared UTC constant can never
            # override or mis-attribute this engine.
            "application_name": MANAGER_ENGINE_APPLICATION_NAME,
            # connect_timeout stays the query's LAST entry (the
            # boot-budget bound remains the URL's tail — pinned by
            # tests/unit/test_connect_timeout.py).
            "connect_timeout": str(BOOT_DB_TIMEOUT_S),
        },
    ).render_as_string(hide_password=False)

    logger.info(
        f"Creating PostgreSQL engine: {host}:{port}/{db}"
    )

    if not MANAGER_ENGINE_IDLE_IN_TXN_BACKSTOP_ENABLED:
        # D-47: the boot path discloses the DISABLED backstop while
        # the rendered options string omits the clause.
        logger.info(
            "MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS DISABLED — "
            "no trustworthy Phase-0 measurement"
        )
    # ── Manager engine pool sizing (devops incident fix item #7) ────────
    # The pool size arrives as the EXPLICIT ``manager_pool_size`` kwarg —
    # threaded from the boot-applied YAML Config by the caller (the
    # manager reads ``self.config.limits.manager_pool_size`` AFTER
    # ``apply_db_settings_overrides`` has mutated the field in place, so
    # the value here already carries the winning ladder tier:
    # DB > env > yaml > default). It is NOT read off ``config`` — the
    # ensemble.json ``EnsembleConfig`` has no ``.limits`` (an earlier
    # defensive read here was dead code: every tier silently degraded to
    # the default constant). Callers without a boot-applied Config omit
    # the kwarg and get the default tier.
    # SQLite guard — structural: this kwarg feed lives ONLY on this
    # PG-only factory; the SQLite engine branch
    # (``create_engine_from_config``) constructs without ``pool_size``
    # and never sees the knob.
    logger.info(
        "Manager engine pool sizing: pool_size=%s "
        "(limits.manager_pool_size; default tier %s, floor = default)",
        manager_pool_size,
        MANAGER_POOL_SIZE_DEFAULT,
    )

    engine = create_engine(
        url,
        echo=False,
        pool_size=manager_pool_size,
        max_overflow=10,
        pool_pre_ping=True,
        # F2 (db-pool-idle-txn): pin the pool hygiene invariants
        # EXPLICITLY instead of relying on library defaults —
        # pool_reset_on_return="rollback" pins "an aborted connection
        # is never handed out" (measured already-clean at base — the
        # library default applies it — but an implicit default is not
        # a pinned invariant); pool_recycle mirrors REPAIR_POOL_RECYCLE_S;
        # pool_timeout is the library default, pinned so it cannot
        # drift (D-15: deliberately NOT lowered — see
        # daemon/constants.py). Sizing is NOT pinned here: the pool
        # size is the CONFIG-DRIVEN ``manager_pool_size`` (the
        # ``limits.manager_pool_size`` ladder; default tier 15, floor
        # 15, ceiling 30) with ``max_overflow`` 10 — the soak lane's
        # A4 sizing lives on the P2 pools, not this engine.
        pool_reset_on_return="rollback",
        pool_recycle=MANAGER_ENGINE_POOL_RECYCLE_S,
        pool_timeout=MANAGER_ENGINE_POOL_TIMEOUT_S,
        # B2/B3: render every PG session clock in UTC. The manager
        # engine binds its OWN D-47 TEMPLATE (see
        # ``MANAGER_PG_SESSION_CONNECT_ARGS`` above) — the shared
        # ``PG_SESSION_CONNECT_ARGS`` stays byte-identical for the
        # repair engine (D-17). ``connect_args`` bind at connection
        # CREATION — initial pool fill, overflow growth, and any
        # replacement after a pool_pre_ping invalidation all pass
        # through the same creator, so no pooled connection can escape
        # the UTC frame.
        connect_args=dict(MANAGER_PG_SESSION_CONNECT_ARGS),
    )
    return engine


def _add_agent_id_column(conn, table_name: str, logger) -> None:
    """Add agent_id column to a table if it doesn't exist and populate from agent_dir.

    Args:
        conn: Database connection.
        table_name: Name of the table to migrate.
        logger: Logger instance for recording migration progress.
    """
    from sqlalchemy import text

    # Skip for non-SQLite databases (PostgreSQL uses SQLModel metadata)
    if "sqlite" not in str(conn.engine.url):
        return

    # Check if column exists
    result = conn.execute(text(f"SELECT sql FROM sqlite_master WHERE type='table' AND name='{table_name}'"))
    row = result.fetchone()
    if not row or not row[0]:
        return
    
    table_sql = row[0]
    if 'agent_id' in table_sql:
        return  # Column already exists
    
    # Determine PK column per table
    pk_column = "instance_id"
    if table_name in ("instance_mappings", "session_mappings"):
        pk_column = "mapping_id"
    elif table_name in ("job_queue_items", "jobqueue"):
        pk_column = "job_id"
    
    # Add column as nullable first (for backward compat with old rows)
    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN agent_id TEXT"))
    conn.commit()
    logger.info(f"Migration: Added agent_id column to {table_name} table")
    
    # Populate agent_id from agent_dir using Python (more reliable than complex SQL)
    # Fetch rows that need updating
    result = conn.execute(text(f"SELECT {pk_column}, agent_dir FROM {table_name} WHERE agent_id IS NULL AND agent_dir IS NOT NULL AND agent_dir != ''"))
    rows = result.fetchall()
    
    for row in rows:
        pk_value, agent_dir = row
        # Extract last path component (e.g., 'developer' from './agents/developer')
        agent_id = agent_dir.rstrip('/').rsplit('/', 1)[-1] if '/' in agent_dir else agent_dir
        agent_id = agent_id.rsplit('\\', 1)[-1] if '\\' in agent_id else agent_id
        conn.execute(text(f"UPDATE {table_name} SET agent_id = :agent_id WHERE {pk_column} = :pk_value"), 
                    {"agent_id": agent_id, "pk_value": pk_value})
    
    conn.commit()
    logger.info(f"Migration: Populated agent_id from agent_dir in {table_name} table ({len(rows)} rows)")


def run_migrations(engine: Engine) -> None:
    """Run database migrations to add missing columns to existing tables.

    This function checks for and adds any columns that exist in the model
    but are missing from the actual database schema. This handles cases where
    new columns are added to models after the database was initially created.

    Args:
        engine: SQLAlchemy Engine instance.
    """
    from sqlalchemy import text
    import logging

    logger = logging.getLogger(__name__)

    # Skip for non-SQLite databases (PostgreSQL uses SQLModel metadata)
    if "sqlite" not in str(engine.url):
        logger.info("Skipping SQLite migrations for non-SQLite database")
        return

    # Get the connection to check existing columns
    with engine.connect() as conn:
        # Migration: Add job_queue_paused to projects
        try:
            result = conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='projects'"))
            row = result.fetchone()
            if row:
                table_sql = row[0] if row[0] else ""
                if 'job_queue_paused' not in table_sql:
                    conn.execute(text("ALTER TABLE projects ADD COLUMN job_queue_paused BOOLEAN DEFAULT 0"))
                    conn.commit()
                    logger.info("Migration: Added job_queue_paused column to projects table")
        except Exception as e:
            logger.warning(f"Migration check failed (table may not exist yet): {e}")
        
        # Migration: Add creator_agent_id to projects
        try:
            result = conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='projects'"))
            row = result.fetchone()
            if row:
                table_sql = row[0] if row[0] else ""
                if 'creator_agent_id' not in table_sql:
                    conn.execute(text("ALTER TABLE projects ADD COLUMN creator_agent_id TEXT"))
                    conn.commit()
                    logger.info("Migration: Added creator_agent_id column to projects table")
        except Exception as e:
            logger.warning(f"Migration check failed for creator_agent_id: {e}")
        
        # Migration: Add agent_id to instances
        try:
            _add_agent_id_column(conn, "instances", logger)
        except Exception as e:
            logger.warning(f"Migration failed for instances table: {e}")
        
        # Migration: Add agent_id to instance_mappings
        try:
            _add_agent_id_column(conn, "instance_mappings", logger)
        except Exception as e:
            logger.warning(f"Migration failed for instance_mappings table: {e}")
        
        # Migration: Add agent_id to jobqueue (legacy table name)
        try:
            _add_agent_id_column(conn, "jobqueue", logger)
        except Exception as e:
            logger.warning(f"Migration failed for jobqueue table: {e}")
        
        # Migration: Add agent_id to job_queue_items (new table name)
        try:
            _add_agent_id_column(conn, "job_queue_items", logger)
        except Exception as e:
            logger.warning(f"Migration failed for job_queue_items table: {e}")

        # NOTE: The agent_id rename 'coder' → 'developer' was previously handled
        # here as a Python UPDATE block. This function is no longer called in
        # production (factory creation paths rely on the SQLModel metadata +
        # MigrationRunner pipeline). Production SQLite migrations are now
        # applied via:
        #   daemon/migrations/versions/20260626_000001_rename_coder_to_developer.sql
        # and the corresponding PostgreSQL updates live in
        # daemon/manager.py:_ensure_postgres_columns().


def create_project_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SQLModelProjectRepository:
    """Create a ProjectRepository from configuration or shared engine.
    
    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.
    
    Returns:
        Configured SQLModelProjectRepository instance.
    
    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)
    
    if create_tables:
        SQLModel.metadata.create_all(engine)
    
    # NOTE: File-based migrations are now handled by MigrationRunner
    # via run_pending_migrations() in the API startup.
    # Legacy Python migrations (run_migrations) are disabled.
    
    return SQLModelProjectRepository(engine)


def create_instance_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SQLModelInstanceRepository:
    """Create an InstanceRepository from configuration or shared engine.
    
    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.
    
    Returns:
        Configured SQLModelInstanceRepository instance.
    
    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)
    
    if create_tables:
        SQLModel.metadata.create_all(engine)
    
    # NOTE: File-based migrations are now handled by MigrationRunner
    # via run_pending_migrations() in the API startup.
    # Legacy Python migrations (run_migrations) are disabled.
    
    return SQLModelInstanceRepository(engine)


def create_message_queue_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SQLModelMessageQueueRepository:
    """Create a MessageQueueRepository from configuration or shared engine.
    
    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.
    
    Returns:
        Configured SQLModelMessageQueueRepository instance.
    
    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)
    
    if create_tables:
        SQLModel.metadata.create_all(engine)
    
    # NOTE: File-based migrations are now handled by MigrationRunner
    # via run_pending_migrations() in the API startup.
    # Legacy Python migrations (run_migrations) are disabled.
    
    return SQLModelMessageQueueRepository(engine)


def create_source_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SQLModelSourceRepository:
    """Create a SourceRepository from configuration or shared engine.
    
    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.
    
    Returns:
        Configured SQLModelSourceRepository instance.
    
    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)
    
    if create_tables:
        SQLModel.metadata.create_all(engine)
    
    # NOTE: File-based migrations are now handled by MigrationRunner
    # via run_pending_migrations() in the API startup.
    # Legacy Python migrations (run_migrations) are disabled.
    
    return SQLModelSourceRepository(engine)


def create_db_connection_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> DbConnectionRepository:
    """Create a DbConnectionRepository from configuration or shared engine.

    The repository is the persistence layer for the Database Tool
    Category's Connection Registry (Phase 1). It stores credentials
    as opaque encrypted strings — encryption/decryption is the
    responsibility of the tool layer, not the repository.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured DbConnectionRepository instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return DbConnectionRepository(engine)


def create_job_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> JobRepository:
    """Create a JobRepository from configuration or shared engine.
    
    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.
    
    Returns:
        Configured JobRepository instance.
    
    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)
    
    if create_tables:
        SQLModel.metadata.create_all(engine)
    
    # NOTE: File-based migrations are now handled by MigrationRunner
    # via run_pending_migrations() in the API startup.
    # Legacy Python migrations (run_migrations) are disabled.
    
    return JobRepository(engine)


def create_job_queue_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> JobQueueRepository:
    """Create a JobQueueRepository from configuration or shared engine.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured JobQueueRepository instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return JobQueueRepository(engine)


def create_infra_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SQLModelInfraRepository:
    """Create an InfraRepository from configuration or shared engine.

    Persistence layer for the infrastructure asset storage
    (Phase 1 of the infra info storage design). Three tables
    are created on first use:

    * ``infra_asset_types`` — global type-registry (no
      ``project_id``).
    * ``infra_assets`` — per-project asset storage with
      ``UNIQUE(project_id, type, name)`` and JSONB columns
      for ``attributes`` and ``relationships``.
    * ``infra_asset_history`` — built-in audit trail.

    The JSONB columns are typed via the
    :class:`~daemon.repositories.infra.types.JSONBType`
    TypeDecorator, which maps to ``JSONB`` on PostgreSQL and
    ``JSON`` on SQLite so the same schema works on both
    drivers. GIN indexes for the JSONB columns are declared
    in SQLAlchemy ``__table_args__`` with
    ``postgresql_using="gin"`` — SQLAlchemy emits them on
    PostgreSQL and silently skips them on SQLite (which has
    no GIN equivalent).

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SQLModelInfraRepository` instance.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SQLModelInfraRepository(engine)


def create_shared_meta_kv_repository(
    engine: Engine,
    create_tables: bool = False,
) -> SharedMetaKVRepository:
    """Create a SharedMetaKVRepository bound to ``engine``.

    Persistence layer for the ``shared_context_metadata`` DB table
    (table name kept for backwards compatibility — only the Python
    symbols have been renamed to ``SharedMetaKV`` /
    :func:`SharedMetaKVRepository`).

    One table:

    * ``shared_context_metadata`` — generic ``(context_key,
      meta_key) → meta_value`` KV store with a composite
      ``UniqueConstraint`` enforcing no duplicate keys within a
      context. The ``meta_value`` column is typed via
      :class:`~daemon.repositories.infra.types.JSONBType` so the
      same schema works on both SQLite and PostgreSQL.

    Args:
        engine: Shared engine instance (recommended for avoiding
            lock contention). The repository is a thin wrapper
            around this engine; no per-call engine creation.
        create_tables: If True, create the table on the bound
            engine if it does not already exist. Defaults to
            ``False`` because the table is created by
            ``SQLModel.metadata.create_all()`` at startup —
            no migration file required.

    Returns:
        Configured :class:`SharedMetaKVRepository` instance.
    """
    if create_tables:
        SharedMetaKV.__table__.create(engine)

    return SharedMetaKVRepository(engine)


def create_skill_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillRepository:
    """Create a SkillRepository from configuration or shared engine.

    Persistence layer for the Skill Evolution System (Phase 1).
    Six tables are created on first use (via
    ``SQLModel.metadata.create_all``):

    * ``skills`` — skill document + counter columns.
    * ``skill_lineage`` — parent/child evolution DAG.
    * ``skill_usage_records`` — per-task usage events.
    * ``skill_triggers`` — declarative condition → action rules.
    * ``skill_embeddings`` — cached per-skill vector embeddings
      (JSON array of floats, cross-driver via ``JSONBType``).
    * ``skill_ab_tests`` — A/B test buckets grouping old + new
      variants.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillRepository(engine)


def create_blueprint_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> BlueprintRepository:
    """Create a BlueprintRepository from configuration or shared engine.

    Persistence layer for the Project Blueprint subsystem (Phase 1).
    Three tables are created on first use (via
    ``SQLModel.metadata.create_all``):

    * ``project_blueprints`` — project-scoped blueprint documents.
    * ``project_blueprint_triggers`` — trigger queries and embeddings.
    * ``project_blueprint_revisions`` — append-only content snapshots.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`BlueprintRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return BlueprintRepository(engine)


def create_blueprint_embedding_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> BlueprintEmbeddingRepository:
    """Create a BlueprintEmbeddingRepository from configuration or shared engine.

    Thin, well-typed handle over the ``project_blueprint_triggers`` table,
    used by the blueprint embedding service (independent of skill_evolution).
    Reuses the existing trigger table (no new migration).

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`BlueprintEmbeddingRepository` instance.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return _create_blueprint_embedding_repository(engine)


def create_blueprint_pending_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> BlueprintPendingRepository:
    """Create a BlueprintPendingRepository from configuration or shared engine.

    Persistence layer for the C3 pending-experience queue
    (``project_blueprint_pending_updates``). The table is created on
    first use via ``SQLModel.metadata.create_all`` (matching the
    convention of the surrounding factory functions).

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`BlueprintPendingRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return _create_blueprint_pending_repository(engine)


def create_skill_lineage_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillLineageRepository:
    """Create a SkillLineageRepository from configuration or shared engine.

    Persistence layer for the ``skill_lineage`` table (Phase 1
    of the Skill Evolution System). The table is created on
    first use via ``SQLModel.metadata.create_all``.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillLineageRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillLineageRepository(engine)


def create_skill_usage_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillUsageRepository:
    """Create a SkillUsageRepository from configuration or shared engine.

    Persistence layer for the ``skill_usage_records`` table
    (Phase 1 of the Skill Evolution System). The table is
    created on first use via ``SQLModel.metadata.create_all``.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillUsageRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillUsageRepository(engine)


def create_skill_trigger_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillTriggerRepository:
    """Create a SkillTriggerRepository from configuration or shared engine.

    Persistence layer for the ``skill_triggers`` table (Phase 1
    of the Skill Evolution System). The table is created on
    first use via ``SQLModel.metadata.create_all``. The
    ``condition_json`` column is typed via
    :class:`~daemon.repositories.infra.types.JSONBType` so the
    same schema works on both SQLite and PostgreSQL.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillTriggerRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillTriggerRepository(engine)


def create_skill_embedding_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillEmbeddingRepository:
    """Create a SkillEmbeddingRepository from configuration or shared engine.

    Persistence layer for the ``skill_embeddings`` table
    (Phase 1 of the Skill Evolution System). The table is
    created on first use via ``SQLModel.metadata.create_all``.
    The ``embedding`` column stores a JSON array of floats via
    :class:`~daemon.repositories.infra.types.JSONBType` — NOT
    BYTEA, NOT pickle — so the same schema works on both SQLite
    and PostgreSQL.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillEmbeddingRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillEmbeddingRepository(engine)


def create_skill_ab_test_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillABTestRepository:
    """Create a SkillABTestRepository from configuration or shared engine.

    Persistence layer for the ``skill_ab_tests`` table (Phase 1
    of the Skill Evolution System). The table is created on
    first use via ``SQLModel.metadata.create_all``. Counter
    columns (``comparisons``, ``extension_count``) are bumped
    atomically via raw-SQL UPDATE in the repository methods to
    avoid the read-modify-write race under concurrent feedback
    ingestion.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillABTestRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillABTestRepository(engine)


def create_skill_bank_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> SkillBankRepository:
    """Create a SkillBankRepository from configuration or shared engine.

    Persistence layer for the Skill Bank — an isolated,
    user-facing CRUD store (NOT part of the Skill Evolution
    System). One table is created on first use via
    ``SQLModel.metadata.create_all``:

    * ``skill_bank`` — user-managed skill templates, scoped per
      project (or ``project_id IS NULL`` for global). No FK to
      ``skills``. No counters, no lineage, no embeddings.

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`SkillBankRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return SkillBankRepository(engine)


def create_message_metadata_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> MessageMetadataRepository:
    """Create a MessageMetadataRepository from configuration or shared engine.

    Persistence layer for the C2 ``message_metadata`` side table
    (Phase 1 of the langgraph-checkpoint-perf plan). The repo is
    SYNC (decisions.md D14) — it matches the shared engine factory
    contract at :func:`create_engine_from_config`. The 4 tap sites
    in :mod:`daemon.services.message_tap` bridge via
    ``asyncio.to_thread``.

    One table is created on first use via
    ``SQLModel.metadata.create_all`` (the ``message_metadata`` model
    is registered at module-import time via
    ``daemon/repositories/message_metadata/__init__.py``):

    * ``message_metadata`` — per-(``thread_id``, ``message_id``)
      timestamp rows + a nullable ``seq`` column reserved for
      Phase 2 PERF-2 cursor pagination (decisions.md D5). The
      companion ``ix_message_metadata_thread`` index on
      ``thread_id`` backs the ``get_for_thread`` read primitive
      (PR3 C1 read-flip will consume it).

    SQLite databases receive the table + index from the
    ``MigrationRunner`` via
    ``daemon/migrations/versions/20260825_000001_create_message_metadata.sql``;
    existing PG databases receive the equivalent idempotent DDL from
    ``daemon/manager.py::_ensure_postgres_columns()`` (decisions.md
    D2 — dual-driver convention is intentional; the contract is
    "table exists + index name matches").

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding
            lock contention with the other singleton repositories).
        create_tables: If True, run ``SQLModel.metadata.create_all``
            before returning. Callers that already triggered the
            manager-level create_all pass ``False``.

    Returns:
        Configured :class:`MessageMetadataRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return MessageMetadataRepository(engine)


def create_prompt_version_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> "PromptVersionRepository":
    """Create a PromptVersionRepository from configuration or shared engine.

    Persistence layer for the prompt-version + prompt-audit-event
    tables that back the agent-prompt-immutability Phase A
    feature. Two brand-new tables:

    * ``prompt_versions`` — versioned override rows for agent
      prompt artifacts (soul/rule/workflow/tools_note/tools/skill
      per the F2 conservative-default set). PK ``version_id`` TEXT;
      key ``(agent_id, version_tag, artifact, version)`` UNIQUE per
      A7/C5/G-4e; ``is_selected`` flag for the per-key
      one-selection-pointer invariant (F5); split identity columns
      per decisions.md D-IDENTITY-STAMPING.

    * ``prompt_audit_events`` — audit/event-row table
      (drift_events precedent). One row per state transition /
      selection change / template-copy event.

    Both tables are created on first use via
    ``SQLModel.metadata.create_all`` — brand-new tables need no
    ``_ensure_postgres_columns`` mirror (snapshot / stored_watches
    precedent; ``research-findings-db-api.md`` §1).

    Args:
        config: Database configuration (required if engine not provided).
        engine: Shared engine instance (recommended for avoiding lock contention).
        create_tables: If True, create tables if they don't exist.

    Returns:
        Configured :class:`PromptVersionRepository` instance.

    Note:
        Either config or engine must be provided. If both are provided,
        engine takes precedence.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return PromptVersionRepository(engine)


def create_custom_agent_config_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> CustomAgentConfigRepository:
    """Create a CustomAgentConfigRepository from config or engine.

    Persistence layer for the custom-agent config table that
    backs the agent-prompt-immutability Phase C / User Directive
    #5A feature (R-A1/A2/B1-B4 ruling, 2026-10-14 overnight).
    ONE brand-new table — ``custom_agent_configs`` — that holds
    the meta.json-equivalent configuration for user-defined
    custom agents that have NO on-disk ``.md`` file. Prompt
    content for customs lives in the existing ``prompt_versions``
    table (Phase A) keyed by the SAME wire identity.

    The table is created on first use via
    ``SQLModel.metadata.create_all`` — brand-new tables need no
    ``_ensure_postgres_columns`` mirror (snapshot /
    stored_watches precedent; ``research-findings-db-api.md`` §1).

    Args:
        config: Database configuration (required if engine not
            provided).
        engine: Shared engine instance (recommended to avoid
            lock contention).
        create_tables: If ``True``, create the table if it does
            not yet exist.

    Returns:
        Configured :class:`CustomAgentConfigRepository` instance.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return CustomAgentConfigRepository(engine)


def create_maintenance_task_ledger_repository(
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    create_tables: bool = True,
) -> MaintenanceTaskLedgerRepository:
    """Create a MaintenanceTaskLedgerRepository from config or engine.

    Persistence layer for the ``maintenance_task_ledger`` table — the
    durable proof store behind the one-time-task-ledger commission
    (2026-12-06). ONE brand-new table:

    * ``maintenance_task_ledger`` — one row per (catalog task, cadence
      window): WHAT HAS RUN, WHEN, AND WITH WHAT RESULT. The composite
      primary key is ``(task_id, window_key)``; ``completed_at`` is
      stamped ONLY on a verified success.

    The ledger is the ONLY source of truth for a task's done-ness, so
    the table is created on first use via
    ``SQLModel.metadata.create_all`` — a brand-new table needs no
    ``_ensure_postgres_columns`` mirror (the project_future /
    stored_watches precedent). Fresh SQLite databases pick the table up
    from the MigrationRunner via
    ``daemon/migrations/versions/20261206_013000_create_maintenance_task_ledger.sql``.

    The repo is intentionally SYNC — async callers wrap the calls in
    ``asyncio.to_thread`` (the shared engine factory contract).

    Args:
        config: Database configuration (required if engine not
            provided).
        engine: Shared engine instance (recommended to avoid lock
            contention).
        create_tables: If ``True``, run ``SQLModel.metadata.create_all``
            before returning. Callers that already triggered the
            manager-level create_all pass ``False``.

    Returns:
        Configured :class:`MaintenanceTaskLedgerRepository` instance.
    """
    if engine is None:
        if config is None:
            raise ValueError("Either config or engine must be provided")
        engine = create_engine_from_config(config)

    if create_tables:
        SQLModel.metadata.create_all(engine)

    return MaintenanceTaskLedgerRepository(engine)


# Backward compatibility alias
create_task_repository = create_job_repository


__all__ = [
    "DatabaseConfig",
    "create_engine_from_config",
    "create_project_repository",
    "create_instance_repository",
    "create_message_queue_repository",
    "create_source_repository",
    "create_db_connection_repository",
    "create_job_repository",
    "create_job_queue_repository",
    "create_mcp_server_repository",
    "create_infra_repository",
    "create_shared_meta_kv_repository",
    "create_skill_repository",
    "create_skill_lineage_repository",
    "create_skill_usage_repository",
    "create_skill_trigger_repository",
    "create_skill_embedding_repository",
    "create_skill_ab_test_repository",
    "create_skill_bank_repository",
    "create_message_metadata_repository",
    "create_prompt_version_repository",
    "create_custom_agent_config_repository",
    "create_maintenance_task_ledger_repository",
    "run_migrations",
]
