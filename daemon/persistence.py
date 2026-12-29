"""
Persistence layer for LangGraph checkpointing — supports SQLite and PostgreSQL.

Threading Notes (SQLite):
- AsyncSqliteSaver uses aiosqlite which runs SQLite operations in a background thread pool.
- This is safe because aiosqlite manages thread isolation internally.
- The checkpointer operates independently from the main SQLAlchemy session used by repositories.
- No additional synchronization is needed between checkpointing and repository operations since they
  use separate connections.

PostgreSQL Notes:
- For PostgreSQL, the saver is backed by a ``psycopg_pool.AsyncConnectionPool``
  (driver psycopg 3, via ``langgraph-checkpoint-postgres`` 3.1.0). The pool
  transparently replaces dead connections — incident 2026-10-10 (PG restart
  killed the prior single long-lived ``AsyncConnection`` permanently). The
  pool is constructed with ``autocommit=True``, ``prepare_threshold=None``
  and ``row_factory=dict_row`` flowing through to every connection via the
  pool's ``kwargs`` (psycopg_pool's ``_connect`` applies them on every
  fresh-connect, including replacements). ``prepare_threshold=None``
  DISABLES psycopg3 prepared statements (documented psycopg3 semantics) so
  the server plans every execution freshly instead of serving it from a
  cached generic plan — the prevention half of the generic-plan regression
  class documented at the pool construction site. The adapter additionally
  maintains an ``asyncpg.Pool`` for the raw SQL operations used by
  maintenance.py (Phase 2 migration) — a separate driver, separate purpose.
- All imports (psycopg/psycopg_pool/asyncpg + langgraph.checkpoint.postgres.aio)
  are LAZY so the SQLite path is unaffected when PostgreSQL extras are not
  installed.
"""

import asyncio
import logging
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from daemon.checkpoint_adapter import CheckpointerAdapter, SqliteCheckpointerAdapter
from daemon.checkpoint_perf import (
    checkpoint_perf_logs_enabled,
    log_messages_api,
    time_saver_op,
)
from daemon.constants import (
    CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
    CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
)
from daemon.ensemble_config import EnsembleConfig

logger = logging.getLogger(__name__)


# ── asyncpg checkpoint-adapter pool attribution (db-pool-idle-txn, F2.6) ────
# The adapter pool's ``application_name``, delivered via asyncpg's OWN
# ``server_settings`` channel on a DSN built separately from the shared
# ``conn_string`` (see ``create_postgres_checkpointer``). Attribution
# only — the adapter's idle-in-transaction HOLD is routed to the
# follow-up DB-pool commission (D-58).
CHECKPOINT_ADAPTER_APPLICATION_NAME = "ensemble-checkpoint-adapter"


# ── the F7 saver-op bytes observation (central-metrics-v1 P4) ─────────────
#
# The F7 bytes histogram (``ensemble_checkpoint_op_bytes{op}``) is a
# REUSE observation of the saver-op seam: the byte count is measured
# ONCE, at the EXISTING observe point, from the payload the read
# actually returned.  Before this, the hot path forwarded ``bytes_=0``
# and the histogram was permanently under-reported.
#
# THE MEASURE IS THE HOUSE'S OWN
# ------------------------------
# ``bounded_deep_size`` is the bounded, memoised deep-size walk the
# resource-charge seam and the read-instrumentation family (F7b) both
# use — so the F7 bytes histogram and the F7b read-size histogram
# report the SAME number for the same read.
#
# THE GATE IS THE HOUSE'S HOT-PATH-COST GATE (W-1)
# ------------------------------------------------
# The observe point runs on the POLLED ``GET /messages`` path, and on
# THAT path the walk is an EXTRA walk: the read uses the RAW saver
# (``checkpointer.raw_saver``), which BYPASSES the adapter's proxy, so
# the adapter's own shared walk (``daemon/checkpoint_adapter.py``) never
# runs for this read.  The walk is O(payload) and it lands on the EVENT
# LOOP of a polled endpoint — the 2026-10-26 incident class.
#
# So the whole F7 seam (the walk AND the observation) is behind
# ``checkpoint_perf_logs_enabled()`` — the house's existing gate for
# exactly this shape ("call sites that conditionally pay a hot-path
# cost", ``daemon/checkpoint_perf.py``).  With the switch off, NO walk
# happens and the family renders no series (absent ≠ zero).  With the
# switch on, the walk runs on the event loop — the operator's lever,
# and the same posture the read-instrumentation lane documents.
#
# FAIL-SOFT, ALWAYS
# -----------------
# The metrics layer may be unwired (a test, a partial boot).  The
# import is lazy and every step is guarded: a metrics problem NEVER
# breaks a read.


def _observe_saver_op_bytes(op: str, state: Any) -> None:
    """Record the saver-op payload size on the F7 bytes histogram.

    GATED by ``checkpoint_perf_logs_enabled()``: the walk this needs is
    O(payload) and runs on the event loop of the polled GET /messages
    path (W-1).  With the gate off, no walk happens and nothing is
    recorded.
    """
    if not checkpoint_perf_logs_enabled():
        return
    try:
        from daemon.services.metrics_query.wiring.w2 import checkpoint_op_bytes
    except Exception:  # noqa: BLE001 — the metrics layer is optional
        return
    if state is None:
        # A MISS is still a read (a DB round trip that returned no
        # checkpoint) — it counts with ZERO bytes (the read-lane
        # precedent), never with the size of the ``None`` object.
        size = 0
    else:
        try:
            from daemon.services.resource_monitor.charge import bounded_deep_size

            size, _nodes, _partial = bounded_deep_size(state)
        except Exception:  # noqa: BLE001 — a failed walk records nothing
            return
    try:
        checkpoint_op_bytes.labels(op=op).observe(float(size))
    except Exception:  # noqa: BLE001 — a metrics problem never breaks a read
        return


# ── row_absent WARNING emission gate (Phase-5 review fix F7) ─────────────────
#
# The ``row_absent`` WARNING in :func:`get_instance_messages` fires when the
# ``message_metadata`` side table has no rows for a thread. That is the NORMAL
# state for a fresh / pre-tap thread (no turn has run yet, or the instance
# predates the side table), and GET /messages is POLLED — so an unconditional
# warning degenerates into per-poll production log spam. FR-6 / AC-6.1 require
# the reason category to stay observable, so the fix is a bounded
# once-per-thread_id emission cache, not a level drop: the FIRST row_absent
# lookup for a thread warns, subsequent lookups for the SAME thread stay
# silent, and a different thread_id warns again. The cache is a capped
# LRU (OrderedDict) so unbounded thread churn cannot grow memory; evicted
# thread ids simply become eligible to warn again.
_ROW_ABSENT_EMITTED_CAP = 1024
_row_absent_emitted: "OrderedDict[str, None]" = OrderedDict()
_row_absent_lock = threading.Lock()


def _row_absent_should_emit(thread_id: str) -> bool:
    """Return True only for the first (or post-eviction) row_absent lookup
    of ``thread_id``.

    Thread-safe; O(1) per call. Fail-open on any internal error — a broken
    gate must never suppress (or break) the read path, so the fallback is
    to warn. NEVER catches ``BaseException`` (C-14): ``CancelledError``
    must propagate.
    """
    try:
        with _row_absent_lock:
            if thread_id in _row_absent_emitted:
                # LRU refresh — an actively-polled thread stays pinned so
                # the cap cannot silence a hot thread's one guaranteed
                # emission by evicting it between polls.
                _row_absent_emitted.move_to_end(thread_id)
                return False
            _row_absent_emitted[thread_id] = None
            while len(_row_absent_emitted) > _ROW_ABSENT_EMITTED_CAP:
                _row_absent_emitted.popitem(last=False)
            return True
    except Exception:  # noqa: BLE001 — fail-open gate, see docstring
        return True


def _reset_row_absent_gate_for_tests() -> None:
    """Reset the once-per-thread emission cache (test seam, mirroring
    ``daemon.checkpoint_metrics.reset_for_tests``)."""
    with _row_absent_lock:
        _row_absent_emitted.clear()


# ── SQLite Path ───────────────────────────────────────────────────────────────


async def _open_sqlite_adapter(db_path: Path) -> CheckpointerAdapter:
    """Async factory for the SQLite-backed CheckpointerAdapter.

    Opens an aiosqlite connection with the same PRAGMAs as the previous
    implementation, wraps it in an ``AsyncSqliteSaver``, then returns a
    ``SqliteCheckpointerAdapter``.

    Args:
        db_path: Path to the SQLite database file.

    Returns:
        A ``CheckpointerAdapter`` instance backed by SQLite.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Create connection directly - don't use async context manager.
    # This is intentional: the connection must outlive this function for the
    # lifetime of the application, matching the historical pattern.
    conn = await aiosqlite.connect(str(db_path))
    await conn.execute("PRAGMA busy_timeout=5000")
    await conn.execute("PRAGMA synchronous=NORMAL")
    saver = AsyncSqliteSaver(conn)
    return SqliteCheckpointerAdapter(saver)


# ── PostgreSQL Path ───────────────────────────────────────────────────────────


def _build_pg_connection_string(config: EnsembleConfig) -> str:
    """Build the PostgreSQL connection string used by psycopg/asyncpg.

    Resolution (g8-precedence): an explicitly-provided config value is never
    overridden by an ambient ``POSTGRES_*`` env var. Absent/defaulted fields
    fall back to the ambient env. ``POSTGRES_URL`` is honored ONLY when no
    postgres field is explicit; otherwise it is ignored (and journaled) so it
    cannot override an explicit config.

    Returns a DSN of the form ``postgresql://user:password@host:port/db`` which is
    accepted by both ``psycopg.AsyncConnection.connect`` and ``asyncpg.create_pool``.
    """
    from daemon.ensemble_config import (
        explicit_postgres_fields,
        resolve_postgres_settings,
    )

    # 1. Full DSN shortcut — honored only when no field is explicit.
    direct = os.environ.get("POSTGRES_URL")
    explicit = explicit_postgres_fields(config)
    if direct:
        if explicit:
            logger.info(
                "POSTGRES_URL ignored: explicit postgres config present (%s)",
                sorted(explicit),
            )
        else:
            return direct

    # 2/3. Compose from resolved settings (explicit wins; absent falls back to env).
    r = resolve_postgres_settings(config)
    host = r.host
    port = r.port
    db = r.db
    user = r.user
    password = r.password

    # URL-encode credentials so that special characters in user/password
    # (e.g. ``@``, ``:``, ``/``, ``?``, ``#``) cannot break the DSN.
    return f"postgresql://{quote_plus(user)}:{quote_plus(password)}@{host}:{port}/{db}"


async def create_postgres_checkpointer(
    config: EnsembleConfig,
    *,
    checkpoint_pool_max_size: int = CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
    checkpoint_pool_timeout_s: float = CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
) -> CheckpointerAdapter:
    """Create a PostgreSQL-backed CheckpointerAdapter.

    This function performs LAZY imports of the optional PostgreSQL dependencies
    (psycopg, asyncpg, and ``langgraph.checkpoint.postgres.aio``). If they are
    not installed, a clear ``ImportError`` is raised instructing the user to
    install the ``postgres`` extras.

    The returned adapter wraps:
    - An ``AsyncConnectionPool`` (psycopg_pool 3.3.1) feeding an
      ``AsyncPostgresSaver`` (the LangGraph checkpointer). ``setup()`` is
      called on the saver to create the required tables.
      Incident 2026-10-10 fix: the pool transparently replaces dead
      connections after a PG restart (was: a single long-lived
      ``psycopg.AsyncConnection`` that the daemon never reconnected,
      permanently breaking every checkpoint op).
    - An ``asyncpg.Pool`` used by ``PostgresCheckpointerAdapter`` for the
      raw SQL operations required by maintenance.py (operation D, etc.).
      This pool is a SEPARATE driver from the saver pool — independent
      lifecycle, independent failure domain.

    The connection string is built by the shared provenance-aware resolver
    (``daemon.ensemble_config.resolve_postgres_settings``), with
    ``POSTGRES_URL`` as a shortcut honored only when no postgres field is
    explicit.

    Args:
        config: Ensemble configuration containing ``postgres`` connection
                details. Precedence (g8-precedence): an EXPLICIT config value
                (not the pydantic default AND not empty) wins over the
                ambient env; an absent/defaulted/empty field falls back to
                the ambient ``POSTGRES_*`` env var. Credential rotation
                without rewriting ensemble.json is done via
                ``ENSEMBLE_POSTGRES_ENV_OVERRIDE`` (comma-separated field
                names the environment owns).
        checkpoint_pool_max_size: The psycopg saver-pool ``max_size`` (and
                the adapter asyncpg pool's ``max_size``). Keyword-only,
                default = ``CHECKPOINT_POOL_MAX_SIZE_DEFAULT``. Resolved by
                the BOOT CALLER (``InstanceManager.initialize``) from the
                full YAML ``Config.limits`` — see the sizing block below
                for why this function does not read ``limits`` itself.
        checkpoint_pool_timeout_s: The psycopg saver-pool acquisition
                ``timeout`` in seconds. Keyword-only, default =
                ``CHECKPOINT_POOL_TIMEOUT_S_DEFAULT``. Same boot-caller
                resolution as ``checkpoint_pool_max_size``.

    Returns:
        A ``PostgresCheckpointerAdapter`` ready to be used by LangGraph and
        the maintenance service.

    Raises:
        ImportError: If psycopg/asyncpg/langgraph-checkpoint-postgres are
                     not installed. The error message tells the user to run
                     ``pip install ensemble[postgres]``.
    """
    # ── Lazy imports ───────────────────────────────────────────────────────
    # NOTE: ``psycopg_pool`` is required transitively by
    # ``langgraph-checkpoint-postgres`` 3.1.0 — the saver's
    # ``_ainternal.get_connection`` (aio.py:374) accepts an
    # ``AsyncConnectionPool`` and routes every cursor-open through it via
    # ``pool.connection()``. SQLite-only installs would not pay for it,
    # but in practice the ``postgres`` extras already pull it in; we keep
    # the import lazy for symmetry with the psycopg import above so the
    # SQLite path's import surface stays minimal.
    try:
        import asyncpg
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg.rows import dict_row
        import psycopg
        from psycopg_pool import AsyncConnectionPool
    except ImportError as e:
        raise ImportError(
            "PostgreSQL checkpoint support requires optional dependencies. "
            "Install postgres support: pip install ensemble[postgres]"
        ) from e

    conn_string = _build_pg_connection_string(config)
    logger.info(
        f"Creating PostgreSQL checkpointer for {config.postgres.host}:"
        f"{config.postgres.port}/{config.postgres.db}"
    )

    # ── Checkpoint pool sizing knobs (soak-gate-mcp-warmup, A4; plan
    # Track-1 item 5 — severed-knob repair, D5) ─────────────────────────
    # The knobs arrive as EXPLICIT keyword-only kwargs resolved by the
    # boot caller (``InstanceManager.initialize``) from the FULL YAML
    # ``Config.limits`` — the boot-applied carrier of the 4-tier ladder
    # (DB > env > yaml > default). This function deliberately does NOT
    # read ``limits`` off ``config``: ``EnsembleConfig`` (this function's
    # argument) has NO ``limits`` field, so the former
    # ``getattr(config, "limits", None)`` read here was SEVERED (plan D5)
    # — every tier silently degraded to the defaults below. Same explicit
    # threading shape as the manager engine pool
    # (``manager.py`` → ``create_postgres_engine``, factory.py).
    #
    # HONESTY — which half of the knob pair matters (plan §5.1/D2): the
    # TIMEOUT is the valuable half. The saver's single ``asyncio.Lock``
    # (langgraph ``aio.py:59``) is acquired BEFORE pool checkout and held
    # across the whole cursor block, so checkpoint I/O is serialized to
    # concurrency=1 regardless of ``max_size`` — a larger pool buys
    # ~nothing under this saver; what the timeout buys is a fail-fast
    # checkout under incident load instead of the psycopg 30 s library
    # default (the ghost-waiter lifetime of an abandoned readiness
    # probe).
    logger.info(
        "Checkpoint pool sizing applied: max_size=%s timeout_s=%s "
        "(explicit kwargs; boot caller resolves "
        "limits.checkpoint_pool_max_size / limits.checkpoint_pool_timeout_s "
        "from the YAML Config; default tier %s/%s)",
        checkpoint_pool_max_size,
        checkpoint_pool_timeout_s,
        CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
        CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
    )

    # Both the saver (psycopg) and the adapter's asyncpg pool are long-lived
    # resources tied to the application's lifetime. We open them inside a
    # single try/except so that a failure during pool creation also closes
    # the saver pool (otherwise it would leak on startup errors).
    saver_pool = None
    try:
        # ── Pool-backed saver (incident 2026-10-10 fix) ─────────────────
        #
        # Before this change the saver held a SINGLE long-lived
        # ``psycopg.AsyncConnection`` (``saver_conn``). When the PG server
        # killed that connection (DC node restart, failover), EVERY
        # subsequent checkpoint op raised
        # ``psycopg.OperationalError: the connection is closed`` and the
        # instance pipeline terminated the run. Readiness was blind
        # because its database probe uses a fresh SQLAlchemy engine conn.
        #
        # The fix is to back the saver with an ``AsyncConnectionPool``
        # (psycopg_pool 3.3.1). The pool acquires a fresh connection
        # whenever the saver opens a cursor via
        # ``_ainternal.get_connection`` → ``pool.connection()``; dead
        # connections are detected by ``check=`` and replaced transparently
        # on the next acquire.
        #
        # ``kwargs=`` vs ``configure=``: psycopg_pool's ``_connect``
        # (pool_async.py:682-708) calls ``connection_class.connect(conninfo,
        # **kwargs)`` for EVERY new connection — so ``kwargs`` flows
        # through to every freshly-created connection, including the ones
        # the pool spins up to replace one that died. We do NOT need a
        # ``configure=`` callback for the simple setters used here
        # (``autocommit``, ``prepare_threshold``, ``row_factory``); those
        # are constructor kwargs to ``AsyncConnection.connect`` and apply
        # uniformly. ``configure=`` is reserved for per-reconnect
        # runtime state (session vars, GUCs) that need to be re-applied
        # after a reconnect — we have none of that today.
        #
        # ``max_lifetime=3600``: rotate every connection hourly so a
        # connection cannot drift into an unhealthy state.
        # ``max_idle=600``: drop idle conns after 10 min so they don't
        # accumulate when traffic is bursty.
        # ``reconnect_timeout=300``: failed-reconnect back-off window
        # (matches psycopg_pool default; documented for clarity).
        # ``check=AsyncConnectionPool.check_connection``: a one-line
        # ``conn.execute("")`` liveness probe the pool runs before
        # handing out a connection — caught dead conns get replaced
        # transparently. The check runs on a worker thread, NOT the
        # caller's event loop.
        #
        # POOL SIZING (soak-gate-mcp-warmup, A4 — delivered knob; the
        # "FUTURE KNOB" note formerly below is SUPERSEDED): ``max_size``
        # is the config knob ``limits.checkpoint_pool_max_size`` and
        # ``timeout`` is ``limits.checkpoint_pool_timeout_s`` — the
        # psycopg 30.0s library default (the ghost-waiter lifetime of an
        # abandoned readiness probe) is thereby bounded. HONESTY
        # (db-pool-idle-txn, F2.7/D-21): sizing
        # does NOT cure the underlying pool problem — the manager engine's
        # idle-in-transaction RETENTION / TRANSACTION-HYGIENE class is
        # REPAIRED by fix/db-pool-idle-txn (2026-10-28); its
        # DWELL / OCCUPANCY class is NOT REPAIRED (the recurrence
        # precondition — sync DB work on the event loop and the BFS
        # depth-loop span — is NOT removed), and the engine-level
        # backstop MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS ships DEFINED
        # BUT NOT APPLIED (DISABLED — the manager engine has NO
        # server-side idle-in-txn reap; the daemon logs the DISABLED
        # line at boot). Full wording, disclosed limits and the
        # enablement mechanism: see daemon/constants.py
        # (CHECKPOINT_POOL_MAX_SIZE_DEFAULT) — the single canonical home.
        saver_pool = AsyncConnectionPool(
            conninfo=conn_string,
            open=False,
            min_size=1,
            max_size=checkpoint_pool_max_size,
            timeout=checkpoint_pool_timeout_s,
            check=AsyncConnectionPool.check_connection,
            max_lifetime=3600,
            max_idle=600,
            reconnect_timeout=300,
            kwargs={
                "autocommit": True,
                # ``prepare_threshold=None`` — psycopg3 semantics
                # (documented in ``psycopg.Connection``): ``None``
                # DISABLES prepared statements entirely, so every
                # execution is planned fresh by the server (custom
                # plan). The PREVIOUS value was ``0`` — NOT psycopg3's
                # default of ``5``: ``0`` means "prepare IMMEDIATELY on
                # the first execution", while the psycopg default ``5``
                # means "prepare only after the statement text has been
                # executed five times". Preparation is PER-DISTINCT-
                # STATEMENT-TEXT (the same query executed 4 times
                # prepares ONE statement; three DIFFERENT statement
                # texts prepare three). With the old ``0``, the
                # statement lived in the per-connection statement cache
                # and, after the server's 5-execution threshold, PG may
                # serve it from the cached GENERIC plan instead of
                # planning it afresh. That cached generic plan is the
                # mechanism the read-path audit attributed the 8.56
                # ms-vs-0.064 ms regression class to (parameterized
                # checkpoint reads — the pinned latest-checkpoint
                # SELECT).
                # HONESTY: the 8.56 ms state was NOT reproducible on
                # prod at audit time (autovacuum had analyzed; the live
                # plan was an index scan) — the pathology is EPISODIC,
                # so this is PREVENTION, not a repair of an observable
                # regression. The companion half of the same plan
                # (ANALYZE right after a destructive prune, so the
                # planner's statistics are never stale) lives in
                # ``daemon/services/checkpoint_prune.py``.
                #
                # MEASURED COST (dev DB A/B, plan Track-1 item 3 — the
                # TESTER's measured numbers are AUTHORITATIVE):
                # disabling the statement cache costs a re-parse per
                # execution. Measured +0.229…+0.254 ms per read, 95 %
                # CI [+0.220, +0.261], across 4 repetitions with varied
                # leg order — the cost is LOAD-DEPENDENT (it scales
                # with how much of the read time is planning rather
                # than execution). BOTH arms picked the SAME plan (no
                # generic-plan divergence at that size; 0 non-timing
                # EXPLAIN leaf differences across 10 EXPLAINs per leg).
                # The trade is parse time for plan freshness, and the
                # pool keeps its exclusive per-connection checkout
                # either way.
                "prepare_threshold": None,
                "row_factory": dict_row,
            },
        )
        await saver_pool.open()
        # ``conn=`` accepts an ``AsyncConnectionPool`` (aio.py:45-61;
        # ``_ainternal.Conn`` is the union). ``setup`` runs through the
        # pool (``_ainternal.get_connection`` → ``pool.connection()`` per
        # call) so the DDL lands on a pooled connection — idempotent and
        # safe to retry.
        saver = AsyncPostgresSaver(conn=saver_pool)
        await saver.setup()

        # ── Open an asyncpg pool for the adapter's direct SQL operations ───
        # The adapter uses asyncpg for the GROUP BY / DELETE / COUNT operations
        # that maintenance.py needs. asyncpg's connection pool is the most
        # ergonomic way to share connections across the maintenance service.
        # This pool is independent of the saver pool (different driver,
        # different purpose — the maintenance service does raw SQL that
        # the saver does not own).
        #
        # ``max_size`` shares the checkpoint pool-sizing knob
        # (``limits.checkpoint_pool_max_size``) — DISCLOSED: this is the
        # max-size only; the saver pool's acquisition ``timeout`` kwarg has
        # no asyncpg equivalent (asyncpg's ``create_pool`` takes
        # ``max_inactive_connection_lifetime`` / ``command_timeout``, which
        # are DIFFERENT semantics and are deliberately NOT wired here).
        #
        # F2.6 (db-pool-idle-txn, D-49/D-36): pool attribution. The
        # asyncpg pool's ``application_name`` rides asyncpg's OWN
        # ``server_settings`` channel (measured to land — BASELINE.md
        # T3c) — 100% of the attribution comes from server_settings;
        # the DSN VALUE itself is byte-identical to the shared
        # ``conn_string`` (same builder, same config/env — the alias
        # below exists for READER clarity, not conninfo isolation).
        # The shared conninfo stays pinned byte-identical because it
        # also feeds the P2 psycopg ORACLE pool above (T2.7/AC18);
        # attribution needs no DSN separation since server_settings is
        # per-pool (measured, BASELINE.md:325-338). The adapter pool
        # opens explicit ``conn.transaction()`` blocks (its backends
        # sit idle-in-transaction between statements with no
        # server-side reap) — the HOLD itself is ROUTED to the
        # follow-up DB-pool commission (D-58); this lane ships
        # attribution only.
        adapter_pool_dsn = _build_pg_connection_string(config)
        pool = await asyncpg.create_pool(
            adapter_pool_dsn,
            min_size=1,
            max_size=checkpoint_pool_max_size,
            server_settings={
                "application_name": CHECKPOINT_ADAPTER_APPLICATION_NAME,
            },
        )
    except Exception:
        # If any step in resource setup fails, close the saver pool
        # (if it was opened) and re-raise. The asyncpg pool, if it was
        # the failing step, cleans itself up automatically on creation
        # failure.
        if saver_pool is not None:
            try:
                await saver_pool.close()
            except Exception:
                pass
        raise

    # Lazy import to avoid pulling PostgresCheckpointerAdapter at module import
    # time on SQLite-only installs (it has no postgres-specific code, but the
    # pattern keeps the SQLite path's import surface minimal).
    from daemon.checkpoint_adapter import PostgresCheckpointerAdapter

    adapter = PostgresCheckpointerAdapter(saver, pool)
    logger.info(
        f"PostgreSQL checkpointer adapter ready "
        f"(saver=AsyncPostgresSaver(pool=AsyncConnectionPool), "
        f"adapter_pool=asyncpg.Pool)"
    )
    return adapter


# ── Public Factory ───────────────────────────────────────────────────────────


async def get_checkpointer(
    config: EnsembleConfig,
    *,
    checkpoint_pool_max_size: int = CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
    checkpoint_pool_timeout_s: float = CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
) -> CheckpointerAdapter:
    """Create a checkpointer adapter for the configured database backend.

    Dispatches to the appropriate backend based on ``config.database``:

    - ``"postgres"`` → ``create_postgres_checkpointer`` → returns a
      ``PostgresCheckpointerAdapter`` (lazy-imports psycopg/asyncpg).
    - ``"sqlite"`` (default) → opens an ``AsyncSqliteSaver`` and wraps it
      in a ``SqliteCheckpointerAdapter`` (preserves the historical
      ``PRAGMA busy_timeout=5000`` / ``PRAGMA synchronous=NORMAL`` setup).

    The returned ``CheckpointerAdapter`` exposes the raw saver via the
    ``raw_saver`` property for LangGraph operations (``aget``, ``aput``,
    ``alist``, …) that the adapter does not cover.

    Lifecycle:
    - This is intentionally NOT an async context manager: the returned
      adapter (and its underlying connections) lives for the entire
      application lifetime, just like the pre-migration
      ``AsyncSqliteSaver`` did. Cleanup happens at process shutdown.

    Args:
        config: Loaded ``EnsembleConfig`` selecting the database backend.
                When ``config.is_postgres`` is True the PostgreSQL path is
                used; otherwise the SQLite path is used.
        checkpoint_pool_max_size: Keyword-only passthrough to
                ``create_postgres_checkpointer`` (default =
                ``CHECKPOINT_POOL_MAX_SIZE_DEFAULT``). The boot caller
                (``InstanceManager.initialize``) resolves it from the full
                YAML ``Config.limits``.
        checkpoint_pool_timeout_s: Keyword-only passthrough to
                ``create_postgres_checkpointer`` (default =
                ``CHECKPOINT_POOL_TIMEOUT_S_DEFAULT``). Same boot-caller
                resolution.

    Returns:
        A ``CheckpointerAdapter`` (concrete type depends on the backend).

    Raises:
        ImportError: If the database is ``"postgres"`` but the optional
                     PostgreSQL dependencies are not installed.
    """
    if config.is_postgres:
        return await create_postgres_checkpointer(
            config,
            checkpoint_pool_max_size=checkpoint_pool_max_size,
            checkpoint_pool_timeout_s=checkpoint_pool_timeout_s,
        )

    # SQLite path — config.sqlite.checkpoints_db is the file path.
    db_path = Path(config.sqlite.checkpoints_db)
    return await _open_sqlite_adapter(db_path)


# ── Message History ──────────────────────────────────────────────────────────


async def get_instance_messages(
    checkpointer: Any,
    instance_id: str,
    manager: Any | None = None,
) -> list[dict[str, Any]]:
    """Get message history from LangGraph checkpoints.

    Accepts either the raw saver (``AsyncSqliteSaver`` / ``AsyncPostgresSaver``)
    or a ``CheckpointerAdapter``; the function uses ``.raw_saver`` automatically
    when given an adapter, so callers can pass ``self._checkpointer`` regardless
    of which backend is active.

    Args:
        checkpointer: Raw LangGraph checkpointer, or a ``CheckpointerAdapter``
                      wrapping one. Must support ``aget(config)`` (both
                      ``AsyncSqliteSaver`` and ``AsyncPostgresSaver`` do).
                      Since Phase 1 C1 (PR3) the ``alist()`` history walk is
                      GONE — this function makes ZERO ``alist`` calls; message
                      timestamps come from the ``message_metadata`` side table
                      (see the C1 block below).
        instance_id: Instance identifier to retrieve messages for.
        manager: Optional ``InstanceManager`` reference. When provided, the
                 function attempts to reconstruct the agent's system prompt
                 (which is **not** persisted to the LangGraph checkpoint) and
                 inject it as a synthetic ``role="system"`` message at the
                 start of the returned list. This is needed by the frontend
                 "View system message" toggle. Any failure is swallowed and
                 the function returns the original list — the synthetic
                 message is best-effort, never load-bearing.

                 Phase 1 C1 (PR3): when provided, the manager's
                 ``message_metadata_repo`` (a SYNC repository; decisions.md
                 D14) is ALSO used to look up per-message first-appearance
                 timestamps for the thread — one indexed read via
                 ``asyncio.to_thread``, replacing the pre-C1 ``alist()``
                 checkpoint-history walk. A missing/None repo degrades to
                 the ``state.ts`` fallback for every message (the accepted
                 degradation, mirroring old threads that predate the side
                 table).

                 When the resolved injection mode is ``"human_messages"``
                 (Phase 4 add), the function additionally calls
                 :func:`daemon.services.context_messages.assemble_context_messages`
                 to rebuild the per-turn context messages on-demand and
                 inserts them between the synthetic system message and the
                 most recent user message. Each rebuilt context message is
                 stamped with ``is_synthetic=True`` and a ``context_kind``
                 field so the frontend can identify them.

    Returns:
        List of message dictionaries with role, content, thinking, tool_calls.
        When ``manager`` is provided and the system prompt can be
        reconstructed, a synthetic ``role="system"`` message is prepended.
        When the agent opts into ``human_messages`` mode, zero or more
        synthetic context messages are inserted immediately before the
        most recent user message. The response shape is additive —
        existing API consumers continue to see the same messages they
        saw before; only ``is_synthetic`` + ``context_kind`` fields are
        added on the new entries.
    """
    from daemon.utils import serialize_message

    # Accept either a raw saver or a CheckpointerAdapter.
    saver = checkpointer.raw_saver if isinstance(checkpointer, CheckpointerAdapter) else checkpointer

    config = {"configurable": {"thread_id": instance_id}}

    # PR1 (C4) — observation-only timing for the GET /messages read path.
    # The t0 anchor lets us report total wall time including the side-table
    # lookup + serialize + every downstream hook; the per-op
    # ``time_saver_op`` wrapper around ``aget`` reports just the aget
    # cost. (Pre-C1 this bracket also covered the alist walk — Phase 1
    # C1 (PR3) deleted that walk.)
    t0 = time.perf_counter()

    # Get the current state from async checkpointer
    state = await time_saver_op("aget", instance_id, saver.aget(config))
    # F7 completion (central-metrics-v1 P4) — the saver-op seam gains a
    # REAL byte count.  The bytes histogram used to be permanently
    # under-reported: the hot path forwarded ``bytes_=0``.  The size is
    # the HOUSE's bounded deep-size measure — the same number the
    # read-instrumentation family (F7b) records — so the two families
    # agree.  This is the EXISTING observe point (no new observe site).
    #
    # THE COST IS NOT FREE ON THIS PATH (W-1): this read uses the RAW
    # saver, which bypasses the adapter's proxy, so the adapter's own
    # shared walk does NOT run for it — the walk below is an EXTRA
    # O(payload) walk ON THE EVENT LOOP of a POLLED endpoint.  The whole
    # seam is therefore behind ``checkpoint_perf_logs_enabled()`` (the
    # house's hot-path-cost gate); with the switch off, no walk happens
    # and the F7 family renders no series.
    _observe_saver_op_bytes("aget", state)
    if state is None:
        return []

    # LangGraph stores messages in channel_values
    channel_values = state.get("channel_values", {})
    messages = channel_values.get("messages", [])
    if not messages:
        # Emit a single observation line so the [/Messages] stream stays
        # searchable in dev even when the instance has no persisted messages
        # yet (the frontend polls /messages after instance creation). Pass
# 0 for alist_count — post-C1 there is no alist walk at all, so 0
        # is the permanent truth on this early-return path (0 by absence).
        log_messages_api(
            instance_id,
            int((time.perf_counter() - t0) * 1000),
            0,
            0,
            0,
        )
        return []

    # ── Phase 1 C1 (PR3) — the read flip ─────────────────────────────────
    # Timestamps now come from the C2 ``message_metadata`` side table
    # instead of enumerating checkpoint history. ZERO ``alist()`` calls
    # on this path — the alist walk that formerly reconstructed
    # first-appearance timestamps from up to 1000 checkpoint tuples
    # (the ~206MB/42s GET /messages hot spot) is deleted.
    #
    # JOIN DIRECTION — checkpoint side: the serialization loop below
    # iterates the ``aget`` messages and enriches each from this dict,
    # so side-table rows for messages NOT in the latest checkpoint
    # simply never join. That is the over-record property documented
    # in ``daemon/services/message_tap.py`` (a pause landing between
    # the tap and the node's checkpoint commit leaves rows for
    # messages that were never checkpointed) — benign by construction
    # here because the side table is an ENRICHMENT lookup, never the
    # authoritative message source.
    #
    # Under-record (a checkpoint message with no tap row — direct-ainvoke
    # entries, threads predating the side table) is NOT a bug: it falls
    # through to the ``state.ts`` fallback in the loop below, the same
    # degradation the pre-C1 walk produced for id-less messages.
    msgs_repo = (
        getattr(manager, "message_metadata_repo", None)
        if manager is not None
        else None
    )
    metadata: dict[str, tuple[str, int | None]] = {}
    if msgs_repo is not None:
        # SYNC repo bridged via asyncio.to_thread (decisions.md D14) —
        # the same bridge the ``MessageTapSlot`` write side uses. One
        # indexed per-thread lookup; the (ts, seq) tuple keeps seq for
        # potential future ordering use.
        try:
            metadata = await asyncio.to_thread(
                msgs_repo.get_for_thread, instance_id
            )
            if not metadata:
                # Repo lookup succeeded but returned ZERO rows. This is
                # distinct from "repo missing" / "repo exception" —
                # the side table exists, the connection works, but
                # this specific thread has no rows. Could be a fresh
                # thread (no taps yet — benign) OR a regression that
                # would silently produce wrong timestamps. Warn with
                # reason=``row_absent`` so the operator can disambiguate.
                # FR-6 AC-6.1 reason categories are recorded verbatim in
                # the message.
                #
                # F7 — GET /messages is POLLED and pre-tap threads are the
                # NORMAL row_absent case, so the warning emits ONCE PER
                # thread_id (bounded 1024-entry LRU gate) instead of on
                # every poll. Level + reason category are unchanged (the
                # FR-6 contract is observability, not per-poll spam).
                if _row_absent_should_emit(instance_id):
                    logger.warning(
                        f"get_instance_messages: message_metadata row_absent "
                        f"for {instance_id[:8] if instance_id else '?'} — "
                        f"reason=row_absent (side table has no rows for this "
                        f"thread; falling back to state.ts; emitted once per "
                        f"thread)"
                    )
        except Exception as exc:
            # Enrichment-only lookup: a side-table failure degrades to
            # the state.ts fallback (the accepted degradation for a
            # missing repo), never fails GET /messages. Warned, not
            # silent, so a persistent DB issue stays observable. Catch
            # is ``except Exception:`` ONLY (NEVER ``except BaseException:``
            # per C-14 — CancelledError must propagate on Python 3.13).
            logger.warning(
                f"get_instance_messages: message_metadata lookup failed "
                f"for {instance_id[:8] if instance_id else '?'} — "
                f"reason={type(exc).__name__} (falling back to state.ts "
                f"timestamps): {exc}"
            )
            metadata = {}
    else:
        # PR3 external review — the None-guard short-circuit used to
        # degrade SILENTLY: messages>0 with no resolvable repo (manager
        # is None, or the manager shape lacks ``message_metadata_repo``)
        # stamps every timestamp from state.ts with no trace. Warn once
        # per call so a mis-wired manager stays observable — a single
        # concise line, no rate-limiter (per review scope). FR-6 AC-6.1
        # reason category is recorded verbatim.
        reason = (
            "manager_missing" if manager is None
            else "repo_missing"
        )
        logger.warning(
            f"get_instance_messages: {reason} for "
            f"{instance_id[:8] if instance_id else '?'} — "
            f"all timestamps fall back to state.ts"
        )
    msg_timestamps: dict[str, str] = {
        mid: ts for mid, (ts, _seq) in metadata.items()
    }

    # Build a map of tool_call_id -> output from ToolMessages
    tool_outputs = {}
    for msg in messages:
        if hasattr(msg, 'tool_call_id'):  # It's a ToolMessage
            tool_outputs[msg.tool_call_id] = msg.content

    result = []

    for msg in messages:
        msg_type = getattr(msg, 'type', 'unknown')

        # Skip tool messages (they're included in tool_calls of AIMessages)
        if msg_type == 'tool':
            continue

        # Serialize the message using shared utility
        serialized = serialize_message(msg, tool_outputs)

        # Get message ID and use it to look up timestamp
        msg_id = serialized["message_id"]
        created_at = msg_timestamps.get(msg_id)
        if not created_at:
            created_at = state.get("ts")

        # Add instance_id and created_at
        serialized["instance_id"] = instance_id
        serialized["created_at"] = created_at

        result.append(serialized)

    # PR1 (C4) — emit ONE [/Messages] line per request. Placement:
    # after the result list is finalized but BEFORE synthetic
    # system-prompt / context-message injection so the message_count we
    # report equals the persisted messages (not the API-shape with
    # synthetics prepended).
    #
    # S4 — message_count and bytes_estimate derive from the SAME source:
    # the post-serialization response ``result`` list (NOT the raw
    # pre-serialization ``messages`` channel). This keeps the pair
    # coherent — a ToolMessage present in the channel but excluded from
    # ``result`` is counted by neither. bytes_estimate is the summed
    # length of the serialized content strings, not a wire-format byte
    # count.
    #
    # Phase 1 C1 (PR3) — the alist walk is gone, so the observed
    # alist_count on this path is the literal 0 (grep-friendly
    # post-flip invariant; the pre-C1 observation collapsed to zero
    # by construction).
    if checkpoint_perf_logs_enabled():
        try:
            bytes_estimate = sum(
                len(str(m.get("content", ""))) for m in result
            )
        except Exception:
            # Defensive: content is heterogeneous (str / list[dict] / bytes);
            # str() coercion is best-effort. Never let the log emit fail the
            # API call — the response shape is the contract.
            bytes_estimate = 0
    else:
        # W3 — the [/Messages] emit below no-ops when logging is disabled;
        # do not pay the O(total-content) walk for a line that will never
        # be written. Pass 0 (the emit is suppressed anyway).
        bytes_estimate = 0
    log_messages_api(
        instance_id,
        int((time.perf_counter() - t0) * 1000),
        len(result),
        bytes_estimate,
        0,
    )

    # ── Phase 4: resolve instance/agent metadata + injection mode once ─────────
    # ``get_instance_messages`` may need to do TWO things with this
    # metadata:
    #
    #   1. Reconstruct the full system prompt for the synthetic system
    #      message (legacy behavior).
    #   2. Rebuild per-turn context messages when the agent opts into
    #      ``human_messages`` mode (Phase 4 add).
    #
    # Both lookups touch the same repos + the agent registry, so we
    # resolve them once here and thread the result into both helpers
    # rather than re-doing the work in each. When ``manager`` is None
    # or the instance meta is missing, ``ctx`` is ``None`` and both
    # downstream paths skip (backward-compatible — the legacy code
    # returned the persisted list unchanged).
    ctx = None
    if manager is not None:
        try:
            ctx = _resolve_instance_message_context(instance_id, manager)
        except Exception as exc:
            logger.debug(
                f"get_instance_messages: context metadata resolution "
                f"failed for {instance_id[:8] if instance_id else '?'}: {exc}"
            )
            ctx = None

    # ── Synthetic system message injection ──────────────────────────────────
    # The agent's system prompt is NOT persisted to the LangGraph checkpoint
    # (it is constructed locally in the agent_node for each LLM call, then
    # discarded). This means the frontend "View system message" toggle sees
    # no system message. Reconstruct it from the manager + prompt cache and
    # prepend it as a synthetic role="system" entry. Best-effort: any
    # failure (missing instance meta, no manager, no cache, etc.) leaves the
    # original list unchanged.
    if manager is not None:
        try:
            # The full prompt path (load_and_cache_prompt + DB read +
            # _apply_post_cache_appends) does sync filesystem + DB I/O and
            # may walk the registry. Offload the whole reconstruction to a
            # worker thread so we don't block the event loop, matching the
            # pattern already used inside the helper for the SQLAlchemy
            # ``Repository.get`` call.
            reconstruction = await asyncio.to_thread(
                _reconstruct_full_system_prompt,
                instance_id,
                manager,
                ctx,
            )
            if reconstruction is not None:
                system_prompt, instance_created_at = reconstruction
            else:
                system_prompt, instance_created_at = None, None
            if system_prompt and system_prompt.strip():
                created_at = (
                    instance_created_at.isoformat()
                    if hasattr(instance_created_at, "isoformat")
                    else str(instance_created_at or instance_id)
                )
                system_msg = {
                    "message_id": f"synthetic-system-{instance_id}",
                    "type": "system",
                    "role": "system",
                    "content": system_prompt,
                    "thinking": None,
                    "thinking_extracted": None,
                    "tool_calls": None,
                    "images": None,
                    "created_at": created_at,
                    "instance_id": instance_id,
                    "is_synthetic": True,
                }
                result.insert(0, system_msg)
        except Exception as exc:
            # Best-effort injection — never fail the call because of a
            # missing system prompt.
            logger.debug(
                f"get_instance_messages: skipping synthetic system prompt "
                f"for {instance_id[:8] if instance_id else '?'}: {exc}"
            )

    # ── Phase 4: per-turn context messages for ``human_messages`` mode ──────
    # Two paths emit context messages in ``human_messages`` mode:
    #
    # * Path A (write — ``_build_graph_input`` in
    #   ``daemon/services/instance_messaging.py:203-211``) INTENTIONALLY
    #   pre-pends ``persistent_context_msgs`` (project + shared context
    #   + skills) to ``graph_input`` so LangGraph's ``add_messages``
    #   reducer checkpoints them as REAL messages alongside the user
    #   turn. This is the desired design — preserves the LLM prefix-
    #   cache and makes the skill block visible in message history for
    #   debugging.
    #
    # * Path B (read — this function) previously assumed the
    #   checkpoint had NO context messages and rebuilt them on every
    #   GET /messages call as ``is_synthetic=True`` entries. With Path A
    #   active, that assumption is wrong: rebuilding here produces
    #   DUPLICATE ``[SYSTEM CONTEXT]`` entries in the API response (one
    #   real checkpointed msg + one synthetic rebuild).
    #
    # The guard below skips the synthetic rebuild whenever the
    # checkpoint already contains context messages. The real entries
    # are serialized into ``result`` by the normal loop above and the
    # frontend sees exactly one block per turn — matching what the LLM
    # actually received. The synthetic rebuild path is preserved as
    # the fallback for any instance that predates the Path A
    # checkpointing behavior.
    #
    # Strictly read-only: no DB writes, no skill tracking. Errors are
    # swallowed so a flaky context build never breaks the GET endpoint.
    if ctx is not None:
        if _messages_have_context_block(messages):
            # Two-path conflict: checkpoint already carries context
            # messages from Path A. The normal serialization loop above
            # has already emitted them — skip the synthetic rebuild so
            # the API response does not duplicate every [SYSTEM CONTEXT]
            # block. Logged at DEBUG so the dedup path is observable in
            # the daemon log without surfacing to the API caller.
            logger.debug(
                f"get_instance_messages: checkpoint already contains "
                f"context messages for {instance_id[:8] if instance_id else '?'}; "
                f"skipping synthetic rebuild to avoid duplicates"
            )
        else:
            # Rebuild context messages for the *current* turn using the
            # same helper ``agent_node`` uses every turn. The rebuilt
            # entries are stamped with ``is_synthetic=True`` and a
            # stable ``synthetic-context-<kind>-…`` ``message_id`` so
            # the frontend can identify them.
            try:
                context_dicts = await _build_context_dicts_for_response(
                    instance_id=instance_id,
                    ctx=ctx,
                    manager=manager,
                    messages=messages,
                )
                if context_dicts:
                    # Insert AFTER the synthetic system message (if any) but
                    # BEFORE the most recent user message. The orchestrator
                    # rebuilds context for the *current* turn, so only the
                    # last user turn is preceded by context — historical
                    # turns remain bare in the API response, matching what
                    # the LLM actually received on those earlier turns.
                    insert_at = _locate_context_insertion_index(result)
                    result[insert_at:insert_at] = context_dicts
            except Exception as exc:
                # Best-effort — never fail GET /messages because context
                # rebuild broke.
                logger.debug(
                    f"get_instance_messages: skipping context rebuild for "
                    f"{instance_id[:8] if instance_id else '?'}: {exc}"
                )

    return result


def _resolve_instance_message_context(
    instance_id: str,
    manager: Any,
) -> dict[str, Any] | None:
    """Resolve the metadata ``get_instance_messages`` needs to inject.

    Returns a dict with two keys:

    * ``instance_meta`` — the ``Instance`` row from the manager's
      ``_instance_repository``. ``None`` if the instance is gone or
      the repo is missing.
    * ``agent_meta`` — best-effort resolved ``AgentMetadata`` for
      the agent (versioned first, then base). ``None`` when the
      registry is unreachable.

    ``None`` is returned when no instance repository is attached or
    the instance row cannot be loaded — callers treat that as
    "skip both synthetic system message and context rebuild".

    The function is sync because all the lookups it performs are
    sync (SQLAlchemy ``Repository.get`` and the in-process agent
    registry). Callers that need async-safety wrap the call in
    :func:`asyncio.to_thread` (see ``get_instance_messages``).
    """
    instance_repo = getattr(manager, "_instance_repository", None)
    if instance_repo is None:
        return None

    # Repository.get() is sync SQLAlchemy.
    instance_meta = instance_repo.get(instance_id)
    if instance_meta is None:
        return None

    agent_id = getattr(instance_meta, "agent_id", None)
    version_tag = getattr(instance_meta, "agent_tag", None)

    # Best-effort agent_meta lookup so context_injection and allowed_models
    # appenders (which are gated on agent_meta flags) can run too. The
    # resolve mirrors the restore path: try the versioned agent first, then
    # fall back to the base, then to None. Any registry failure is
    # swallowed — the prompt will still get the other appends.
    agent_meta: Any = None
    try:
        from daemon.registry import get_registry
        registry = get_registry()
        if version_tag is not None:
            agent_meta = registry.get_version(agent_id, version_tag)
        if agent_meta is None:
            agent_meta = registry.get_resolved(agent_id)
    except Exception:
        agent_meta = None

    return {
        "instance_meta": instance_meta,
        "agent_meta": agent_meta,
    }


def _messages_have_context_block(messages: list[Any]) -> bool:
    """Return True when any checkpoint message is a context HumanMessage.

    Detects context messages by matching the ``additional_kwargs``
    metadata that
    :func:`daemon.services.context_messages._make_context_message`
    sets on every emitted message: ``{"injected_message": True,
    "context_kind": <kind>}`` where ``kind`` is one of
    ``"project"``, ``"shared_context"``, or ``"skills"``. The metadata
    is the canonical marker for ADR-5 — matching on it (rather than
    the ``[SYSTEM CONTEXT: ...]`` content prefix) keeps the guard
    robust against content rewrites by compaction, mangling, or any
    other serialise/deserialise round-trip.

    Used by ``get_instance_messages`` to skip the duplicate-context
    synthetic rebuild when the LangGraph checkpoint already contains
    context messages — the desired behavior when Path A
    (``_build_graph_input`` in ``instance_messaging.py``) checks
    those messages through LangGraph's ``add_messages`` reducer.

    The canonical ``context_kind`` set is duplicated here as a
    module-local constant so the early-skip guard stays a cheap,
    import-free dict lookup. The values are kept in sync with
    ``daemon.services.context_messages.CONTEXT_KIND_*`` constants
    by test coverage (``tests/integration/test_context_injection_integration.py``).

    Args:
        messages: The persisted checkpoint messages list (LangChain
            ``BaseMessage`` subclasses read from
            ``saver.aget(...)['channel_values']['messages']``).

    Returns:
        True as soon as one context message is found; False otherwise.
        Defensive: any malformed message (missing attribute, wrong
        type, etc.) is silently treated as "not a context message"
        so the synthetic rebuild path stays load-bearing for any
        unexpected branch.
    """
    # Mirrors ``context_messages.CONTEXT_KIND_*`` — keep in sync.
    # ``auto_load_skills`` is included so the read path serves the
    # checkpointed auto-load block directly instead of rebuilding +
    # re-running clone-on-miss on every ``GET /messages`` poll once the
    # block has been checkpointed on turn 1.
    _CONTEXT_KINDS = frozenset({
        "project", "shared_context", "auto_load_skills", "skills",
        "task_context", "blueprint",  # C10: blueprint context MUST persist in checkpoints
        "project_scope_guide",  # C10: scope guide MUST persist in checkpoints to avoid rebuild duplication
        "empress_lovely_care",  # NOT load-bearing: rebuilt on demand like pok/memoir kinds (set omits pok + memoir kinds)
    })

    for msg in messages:
        try:
            kwargs = getattr(msg, "additional_kwargs", None) or {}
        except Exception:
            continue
        if not kwargs:
            continue
        if not kwargs.get("injected_message"):
            continue
        if kwargs.get("context_kind") in _CONTEXT_KINDS:
            return True
    return False


async def _build_context_dicts_for_response(
    *,
    instance_id: str,
    ctx: dict[str, Any],
    manager: Any,
    messages: list[Any],
) -> list[dict[str, Any]]:
    """Build the synthetic context-message dicts for the API response.

    Calls :func:`daemon.services.context_messages.assemble_context_messages`
    using the pre-resolved metadata from :func:`_resolve_instance_message_context`
    and the *latest user message* from the persisted checkpoint as the
    ``user_query``. The resulting ``HumanMessage`` instances are then
    run through :func:`daemon.utils.serialize_message` (which emits
    ``context_kind`` per Phase 4 CHANGE 1) and stamped with
    ``is_synthetic=True`` and a stable ``synthetic-context-<kind>-<idx>``
    ``message_id`` so the frontend can identify them.

    Args:
        instance_id: The instance whose context to rebuild.
        ctx: Pre-resolved metadata from ``_resolve_instance_message_context``.
        manager: The :class:`InstanceManager` facade (passed through to
            ``assemble_context_messages`` for repo / skill-search access).
        messages: The persisted checkpoint messages list. Used to find
            the latest user message text.

    Returns:
        Serialized context-message dicts in the same canonical order as
        ``assemble_context_messages`` emits them. Empty list when there
        is no user message yet (nothing to query against) or when the
        helper returned no messages (no context to show).
    """
    # Need a user query to drive the RAG + skill-search pipelines.
    # ``assemble_context_messages`` requires non-empty input; we mirror
    # the agent_node contract by using the latest persisted user message.
    user_query = ""
    for msg in reversed(messages):
        if getattr(msg, "type", None) == "human":
            content = getattr(msg, "content", "") or ""
            user_query = content if isinstance(content, str) else str(content)
            break
    if not user_query:
        # No user turn yet — nothing to contextualize against.
        return []

    instance_meta = ctx["instance_meta"]
    project_id = getattr(instance_meta, "project_id", None)
    # Normalize legacy "" parent rows to None — _resolve_tree_root_id
    # treats None as "root instance, use own id" and any other string
    # (including "") would resolve to an empty context partition. The
    # messaging path (instance_messaging.py:3683-3692) and the
    # restore path (instance_lifecycle.py:3984-3994) already
    # normalize this exact shape; mirror them on the read-rebuild.
    parent_id = getattr(instance_meta, "parent_id", None) or None
    agent_meta = ctx["agent_meta"]
    instance_repo = getattr(manager, "_instance_repository", None)

    # Lazy import — keeps the import-time graph ↔ services cycle from
    # biting during ``daemon.persistence`` import in test collection.
    from daemon.services.context_messages import assemble_context_messages

    # Hybrid Context Injection (2026-07-29): the orchestrator now
    # returns ``(persistent_msgs, ephemeral_msgs)``. The read path
    # (``GET /messages``) needs ALL context kinds surfaced as
    # synthetic messages so the frontend can render the full context
    # block — flatten the tuple and emit in canonical order
    # (project → shared_context → skills) regardless of which half
    # the runtime agent_node would consume.
    persistent_msgs, ephemeral_msgs = await assemble_context_messages(
        instance_id=instance_id,
        user_query=user_query,
        project_id=project_id,
        agent_meta=agent_meta,
        manager=manager,
        instance_repository=instance_repo,
        parent_id=parent_id,
        # Pre-computed skill result is unavailable on the read path;
        # ``assemble_context_messages`` will run the search itself.
        skill_injection_result=None,
    )
    context_msgs = list(persistent_msgs) + list(ephemeral_msgs)
    if not context_msgs:
        return []

    # Lazy import — matches the existing helper above.
    from daemon.utils import serialize_message

    out: list[dict[str, Any]] = []
    for idx, msg in enumerate(context_msgs):
        d = serialize_message(msg)
        # Phase 4: mark every context message synthetic so
        # ``child_reports.py`` (lines 523, 1007) and any other
        # ``is_synthetic`` filters continue to exclude them, and the
        # frontend can apply the synthetic styling. Stable ID encodes
        # the kind so the same kind re-rebuilt on the next request
        # keeps its identity if the frontend wants to key on it.
        context_kind = d.get("context_kind") or "context"
        d["message_id"] = f"synthetic-context-{context_kind}-{instance_id}-{idx}"
        d["instance_id"] = instance_id
        d["is_synthetic"] = True
        out.append(d)
    return out


def _locate_context_insertion_index(result: list[dict[str, Any]]) -> int:
    """Find the index to insert synthetic context messages at.

    The contract: insert AFTER the synthetic system message (if any) but
    BEFORE the most recent user message. When there is no user message
    yet, append at the end of the list (after the synthetic system
    message). The synthetic system message is at index 0 only when it
    was injected — we detect it by the ``message_id`` convention.
    """
    has_synthetic_system = bool(result) and result[0].get("message_id", "").startswith(
        "synthetic-system-"
    )
    scan_from = 1 if has_synthetic_system else 0
    for i in range(len(result) - 1, scan_from - 1, -1):
        if result[i].get("role") == "user":
            return i
    # No user message found after the synthetic system message → append.
    return len(result)


def _reconstruct_full_system_prompt(
    instance_id: str,
    manager: Any,
    ctx: dict[str, Any] | None = None,
) -> tuple[str, Any] | None:
    """Reconstruct the FULL system prompt the LLM actually saw.

    Mirrors the spawn/restore path in
    :func:`daemon.services.instance_lifecycle.spawn_instance` /
    :func:`_restore_instance`:

        base_prompt = load_and_cache_prompt(...)
        full_prompt = _apply_post_cache_appends(base_prompt, ...)

    Args:
        instance_id: The instance whose checkpoint we are reading.
        manager: The ``InstanceManager`` facade. Used to access the
            instance/project/shared-context repositories, the prompt cache,
            and (best-effort) the agent registry.
        ctx: Optional pre-resolved metadata from
            :func:`_resolve_instance_message_context` so we don't
            re-do the instance_repo lookup, the agent registry lookup,
            and the injection-mode resolution when ``get_instance_messages``
            already did them. ``None`` → resolve them locally
            (preserves the pre-Phase-4 call signature used by callers
            outside ``get_instance_messages``).

    Returns:
        The fully composed system prompt (base + post-cache appends), or
        ``None`` if any required dependency is missing. Caller treats
        ``None`` as "skip injection" — never raises.
    """
    # Phase 4: when ``ctx`` is provided by ``get_instance_messages``, reuse
    # the already-resolved metadata. Otherwise fall back to the legacy
    # local lookups so existing direct callers keep working.
    if ctx is not None:
        instance_meta = ctx["instance_meta"]
        agent_meta = ctx["agent_meta"]
        if instance_meta is None:
            return None
    else:
        instance_repo = getattr(manager, "_instance_repository", None)
        prompt_cache = getattr(manager, "prompt_cache", None)
        if instance_repo is None or prompt_cache is None:
            return None

        # Repository.get() is sync SQLAlchemy.
        instance_meta = instance_repo.get(instance_id)
        if instance_meta is None:
            return None

        agent_meta: Any = None
        try:
            from daemon.registry import get_registry
            registry = get_registry()
            version_tag = getattr(instance_meta, "agent_tag", None)
            if version_tag is not None:
                agent_meta = registry.get_version(
                    getattr(instance_meta, "agent_id", None), version_tag
                )
            if agent_meta is None:
                agent_meta = registry.get_resolved(
                    getattr(instance_meta, "agent_id", None)
                )
        except Exception:
            agent_meta = None

    agent_id = getattr(instance_meta, "agent_id", None)
    agent_dir_raw = getattr(instance_meta, "agent_dir", None)
    if not agent_id or not agent_dir_raw:
        return None

    prompt_cache = getattr(manager, "prompt_cache", None)
    if prompt_cache is None:
        return None

    agent_dir = Path(agent_dir_raw)
    mcp_tool_names = None
    inst_meta = getattr(instance_meta, "instance_metadata", None)
    if isinstance(inst_meta, dict):
        mcp_tool_names = inst_meta.get("mcp_tool_names")
    version_tag = getattr(instance_meta, "agent_tag", None)

    # Phase C — User Directive #5A. Thread the registry's
    # ``is_custom`` flag so a reconstructed-from-checkpoint
    # custom instance surfaces the R-A2 empty-state posture
    # (the ``NoPromptContentError`` typed refusal) on a
    # zero-versions DB instead of silently serving an
    # empty prompt. Conservative default: ``False`` — any
    # registry miss here propagates the existing
    # template-fallback behavior (pre-Phase-C contract).
    _is_custom_persist: bool = False
    try:
        from daemon.registry import get_registry as _gr_persist
        if agent_meta is None:
            _gr_persist_inst = _gr_persist()
            agent_meta = _gr_persist_inst.get_resolved(agent_id)
        if agent_meta is not None:
            _is_custom_persist = bool(
                getattr(agent_meta, "is_custom", False)
            )
    except Exception:
        _is_custom_persist = False

    # Lazy import here — same pattern used by the spawn/restore call sites
    # in instance_lifecycle.py so test patches at ``daemon.manager.*``
    # take effect.
    from daemon.manager import load_and_cache_prompt

    system_prompt, _ = load_and_cache_prompt(
        agent_id=agent_id,
        agent_dir=agent_dir,
        cache=prompt_cache,
        mcp_tool_names=mcp_tool_names,
        version_tag=version_tag,
        is_custom_agent=_is_custom_persist,
    )
    if not system_prompt or not system_prompt.strip():
        return None

    # Apply the post-cache append chain — same call sites as the spawn
    # path at daemon/services/instance_lifecycle.py and the restore
    # path. We mirror those signatures exactly.
    from daemon.services.instance_lifecycle import _apply_post_cache_appends

    instance_repo = getattr(manager, "_instance_repository", None)

    # Source_type is read from the persisted instance metadata so the
    # platform-context appender receives it as a direct parameter. The
    # appender is intentionally pure (no DB lookup) — see the bug fix
    # referenced in the append_platform_context docstring.
    source_type = (
        (getattr(instance_meta, "instance_metadata", None) or {}).get("source_type")
    )

    system_prompt, _user_language = _apply_post_cache_appends(
        system_prompt=system_prompt,
        instance_id=instance_id,
        instance_repository=instance_repo,
        shared_meta_kv_repo=getattr(
            manager, "shared_meta_kv_repo", None
        ),
        parent_id=getattr(instance_meta, "parent_id", None),
        agent_id=agent_id,
        project_id=getattr(instance_meta, "project_id", None),
        project_repository=getattr(manager, "_project_repository", None),
        manager=manager,
        agent_meta=agent_meta,
        disable_auto_load_tracking=True,
        source_type=source_type,
    )
    return system_prompt, getattr(instance_meta, "created_at", None)
