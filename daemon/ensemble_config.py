"""Ensemble configuration — database selection and connection settings.

The `EnsembleConfig` model is loaded from (or auto-created at) `<data_dir>/ensemble.json`.
On first startup, the configuration is auto-detected from environment variables:
    - If POSTGRES_HOST AND POSTGRES_DB are both set → default to "postgres"
    - Otherwise → default to "sqlite"

Resolution rule (g8-precedence): an EXPLICITLY-provided config value (one that is
NOT the pydantic default AND NOT empty) is NEVER overridden by an ambient
``POSTGRES_*`` environment variable. A defaulted/empty/absent field falls back to
the ambient env var (defaulted == absent, because ensemble.json persists every
field with its default). ``ENSEMBLE_POSTGRES_ENV_OVERRIDE`` (comma-separated
field names) opts specific fields back into env ownership for credential
rotation without rewriting ensemble.json.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class PostgresConfig(BaseModel):
    """PostgreSQL connection settings."""

    host: str = "localhost"
    port: int = 5432
    db: str = "ensemble"
    user: str = "ensemble"
    password: str = ""


# Mapping of config field name -> ambient env var name.
POSTGRES_FIELD_ENV_NAMES = {
    "host": "POSTGRES_HOST",
    "port": "POSTGRES_PORT",
    "db": "POSTGRES_DB",
    "user": "POSTGRES_USER",
    "password": "POSTGRES_PASSWORD",
}

# Pydantic defaults for PostgresConfig (used to detect "absent"/defaulted).
_POSTGRES_DEFAULTS = {
    "host": "localhost",
    "port": 5432,
    "db": "ensemble",
    "user": "ensemble",
    "password": "",
}


def _is_empty_value(field: str, value) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def explicit_postgres_fields(config: "EnsembleConfig") -> set:
    """Return the set of postgres field names that are EXPLICIT in config.

    EXPLICIT := not the pydantic default AND not empty.
    """
    pg = config.postgres
    result = set()
    for fname, default in _POSTGRES_DEFAULTS.items():
        val = getattr(pg, fname)
        if _is_empty_value(fname, val):
            continue
        if val == default:
            continue
        result.add(fname)
    return result


def _override_fields() -> set:
    raw = os.environ.get("ENSEMBLE_POSTGRES_ENV_OVERRIDE", "")
    out = set()
    for part in raw.split(","):
        name = part.strip().lower()
        if name in POSTGRES_FIELD_ENV_NAMES:
            out.add(name)
    return out


@dataclass(frozen=True)
class ResolvedPostgres:
    host: str
    port: int
    db: str
    user: str
    password: str
    sources: dict = field(default_factory=dict)


def resolve_postgres_settings(config: "EnsembleConfig") -> ResolvedPostgres:
    """Resolve postgres settings with provenance-aware precedence.

    EXPLICIT config field (not default, not empty) wins unless the field is
    named in ENSEMBLE_POSTGRES_ENV_OVERRIDE, in which case the ambient env
    var owns it. Absent/defaulted/empty fields fall back to the ambient env
    var, then to the config value (the default).
    """
    pg = config.postgres
    overrides = _override_fields()
    if overrides:
        logger.info(
            "ENSEMBLE_POSTGRES_ENV_OVERRIDE active: environment owns fields %s",
            sorted(overrides),
        )

    values = {}
    sources = {}
    for fname, env_name in POSTGRES_FIELD_ENV_NAMES.items():
        config_val = getattr(pg, fname)
        default_val = _POSTGRES_DEFAULTS[fname]
        explicit = (not _is_empty_value(fname, config_val)) and (config_val != default_val)

        env_raw = os.environ.get(env_name)
        env_present = env_raw is not None and str(env_raw).strip() != ""

        if explicit and fname not in overrides:
            values[fname] = config_val
            sources[fname] = "config"
        else:
            # absent or overridden: env fills
            if env_present:
                if fname == "port":
                    try:
                        values[fname] = int(env_raw)
                    except (TypeError, ValueError):
                        values[fname] = config_val
                        sources[fname] = "config"
                        continue
                else:
                    values[fname] = env_raw
                sources[fname] = "env"
            else:
                values[fname] = config_val
                if explicit and fname in overrides:
                    # overridden but env absent -> config value used
                    sources[fname] = "config"
                else:
                    sources[fname] = "default"

    return ResolvedPostgres(
        host=values["host"],
        port=values["port"],
        db=values["db"],
        user=values["user"],
        password=values["password"],
        sources=sources,
    )


class SqliteConfig(BaseModel):
    """SQLite database file paths."""

    instances_db: str = "./data/instances.db"
    checkpoints_db: str = "./data/checkpoints.db"


class EnsembleConfig(BaseModel):
    """Ensemble configuration loaded from ensemble.json."""

    database: str = "sqlite"  # "sqlite" or "postgres"
    postgres: PostgresConfig = PostgresConfig()
    sqlite: SqliteConfig = SqliteConfig()

    @property
    def is_postgres(self) -> bool:
        return self.database == "postgres"

    @property
    def is_sqlite(self) -> bool:
        return self.database == "sqlite"

    @classmethod
    def load_or_create(cls, data_dir: Path) -> "EnsembleConfig":
        """Load ensemble.json from data_dir, or create with auto-detected defaults.

        Auto-detection rule:
            - If ensemble.json exists → load it
            - If POSTGRES_HOST AND POSTGRES_DB are both set AND ensemble.json doesn't
              exist AND no SQLite DBs (instances.db/checkpoints.db) → default to "postgres"
            - If POSTGRES_HOST AND POSTGRES_DB are both set AND ensemble.json doesn't
              exist BUT SQLite DBs exist → default to "sqlite" (migration preparation)
            - Otherwise → default to "sqlite"

        The resulting configuration is always persisted to disk via `save()` so the
        first-startup decision is recorded and can be inspected later.
        """
        config_path = data_dir / "ensemble.json"

        if config_path.exists():
            try:
                data = json.loads(config_path.read_text(encoding="utf-8"))
                config = cls(**data)
                logger.info(f"Loaded ensemble config: database={config.database}")
                return config
            except Exception as e:
                logger.warning(f"Failed to load ensemble.json: {e}. Using defaults.")
                return cls()

        # Auto-detect from environment variables
        if os.environ.get("POSTGRES_HOST") and os.environ.get("POSTGRES_DB"):
            has_sqlite_dbs = (data_dir / "instances.db").exists() or (data_dir / "checkpoints.db").exists()
            if has_sqlite_dbs:
                logger.info("PostgreSQL ENV vars detected but SQLite DBs exist, defaulting to sqlite for migration preparation")
                config = cls()
            else:
                logger.info("PostgreSQL ENV vars detected, defaulting to postgres")
                config = cls(database="postgres")
        else:
            logger.info("No PostgreSQL ENV vars detected, defaulting to sqlite")
            config = cls()

        # Save the auto-created config (atomic write)
        config.save(data_dir)
        return config

    def save(self, data_dir: Path) -> None:
        """Save config to ensemble.json with atomic write (write to temp, then os.replace)."""
        config_path = data_dir / "ensemble.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)

        temp_path = config_path.with_suffix(".json.tmp")
        try:
            temp_path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")
            os.replace(str(temp_path), str(config_path))
            logger.info(f"Saved ensemble config to {config_path}")
        except Exception as e:
            logger.error(f"Failed to save ensemble.json: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise

    def get_postgres_url(self) -> str:
        """Get PostgreSQL connection URL for async engine creation.

        Format: postgresql+asyncpg://user:password@host:port/db

        Explicitly-provided config values are never overridden by ambient
        env vars (g8-precedence). Absent/defaulted fields fall back to the
        ambient env. ``ENSEMBLE_POSTGRES_ENV_OVERRIDE`` opts fields into
        env ownership.
        """
        r = resolve_postgres_settings(self)
        return f"postgresql+asyncpg://{r.user}:{r.password}@{r.host}:{r.port}/{r.db}"

    @property
    def postgres_env_available(self) -> bool:
        """Check if PostgreSQL ENV vars are available."""
        return bool(os.environ.get("POSTGRES_HOST") and os.environ.get("POSTGRES_DB"))


def assert_db_resolution_sanctioned(data_dir) -> None:
    """DB-resolution guard: refuse an ambient-POSTGRES-driven first boot
    (tier 2) unless ``ENSEMBLE_DB_AMBIENT_ALLOW=1`` is set.

    Fail-closed on the tier-2 poison case AND on a guard-internal error
    (fix-round 2 / N5 — leader fail-polarity decision: an unverifiable DB
    sanction must not proceed; the guard logs a clear reason and exits 78).
    CLI exemption CLOSED (rogue-containment p2, component B2 §4.7): the
    old "documented exemption" at daemon/auth/cli.py resolve_engine was an
    active poisoner (its load_or_create AUTO-PERSISTS ensemble.json);
    resolve_engine now calls THIS guard BEFORE load_or_create (a refused
    CLI persists no artifact) and the prod-DSN gate
    (assert_prod_dsn_sanctioned, below) after load. Operator escape hatch
    on the live install: ENSEMBLE_SELF_ENV=live.

    Fires (sys.exit(78) + marker line) iff:
      - (data_dir / "ensemble.json") does NOT exist (tier 2 path), AND
      - POSTGRES_HOST and POSTGRES_DB are both set, AND
      - ENSEMBLE_DB_AMBIENT_ALLOW != "1".

    Tier 1 (json exists) => THIS ambient tier does not fire — but tier 1
    is NO LONGER categorically sanctioned (rogue-containment p2, B2 §4.2):
    a tier-1 boot whose RESOLVED DSN targets ensemble_prod is fenced
    post-load by assert_prod_dsn_sanctioned (below) unless the boot
    identity is live. Tier 3/4 (sqlite) => does not fire. Marker line
    names the tier + ambient var NAMES only (never values) + the fence
    var name (F7).

    EXIT-CODE NOTE (iter-1 D4): this function calls sys.exit(78). When
    invoked from daemon/__main__._boot_db_preflight (BEFORE uvicorn) the
    process exits 78 (the launcher's refuse track). When invoked from
    the api.py lifespan (a defense-in-depth backstop, unreachable when
    the preflight ran) the SystemExit propagates through uvicorn's
    lifespan handler as exit 3 (crash track). The __main__ preflight is
    the exit-78 owner on BOTH entry paths (python -m daemon and frozen
    run_app); the lifespan call is backstop only.
    """
    import sys as _sys

    try:
        dd = Path(data_dir)
        config_path = dd / "ensemble.json"
        if config_path.exists():
            return  # tier 1 — ambient tier does not fire; the prod-name fence is the post-load assert_prod_dsn_sanctioned
        host_set = bool(os.environ.get("POSTGRES_HOST"))
        db_set = bool(os.environ.get("POSTGRES_DB"))
        if not (host_set and db_set):
            return  # tier 3/4 — sqlite default, safe
        if os.environ.get("ENSEMBLE_DB_AMBIENT_ALLOW") == "1":
            return  # sanctioned
        ambient_names = []
        for name in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                     "POSTGRES_USER", "POSTGRES_PASSWORD"):
            if os.environ.get(name):
                ambient_names.append(name)
        logger.error(
            "DB RESOLUTION REFUSED (rogue-containment): tier=ambient "
            "(ensemble.json absent) with ambient POSTGRES_* present "
            "(%s) and ENSEMBLE_DB_AMBIENT_ALLOW != 1. "
            "Refusing before any TCP connection. Set "
            "ENSEMBLE_DB_AMBIENT_ALLOW=1 for a sanctioned first boot "
            "(the persisted ensemble.json makes later boots tier 1).",
            ",".join(ambient_names),
        )
        _sys.exit(78)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        # FAIL-CLOSED (fix-round 2 / N5, leader decision): if the guard
        # cannot EVALUATE the sanction, the DB resolution is unverified and
        # must not proceed. Loud, explicit, and exit 78 (the existing
        # configuration-refusal contract — the launcher does not loop).
        logger.error(
            "DB RESOLUTION UNVERIFIABLE (rogue-containment guard error): "
            "%s: %s — refusing boot (fail-closed; exit 78).",
            type(exc).__name__,
            exc,
        )
        _sys.exit(78)


# ── Prod-DSN fence — multi-view DSN resolution ───────────────────────────────
# Commission prod-fence-libpq-fix (review finding F2): the fence used to
# parse ONLY ``urlparse(direct).path``, so a DSN that carries the database
# in a QUERY PARAMETER (``…/ensemble_dev?dbname=ensemble_prod``) or in a
# key=value CONNINFO string (``host=h dbname=ensemble_prod user=u``)
# evaded it while libpq — the parser the psycopg saver pool uses, and
# that pool opens FIRST — resolved the DSN to ``ensemble_prod``.
#
# THE STANDARD (front door, verbatim): "A fence is only honest if it reads
# the same source the connection reads. The fence must REFUSE every DSN
# form that libpq resolves to the database ensemble_prod — the path form,
# the query-parameter form, the percent-encoded form (regression: keep
# closed), and any key=value conninfo form the boot path can actually
# receive. Prove it by refusal, not by string comparison."
#
# Two parsers read ONE string and DISAGREE (measured): libpq honours the
# ``dbname`` QUERY parameter over the URI path, asyncpg honours the URI
# PATH over the query parameter. The fence therefore reads EVERY view.

# Reason classes for an UNRESOLVABLE DSN. The DSN itself is NEVER named
# (it can carry a password — F7 discipline): only the class is.
_DB_RESOLUTION_REASON_BUILDER_UNAVAILABLE = "builder-unavailable"
_DB_RESOLUTION_REASON_LIBPQ_UNAVAILABLE = "libpq-unavailable"
_DB_RESOLUTION_REASON_LIBPQ_REJECTED = "libpq-rejected"
_DB_RESOLUTION_REASON_NO_DATABASE = "no-database"
_DB_RESOLUTION_REASON_ASYNCPG_UNAVAILABLE = "asyncpg-unavailable"


class DbResolutionUnresolvable(Exception):
    """The DSN the pools will read could not be resolved to a database name.

    ``reason`` is a REASON CLASS — never the DSN (F7).
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _libpq_resolved_db_name(dsn: str) -> str:
    """The database name LIBPQ resolves in ``dsn`` (the psycopg pool's view).

    Read THROUGH libpq's own parser (``psycopg.conninfo.conninfo_to_dict``)
    — NEVER re-parsed in Python. libpq resolves the URI path AND the
    ``dbname`` query parameter (the LAST one wins) AND the key=value
    conninfo form, and it PERCENT-DECODES every URI component.

    Fail-closed classes (the caller turns them into exit 78):
      * libpq is not importable → the pool cannot open at all;
      * libpq REJECTS the DSN → no connection is attempted;
      * the DSN carries NO database name → libpq then targets a
        connect-time default (``PGDATABASE`` env, else the user name) —
        the DSN does not say which database, so the fence cannot say
        either (this also closes ``service=`` indirection).
    """
    try:
        from psycopg.conninfo import conninfo_to_dict
    except Exception:  # noqa: BLE001 — a missing libpq binding is FAIL-CLOSED
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_LIBPQ_UNAVAILABLE
        )
    try:
        info = conninfo_to_dict(dsn)
    except Exception:  # noqa: BLE001 — libpq REJECTED the DSN (no connect)
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_LIBPQ_REJECTED
        )
    name = info.get("dbname")
    if name is None or not str(name).strip():
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_NO_DATABASE
        )
    return str(name).strip().lower()


# The keyword arguments the fence passes to asyncpg's DSN parser — the
# SAME set asyncpg's own connect path passes (every other argument
# None). Kept as ONE named constant so the SURFACE PIN (a unit test)
# checks the fence's own keys against the parser's signature without
# duplicating them, and without hard-coding the parser's parameter list.
_ASYNCPG_DSN_PARSER_KWARGS = (
    "dsn",
    "host",
    "port",
    "user",
    "password",
    "passfile",
    "database",
    "ssl",
    "service",
    "servicefile",
    "direct_tls",
    "server_settings",
    "target_session_attrs",
    "krbsrvname",
    "gsslib",
)


def _asyncpg_resolved_db_name(dsn: str):
    """The database name ASYNCPG resolves in ``dsn`` — or ``None`` when
    asyncpg REJECTS the DSN.

    ``None`` is a REAL OUTCOME, not a fence failure: asyncpg's pool simply
    cannot open that DSN (the psycopg pool is the one that opens FIRST).

    Read THROUGH asyncpg's own DSN parser
    (``asyncpg.connect_utils._parse_connect_dsn_and_args``) called with
    the SAME keyword arguments asyncpg's own connect path passes (every
    other argument None — the set is ``_ASYNCPG_DSN_PARSER_KWARGS``, the
    ONE named source of truth the SURFACE PIN checks against the parser's
    signature), so the fence sees what the asyncpg pool sees.
    asyncpg honours the URI PATH over a ``dbname`` query parameter — the
    mirror image of libpq.

    Fail-closed class: the parser cannot be imported or called (API
    drift) — the fence must not silently lose a view.
    """
    try:
        from asyncpg.connect_utils import _parse_connect_dsn_and_args
        from asyncpg.exceptions import ClientConfigurationError
    except Exception:  # noqa: BLE001 — API drift / missing binding ⇒ FAIL CLOSED
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_ASYNCPG_UNAVAILABLE
        )
    if not callable(_parse_connect_dsn_and_args):
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_ASYNCPG_UNAVAILABLE
        )
    kwargs = dict.fromkeys(_ASYNCPG_DSN_PARSER_KWARGS)
    kwargs["dsn"] = dsn
    try:
        import inspect

        accepted = inspect.signature(
            _parse_connect_dsn_and_args
        ).parameters
    except (TypeError, ValueError):
        accepted = None
    if accepted is not None and any(k not in accepted for k in kwargs):
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_ASYNCPG_UNAVAILABLE
        )
    try:
        _addrs, conn_params = _parse_connect_dsn_and_args(**kwargs)
    except (ClientConfigurationError, ValueError):
        return None  # asyncpg REJECTS the DSN — its pool cannot open
    except Exception:  # noqa: BLE001 — API drift ⇒ FAIL CLOSED
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_ASYNCPG_UNAVAILABLE
        )
    name = getattr(conn_params, "database", None)
    if name is None or not str(name).strip():
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_NO_DATABASE
        )
    return str(name).strip().lower()


def _pg_connection_string_module():
    """The module that OWNS the pools' DSN builder
    (``daemon.persistence._build_pg_connection_string``).

    IMPORT-ORDER HAZARD (measured at the base): ``daemon.persistence``
    imports ``daemon.checkpoint_adapter`` → ``daemon.services`` →
    ``daemon.services.instance_messaging`` → ``daemon.persistence`` — a
    cycle that makes ``daemon.persistence`` UNIMPORTABLE as the FIRST
    daemon module of a process. The daemon's own boot never trips it
    (``daemon.api`` imports ``daemon.services`` first, and the module is
    already in ``sys.modules`` by the time the fence runs on that path).
    The fence imports the services package FIRST so it never trips it
    either — the same order the daemon uses.

    The fence must never DUPLICATE the builder's gate (the full-DSN
    variable is honored only when no postgres field is explicit): the
    builder IS the gate, so the fence CALLS the builder.
    """
    import importlib
    import sys

    module = sys.modules.get("daemon.persistence")
    if module is None or not hasattr(module, "_build_pg_connection_string"):
        try:
            importlib.import_module("daemon.services")
        except Exception:  # noqa: BLE001 — the direct import below decides
            pass
        try:
            module = importlib.import_module("daemon.persistence")
        except Exception:  # noqa: BLE001 — the builder is unreachable ⇒ FAIL CLOSED
            raise DbResolutionUnresolvable(
                _DB_RESOLUTION_REASON_BUILDER_UNAVAILABLE
            )
    if not hasattr(module, "_build_pg_connection_string"):
        raise DbResolutionUnresolvable(
            _DB_RESOLUTION_REASON_BUILDER_UNAVAILABLE
        )
    return module


def resolved_postgres_db_names(config) -> tuple[str, ...]:
    """EVERY database name a connection parser in the boot path resolves.

    THE FENCE READS THE STRING THE POOLS READ: the DSN is
    ``daemon.persistence._build_pg_connection_string(config)`` — the very
    string the psycopg saver pool (libpq, opens FIRST and runs
    ``saver.setup()``) and the asyncpg adapter pool open. The builder's
    own gate (the ambient full-DSN variable is honored only when NO
    postgres field is explicit) is NOT duplicated here — duplicating it
    is the defect class in miniature.

    TWO PARSERS READ ONE STRING AND DISAGREE (measured), so BOTH views
    are returned, each read THROUGH its own parser (never re-parsed in
    Python):

      * the LIBPQ view — the psycopg saver pool's database;
      * the ASYNCPG view — the adapter pool's database.

    The fence refuses when ANY view is ``ensemble_prod``: libpq resolves
    the ``dbname`` QUERY PARAMETER over the URI path (so
    ``…/ensemble_dev?dbname=ensemble_prod`` IS a prod DSN for libpq),
    while asyncpg resolves the URI PATH over the query parameter (so
    ``…/ensemble_prod?dbname=ensemble_dev`` IS a prod DSN for asyncpg).
    A libpq-ONLY view would let the second form through.

    Raises ``DbResolutionUnresolvable`` (the caller fails closed) when a
    view cannot be read: libpq rejects the DSN, the DSN carries no
    database name, or the asyncpg parser cannot be imported or called.
    """
    module = _pg_connection_string_module()
    dsn = module._build_pg_connection_string(config)
    names = [_libpq_resolved_db_name(dsn)]
    asyncpg_name = _asyncpg_resolved_db_name(dsn)
    if asyncpg_name is not None and asyncpg_name not in names:
        names.append(asyncpg_name)
    return tuple(names)


def resolved_postgres_db_name(config) -> str:
    """The POST-resolution PostgreSQL DB NAME, normalized (single-name view).

    LEGACY accessor, kept working for its existing callers. It returns the
    FIRST view of ``resolved_postgres_db_names`` — the LIBPQ view, i.e.
    the database the psycopg saver pool (the pool that opens FIRST)
    targets. The PROD-DSN FENCE does NOT read this function: it reads the
    FULL view set (``resolved_postgres_db_names``), because the two
    parsers can disagree.

    RE-DERIVATION (2026-12-12, commission prod-fence-libpq-fix — review
    finding F2, revision bounce): this accessor used to SILENTLY FALL
    BACK to the resolver's db name when the DSN could not be resolved
    ("the pre-fix behaviour"). That fallback is REMOVED: a DSN the fence
    cannot resolve must never fall through to an ALLOW silently, and a
    silently-falling-back function under THIS name is a trap for the next
    caller (this name was the fence's own view for two releases). The
    accessor now PROPAGATES ``DbResolutionUnresolvable`` exactly like
    ``resolved_postgres_db_names`` — the caller decides what an
    unresolvable DSN means (the fence fails closed; a test asserts the
    refusal).
    """
    return resolved_postgres_db_names(config)[0]


def assert_prod_dsn_sanctioned(ensemble_config) -> None:
    """Tier-1 prod-DSN fence (rogue-containment p2, component B2 — the
    occ#9 closer): refuse a boot whose RESOLVED DSN targets
    ``ensemble_prod`` — the live production database — unless the boot's
    identity is the sanctioned live environment. Pre-TCP: call it BEFORE
    any engine construction / socket activity. ``daemon/__main__.
    _boot_db_preflight`` is the exit-78 owner on BOTH entry paths
    (python -m daemon and frozen ``run_app``); the ``daemon/api.py``
    lifespan call is a defense-in-depth backstop whose SystemExit(78)
    maps to exit 3 (crash track) through uvicorn's LifespanOn;
    ``daemon/auth/cli.resolve_engine`` exits 78 straight out of its
    argparse ``main``.

    Predicate (exact, normalized): ANY view in
    ``resolved_postgres_db_names(config)`` equals ``ensemble_prod``.

    The views are read THROUGH the connection parsers, from THE STRING
    THE POOLS READ (``persistence._build_pg_connection_string(config)``):
    the LIBPQ view (the psycopg saver pool — it opens FIRST and runs
    ``saver.setup()``) and the ASYNCPG view (the adapter pool). Two
    parsers read one string and DISAGREE, so both are read:

      * libpq resolves a ``dbname`` QUERY PARAMETER over the URI path
        (``…/ensemble_dev?dbname=ensemble_prod`` ⇒ ``ensemble_prod``) and
        resolves the key=value CONNINFO form
        (``host=h dbname=ensemble_prod user=u`` ⇒ ``ensemble_prod``);
      * asyncpg resolves the URI PATH over the query parameter
        (``…/ensemble_prod?dbname=ensemble_dev`` ⇒ ``ensemble_prod``).

    A DSN the fence cannot resolve NEVER falls through to an ALLOW: the
    fence fails CLOSED (exit 78) naming the REASON CLASS — libpq rejected
    the DSN, the DSN carries no database name (libpq then targets a
    connect-time default: the ``PGDATABASE`` env var, else the user
    name), or the asyncpg parser cannot be imported or called (API drift).
    The DSN itself is never logged (it can carry a password — F7).

    The resolver (``resolve_postgres_settings``) applies the g8-precedence
    rule: an EXPLICIT config value (not the pydantic default AND not
    empty) is never overridden by the ambient env, while a
    defaulted/empty/absent field falls back to the ambient
    ``POSTGRES_DB``. Consequently an ambient ``POSTGRES_DB`` override
    of a tier-1 file boot is INSIDE the predicate's view ONLY when the
    file's db is defaulted/absent (the live shape: file ``ensemble`` +
    ambient ``ensemble_prod`` ⇒ resolved ``ensemble_prod`` ⇒ fenced).
    When the file's db IS explicit, the ambient override is OUTSIDE
    the view BY DESIGN — the explicit config is what the connection
    targets, so the fence sees (and refuses) that same explicit name.
    ``ENSEMBLE_POSTGRES_ENV_OVERRIDE`` is the sanctioned opt-in for
    giving the environment ownership of an explicit field (rotation
    without rewriting ensemble.json); the fence reads the resolved
    name, so an override still lands inside its view.
    ``ensemble_prod`` is the ONLY refused name: ``ensemble_dev`` is the
    sanctioned dev DB and ``ensemble_prod_test``/scratch names are
    harness territory (B2 §4.4 — exact-match design, never a prefix or
    the harness ``FORBIDDEN_DB_NAMES`` set).

    Identity carve-out via ``_self_env_marker()`` — imported from
    ``daemon.tools.upgrade_tools`` FUNCTION-LOCALLY (call-time lookup;
    keeps the very-early preflight import cycle-free; precedent
    ``daemon/services/port_ownership.resolve_self_install_dir``):

      - ``"live"``  → SANCTIONED — proceed, one INFO line naming the
        resolution source (explicit / derived).
      - ``"dev"`` / ``"demo"`` / ``"sandbox"`` → REFUSE — exit 78 +
        marker. Positive proof of a NON-live boot targeting prod: the
        wi-2454ede3 rogue derived ``sandbox`` (frozen staged binary +
        ``releases/`` + non-canonical dir) — refused by construction.
      - ``None``    → DEGRADE — loud WARNING carrying the
        ``_self_env_source`` vocabulary (``explicit`` / ``opted-out`` /
        ``auto`` / ``auto-unresolved`` / ``ignored-garbage``), then
        proceed. RATIFIED V2 (leader, 2026-11-14): the live boot
        carries NO explicit ``ENSEMBLE_SELF_ENV`` and its fence-pass
        depends ENTIRELY on auto-derive, so refuse-on-None would
        convert any derive-regression into a live-down at promote
        (BF-2). The deliberate identity-blurring rogue in the
        None+prod class is narrowed by the tier-2 pre-guard (above)
        + component A.
      - resolver RAISES → FAIL-CLOSED — exit 78 + ``UNVERIFIABLE``
        marker (an evaluation failure is NOT a resolution of None;
        same polarity as the shipped tier-2 guard).

    ``ENSEMBLE_DB_AMBIENT_ALLOW`` is NEVER consulted here (independent
    gating, B2 §4.6): the var grants tier-2 (ambient-first-boot)
    sanction only and is permanently removed from the prod-name
    decision path — a rogue inheriting ``ALLOW=1`` (it is NOT in
    ``SPAWN_BOUNDARY_STRIP_ENV``) that resolves a prod DSN passes the
    tier-2 guard and is refused by THIS gate.

    Residuals (declared, not closed): a same-host rogue whose ambient
    prod env + ``~/agents-ensemble/.env`` cross-check derives ``live``
    passes the carve-out — identity is HOST-scoped, not process-scoped;
    the containment boundary remains uid + DB credential (the
    port-ownership H1-analog, B2 §10-R1). A same-host None-shaped
    rogue with a copied prod json passes the degrade (B2 §10-R2).
    Ambient ``POSTGRES_HOST`` re-pointing at an impostor host with a
    non-prod DB name is a different threat class, out of scope (B2
    §10-R7). Out-of-hook residual: ``daemon/services/migration_worker``
    builds a fresh post-boot config — boot already fenced; that is
    post-boot migration work, not a boot-time resolution path.

    Marker / F7 discipline: ambient var VALUES are never logged; the DB
    name and the derived self-env label ARE named because they ARE the
    refusal reason (neither is a credential). The UNRESOLVABLE marker
    names the REASON CLASS only — never any part of the DSN (it can carry
    a password). This refusal fires BEFORE
    ``install_root_logging()`` ⇒ the marker lands via root-logger
    lastResort → stderr → journald (the stage-verification S-legs
    assert on stderr/journal text for the B2 family).

    Operator escape hatch (degraded identity on the live install):
    stage ``ENSEMBLE_SELF_ENV=live`` explicitly — the explicit marker
    wins.
    """
    import sys as _sys

    try:
        if not ensemble_config.is_postgres:
            return  # sqlite backend — nothing to fence
        try:
            db_names = resolved_postgres_db_names(ensemble_config)
        except DbResolutionUnresolvable as exc:
            # FAIL CLOSED: the DSN the pools will read could not be
            # resolved to a database name, so the fence cannot say which
            # database the boot would target. The marker names the REASON
            # CLASS only — never the DSN (it can carry a password, F7).
            logger.error(
                "DB RESOLUTION REFUSED (rogue-containment): "
                "tier=resolved-dsn-unresolvable reason=%s — refusing boot "
                "(fail-closed; exit 78).",
                exc.reason,
            )
            _sys.exit(78)
        if "ensemble_prod" in db_names:
            from daemon.tools.upgrade_tools import (
                _self_env_marker,
                _self_env_source,
            )

            marker = _self_env_marker()
            try:
                source = _self_env_source()
            except Exception:  # noqa: BLE001 - label read is NON-decisive (B2 §4.3): never fail-close a decided verdict on it
                source = None
            resolution = "explicit" if source == "explicit" else ("unknown" if source is None else "derived")
            if marker == "live":
                logger.info(
                    "DB RESOLUTION SANCTIONED (rogue-containment): resolved "
                    "DSN targets ensemble_prod and boot identity is live "
                    "(resolution=%s) — proceeding.",
                    resolution,
                )
                return
            if marker in ("dev", "demo", "sandbox"):
                logger.error(
                    "DB RESOLUTION REFUSED (rogue-containment): "
                    "tier=resolved-dsn-targets-prod db=ensemble_prod "
                    "self_env=%s resolution=%s — refusing boot; set "
                    "ENSEMBLE_SELF_ENV=live only on the live install.",
                    marker,
                    resolution,
                )
                _sys.exit(78)
            # marker is None — unresolved identity (incl. explicit
            # opt-out): DEGRADE, loud, then proceed (ratified V2).
            logger.warning(
                "DB RESOLUTION DEGRADED (rogue-containment): resolved DSN "
                "targets ensemble_prod but boot identity is UNRESOLVED "
                "(self_env_source=%s) — proceeding WITHOUT positive live "
                "proof; set ENSEMBLE_SELF_ENV=live only on the live "
                "install.",
                source,
            )
            return
        # NO view is the prod name — nothing to fence
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        # FAIL-CLOSED (mirror of the tier-2 guard): if the guard cannot
        # EVALUATE the sanction, the DB resolution is unverified and must
        # not proceed. Loud, explicit, and exit 78 (the existing
        # configuration-refusal contract — the launcher does not loop).
        logger.error(
            "DB RESOLUTION UNVERIFIABLE (rogue-containment prod-dsn guard "
            "error): %s: %s — refusing boot (fail-closed; exit 78).",
            type(exc).__name__,
            exc,
        )
        _sys.exit(78)
