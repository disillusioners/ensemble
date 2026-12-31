"""Direct ``ensemble_prod`` access tools for the maintenancer agent.

The ``ens-db`` category gives the maintenancer agent privileged
read/write access to the daemon's own database via the shared
``InstanceManager.engine`` (read path) and a dedicated small pool
(repair writer). Four tools:

* ``ens_db_postgres_select`` — SELECT-only read of the daemon's DB.
  Uses ``manager.engine`` directly so it shares the existing
  ~16-repository connection pool. Per-transaction ``SET LOCAL
  statement_timeout`` is applied INSIDE the tool's own connection
  block (architect §3.1 — NOT engine-wide connect_args, which would
  cap every repository operation).
* ``ens_db_inspect`` — public-schema-only schema inspector
  (``pg_stat_user_tables.n_live_tup``, columns, indexes, FK chains,
  last-ANALYZE/autovacuum, pool status). Credentials are withheld
  (``has_password`` boolean only); pg_catalog noise, role grants,
  and other backends' SQL text are stripped.
* ``ens_db_repair_execute`` — guarded DDL/DML writer. Three gates
  (confirm nonce + audit + dry-run-first) plus same-transaction
  ``repair_log`` INSERT fail-closed (architect §3.2). DEDICATED
  2+3 pool with ``pool_pre_ping=True``, ``pool_recycle=3600``,
  ``pool_timeout=10s`` (LEADER ADJUDICATION #5 — serialized
  semantics, no queueing pileup). PG ``connect_args``:
  ``statement_timeout=60s``, ``lock_timeout=10s``,
  ``idle_in_transaction_session_timeout=60s``, plus the daemon
  engine's UTC session option (``-c timezone=UTC`` via
  ``PG_SESSION_CONNECT_ARGS`` — B2/B3 parity). Kill-switch:
  ``ENSEMBLE_REPAIR_ENABLED`` (default ON per the wave dispatch
  contract — flag-OFF returns byte-identical no-op per the
  kill-switch flag-ON/OFF contract).
* ``ens_db_pool_status`` — diagnostic. Reports pool counts via
  ``engine.pool.status()``.

Audit contract. Every repair writes a row to ``repair_log`` (see
:mod:`daemon.repositories.ens_db.models`) in the SAME
``BEGIN/COMMIT`` as the repair on the SAME connection — fail-closed
on audit-write failure (architect §3.2). The audit row carries
``created_by_instance_id`` (the agent's own instance id), the SQL
text, the SQL hash, before/after JSONB snapshots, outcome, and the
confirm nonce.

Risk standing guards:

* R13 — ``ensemble_prod`` is NEVER registered into the user-facing
  external-connection pool manager (the ``db`` category's pool
  manager). The ``db`` category resolves against user-registered
  external connections; the dedicated repair engine is a SQLAlchemy
  engine created directly from ``manager.engine.url``.
* Self-surgery (architect §7.2) — the repair tool refuses any SQL
  whose target rows reference the calling instance id, OR whose
  target table is in the audit-sensitive set (``instances``,
  ``messages``, ``message_queue``, ``tasks``) — see
  :func:`_refuse_self_surgery`.
* Migration-runner trap — the tool refuses any input that matches
  ``*.sql`` filename pattern (``runner.py:486-491`` is SQLite-only;
  PG schema uses ``create_all + _ensure_postgres_columns``).

Error surface. Tools return class-name-only error strings — no
SQL text, no internal state — so a leak in tool output cannot
echo back sensitive details to the agent.

Tool registration (architect §4.4, 10-step checklist):

1. @register_tool_category("ens-db") ABOVE @tool on every closure
2. ``CATEGORY_MODULES`` entry ``"ens-db": "daemon.tools.ens_db_tools"``
3. ``DYNAMIC_TOOL_NAMES`` += the 4 names (factory-created)
4. ``KNOWN_TOOL_NAMES`` regenerated via ``discover_source_only_tool_names()``
5. ``create_instance_tools`` list-extends with ``create_ens_db_tools(...)``
6. ``PRIVILEGED_TOOL_CATEGORIES`` += ``"ens-db"``
7. Tool bodies respect the SELECT guard and idempotent-DO$$-only rule

Decorator-only registration is silently invisible — every step
above must land together (the gotcha that bit before).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlmodel import Session

from ._schema_registry import tool
from ._tool_registry import register_tool_category
from .db_tools import _validate_select_only
from .upgrade_journal import iso_plus, mint_nonce, now_iso, parse_iso_utc
from daemon.constants import (
    VACUUM_IDLE_IN_TXN_TIMEOUT_MS,
    VACUUM_LOCK_TIMEOUT_MS,
    VACUUM_STATEMENT_TIMEOUT_MS,
)
from daemon.repositories.ens_db.models import RepairLog
from daemon.repositories.factory import PG_SESSION_CONNECT_ARGS
from sqlalchemy.pool import NullPool

if TYPE_CHECKING:
    from daemon.manager import InstanceManager

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Ensemble DB"
CATEGORY_DOC = """\
Direct read/write access to the daemon's own ``ensemble_prod`` DB for
the maintenancer agent only. Privileged category — opt-in via explicit
``tools.allow`` entry naming ``ens-db`` (R-SR16).

- `ens_db_postgres_select` — SELECT-only reader on the shared engine with
  per-tx `SET LOCAL statement_timeout` inside the tool's own connection
  block (architect §3.1).
- `ens_db_inspect` — public-schema-only schema inspector; withholds
  credentials (returns `has_password` boolean only).
- `ens_db_repair_execute` — guarded DDL/DML writer; three gates
  (confirm + audit + dry-run) + dedicated 2+3 pool; same-transaction
  `repair_log` audit fail-closed.
- `ens_db_pool_status` — pool counts via `engine.pool.status()`.
"""

# Kill-switch env (architect §3.2, §3.3; detail-plan line 417-442). The
# detail-plan parenthetical reads "(default off in dev; must be on in
# live)" — the wave dispatch contract states "default ON, flag-OFF =
# byte-identical". CODE default is ON via the ``_resolve_repair_enabled``
# resolver below; "off in dev" is then env-level provisioning, not a
# code default. A reviewer flip is one line in the env.
KILL_SWITCH_ENV = "ENSEMBLE_REPAIR_ENABLED"


def _resolve_repair_enabled() -> bool:
    """Resolve the repair kill-switch (default ON; flag-OFF = byte-identical).

    Resolution order (mirrors ``_resolve_proactive_enabled`` at
    ``daemon/config.py:2458`` — ENS env > yaml > default):

    1. ``ENSEMBLE_REPAIR_ENABLED`` env (canonical)
    2. legacy aliases ``ENSEMBLE_REPAIR_DISABLED`` / ``ENSEMBLE_REPAIR_OFF``
    3. Default ON

    Returns:
        ``True`` if the repair tool should execute real repairs;
        ``False`` if the kill-switch is OFF (tool returns a byte-identical
        no-op response — pin test at
        ``tests/unit/tools/test_ens_db_repair_killswitch_r13.py``).

    Note: invalid env values raise ``ValueError`` — fail-closed on
    misconfiguration rather than silently enabling writes.
    """
    raw = os.environ.get(KILL_SWITCH_ENV)
    if raw is None:
        # Legacy aliases — accept both spellings.
        if os.environ.get("ENSEMBLE_REPAIR_DISABLED", "").lower() in ("1", "true", "yes", "on"):
            return False
        if os.environ.get("ENSEMBLE_REPAIR_OFF", "").lower() in ("1", "true", "yes", "on"):
            return False
        return True  # default ON
    val = raw.strip().lower()
    if val in ("0", "false", "no", "off"):
        return False
    if val in ("1", "true", "yes", "on", ""):
        return True
    raise ValueError(
        f"Invalid value for {KILL_SWITCH_ENV}: {raw!r} "
        f"(expected 0/1/true/false/yes/no/on/off or empty for default ON)"
    )


# Repair confirm nonce TTL (detail-plan §3.3 — 5 minutes; no human-relay
# factor, intra-process DB mutation under Cardinal #2 confirm).
REPAIR_NONCE_TTL_S = 300

# Dedicated repair engine pool sizing (architect §3.1, LEADER ADJUDICATION #5).
REPAIR_POOL_SIZE = 2
REPAIR_POOL_MAX_OVERFLOW = 3
REPAIR_POOL_RECYCLE_S = 3600
REPAIR_POOL_TIMEOUT_S = 10

# The repair engine's pool attribution (db-pool-idle-txn, F2.5/D-49).
# Rides the CONNINFO channel (a psycopg3 connect_args kwarg merged
# into the conninfo), NOT the ``-c options`` literal — measured
# (BASELINE.md T3): the conninfo parameter BEATS ``options=-c``, and
# the shared UTC constant is interpolated LAST into the options
# string, so a name placed there would be overridden (measured:
# ``repair_engine_reports_manager_name: true``). The conninfo channel
# is override-proof, not merely last-wins-correct.
REPAIR_ENGINE_APPLICATION_NAME = "ensemble-repair"

# PG connect_args timeouts (architect §3.1).
REPAIR_STATEMENT_TIMEOUT_MS = 60_000
REPAIR_LOCK_TIMEOUT_MS = 10_000
REPAIR_IDLE_IN_TXN_TIMEOUT_MS = 60_000

# Per-tx statement_timeout for the shared-engine reader tool.
SELECT_TX_STATEMENT_TIMEOUT_MS = 30_000

# Default dry-run row-count preview cap (architect §3.3).
DRY_RUN_PREVIEW_ROWS = 100

# SELECT client-side timeout (architect §3.1 — server-side timeout is the
# real cap; this is just a belt).
SELECT_CLIENT_TIMEOUT_S = 30.0


class SelectOnlyViolation(ValueError):
    """Raised by ``_validate_select_only`` when a non-SELECT statement slips through.

    Subclass of ``ValueError`` (matches ``daemon/tools/db_tools.py:97``
    contract — that function raises ``ValueError`` on forbidden
    keywords). Pin tests use ``pytest.raises(SelectOnlyViolation)`` and
    also accept ``ValueError`` (legacy callers).
    """


# SQL filename pattern (migration-runner trap — runner.py:486-491).
_SQL_FILENAME_RE = re.compile(r"\b[a-zA-Z0-9_./-]+\.sql\b", re.IGNORECASE)
# Non-idempotent DML signals (architect §3.4, R14 idempotent-DO$$-only rule).
# Catches: random/uuid generators, ``now()`` family timestamps, sequence
# ``nextval`` calls. (Incremental UPDATEs like ``SET n = n + 1`` are
# also non-idempotent but require context-sensitive parsing — out of
# scope for the input-validation regex; the dry-run path catches them
# on the second run if needed.)
_NON_IDEMPOTENT_TOKENS: tuple[str, ...] = (
    r"\bgen_random_uuid\b",
    r"\buuid_generate_v\d\b",
    r"\brandom\(\)",
    r"\bclock_timestamp\(\)",
    r"\bstatement_timestamp\(\)",
    r"\bnow\(\)",
    r"\bcurrent_timestamp\b",
    r"\bcurrent_time\b",
    r"\bnextval\(",
)
_NON_IDEMPOTENT_RE = re.compile("|".join(_NON_IDEMPOTENT_TOKENS), re.IGNORECASE)
# Idempotent DDL/DML markers (DO$$ wrapper + DROP IF EXISTS / CREATE OR REPLACE).
# Includes ``IF NOT EXISTS`` on CREATE and ``IF EXISTS`` on DROP — both
# are themselves idempotency markers recognized by the spec's
# "idempotent DO$$-only" rule (R14). DO$$-only is the strong form;
# IF NOT EXISTS / IF EXISTS are the syntactic forms (architect §3.4).
_IDEMPOTENT_DDL_MARKERS: tuple[str, ...] = (
    r"\bCREATE\s+OR\s+REPLACE\b",
    r"\bCREATE\s+.*\bIF\s+NOT\s+EXISTS\b",
    r"\bDROP\s+IF\s+EXISTS\b",
    r"\bDO\s*\$\$",
    r"\bALTER\s+TABLE\s+\S+\s+DROP\s+CONSTRAINT\s+IF\s+EXISTS\b",
)
_IDEMPOTENT_DDL_RE = re.compile("|".join(_IDEMPOTENT_DDL_MARKERS), re.IGNORECASE)

# Audit-sensitive tables the repair tool refuses to mutate (architect §7.2 —
# self-surgery refusal + general "don't let the agent mutate its own bookkeeping").
_SELF_SURGERY_TABLES: frozenset[str] = frozenset({
    "instances",
    "message_queue",
    "messages",
    "tasks",
    "events",
    "schema_migrations",
})


def _classify_sql(sql: str) -> str:
    """Return one of ``"DDL"``, ``"DML"``, ``"SELECT"``, ``"OTHER"``.

    Lightweight first-word heuristic — used by the repair tool to
    decide which validation path to run.

    Note: ``VACUUM`` and ``ANALYZE`` are classified as
    ``"DDL"`` because PG treats them as utility commands alongside
    DDL (they share the ``ALTER`` + ``CREATE`` + ``DROP`` bucket
    above). The idempotency exemption in
    :func:`_is_idempotent` handles the narrow allow-list (plain
    VACUUM / VACUUM ANALYZE / ANALYZE — VACUUM FULL stays rejected).
    """
    cleaned = sql.strip().lstrip("(").lstrip()
    if not cleaned:
        return "OTHER"
    head = cleaned.split(None, 1)[0].upper().rstrip(";")
    if head in {"SELECT", "WITH"}:
        return "SELECT"
    if head in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
        return "DML"
    if head in {
        "CREATE", "DROP", "ALTER", "TRUNCATE", "GRANT", "REVOKE",
        "COMMENT", "ANALYZE", "VACUUM", "REINDEX",
    }:
        return "DDL"
    return "OTHER"


# VACUUM / ANALYZE exemption — see ``_statement_is_vacuum_analyze``
# below. The ``_is_idempotent`` gate calls that helper BEFORE the
# strict DDL heuristic so plain VACUUM / VACUUM (ANALYZE) / bare
# ANALYZE pass without needing ``IF NOT EXISTS`` (VACUUM does not
# accept that form anyway). ``VACUUM FULL`` is DELIBERATELY kept in
# the rejection bucket — PG takes an ACCESS EXCLUSIVE lock on the
# table and the commission forbids it cluster-wide.


def _statement_is_vacuum_analyze(sql: str) -> bool:
    """Return True iff ``sql`` (after leading whitespace + ``;``
    stripping) is an allow-listed VACUUM/ANALYZE statement.

    The grammar we accept:

    * ``ANALYZE`` (no args)
    * ``ANALYZE [VERBOSE] [<table_identifier>]``

    * ``VACUUM`` (no args)
    * ``VACUUM <table_identifier>``
    * ``VACUUM (option_list) [<table_identifier>]`` —
      where ``option_list`` must lead with ``ANALYZE`` and may
      contain only uppercase-identifier tokens
      (the FULL keyword is rejected via the scan below)

    The grammar rejects:

    * ``VACUUM FULL``, ``VACUUM FULL table``, ``VACUUM (FULL ...)``
    * ``VACUUM (option, FULL, ...)`` — any FULL keyword anywhere
      in the remainder of the statement
    * schema-qualified table names (``schema.table``) — out of
      scope today (the vacuum job only ever references unqualified
      PG catalog ``relname`` strings from ``pg_stat_user_tables``).
      A future commission that extends the job to schema-qualified
      tables would need to expand the grammar below.
    * any non-leading whitespace / comment we do not expect (the
      regex below accepts the conventional form only)
    """
    # Strip leading/trailing whitespace and a trailing ``;``; PG
    # accepts both, the SQLAlchemy ``text(...)`` wrapper often adds
    # a trailing ``;`` through Python source, and the
    # ``ens_db_repair`` tool's callers are allowed to wrap their
    # statement either way.
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        return False
    upper = cleaned.upper()

    # ── ANALYZE branch ─────────────────────────────────────────────
    # ANALYZE has no FULL form, so no FULL scan is needed here.
    # Order: optional VERBOSE first, then optional identifier.
    # The whole statement must be consumed (anchored regex).
    if re.match(
        r"ANALYZE(?:\s+VERBOSE)?(?:\s+[A-Z_][A-Z0-9_]*)?\s*$",
        upper,
    ):
        return True

    # ── VACUUM branch ──────────────────────────────────────────────
    # Must start with the head-word ``VACUUM`` followed by exactly
    # one of: nothing, ``(<option_list>)`` (optional), ``<identifier>``
    # (optional after the parens or directly), and NOTHING ELSE.
    if not upper.startswith("VACUUM"):
        return False
    # FULL-keyword scan in the entire remainder of the statement.
    # The scan is intentionally over the WHOLE statement (not just
    # the leading tokens) so a FULL inside a parens option-list is
    # also rejected.
    if re.search(r"\bFULL\b", upper):
        return False
    # Drop the leading ``VACUUM`` keyword + its trailing space(s).
    # After stripping whitespace, the remainder is either empty,
    # a parenthesised option list, an identifier, or a parens
    # followed by an identifier.
    rest = upper[len("VACUUM"):].lstrip()

    # ── Option-list branch ──────────────────────────────────────────
    # PG's grammar permits `VACUUM [ ( option [, option ...] ) ]`.
    # For the repair-lane exemption we accept the LITERAL option list
    # ``(ANALYZE)`` only — VERBOSE, FREEZE, PARALLEL N, and any other
    # option are rejected (fail-closed). An operator who needs
    # VERBOSE / FREEZE must hoist it through a maintenance window
    # outside the agent-facing repair lane; FREEZE in particular is a
    # load-bearing rewrite hint that we never want smuggled into a
    # short-window exempt path.
    #
    # Note: ``(FULL, ...)`` is rejected upstream by the FULL scan
    # above (literal FULL inside the parens is also caught — see the
    # test ``VACUUM (FULL, ANALYZE) → False``).
    m = re.match(r"\(ANALYZE\)", rest)
    if m is not None:
        after = rest[m.end():].lstrip()
        # After the parens we may have an optional table identifier.
        # No more options / no chained statements.
        if not re.match(
            r"(?:[A-Z_][A-Z0-9_]*)?\s*$", after,
        ):
            return False
        return True

    # ── Bare-table branch (no parens) ───────────────────────────────
    # ``VACUUM <table>`` or just ``VACUUM``.
    return bool(re.match(r"(?:[A-Z_][A-Z0-9_]*)?\s*$", rest))


def _is_idempotent(sql: str, sql_class: str) -> tuple[bool, str]:
    """Return (is_idempotent, reason_if_not).

    Heuristics (architect §3.4 — repository-methods-first + R14 idempotent
    DO$$-only rule):

    * DDL: must carry at least one of
      ``DO $$``, ``CREATE OR REPLACE``, ``CREATE ... IF NOT EXISTS``,
      ``DROP IF EXISTS``, or
      ``ALTER TABLE ... DROP CONSTRAINT IF EXISTS``.
    * DML: must NOT contain any of the non-idempotent token patterns
      (``random()``, ``now()``, ``gen_random_uuid()``, ``nextval()``,
      ``current_timestamp``, ``clock_timestamp()``).
    * SELECT: not validated here (the SELECT-only guard runs upstream).
    """
    if sql_class == "DDL":
        # Section 1 / vacuum-maintenance: maintenance-command
        # allow-list. VACUUM and ANALYZE are re-runnable in PG (PG
        # marks the dead-tuple reclaim as complete or no-ops on
        # already-reclaimed tuples). The allow-list MUST be checked
        # BEFORE the strict DDL heuristic so a plain "VACUUM foo"
        # passes without needing "IF NOT EXISTS" (it has no such
        # qualifier — VACUUM does not accept that form anyway).
        if _statement_is_vacuum_analyze(sql):
            return True, ""
        if _IDEMPOTENT_DDL_RE.search(sql):
            return True, ""
        return False, (
            "non-idempotent-DDL: repair DDL must include at least one of "
            "DO $$, CREATE OR REPLACE, DROP IF EXISTS, "
            "ALTER TABLE ... DROP CONSTRAINT IF EXISTS, or a maintenance "
            "command (VACUUM [table], VACUUM (ANALYZE [table]), ANALYZE "
            "[table]) — VACUUM FULL is rejected"
        )
    if sql_class == "DML":
        m = _NON_IDEMPOTENT_RE.search(sql)
        if m:
            return False, (
                f"non-idempotent-DML: repair DML contains non-idempotent "
                f"token {m.group(0)!r} — repair DML must be re-runnable to "
                f"the same final state (R14 idempotent DO$$-only rule)"
            )
        return True, ""
    return True, ""


def _refuse_self_surgery(sql: str, current_instance_id: str) -> str | None:
    """Return an error message if the SQL mutates the calling instance's own rows.

    Two heuristic checks (architect §7.2 — self-surgery refusal):

    1. The ``current_instance_id`` literal appears anywhere in the SQL.
    2. The SQL targets an audit-sensitive table (``instances``,
       ``messages``, ``message_queue``, ``tasks``, ``events``,
       ``schema_migrations``).

    The first check catches ``UPDATE instances SET ... WHERE id = '<self>'``
    attempts. The second is the standing-guard "don't let the agent
    touch its own bookkeeping at all".
    """
    if not current_instance_id:
        return None
    if current_instance_id in sql:
        return (
            "self-surgery-refused: repair SQL references the calling "
            "instance id (architect §7.2 self-surgery refusal); delegate "
            "to leader/HTTP for own-state mutations"
        )
    # Audit-sensitive table check — naive but load-bearing. The
    # regex anchors the table name as a whole word OR a word
    # followed by ``_`` (handles suffixes like ``instances_backup``).
    sql_lower = sql.lower()
    for tbl in _SELF_SURGERY_TABLES:
        # Match ``FROM tbl``, ``UPDATE tbl``, ``INTO tbl``, ``TABLE tbl``.
        # The ``(?![a-z0-9_])`` negative lookahead ensures we stop at
        # word boundaries (including the underscore, so ``instances``
        # does NOT match ``instances_backup``'s CREATE — only
        # ``instances`` itself).
        pattern = rf"\b(from|update|into|table)\s+{re.escape(tbl)}(?![a-z0-9_])"
        if re.search(pattern, sql_lower):
            return (
                f"self-surgery-refused: repair SQL targets audit-sensitive "
                f"table {tbl!r}; the maintenancer tool family must not "
                f"mutate own-bookkeeping tables (architect §7.2)"
            )
    return None


@dataclass(frozen=True)
class _RepairNonce:
    """In-memory nonce record (mirrors upgrade_journal.PendingAction)."""
    nonce: str
    target: str
    instance_id: str
    expires_at: str  # ISO-8601


class _RepairNonceStore:
    """In-memory single-use nonce store for ``ens_db_repair_execute``.

    Mirrors :class:`daemon.tools.upgrade_journal.PendingAction` minus
    the journal persistence (repairs are intra-process DB mutations
    — the ``repair_log`` table is the durable audit trail). The TTL
    is 5 minutes; after expiry the nonce is silently removed from the
    dict (fail-closed on lookup of an expired nonce).

    Threading: the underlying SQLAlchemy engine may be touched from
    worker threads (``asyncio.to_thread``); the nonce dict is
    guarded by a :class:`threading.Lock` to keep
    mint/consume/expiry-sweep race-free.
    """

    def __init__(self, ttl_seconds: int = REPAIR_NONCE_TTL_S) -> None:
        self._ttl_seconds = ttl_seconds
        self._store: dict[str, _RepairNonce] = {}
        self._lock = threading.Lock()

    def mint(self, instance_id: str, target: str) -> _RepairNonce:
        """Mint a new nonce bound to (instance_id, target)."""
        with self._lock:
            self._sweep_locked()
            nonce = mint_nonce()
            record = _RepairNonce(
                nonce=nonce,
                target=target,
                instance_id=instance_id,
                expires_at=iso_plus(now_iso(), self._ttl_seconds),
            )
            self._store[nonce] = record
            return record

    def consume(
        self,
        instance_id: str,
        nonce: str,
        target: str,
    ) -> tuple[bool, str | None]:
        """Consume a nonce. Returns (success, error_message_if_failed).

        Fail-closed semantics matching ``upgrade_tools.py:1946-1984``:

        * nonce unknown → ``nonce-mismatch``
        * nonce already consumed → ``nonce-already-used``
        * nonce bound to another instance → ``nonce-instance-mismatch``
        * nonce expired (TTL elapsed) → ``nonce-expired``
        * nonce bound to a different target → ``nonce-action-mismatch``
        """
        with self._lock:
            self._sweep_locked()
            record = self._store.get(nonce)
            if record is None:
                return False, "nonce-mismatch"
            if record.instance_id != instance_id:
                return False, "nonce-instance-mismatch"
            if record.target != target:
                return False, "nonce-action-mismatch"
            ttl = parse_iso_utc(record.expires_at)
            if ttl is None or datetime.now(tz=timezone.utc) > ttl:
                # Expired — drop and fail.
                self._store.pop(nonce, None)
                return False, "nonce-expired"
            # Single-use — pop on consume.
            self._store.pop(nonce, None)
            return True, None

    def _sweep_locked(self) -> None:
        """Drop expired entries (called under self._lock)."""
        now = datetime.now(tz=timezone.utc)
        expired: list[str] = []
        for nonce, record in self._store.items():
            ttl = parse_iso_utc(record.expires_at)
            if ttl is None or now > ttl:
                expired.append(nonce)
        for nonce in expired:
            self._store.pop(nonce, None)


def _sql_hash(sql: str) -> str:
    """Short fingerprint of the SQL (for ``repair_log.sql_hash``)."""
    return hashlib.sha256(sql.encode("utf-8")).hexdigest()[:16]


def _build_repair_engine(shared_engine: Engine) -> Engine:
    """Build the DEDICATED repair engine (architect §3.1 — Option 4′).

    Pool sizing: ``2+3`` (size + max_overflow), ``pool_pre_ping=True``,
    ``pool_recycle=3600``, ``pool_timeout=10s``. PG-only
    ``connect_args`` timeouts are applied when the underlying URL is
    a PostgreSQL dialect — SQLite ignores them silently (architect
    §7.5 — dual-engine parity). The PG options also carry the daemon
    engine's UTC session (``PG_SESSION_CONNECT_ARGS``) so the repair
    path reads/writes the same clock frame as the repositories.

    **R13 standing guard:** the returned engine is created from the
    shared ``engine.url`` and is NOT registered with the user-
    facing external-connection pool manager. The shared manager
    holds asyncpg pools against user-registered external
    connections — adding ``ensemble_prod`` there would bypass the
    ``ens-db`` exclusivity.

    Engine reuse: the engine is cached per-process per
    ``shared_engine.url`` so we do not create a fresh engine on
    every tool invocation.
    """
    cache_key = (
        shared_engine.url.render_as_string(hide_password=True),
        shared_engine.url.get_backend_name(),
    )
    cached = _REPAIR_ENGINE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    is_pg = shared_engine.url.get_backend_name().startswith("postgres")
    url = shared_engine.url.render_as_string(hide_password=False)
    kwargs: dict[str, Any] = dict(
        pool_size=REPAIR_POOL_SIZE,
        max_overflow=REPAIR_POOL_MAX_OVERFLOW,
        pool_pre_ping=True,
        pool_recycle=REPAIR_POOL_RECYCLE_S,
        pool_timeout=REPAIR_POOL_TIMEOUT_S,
        # F2.5 (db-pool-idle-txn): pin the reset invariant explicitly —
        # "an aborted connection is never handed out" (the library
        # default applies it; an implicit default is not a pinned
        # invariant). The ONLY knob addition in this lane.
        pool_reset_on_return="rollback",
    )
    if is_pg:
        # The UTC session option rides the SAME libpq ``options``
        # parameter as the timeout options, sourced from the daemon
        # engine factory's ``PG_SESSION_CONNECT_ARGS`` so the repair
        # path's SQL-side ``now()`` readers evaluate in the same frame
        # the naive-UTC digit writers stamp (B2/B3 class-closing fix,
        # daemon/repositories/factory.py). The literal below is
        # BYTE-IDENTICAL to its pre-F2 form (D-17): the shared
        # constant is interpolated LAST and nothing is appended — the
        # engine's ``application_name`` rides the conninfo parameter
        # (its own connect_args key), never this string.
        kwargs["connect_args"] = {
            "options": (
                f"-c statement_timeout={REPAIR_STATEMENT_TIMEOUT_MS} "
                f"-c lock_timeout={REPAIR_LOCK_TIMEOUT_MS} "
                f"-c idle_in_transaction_session_timeout="
                f"{REPAIR_IDLE_IN_TXN_TIMEOUT_MS} "
                f"{PG_SESSION_CONNECT_ARGS['options']}"
            ),
            # D-49: attribution via the CONNINFO channel (psycopg3
            # merges connect_args kwargs into the conninfo) — the
            # override-proof channel; a later-appended shared constant
            # cannot flip it.
            "application_name": REPAIR_ENGINE_APPLICATION_NAME,
        }
    else:
        # SQLite — mirror the shared engine's pragmas (WAL + busy_timeout)
        # so the repair engine does not starve under contention.
        kwargs["connect_args"] = {"check_same_thread": False}

    repair_engine = create_engine(url, **kwargs)
    if not is_pg:
        # Mirror the WAL/busy_timeout pragmas on SQLite (architect §7.5).
        @event.listens_for(repair_engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, connection_record):  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    _REPAIR_ENGINE_CACHE[cache_key] = repair_engine
    return repair_engine


def _build_vacuum_autocommit_engine(shared_engine: Engine) -> Engine:
    """Build a DEDICATED autocommit engine for vacuum/analyze statements.

    Mirrors the proven pattern in
    :func:`daemon.services.vacuum_maintenance._build_vacuum_engine`
    (services/vacuum_maintenance.py:515-548). Required because PG
    refuses VACUUM / ANALYZE inside an explicit transaction
    (``25001 — VACUUM cannot be executed inside a transaction
    block``); the existing pooled repair engine opens an implicit
    txn on every session (``SQLAlchemy autobegin``), which would
    deterministically trip that error and leak a misleading
    "DRY-RUN DDL FAILED … fix the SQL" into the agent lane.

    Distinct from :func:`_build_repair_engine`:

    * ``autocommit=True`` on the PG ``connect_args`` so each VACUUM
      lives in its own implicit transaction.
    * ``NullPool`` — per-invocation engine. The caller MUST
      ``dispose()`` in a ``finally``; pooling would persist a
      session's timeouts across calls and smudge the per-call
      timeout budget.
    * VACUUM_TIMEOUT constants from :mod:`daemon.constants` (10min
      statement / 45s lock / 60s idle-in-txn) — same as the
      maintenance job; the existing repair constants are 60s
      statement / 10s lock / 60s idle-in-txn, which are too tight
      for a real-table VACUUM.
    * UTC session option rides the same ``options`` string so
      SQL-side ``now()`` calls align with the daemon engine's
      UTC frame.

    Returns:
        A fresh SQLAlchemy ``Engine`` with ``autocommit=True``
        ready to connect. Caller MUST ``dispose()``.
    """
    url = shared_engine.url.render_as_string(hide_password=False)
    options_str = (
        f"-c statement_timeout={VACUUM_STATEMENT_TIMEOUT_MS} "
        f"-c lock_timeout={VACUUM_LOCK_TIMEOUT_MS} "
        f"-c idle_in_transaction_session_timeout="
        f"{VACUUM_IDLE_IN_TXN_TIMEOUT_MS} "
        f"{PG_SESSION_CONNECT_ARGS['options']}"
    )
    return create_engine(
        url,
        echo=False,
        connect_args={"options": options_str, "autocommit": True},
        poolclass=NullPool,
    )


# Process-level cache for repair engines (keyed by shared-engine URL).
_REPAIR_ENGINE_CACHE: dict[tuple[str, str], Engine] = {}


def _format_select_result(columns: list[str], rows: list[tuple[Any, ...]]) -> str:
    """Render SELECT result rows as a markdown table (caller-side safety)."""
    if not columns:
        return "(no columns)"
    header = "| " + " | ".join(columns) + " |"
    sep = "|" + "|".join(["---"] * len(columns)) + "|"
    if not rows:
        return f"{header}\n{sep}\n(empty result set)"
    lines: list[str] = [header, sep]
    for row in rows:
        cells = ["" if v is None else str(v).replace("|", "\\|").replace("\n", " ")[:500] for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _tool_error(exc: BaseException, prefix: str) -> str:
    """Build the agent-facing error string (class-name-only).

    Per spec: error surface is class-name-only — never echo the SQL
    text or internal state into the agent-visible return value. The
    full exception is logged at WARNING for operators.
    """
    logger.warning("%s: %s", prefix, exc)
    return f"ERROR: {prefix} ({type(exc).__name__})."


def create_ens_db_tools(
    manager: "InstanceManager",
    current_instance_id: str,
    agent_id: str = "",
) -> list:
    """Create the ``ens-db`` category's 4-tool surface.

    Mirrors ``create_system_log_tools`` closure-injection pattern at
    ``daemon/tools/system_log_tools.py:256``.

    Args:
        manager: The :class:`InstanceManager`. ``manager.engine`` is
            the shared SQLAlchemy engine for the read tools.
        current_instance_id: Owning instance id (audit + self-surgery
            refusal check).
        agent_id: Caller agent id (audit column on ``repair_log``).

    Returns:
        ``[ens_db_postgres_select, ens_db_inspect,
        ens_db_repair_execute, ens_db_pool_status]``.
    """
    nonce_store = _RepairNonceStore()

    # ── Tool 1 — ens_db_postgres_select ─────────────────────────────────
    @register_tool_category("ens-db")
    @tool
    async def ens_db_postgres_select(query: str, max_rows: int = 500) -> str:
        """Run a SELECT query against the daemon's own ``ensemble_prod`` DB.

        Defense-in-depth SELECT-only guard runs FIRST
        (``_validate_select_only`` from :mod:`daemon.tools.db_tools`).
        Per-transaction ``SET LOCAL statement_timeout`` is applied
        INSIDE the tool's own connection block (architect §3.1 — NOT
        engine-wide ``connect_args``). Async→sync bridge via
        ``asyncio.to_thread`` + ``asyncio.wait_for`` belt (the
        thread-bridge cancels the awaitable but does NOT abort the
        blocking psycopg call; the server-side statement_timeout is
        the real cap).

        Args:
            query: SELECT or WITH query. INSERT/UPDATE/DELETE/DDL all
                raise ``SelectOnlyViolation`` (also a ``ValueError``).
            max_rows: Row cap (default 500; soft-capped at 5000).

        Returns:
            Markdown table of columns + rows; or structured refusal
            string on guard violation / timeout / engine error.
        """
        # SELECT-only guard runs FIRST (architect §3.1, §7.2).
        try:
            _validate_select_only(query)
        except ValueError as exc:
            return _tool_error(SelectOnlyViolation(str(exc)), "ens_db_postgres_select: select-only-guard")

        if max_rows <= 0 or max_rows > 5000:
            max_rows = min(max(max_rows, 1), 5000)

        def _run_select() -> str:
            with manager.engine.begin() as conn:
                # Per-tx statement_timeout inside the tool's own tx
                # (NOT engine-wide connect_args). Only emitted on PG —
                # SQLite does NOT support ``SET LOCAL statement_timeout``
                # and would raise OperationalError (architect §7.5 dual-
                # engine parity).
                if manager.engine.url.get_backend_name().startswith("postgres"):
                    conn.execute(
                        text(f"SET LOCAL statement_timeout = {int(SELECT_TX_STATEMENT_TIMEOUT_MS)}")
                    )
                result = conn.execute(text(query))
                cols = list(result.keys())
                rows = list(result.fetchmany(max_rows))
            return _format_select_result(cols, rows)

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_run_select),
                timeout=SELECT_CLIENT_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "ens_db_postgres_select client-side timeout after %ss (server-side statement_timeout=%sms continues)",
                SELECT_CLIENT_TIMEOUT_S, SELECT_TX_STATEMENT_TIMEOUT_MS,
            )
            return (
                f"ERROR: ens_db_postgres_select (TimeoutError) — server-side "
                f"statement_timeout={SELECT_TX_STATEMENT_TIMEOUT_MS}ms is the "
                f"real cap; client cancelled after {SELECT_CLIENT_TIMEOUT_S}s."
            )
        except Exception as exc:
            return _tool_error(exc, "ens_db_postgres_select")

    # ── Tool 2 — ens_db_inspect ─────────────────────────────────────────
    @register_tool_category("ens-db")
    @tool
    async def ens_db_inspect(target: str = "tables") -> str:
        """Public-schema-only schema inspector (architect §3.5).

        Modes:

        * ``"tables"`` — list public-schema tables + approximate row
          counts via ``pg_stat_user_tables.n_live_tup``, last
          ANALYZE / autovacuum timestamps.
        * ``"columns:<table>"`` — column types, nullability, defaults.
        * ``"indexes:<table>"`` — index name + definition.
        * ``"fkeys:<table>"`` — foreign-key chains (incoming + outgoing).
        * ``"pool"`` — engine pool counts via ``engine.pool.status()``.

        Withheld (defense-in-depth):

        * Credentials (``has_password`` boolean only).
        * Role grants.
        * ``pg_catalog`` noise.
        * Other backends' SQL text.

        Returns:
            Markdown rendering, or a structured refusal on guard
            violation / engine error. SELECT-only — never mutates.
        """
        # Whitelist mode string — refuse anything else before hitting DB.
        allowed_modes_prefixes = (
            "tables",
            "columns:",
            "indexes:",
            "fkeys:",
            "pool",
        )
        if not any(target == m or target.startswith(m) for m in allowed_modes_prefixes):
            return (
                f"ERROR: ens_db_inspect — unknown target {target!r}; "
                f"allowed: tables | columns:<t> | indexes:<t> | fkeys:<t> | pool"
            )

        def _run_inspect() -> str:
            is_pg = manager.engine.url.get_backend_name().startswith("postgres")
            if target == "pool":
                # Diagnostic — works on both engines.
                st = manager.engine.pool.status()
                return f"POOL STATUS (shared engine):\n{st}"

            if not is_pg:
                # SQLite path — degrade gracefully (architect §7.5 dual-engine).
                return (
                    "ens_db_inspect: full schema introspection is PG-only; "
                    "SQLite engine detected. Use ``ens_db_postgres_select`` "
                    "for direct queries; pool mode works on both engines."
                )

            with manager.engine.begin() as conn:
                # Per-tx statement_timeout inside the tool's own tx
                # (NOT engine-wide connect_args). PG-only — SQLite
                # does NOT support ``SET LOCAL statement_timeout``
                # (architect §7.5 dual-engine parity).
                if manager.engine.url.get_backend_name().startswith("postgres"):
                    conn.execute(
                        text(f"SET LOCAL statement_timeout = {int(SELECT_TX_STATEMENT_TIMEOUT_MS)}")
                    )
                if target == "tables":
                    return _inspect_tables(conn)
                if target.startswith("columns:"):
                    tbl = target.split(":", 1)[1].strip()
                    return _inspect_columns(conn, tbl)
                if target.startswith("indexes:"):
                    tbl = target.split(":", 1)[1].strip()
                    return _inspect_indexes(conn, tbl)
                if target.startswith("fkeys:"):
                    tbl = target.split(":", 1)[1].strip()
                    return _inspect_fkeys(conn, tbl)
            return ""

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_run_inspect),
                timeout=SELECT_CLIENT_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            return (
                f"ERROR: ens_db_inspect (TimeoutError) — server-side "
                f"statement_timeout={SELECT_TX_STATEMENT_TIMEOUT_MS}ms is the "
                f"real cap; client cancelled after {SELECT_CLIENT_TIMEOUT_S}s."
            )
        except Exception as exc:
            return _tool_error(exc, "ens_db_inspect")

    # ── Tool 3 — ens_db_repair_execute (the heavy hitter) ────────────────
    @register_tool_category("ens-db")
    @tool
    async def ens_db_repair_execute(
        sql: str,
        confirm: bool = False,
        nonce: str | None = None,
        target_label: str | None = None,
        dry_run: bool = True,
    ) -> str:
        """Execute a guarded DDL/DML repair on ``ensemble_prod``.

        Three independent gates — ALL must clear before commit:

        1. **Kill-switch** ``ENSEMBLE_REPAIR_ENABLED`` (default ON via
           :func:`_resolve_repair_enabled`). Flag-OFF returns a
           byte-identical no-op (pin test at
           ``tests/unit/tools/test_ens_db_repair_killswitch_r13.py``).
        2. **Input validation** — refuse ``*.sql`` filenames
           (migration-runner trap), refuse non-idempotent DML
           (R14), refuse self-surgery (architect §7.2).
        3. **Confirm gate** — single-use nonce + 5-min TTL +
           action-bound (``kind='repair'``, ``target=<target_label>``).
           The dry-run call mints the nonce; the confirm call
           consumes it. Borrowed from
           ``upgrade_tools.py:1937-2006`` primitives WITHOUT the
           human-relay factor.

        Audit contract (architect §3.2): every dry-run AND every
        committed repair writes a row to ``repair_log`` in the SAME
        ``BEGIN/COMMIT`` as the repair on the SAME connection —
        fail-closed on audit-write failure.

        Args:
            sql: The SQL to execute. Idempotent ``DO $$`` /
                ``CREATE OR REPLACE`` / ``DROP IF EXISTS`` for DDL;
                re-runnable-to-same-state for DML.
            confirm: True to execute; False (default) to dry-run
                preview.
            nonce: Confirm nonce from a prior dry-run. Required when
                ``confirm=True``; ignored on dry-run.
            target_label: Free-form target identifier used to bind
                the nonce (``target=<table/op>``). Required on the
                dry-run that mints the nonce; must match the value
                used at mint time on the confirm call.
            dry_run: Default True. Pin tests force-confirm by setting
                ``confirm=True, dry_run=False, nonce=<prior>``.

        Returns:
            On dry-run: preview markdown (row-count projection +
            first ~100 affected-row preview; DDL preview runs inside a
            rollback-only transaction — execute, then unconditional
            ROLLBACK — never a commit). DML previews carry a
            ``PRE-IMAGE:`` line from the same capture helper the commit
            path uses (fix1 parity) — captured N rows, unavailable (+why),
            or could-not-run; never silent.
            On commit: confirmation message with ``repair_log.id``.
            On refusal: structured error string naming the rule
            violated (class-name-only surface).
        """
        # ── Gate 0: kill-switch ──────────────────────────────────────
        if not _resolve_repair_enabled():
            # Pin test: flag-OFF = byte-identical no-op.
            return (
                "ens_db_repair_execute: kill-switch OFF "
                f"(env {KILL_SWITCH_ENV}=0). No-op response per "
                "kill-switch flag-OFF byte-identical contract."
            )

        # ── Gate 1: input validation ────────────────────────────────
        if not sql or not sql.strip():
            return "ERROR: ens_db_repair_execute — sql is empty"
        if _SQL_FILENAME_RE.search(sql):
            return (
                "ERROR: ens_db_repair_execute — migration-runner-trap: "
                "*.sql filename input is refused (runner.py:486-491 is "
                "SQLite-only; PG schema uses create_all + "
                "_ensure_postgres_columns). Submit raw SQL text."
            )

        sql_class = _classify_sql(sql)
        if sql_class in ("DDL", "DML"):
            ok, reason = _is_idempotent(sql, sql_class)
            if not ok:
                return f"ERROR: ens_db_repair_execute — {reason}"

        self_surgery = _refuse_self_surgery(sql, current_instance_id)
        if self_surgery is not None:
            return f"ERROR: ens_db_repair_execute — {self_surgery}"

        target_label = (target_label or "").strip() or sql_class

        # ── Gate 2: confirm gate (nonce) ─────────────────────────────
        if confirm:
            if not nonce:
                return (
                    "ERROR: ens_db_repair_execute — user-confirmation-missing: "
                    "no nonce supplied (relay the dry-run nonce to yourself "
                    "and re-call with confirm=True, nonce=<nonce>)"
                )
            ok, err = nonce_store.consume(current_instance_id, nonce, target_label)
            if not ok:
                return (
                    f"ERROR: ens_db_repair_execute — {err}: nonce does not "
                    f"authorize target={target_label!r} from this instance; "
                    f"re-run dry_run to mint a fresh nonce"
                )

        # ── Build repair engine + run ────────────────────────────────
        repair_engine = _build_repair_engine(manager.engine)
        sql_hash = _sql_hash(sql)

        def _run_repair() -> str:
            # ── Maintenance-command branch (FIX-1) ──────────────────
            # VACUUM / ANALYZE statements are dispatched to a DEDICATED
            # autocommit engine. PG forbids them inside a transaction
            # block (25001); the standard ``Session(repair_engine)``
            # context below opens an implicit txn on the pooled repair
            # engine, which would deterministically fail. The branch
            # is fire-and-forget from the audit-row's perspective —
            # the VACUUM runs on the autocommit engine, the audit
            # row lands via ``_write_audit_outcome`` (best-effort) on
            # the regular repair engine, and the autocommit engine is
            # disposed in ``finally`` (per the proven
            # ``_build_vacuum_engine`` pattern in vacuum_maintenance).
            is_maintenance = _statement_is_vacuum_analyze(sql)
            if is_maintenance and not dry_run:
                vacuum_engine = _build_vacuum_autocommit_engine(manager.engine)
                try:
                    try:
                        with Session(vacuum_engine) as vsession:
                            vsession.execute(text(sql))
                        audit_id = _write_audit_outcome(
                            repair_engine,
                            current_instance_id, agent_id,
                            sql, sql_class, sql_hash,
                            target_label, nonce,
                            outcome="committed",
                            error_message=None,
                        )
                        return (
                            f"REPAIR COMMITTED (autocommit maintenance) — id={audit_id}\n"
                            f"target={target_label!r} sql_class={sql_class} "
                            f"sql_hash={sql_hash} nonce={'<consumed>' if nonce else 'n/a'}\n"
                            f"rows_after=0 (no row image for VACUUM / ANALYZE)"
                        )
                    except Exception as exc:
                        _write_audit_outcome(
                            repair_engine,
                            current_instance_id, agent_id,
                            sql, sql_class, sql_hash,
                            target_label, nonce,
                            outcome="error",
                            error_message=f"{type(exc).__name__}: {str(exc)[:200]}",
                        )
                        raise
                finally:
                    vacuum_engine.dispose()

            with Session(repair_engine) as session:
                try:
                    # DML pre-image: shadow plain SELECT (rows NOT locked).
                    pre_snapshot = None
                    if sql_class == "DML" and not dry_run:
                        pre_snapshot = _capture_pre_image_sqlite_safe(
                            session, sql, repair_engine
                        )

                    # DDL dry-run wrapper: execute, then unconditional
                    # ROLLBACK (autobegin — no explicit BEGIN).
                    # DML dry-run wrapper: execute + row-count
                    # projection + first ~100 rows, then the same
                    # unconditional ROLLBACK.
                    if dry_run:
                        return _dry_run_sqlite_safe(
                            session, sql, sql_class, target_label,
                            nonce_store, current_instance_id, sql_hash,
                            repair_engine, manager, agent_id,
                        )

                    # COMMITTED path. Audit row in SAME tx.
                    try:
                        # Execute the repair SQL — RETURNING * if DML.
                        result = session.execute(text(sql))
                        after_snapshot: list[dict[str, Any]] | None = None
                        if sql_class == "DML":
                            after_snapshot = _rows_to_dicts(result)
                        elif sql_class == "DDL":
                            # DDL: no row image exists.
                            after_snapshot = None

                        # Audit row — fail-closed (architect §3.2).
                        audit = RepairLog(
                            created_by_instance_id=current_instance_id,
                            created_by_agent_id=agent_id or None,
                            sql_text=sql,
                            sql_class=sql_class,
                            sql_hash=sql_hash,
                            dry_run=False,
                            before_snapshot=pre_snapshot,
                            after_snapshot=after_snapshot,
                            outcome="committed",
                            error_message=None,
                            target_table=target_label,
                            nonce=nonce,
                            ttl_expires_at=None,
                        )
                        session.add(audit)
                        session.commit()
                    except Exception as exc:
                        session.rollback()
                        # Write a rollback audit row in a fresh session.
                        _write_audit_outcome(
                            repair_engine,
                            current_instance_id, agent_id,
                            sql, sql_class, sql_hash,
                            target_label, nonce,
                            outcome="error",
                            error_message=f"{type(exc).__name__}: {str(exc)[:200]}",
                        )
                        raise
                    audit_id = audit.id
                    return (
                        f"REPAIR COMMITTED — id={audit_id}\n"
                        f"target={target_label!r} sql_class={sql_class} "
                        f"sql_hash={sql_hash} nonce={'<consumed>' if nonce else 'n/a'}\n"
                        f"rows_after={len(after_snapshot) if after_snapshot else 0}"
                    )
                except Exception as exc:
                    # Already rolled back + audit written.
                    return _tool_error(exc, "ens_db_repair_execute")

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_run_repair),
                timeout=REPAIR_STATEMENT_TIMEOUT_MS / 1000.0 + 5.0,
            )
        except asyncio.TimeoutError:
            return (
                f"ERROR: ens_db_repair_execute (TimeoutError) — repair "
                f"pool saturated or server-side timeout exceeded "
                f"({REPAIR_STATEMENT_TIMEOUT_MS}ms statement_timeout, "
                f"{REPAIR_POOL_TIMEOUT_S}s pool_timeout). Retry when the "
                f"current repair completes."
            )
        except Exception as exc:
            return _tool_error(exc, "ens_db_repair_execute")

    # ── Tool 4 — ens_db_pool_status ─────────────────────────────────────
    @register_tool_category("ens-db")
    @tool
    async def ens_db_pool_status() -> str:
        """Diagnostic — pool counts for both engines (read-only).

        Returns:
            Combined ``engine.pool.status()`` block for the shared
            read engine and the dedicated repair engine.
        """
        def _status() -> str:
            shared = manager.engine.pool.status()
            repair = _build_repair_engine(manager.engine).pool.status()
            return (
                f"SHARED ENGINE pool (read tools):\n{shared}\n\n"
                f"REPAIR ENGINE pool (ens_db_repair_execute):\n{repair}"
            )

        try:
            return await asyncio.to_thread(_status)
        except Exception as exc:
            return _tool_error(exc, "ens_db_pool_status")

    return [
        ens_db_postgres_select,
        ens_db_inspect,
        ens_db_repair_execute,
        ens_db_pool_status,
    ]


# ── Helpers used by the repair tool body ────────────────────────────────


def _inspect_tables(conn: Any) -> str:
    """List public-schema tables + approximate row counts."""
    rows = conn.execute(
        text(
            """
            SELECT
              c.relname AS table_name,
              pg_catalog.pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size,
              s.n_live_tup AS approx_rows,
              s.last_analyze,
              s.last_autovacuum
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            ORDER BY c.relname
            """
        )
    ).fetchall()
    cols = ["table", "size", "approx_rows", "last_analyze", "last_autovacuum"]
    return _format_select_result(cols, [tuple(r) for r in rows])


def _inspect_columns(conn: Any, table: str) -> str:
    """Column types for one public-schema table."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table):
        return "ERROR: ens_db_inspect — invalid table identifier"
    rows = conn.execute(
        text(
            """
            SELECT column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = :t
            ORDER BY ordinal_position
            """
        ),
        {"t": table},
    ).fetchall()
    return _format_select_result(
        ["column", "type", "nullable", "default"],
        [tuple(r) for r in rows],
    )


def _inspect_indexes(conn: Any, table: str) -> str:
    """Indexes on one public-schema table."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table):
        return "ERROR: ens_db_inspect — invalid table identifier"
    rows = conn.execute(
        text(
            """
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = 'public' AND tablename = :t
            ORDER BY indexname
            """
        ),
        {"t": table},
    ).fetchall()
    return _format_select_result(["index", "definition"], [tuple(r) for r in rows])


def _inspect_fkeys(conn: Any, table: str) -> str:
    """FK chains for one public-schema table (incoming + outgoing)."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table):
        return "ERROR: ens_db_inspect — invalid table identifier"
    out_rows = conn.execute(
        text(
            """
            SELECT
              tc.constraint_name,
              tc.table_name AS from_table,
              kcu.column_name AS from_column,
              ccu.table_name AS to_table,
              ccu.column_name AS to_column,
              'outgoing' AS direction
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = 'public' AND tc.table_name = :t
            """
        ),
        {"t": table},
    ).fetchall()
    in_rows = conn.execute(
        text(
            """
            SELECT
              tc.constraint_name,
              ccu.table_name AS from_table,
              ccu.column_name AS from_column,
              tc.table_name AS to_table,
              kcu.column_name AS to_column,
              'incoming' AS direction
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = 'public' AND ccu.table_name = :t
            """
        ),
        {"t": table},
    ).fetchall()
    cols = ["constraint", "from_table", "from_col", "to_table", "to_col", "direction"]
    return _format_select_result(cols, [tuple(r) for r in (out_rows + in_rows)])


def _rows_to_dicts(result: Any) -> list[dict[str, Any]]:
    """Convert a SQLAlchemy ``Result`` to a JSON-safe list of dicts.

    Defensive against non-row-returning statements (e.g. plain
    ``UPDATE`` without ``RETURNING``): such results are closed
    automatically by SQLAlchemy and ``result.keys()`` raises
    ``ResourceClosedError``. We return an empty list in that case
    — the audit row carries ``after_snapshot=None`` when no row
    image was captured.
    """
    try:
        keys = list(result.keys())
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    try:
        for row in result.mappings():
            out.append({k: _jsonable(row[k]) for k in keys})
    except Exception:
        return out
    return out[:DRY_RUN_PREVIEW_ROWS]


def _jsonable(v: Any) -> Any:
    """Coerce DB read values to a JSON-safe shape."""
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


_DOLLAR_TAG_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _dollar_quote_opener(s: str, i: int) -> tuple[str, int] | None:
    """Recognise a PostgreSQL dollar-quote OPENER at position ``i``.

    fix2 (v0.33.6): the pre-image builder is dollar-quote-aware. The
    opener is ``$$`` (empty tag) or ``$tag$`` where ``tag`` matches
    ``[A-Za-z_][A-Za-z0-9_]*``; the return is ``(tag, length)`` —
    ``("", 2)`` for ``$$`` — or ``None`` when ``s[i]`` does not open a
    dollar-quoted literal (a bare ``$`` such as the ``$1`` parameter
    placeholder is NOT an opener). ONE shared scanner serves BOTH the
    comment stripper (:func:`_strip_sql_comments`) and the WHERE
    boundary scan (:func:`_scan_where_tail_end`). The ``DO$$``
    occurrences elsewhere in this file are the idempotency markers of
    DO blocks — not literals — and never reach these call sites.
    """
    if s[i] != "$":
        return None
    if s[i + 1: i + 2] == "$":
        return "", 2
    m = _DOLLAR_TAG_RE.match(s, i + 1)
    if m is None or s[m.end(): m.end() + 1] != "$":
        return None
    return m.group(0), m.end() + 1 - i


# -- fix3 (v0.33.6) -- the ONE shared SQL-region scanner ----------------
#
# The WHERE-boundary scan and the comment stripper were TWO separate
# scanners that decided "where does a literal end" DIFFERENTLY: the
# stripper skipped comment text inline (so a ``'`` inside a ``--``
# comment was never a quote), while the boundary scan tracked only
# ``quote``/``dollar_tag`` (so that same ``'`` OPENED a quote state
# that never closed -- the scan then skipped the REAL ``;``, the
# captured tail spanned the statement boundary, and the rendered shadow
# SELECT carried a SECOND statement). ONE scanner now classifies the
# string into CODE / LITERAL / COMMENT regions and BOTH call sites read
# the SAME classification, so they cannot drift again.
#
# Region kinds:
#   code                 -- ordinary SQL text (a ``;`` here is a
#                           statement terminator);
#   literal              -- a ``'``/``"`` literal or a ``$tag$``/``$$``
#                           dollar-quoted literal, copied VERBATIM;
#   literal_unterminated -- a dollar literal with no closer: the tail
#                           is truncated at the literal's START;
#   comment              -- a ``--`` line comment or a ``/* ... */``
#                           block comment;
#   comment_unterminated -- a block comment with no closer: the tail
#                           is truncated at the comment's START.

_SQL_REGION_CODE = "code"
_SQL_REGION_LITERAL = "literal"
_SQL_REGION_LITERAL_UNTERMINATED = "literal_unterminated"
_SQL_REGION_COMMENT = "comment"
_SQL_REGION_COMMENT_UNTERMINATED = "comment_unterminated"


def _scan_sql_regions(sql: str, start: int = 0) -> list[tuple[str, int, int]]:
    """Classify ``sql`` into CODE / LITERAL / COMMENT regions.

    fix3 (v0.33.6): the ONE scanner behind both
    :func:`_strip_sql_comments` and :func:`_scan_where_tail_end`. The
    regions come back in positional order and never overlap:

    * ``code`` -- ordinary SQL text. A ``;`` here is a statement
      terminator.
    * ``literal`` -- a ``'``/``"`` quoted literal (a doubled quote is an
      ESCAPED quote and stays inside) or a ``$tag$``/``$$`` dollar-quoted
      literal, copied VERBATIM: a ``--``, a ``/* */`` and a quote inside
      one are literal text, never a comment and never a quote state.
    * ``literal_unterminated`` -- a dollar-quoted literal with no closer.
    * ``comment`` -- a ``--`` line comment (to the end of the line; the
      NEWLINE is NOT consumed, so a multi-line predicate survives) or a
      ``/* ... */`` block comment (multi-line included).
    * ``comment_unterminated`` -- a block comment with no closer.

    The two UNTERMINATED kinds are the truncation markers: the caller
    cuts the tail at the region START (the pre-existing behaviour of
    both scanners).

    ``start`` lets a caller scan a SUFFIX of a longer string; the
    regions are decided from the scanner state AT ``start`` (the
    callers pass a CODE position).
    """
    regions: list[tuple[str, int, int]] = []
    n = len(sql)
    i = start
    code_start = start

    def _flush_code(upto: int) -> None:
        nonlocal code_start
        if upto > code_start:
            regions.append((_SQL_REGION_CODE, code_start, upto))
        code_start = upto

    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            # A quoted literal -- ends at the matching quote; a doubled
            # quote is an ESCAPED quote and stays inside.
            _flush_code(i)
            lit_start = i
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            regions.append((_SQL_REGION_LITERAL, lit_start, i))
            code_start = i
            continue
        if ch == "$":
            # A dollar-quoted literal -- ends at the matching closer; a
            # ``--``, a ``/* */`` and quotes inside are literal text.
            opener = _dollar_quote_opener(sql, i)
            if opener is None:
                i += 1
                continue
            tag, olen = opener
            _flush_code(i)
            lit_start = i
            closer = "$" + tag + "$"
            i += olen
            closed = False
            while i < n:
                if sql[i] == "$" and sql.startswith(closer, i):
                    i += len(closer)
                    closed = True
                    break
                i += 1
            regions.append((
                _SQL_REGION_LITERAL if closed
                else _SQL_REGION_LITERAL_UNTERMINATED,
                lit_start,
                i,
            ))
            code_start = i
            continue
        if ch == "-" and sql[i + 1: i + 2] == "-":
            # A line comment -- to the end of the line; the NEWLINE is
            # kept, so a multi-line predicate survives.
            _flush_code(i)
            c_start = i
            while i < n and sql[i] != "\n":
                i += 1
            regions.append((_SQL_REGION_COMMENT, c_start, i))
            code_start = i
            continue
        if ch == "/" and sql[i + 1: i + 2] == "*":
            # A block comment -- through the terminator; an
            # UNTERMINATED block comment truncates the tail at its
            # START.
            _flush_code(i)
            c_start = i
            end = sql.find("*/", i + 2)
            if end == -1:
                regions.append((_SQL_REGION_COMMENT_UNTERMINATED, c_start, n))
                code_start = n
                i = n
                break
            i = end + 2
            regions.append((_SQL_REGION_COMMENT, c_start, i))
            code_start = i
            continue
        i += 1
    _flush_code(n)
    return regions


def _strip_sql_comments(where_tail: str) -> str:
    """Remove SQL comment text from a captured WHERE tail.

    fix1-r2: the shadow SELECT builder interpolated the captured tail
    straight into ``... WHERE {w} LIMIT n`` — ONE line. A tail
    carrying a SAME-LINE ``--`` comment (``WHERE id=2 -- trailing
    note``) therefore produced ``... WHERE id=2 -- trailing note LIMIT
    n``: the LIMIT sat INSIDE the comment, the shadow SELECT lost its
    bound, and ``_rows_to_dicts`` materialised EVERY matching row
    before slicing to 100. A ``--`` comment in the MIDDLE of the tail
    additionally truncated the predicate silently (everything after it
    on that line is not part of the predicate any more).

    This removes comment text from the tail:

    * ``--`` line comments — to the end of the line (the newline is
      kept, so a multi-line predicate survives);
    * ``/* ... */`` block comments — including multi-line ones. An
      UNTERMINATED ``/*`` truncates the tail at the comment start: the
      alternative (interpolating a dangling ``/*``) would make the
      shadow SELECT swallow its own LIMIT line and fail.

    Quote-aware: comment markers inside a quoted literal or quoted
    identifier are NOT comments (``WHERE note = 'a--b'``). fix2
    (v0.33.6): a DOLLAR-QUOTED literal is now recognised too — a
    quoted literal END TO END. On a ``$tag$``/``$$`` opener outside a
    quote (via :func:`_dollar_quote_opener`) the opener and every byte
    through the matching closer are copied VERBATIM: no ``--``, no
    ``/* ... */`` and no quote handling inside the literal (``WHERE
    note = $note$ a -- b $note$`` keeps its ``--``). An UNTERMINATED
    dollar literal behaves exactly like the unterminated ``/*``: the
    tail is truncated at the literal's START — a dangling ``$tag$`` is
    never emitted into the shadow SELECT.

    Truthful mis-detection accounting: a residual mis-detection here is
    a ``$``-sequence this scanner reads as an opener where PostgreSQL
    would not (or the reverse, at a tag outside
    ``[A-Za-z_][A-Za-z0-9_]*``) — the tail is then TRUNCATED at the
    literal's start (the shadow SELECT SUCCEEDS over a DIFFERENT, but
    still BOUNDED, row set) or a verbatim literal reaches a parser that
    rejects it (the savepoint guard turns that into an honest
    ``None``). It never produces an unbounded scan: the LIMIT is built
    on its own line (see the builder in
    :func:`_capture_pre_image_sqlite_safe`).
    fix3 (v0.33.6): the implementation is now a THIN wrapper over the
    ONE shared region scanner (:func:`_scan_sql_regions`) -- the comment
    stripper and the WHERE-boundary scan now classify the SAME string
    with the SAME rules, so they cannot drift apart again (the F1 hole
    was exactly such a drift). The OUTPUT is unchanged: this function
    returns exactly the bytes it returned before the refactor (its pins
    stay green).
    """
    out: list[str] = []
    for kind, s, e in _scan_sql_regions(where_tail):
        if kind == _SQL_REGION_CODE or kind == _SQL_REGION_LITERAL:
            out.append(where_tail[s:e])
            continue
        if kind == _SQL_REGION_COMMENT:
            # Comment text is DROPPED. The NEWLINE of a line comment is
            # CODE, so a multi-line predicate survives.
            continue
        # An UNTERMINATED dollar literal or block comment truncates the
        # tail at its START -- the pre-existing behaviour, now shared
        # with the WHERE-boundary scan.
        break
    return "".join(out)
def _strip_trailing_returning(where_tail: str) -> str:
    """Drop a TRAILING ``RETURNING`` clause from a WHERE-predicate tail.

    fix1: ``UPDATE t SET x=1 WHERE id=2 RETURNING *`` used to swallow
    ``RETURNING *`` into ``where_clause``, building the shadow SELECT
    ``SELECT * FROM t WHERE id=2 RETURNING * LIMIT n`` — PG rejects
    ``RETURNING`` inside a plain SELECT, so the capture failed on every
    RETURNING-shaped DML. A trailing ``RETURNING`` is NOT part of the
    WHERE predicate.

    Quote heuristic: a ``RETURNING`` token is only treated as the clause
    keyword when the text BEFORE it has balanced quoting (even counts of
    both ``'`` and ``"``) — a ``RETURNING`` inside a string literal or a
    quoted identifier (``WHERE note = 'returning soon'``) is left alone.

    Truthful mis-detection accounting (fix1-r2): a mis-detection here
    can only truncate the tail INSIDE a quoted literal, which leaves the
    shadow SELECT with an unterminated literal — the statement FAILS,
    and the savepoint guard turns that into an honest ``None``. Comment
    text is removed BEFORE this helper runs (see
    :func:`_strip_sql_comments`), so a comment can never hide a
    ``RETURNING`` clause from it. This helper can never produce an
    UNBOUNDED shadow scan: the LIMIT is built on its own line (see the
    builder in :func:`_capture_pre_image_sqlite_safe`).
    """
    for m in re.finditer(r"\bRETURNING\b", where_tail, re.IGNORECASE):
        head = where_tail[: m.start()]
        if head.count("'") % 2 == 0 and head.count('"') % 2 == 0:
            return head
    return where_tail


def _scan_where_tail_end(sql: str, start: int) -> int:
    """Return the end index of the WHERE tail inside ``sql``: the first
    ``;`` that is NOT inside a ``'`` / ``"`` / dollar-quoted literal AND
    NOT inside a comment, or ``len(sql)`` when the statement has no such
    terminator.

    fix2 (v0.33.6): the boundary used to come from the non-greedy
    ``(?:;|$)`` regex -- a ``;`` INSIDE a quoted literal (``WHERE note =
    $t$ a; b $t$ AND id=2``, or the same through a ``'``-quoted
    literal) terminated the statement early and the predicate was
    truncated mid-literal. The boundary is now computed by a SCAN:
    quote-aware for ``'``/``"`` (doubled-quote escape included) and
    dollar-quote-aware via :func:`_dollar_quote_opener`. The captured
    tail then runs to the real statement terminator (or to the end of
    the string).

    fix3 (v0.33.6): the scan is COMMENT-AWARE. It used to track only
    ``quote``/``dollar_tag`` -- it had NO comment state -- while the
    comment stripper skipped comment text inline, so the two scanners
    decided "where does a literal end" DIFFERENTLY. The shape

        UPDATE t SET a=1 WHERE id=2 -- don't
        ; INSERT INTO log SELECT 1

    opened a quote state at the ``'`` INSIDE the ``--`` comment that
    never closed: the scan then skipped the REAL ``;``, the captured
    tail spanned the statement boundary, and the rendered shadow SELECT
    carried a SECOND statement (which psycopg3 executes as a batch --
    it uses the simple query protocol for a statement with no bind
    parameters -- so the smuggled statement mutated inside the repair's
    transaction and the tool's own execution ran it AGAIN).

    The boundary is now computed from the SAME region classification the
    comment stripper uses (:func:`_scan_sql_regions`): a ``--`` line
    comment (to the end of the line -- the NEWLINE is not consumed, so a
    multi-line predicate survives) and a ``/* ... */`` block comment
    (multi-line included) are COMMENT TEXT, so a comment marker or a
    quote inside one is never a comment and never a quote state. An
    UNTERMINATED ``/*`` ends the tail AT THE COMMENT START -- the
    stripper's existing analogue -- and the tail stays BOUNDED.
    """
    for kind, s, e in _scan_sql_regions(sql, start):
        if kind == _SQL_REGION_CODE:
            idx = sql.find(";", s, e)
            if idx != -1:
                return idx
            continue
        if kind == _SQL_REGION_COMMENT_UNTERMINATED:
            # An UNTERMINATED block comment truncates the tail at the
            # comment START (the stripper's analogue).
            return s
        if kind == _SQL_REGION_LITERAL_UNTERMINATED:
            # An UNTERMINATED dollar literal: no ``;`` outside a
            # literal was seen, so the tail runs to the end of the
            # string; the stripper then truncates it at the literal's
            # START (the tail is cut there, so it stays BOUNDED).
            return len(sql)
    return len(sql)

def _preview_is_single_statement(preview_sql: str) -> bool:
    """True when ``preview_sql`` carries NO ``;`` outside a quoted literal.

    fix3 (v0.33.6): the belt-and-braces leg of the WHERE-boundary fix.
    The shadow SELECT is interpolated (f-string, no bind parameters) and
    executed with ``session.execute(text(...))`` -- psycopg3 uses the
    SIMPLE query protocol when there are no bind parameters, so a
    preview carrying a second statement would have that statement
    EXECUTED as part of the same batch (on PostgreSQL). The
    WHERE-boundary scan is comment-aware now, so the tail cannot smuggle
    a statement -- but the property is asserted DIRECTLY here,
    independent of how the tail was derived, and a preview that is not
    single-statement is REFUSED with the honest ``None`` (no pre-image)
    instead of being executed.
    """
    for kind, s, e in _scan_sql_regions(preview_sql):
        if kind == _SQL_REGION_CODE and ";" in preview_sql[s:e]:
            return False
    return True
def _capture_pre_image_sqlite_safe(
    session: Any, sql: str, engine: Engine
) -> list[dict[str, Any]] | None:
    """Best-effort forensic pre-image capture for DML — NOT a guarantee.

    Strategy: extract the target table + WHERE clause from the DML
    head and run a shadow ``SELECT * FROM <table> [WHERE ...]
    LIMIT n`` (plain SELECT — rows are NOT locked) on the same
    connection in the same tx to capture the rows that are about to
    be modified.

    Actual guarantees (empirically pinned by the W1 integration
    review; extended by fix1):

    * ``UPDATE <table> ...`` — table captured from the DML verb
      itself (``UPDATE <table>``), so a plain UPDATE with no FROM
      still snapshots correctly.
    * ``UPDATE ... FROM <other> ...`` (PG) — the UPDATE target is
      captured, NOT the FROM-clause/subquery table (a first-FROM
      regex gets this wrong; this parse pins the verb's own table).
    * ``DELETE FROM <table> ...`` — table captured from the verb.
    * TRAILING RETURNING (fix1) — a trailing ``RETURNING`` clause is
      NOT part of the WHERE predicate: the shadow SELECT is built
      from ``UPDATE t SET x=1 WHERE id=2 RETURNING *`` as
      ``SELECT * FROM t WHERE id=2`` with the LIMIT on its OWN line
      (see :func:`_strip_trailing_returning`; a ``RETURNING`` token
      inside a quoted literal is left alone).
    * COMMENT TAIL + LIMIT IMMUNITY (fix1-r2) — comment text is
      removed from the captured tail (:func:`_strip_sql_comments`:
      a same-line ``--`` tail, a ``/* ... */`` block, an unterminated
      ``/*``), and the LIMIT is built on its OWN line. The one-line
      builder let a same-line ``--`` tail swallow the LIMIT — the
      shadow SELECT then ran UNBOUNDED and materialised EVERY
      matching row before :func:`_rows_to_dicts` sliced it to 100. No
      tail shape can swallow the LIMIT now, and comment text can never
      smuggle SQL into the shadow SELECT.
    * DOLLAR-QUOTED LITERALS (fix2/v0.33.6) — a ``$tag$``/``$$``
      literal is a quoted literal END TO END: a ``--`` or a ``;``
      inside one no longer truncates or splits the predicate
      (:func:`_strip_sql_comments` copies the literal verbatim;
      :func:`_scan_where_tail_end` bounds the tail at the first ``;``
      OUTSIDE any literal). An UNTERMINATED dollar literal truncates
      the captured tail at the literal's start — a dangling ``$tag$``
      never reaches the shadow SELECT.
    * Statements whose leading verb the regex does not recognize
      (INSERT, DDL, MERGE, ...) — parse yields no table,
      returns ``None``: no snapshot is taken; the tx
      itself is still atomic and the audit row is written with
      ``before_snapshot=None`` (partial-application recovery relies
      on the post-image + ``sql_text``).
    * TX SAFETY (fix1) — the shadow SELECT runs inside
      ``session.begin_nested()`` (SAVEPOINT). On failure the helper
      issues ROLLBACK TO SAVEPOINT so the OUTER transaction stays
      usable: on PG a bare failed statement leaves the tx ABORTED and
      the real UPDATE would die with ``InFailedSqlTransaction``. The
      failure is surfaced in the log (no silent swallow); the helper
      stays best-effort and returns ``None``. ``before_snapshot=None``
      therefore remains an allowed audit shape on the commit path —
      the commit contract is unchanged.

    Interpolation honesty: the shadow SELECT is BUILT via f-string —
    ``SELECT * FROM {target_table} WHERE {where_clause}`` with the
    LIMIT on its OWN line — where ``target_table`` / ``where_clause``
    are regex-extracted fragments of the submitted SQL (an
    internally-derived WHERE clause, not an external parameter). The
    captured tail carries no comment text, so it cannot smuggle SQL
    into the shadow SELECT; it CAN still carry a mis-parsed predicate
    (a bounded-but-different row set) or a literal the naive parse
    cannot see. This is NOT a parameterized query. Full rework
    (parameterized capture) is scheduled for P4.
    """
    # Naive parse — sufficient for the common cases the agent is
    # expected to run (UPDATE … WHERE k=v; DELETE … WHERE k=v).
    sql_upper = sql.upper().lstrip()
    target_table: str | None = None
    where_clause: str | None = None
    m = re.search(r"\b(?:UPDATE|DELETE\s+FROM)\s+([a-zA-Z_][a-zA-Z0-9_\"]*)", sql_upper)
    if m:
        target_table = m.group(1).strip('"')
    m = re.search(r"\bWHERE\b(.*)", sql, re.IGNORECASE | re.DOTALL)
    if m:
        # Sanitise the captured tail BEFORE it is interpolated into the
        # shadow SELECT (fix1-r2; boundary scan fix2/v0.33.6):
        #   1. the tail ENDS at the first ``;`` OUTSIDE a quoted literal
        #      (``'`` / ``"`` / dollar-quoted — :func:
        #      `_scan_where_tail_end`). The pre-fix2 non-greedy
        #      ``(?:;|$)`` regex let a ``;`` INSIDE a literal terminate
        #      the statement early, truncating the predicate
        #      mid-literal;
        #   2. comment text — a same-line ``--`` tail would put the
        #      LIMIT inside the comment (unbounded shadow scan) and a
        #      mid-tail ``--`` would silently truncate the predicate
        #      (fix1-r2 — see _strip_sql_comments);
        #   3. a trailing RETURNING clause is NOT part of the predicate
        #      (fix1 — see _strip_trailing_returning).
        # A tail that is empty after the strip (degenerate ``WHERE
        # RETURNING``) falls back to the whole-table LIMIT scan rather
        # than interpolating ``WHERE``.
        tail = _strip_sql_comments(
            sql[m.start(1): _scan_where_tail_end(sql, m.start(1))]
        )
        where_clause = _strip_trailing_returning(tail).strip() or None
    if not target_table:
        return None
    # LIMIT IMMUNITY (fix1-r2): the LIMIT goes on its OWN line. A
    # one-line builder (``... WHERE {w} LIMIT n``) let a same-line
    # ``--`` comment in the captured tail swallow the LIMIT — the
    # shadow SELECT then ran UNBOUNDED and materialised every matching
    # row before _rows_to_dicts sliced to 100. With the LIMIT on its
    # own line (and no comment text left in the tail) no tail shape
    # can swallow it.
    if where_clause:
        preview_sql = (
            f"SELECT * FROM {target_table} WHERE {where_clause}\n"
            f"LIMIT {DRY_RUN_PREVIEW_ROWS}"
        )
    else:
        preview_sql = (
            f"SELECT * FROM {target_table}\n"
            f"LIMIT {DRY_RUN_PREVIEW_ROWS}"
        )
    # SINGLE-STATEMENT GATE (fix3/v0.33.6): the shadow SELECT is
    # interpolated (f-string, no bind parameters) and executed with
    # ``session.execute(text(...))`` -- psycopg3 uses the SIMPLE query
    # protocol when there are no bind parameters, so a preview carrying
    # a second statement would have that statement EXECUTED as part of
    # the same batch (on PostgreSQL). The WHERE-boundary scan is
    # comment-aware now, so the tail cannot smuggle a statement -- but
    # the property is asserted DIRECTLY here, independent of how the
    # tail was derived: a preview that is not single-statement is
    # REFUSED with the honest ``None`` (no pre-image) instead of being
    # executed. The LIMIT immunity is UNCHANGED: the LIMIT is on its
    # OWN line and the scan stays BOUNDED.
    if not _preview_is_single_statement(preview_sql):
        logger.warning(
            "ens_db_repair_execute: pre-image capture skipped -- the "
            "shadow SELECT is not single-statement (refused; no "
            "pre-image)",
        )
        return None
    # TX safety (fix1): run the shadow SELECT inside a SAVEPOINT so a
    # failed capture cannot abort the caller's transaction.
    try:
        nested = session.begin_nested()
    except Exception as exc:
        logger.warning(
            "ens_db_repair_execute: pre-image capture skipped — "
            "savepoint (begin_nested) unavailable: %s", exc,
        )
        return None
    try:
        result = session.execute(text(preview_sql))
        rows = _rows_to_dicts(result)
    except Exception as exc:
        try:
            nested.rollback()  # ROLLBACK TO SAVEPOINT — outer tx intact
        except Exception as rb_exc:
            logger.warning(
                "ens_db_repair_execute: pre-image savepoint rollback "
                "itself failed: %s", rb_exc,
            )
        logger.warning(
            "ens_db_repair_execute: pre-image shadow SELECT failed "
            "(rolled back to savepoint; outer transaction left usable): %s",
            exc,
        )
        return None
    try:
        nested.commit()  # RELEASE SAVEPOINT — shadow SELECT leaves no trace
    except Exception as exc:
        logger.warning(
            "ens_db_repair_execute: pre-image savepoint release failed "
            "(capture kept; caller's error path owns the tx from here): %s",
            exc,
        )
    return rows


def _dry_run_sqlite_safe(
    session: Any,
    sql: str,
    sql_class: str,
    target_label: str,
    nonce_store: _RepairNonceStore,
    current_instance_id: str,
    sql_hash: str,
    repair_engine: Engine,
    manager: Any,
    agent_id: str,
) -> str:
    """Dry-run wrapper — rollback-only transaction (execute, then
    unconditional ROLLBACK; DDL) or the same wrapper with row-count
    + first-100 preview (DML). Always writes a ``previewed`` audit row
    outside the rolled-back tx (so the dry-run does NOT roll back its
    own audit row). Mints a confirm nonce bound to
    ``(instance_id, target_label)``.

    DML previews additionally exercise the SAME pre-image helper the
    commit path uses (:func:`_capture_pre_image_sqlite_safe`, fix1
    parity) BEFORE the DML execute, and report its outcome in an
    agent-visible ``PRE-IMAGE:`` line — ``N row(s) captured``,
    ``unavailable`` (+ why), or ``capture could not run``. Never
    silent: ``None`` (capture failed/unparsed) is never reported as
    ``0 rows``.

    Maintenance commands (VACUUM / ANALYZE — allow-listed by
    :func:`_statement_is_vacuum_analyze`) NEVER enter the
    transactional wrapper. PG refuses them inside an explicit
    transaction (``25001 — VACUUM cannot be executed inside a
    transaction block``); running them through the standard wrapper
    deterministically raises that error and would leak a misleading
    "DRY-RUN DDL FAILED … fix the SQL" message into the agent lane.
    The wrapper short-circuits with an honest preview note that
    names the maintenance command, the target table(s), and tells
    the agent the dry-run is non-applicable (the confirm lane uses
    a dedicated autocommit engine and is the place that actually
    runs the command).

    Returns the preview markdown + the nonce for the agent to relay.
    """
    # Mint the nonce first — bound to (instance, target).
    nonce_record = nonce_store.mint(current_instance_id, target_label)

    preview_lines: list[str] = []

    # ── Maintenance-command short-circuit (FIX-1) ───────────────────
    # VACUUM / ANALYZE bypass the transactional dry-run wrapper. They
    # would fail PG 25001 if forced into the wrapper, and there is
    # no row-count projection that applies. The dry-run only needs
    # to admit the grammar check already cleared it, name the
    # target, and tell the agent to confirm via the autocommit
    # lane. The audit row lands at the bottom of this function
    # exactly as for any other dry-run (same shape, same fields).
    if _statement_is_vacuum_analyze(sql):
        cleaned = sql.strip().rstrip(";").strip()
        # Extract the target table from the cleaned form for the
        # preview note. Grammar allows ``VACUUM``, ``VACUUM t``,
        # ``VACUUM (ANALYZE)``, ``VACUUM (ANALYZE) t``, and the
        # ANALYZE mirror forms. A ``(no target)`` form is shown
        # as ``<whole DB>``.
        target_token = ""
        rest = cleaned.upper()
        for kw in ("VACUUM (ANALYZE)", "VACUUM", "ANALYZE"):
            if rest.startswith(kw + " "):
                rest = rest[len(kw):].lstrip()
                target_token = rest
                break
            if rest == kw:
                target_token = ""
                break
        preview_lines.append(
            "DRY-RUN MAINTENANCE — recognized autocommit maintenance command"
        )
        preview_lines.append(
            f"  target_table: {target_token!r}"
            + (" (whole database)" if not target_token else "")
        )
        preview_lines.append(
            "  no transactional preview applicable — autocommit "
            "maintenance command (PG forbids VACUUM inside a "
            "transaction block, 25001)"
        )
        preview_lines.append(
            "  confirm-path executes on a dedicated autocommit engine "
            "(per-invocation, NullPool, dispose() in finally)"
        )
    else:
        try:
            if sql_class == "DDL":
                # Dry-run the DDL — SQLAlchemy autobegins the
                # transaction on the execute below; the unconditional
                # ROLLBACK in the ``finally`` is what guarantees it
                # does NOT commit (no explicit BEGIN — the rollback
                # carries the no-commit property, D-01/D-02).
                try:
                    session.execute(text(sql))
                    preview_lines.append(
                        "DRY-RUN DDL EXECUTED INSIDE ROLLBACK-ONLY TRANSACTION — no commit"
                    )
                except Exception as exc:
                    preview_lines.append(
                        f"DRY-RUN DDL FAILED ({type(exc).__name__}): "
                        f"{str(exc)[:200]} — fix the SQL and re-run."
                    )
                finally:
                    # Runs on SQL-success, SQL-error AND when the
                    # rollback itself raises — the only shape that
                    # covers every exit path (D-02). No conditionals
                    # near the rollback path (C2).
                    session.rollback()
            elif sql_class == "DML":
                # DML dry-run — same rollback-only wrapper + row-count
                # projection (the projection stays INSIDE the try,
                # before the rollback).
                #
                # fix1 pre-image parity: the COMMIT path captures the
                # forensic pre-image via :func:`_capture_pre_image_sqlite_safe`
                # BEFORE the UPDATE — so this preview exercises the SAME
                # helper on the SAME statement (a shadow-SELECT defect
                # must surface at preview time, not at commit time). The
                # capture stays best-effort on BOTH paths, but the
                # preview must SAY what happened — captured N rows,
                # unavailable + why, or could-not-run. None is never
                # conflated with [] (0 rows is a captured empty match).
                try:
                    pre_rows = _capture_pre_image_sqlite_safe(
                        session, sql, repair_engine
                    )
                    if pre_rows is None:
                        preview_lines.append(
                            "PRE-IMAGE: unavailable (shadow SELECT returned "
                            "None — parse found no UPDATE/DELETE table, or the "
                            "savepoint-guarded shadow SELECT failed; details in "
                            "the daemon log)"
                        )
                    else:
                        preview_lines.append(
                            f"PRE-IMAGE: {len(pre_rows)} row(s) captured via the "
                            f"commit path's shadow SELECT (LIMIT "
                            f"{DRY_RUN_PREVIEW_ROWS})"
                        )
                except Exception as exc:
                    preview_lines.append(
                        f"PRE-IMAGE: capture could not run "
                        f"({type(exc).__name__}: {str(exc)[:160]})"
                    )
                try:
                    result = session.execute(text(sql))
                    previews = _rows_to_dicts(result)
                    preview_lines.append(
                        f"DRY-RUN DML EXECUTED INSIDE ROLLBACK-ONLY TRANSACTION — projected "
                        f"affected rows (first {DRY_RUN_PREVIEW_ROWS}):"
                    )
                    for i, row in enumerate(previews, 1):
                        preview_lines.append(f"  [{i}] {row}")
                except Exception as exc:
                    preview_lines.append(
                        f"DRY-RUN DML FAILED ({type(exc).__name__}): "
                        f"{str(exc)[:200]} — fix the SQL and re-run."
                    )
                finally:
                    # Same unconditional shape as the DDL branch —
                    # every exit path rolls back (D-02).
                    session.rollback()
            else:
                preview_lines.append(
                    f"DRY-RUN: sql_class={sql_class} — preview skipped "
                    f"(only DDL/DML produce meaningful dry-run output)"
                )
        except Exception as exc:
            preview_lines.append(
                f"DRY-RUN WRAPPER ERROR ({type(exc).__name__}): {str(exc)[:200]}"
            )

    # Repository-methods-first warning (architect §3.4).
    preview_lines.append("")
    preview_lines.append(
        "Repository-methods-first rule (architect §3.4): "
        "if a service method exists for this class (DLQ replay → "
        "DeadLetterService.replay_from_dlq; watcher re-arm → "
        "DependencyWatcherRepository.rearm_cancelled; sentinel heal "
        "→ _insert_deferred_marker; any job_state_machine transition), "
        "prefer the repository over raw SQL."
    )

    # Persist the previewed audit row in a SEPARATE session so the
    # ROLLBACK above does not eat the audit row.
    _write_audit_outcome(
        repair_engine,
        current_instance_id, agent_id,
        sql, sql_class, sql_hash,
        target_label,
        nonce=nonce_record.nonce,
        ttl_expires_at=nonce_record.expires_at,
        outcome="previewed",
        error_message=None,
    )

    nonce = nonce_record.nonce
    preview_lines.append("")
    preview_lines.append(
        f"CONFIRM NONCE: {nonce}  (TTL 5min, single-use, "
        f"action-bound target={target_label!r} instance={current_instance_id})"
    )
    preview_lines.append(
        "To commit, re-call with: confirm=True, nonce=<above>, "
        "target_label=<above>, dry_run=False"
    )
    return "\n".join(preview_lines)


def _write_audit_outcome(
    engine: Engine,
    instance_id: str,
    agent_id: str,
    sql: str,
    sql_class: str,
    sql_hash: str,
    target_label: str,
    nonce: str | None,
    ttl_expires_at: str | None = None,
    outcome: str = "previewed",
    error_message: str | None = None,
    before_snapshot: dict[str, Any] | None = None,
    after_snapshot: list[dict[str, Any]] | None = None,
) -> int | None:
    """Write a ``repair_log`` row in a fresh session (best-effort).

    Called from the rolled-back DML error path, the dry-run
    audit-write step, and the vacuum/analyze committed-path
    (which must use a different connection from the autocommit
    engine that ran the VACUUM). Failures here are logged but
    never block the caller — the inline same-tx audit-write in
    the DDL/DML committed-path is the fail-closed one (architect
    §3.2); this helper is best-effort by design.

    Returns the ``repair_log.id`` of the inserted row on success,
    or ``None`` if the write failed.
    """
    try:
        with Session(engine) as session:
            row = RepairLog(
                created_by_instance_id=instance_id,
                created_by_agent_id=agent_id or None,
                sql_text=sql,
                sql_class=sql_class,
                sql_hash=sql_hash,
                dry_run=(outcome == "previewed"),
                before_snapshot=before_snapshot,
                after_snapshot=after_snapshot,
                outcome=outcome,
                error_message=error_message,
                target_table=target_label,
                nonce=nonce,
                ttl_expires_at=ttl_expires_at,
            )
            session.add(row)
            session.commit()
            return row.id
    except Exception as exc:
        logger.warning("ens_db_repair_execute: audit write failed: %s", exc)
        return None
