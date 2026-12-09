#!/usr/bin/env python3
"""One-time / config-check task ledger — the OPERATOR CLI.

WHY THIS MODULE EXISTS
----------------------
The one-time / config-check task ledger has three halves: the CATALOG
(what the tasks ARE — a versioned data file), the LEDGER (what HAS RUN —
a database table), and the ENGINE (the selection + verification logic).
Those three land in their own modules.  This module is the DELIVERY half:
the operator-facing command line that loads the catalog, opens the ledger
behind a FAIL-CLOSED database fence, and drives the engine.

It exists so that "run the maintenance one-time tasks" is a COMMAND with a
plan mode, not a shell incantation: an operator can always see WHAT would
be selected and WHY before anything is executed.

THE FOUR INVARIANTS THIS CLI ENFORCES
--------------------------------------
1. PLAN MODE FIRST.  ``plan`` mutates NOTHING — no ledger write, no file
   write, no apply, and NOT EVEN A ``CREATE TABLE``: a read-only command
   NEVER issues DDL, so a database whose ledger table is absent is read as
   an EMPTY ledger (the null ledger) and is left exactly as it was.
   ``run`` REFUSES without ``--confirm`` (and it refuses BEFORE the
   database is even resolved, so a refused run cannot touch a database at
   all).
2. THE DATABASE FENCE IS FAIL-CLOSED.  The target is resolved from an
   explicit ``--db-url`` or the ambient ``DATABASE_URL`` / ``POSTGRES_*``
   env, and the resolved DATABASE NAME must be named in ``--allow-db``.
   With no ``--allow-db`` the CLI refuses (exit 2) — it never defaults to
   a production database.  (Discipline copied from
   ``scripts/maintenance/disk_inflight_detector.py``.)
3. NO SECRET EVER CROSSES THIS BOUNDARY.  The CLI prints task ids,
   verdicts and reasons; it never prints a DSN, a password or a secret
   value.  The resolved DATABASE NAME is printed (a name is not a
   credential — the detector prints the same thing when it refuses).
4. THE CATALOG IS NOT THE LEDGER.  This CLI never infers a task's
   done-ness from the catalog file; the ledger is the only source of
   "has this run".

THE SIBLING MODULE CONTRACT
----------------------------
This CLI codes against three modules that land in their own branches:

* ``daemon.services.maintenance_task_catalog`` — ``load_catalog(path)``
  returns a ``Catalog`` (``.version``, ``.path``, ``.tasks``, ``.sha256``)
  and raises ``CatalogError`` on ANY problem (missing file, bad YAML,
  schema violation, secret-lint hit).
* ``daemon.services.maintenance_task_engine`` — ``plan(tasks, repo,
  now_iso=...)``, ``run(tasks, repo, now_iso=..., dry_run=...)`` and
  ``seed(tasks, repo, now_iso=...)``.
* ``daemon.repositories.maintenance_task_ledger`` (the model) plus
  ``daemon.repositories.factory.create_maintenance_task_ledger_repository``
  (the factory).

The three are imported LAZILY (inside the command handlers) so that
``--help``, the ``catalog`` read and the ``run``-without-``--confirm``
refusal all work on a tree where the siblings have not merged yet — and
so that a plain catalog read never drags the database stack in.

WHERE THE BRIEF DID NOT PIN A SIGNATURE
-----------------------------------------
``plan`` / ``run`` / ``seed`` are called EXACTLY as pinned above: a drift
in a sibling's parameter name fails loudly instead of being papered over.
Two entry points are NOT pinned by the commission briefs — the engine's
``prune`` and its single-task check — so those two are called through
``_invoke``: the CLI passes only what the callee declares, and REFUSES
when the callee needs an argument the CLI cannot supply (an engine that
does not accept ``keep_windows`` is an error, never a silently ignored
operator flag).

EXIT CODES
----------
    0  success
    2  refusal / failure — the reason is printed on stderr (and on
       stdout as ``{"error": ...}`` when ``--json`` was requested).
       Never a bare traceback.
"""

from __future__ import annotations

import argparse
import dataclasses
import inspect
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

__all__ = [
    "CatalogLoadError",
    "DbResolutionError",
    "DbTarget",
    "FenceRefused",
    "LedgerDependencyError",
    "OneTimeTasksError",
    "build_parser",
    "check_fence",
    "main",
    "resolve_db_target",
]

EXIT_OK = 0
EXIT_REFUSED = 2

#: The retention bound of the ledger: the newest N monthly windows are
#: kept.  Run-once rows are NEVER pruned (the engine owns that rule).
DEFAULT_KEEP_WINDOWS = 12

#: The ledger table's name — the ONE table this CLI reads.  A read-only
#: command must never create it.
LEDGER_TABLE_NAME = "maintenance_task_ledger"

#: The pinned Decision field names (the engine's dataclass).
_DECISION_FIELDS = (
    "task_id",
    "task_type",
    "selected",
    "reason",
    "detail",
    "window_key",
    "attempts",
    "last_success_at",
    "next_action",
)

#: The engine's published names for a single task's checks, in the order
#: the CLI looks for them.  The commission briefs did not pin this one.
_SINGLE_CHECK_NAMES = ("check_task", "check", "verify_task", "run_checks")

#: Candidate model names in ``daemon.repositories.maintenance_task_ledger``
#: — used only to create the table when the repository factory does not
#: do it itself.
_LEDGER_MODEL_CANDIDATES = (
    "MaintenanceTaskLedger",
    "MaintenanceOneTimeRun",
    "MaintenanceTaskRun",
    "MaintenanceOneTimeTaskRun",
    "MaintenanceTaskLedgerRow",
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:  # runnable from any cwd, no install needed
    sys.path.insert(0, str(_REPO_ROOT))


# ─── errors ─────────────────────────────────────────────────────────────────


class OneTimeTasksError(RuntimeError):
    """Base class for every refusal this CLI raises."""


class DbResolutionError(OneTimeTasksError):
    """The database target could not be resolved."""


class FenceRefused(OneTimeTasksError):
    """The resolved database name is not in the allow-list."""


class LedgerDependencyError(OneTimeTasksError):
    """A sibling module (catalog / engine / ledger) is absent or unusable."""


class CatalogLoadError(OneTimeTasksError):
    """The catalog could not be loaded, validated or secret-linted."""


# ─── database target resolution + fence ─────────────────────────────────────


@dataclass(frozen=True)
class DbTarget:
    """A resolved database target.  ``name`` is the DATABASE NAME only."""

    name: str
    dsn: str
    origin: str


def _sqlite_path(dsn: str) -> str:
    """The absolute path of a SQLite database file ("" for ``:memory:``)."""
    tail = dsn.split("://", 1)[1] if "://" in dsn else ""
    tail = tail.split("?", 1)[0]
    if not tail or tail.startswith(":"):
        return ""
    if tail.startswith("//"):
        # sqlite:////abs/path.db — absolute
        return str(Path(tail[1:]).resolve())
    # sqlite:///relative/path.db — relative to the CURRENT cwd, resolved
    # once here so the connection never depends on the caller's cwd.
    return str((Path.cwd() / tail.lstrip("/")).resolve())


def _dsn_db_name(dsn: str) -> str:
    """Extract the DATABASE NAME from a DSN/URL — never a credential.

    Postgres URLs and libpq conninfo strings yield the database name.
    A SQLite URL yields the ABSOLUTE PATH of the database file: the
    "database name" of a file-backed SQLite database IS the file, and the
    fence is strongest when it names the exact file.  An in-memory
    database is named ``:memory:``.
    """
    if not dsn:
        return ""
    if dsn.lower().startswith("sqlite"):
        return _sqlite_path(dsn) or ":memory:"
    if "://" in dsn:
        tail = dsn.split("://", 1)[1]
        tail = tail.split("@", 1)[-1]
        path = tail.split("?", 1)[0]
        segments = [seg for seg in path.split("/") if seg]
        if segments:
            return segments[-1].split("?", 1)[0]
        return ""
    for token in dsn.split():
        if token.startswith("dbname="):
            return token.split("=", 1)[1]
    return ""


def resolve_db_target(
    *,
    db_url: str | None,
    env: dict[str, str],
) -> DbTarget:
    """Resolve the target from ``--db-url`` or the ambient env (never guess).

    Precedence: an explicit ``--db-url`` wins; then ``DATABASE_URL``;
    then ``POSTGRES_HOST`` + ``POSTGRES_DB``.  Nothing is guessed and
    nothing is defaulted — an unresolvable target is a refusal.
    """
    if db_url:
        return DbTarget(name=_dsn_db_name(db_url), dsn=db_url, origin="--db-url")

    database_url = env.get("DATABASE_URL")
    if database_url:
        return DbTarget(
            name=_dsn_db_name(database_url), dsn=database_url, origin="DATABASE_URL"
        )

    host = env.get("POSTGRES_HOST")
    port = env.get("POSTGRES_PORT", "5432")
    database = env.get("POSTGRES_DB")
    user = env.get("POSTGRES_USER")
    password = env.get("POSTGRES_PASSWORD")
    if not (host and database):
        raise DbResolutionError(
            "no database target: pass --db-url or set DATABASE_URL / "
            "POSTGRES_HOST+POSTGRES_DB"
        )
    parts = [f"host={host}", f"port={port}", f"dbname={database}"]
    if user:
        parts.append(f"user={user}")
    if password:
        parts.append(f"password={password}")
    return DbTarget(name=database, dsn=" ".join(parts), origin="POSTGRES_* env")


def check_fence(target: DbTarget, allowed: Sequence[str]) -> None:
    """Refuse unless the resolved database NAME is explicitly allowed.

    Fail closed in BOTH directions: no ``--allow-db`` at all is a refusal,
    and a name that is not in the allow-list is a refusal.  The refusal
    message names the resolved database (a name is not a credential) and
    never echoes the DSN.
    """
    if not allowed:
        raise FenceRefused(
            f"refusing to touch database {target.name!r}: no --allow-db given "
            f"(resolved from {target.origin})"
        )
    if target.name not in allowed:
        raise FenceRefused(
            f"refusing to touch database {target.name!r}: not in --allow-db "
            f"({', '.join(sorted(allowed))})"
        )


def _engine_dsn(dsn: str) -> str:
    """Normalise a resolved DSN into a SQLAlchemy URL.

    * ``postgres://`` / ``postgresql://`` → ``postgresql+psycopg://``
      (this deployment drives psycopg3; SQLAlchemy's bare
      ``postgresql://`` would demand psycopg2).
    * SQLite → the ABSOLUTE file path, so the connection never depends on
      the caller's cwd.
    """
    if dsn.lower().startswith("sqlite"):
        path = _sqlite_path(dsn)
        if not path:
            return "sqlite:///:memory:"
        return "sqlite:///" + path
    for prefix in ("postgres://", "postgresql://"):
        if dsn.startswith(prefix):
            return "postgresql+psycopg://" + dsn[len(prefix):]
    return dsn


# ─── sibling module loading ─────────────────────────────────────────────────


def _import_sibling(module_path: str, what: str):
    """Import a sibling module lazily, or raise a typed refusal."""
    try:
        module = __import__(module_path, fromlist=["__name__"])
    except ImportError as exc:
        raise LedgerDependencyError(
            f"{what} is not importable: {type(exc).__name__}: {exc}"
        ) from exc
    return module


def _load_catalog_module():
    return _import_sibling(
        "daemon.services.maintenance_task_catalog", "the task catalog module"
    )


def _load_engine_module():
    return _import_sibling(
        "daemon.services.maintenance_task_engine", "the task engine module"
    )


def _load_ledger_module():
    return _import_sibling(
        "daemon.repositories.maintenance_task_ledger", "the task ledger module"
    )


def _load_factory_module():
    return _import_sibling(
        "daemon.repositories.factory", "the repository factory module"
    )


def _signature_params(fn: Any) -> dict[str, inspect.Parameter]:
    """The parameters of ``fn`` (empty when the signature is unreadable)."""
    try:
        return dict(inspect.signature(fn).parameters)
    except (TypeError, ValueError):  # pragma: no cover - builtins only
        return {}


def _invoke(fn: Any, candidates: dict[str, Any]) -> Any:
    """Call ``fn`` with the subset of ``candidates`` its signature accepts.

    Used ONLY for the two entry points whose signature the commission
    briefs did not pin (the engine's ``prune`` and its single-task
    check).  A required parameter the CLI cannot supply raises a typed
    error instead of a bare ``TypeError`` — and a candidate the callee
    does not declare is DROPPED, never silently substituted.
    """
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):  # pragma: no cover - builtins only
        return fn(**candidates)

    args: list[Any] = []
    kwargs: dict[str, Any] = {}
    for name, parameter in signature.parameters.items():
        if parameter.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        if name not in candidates:
            if parameter.default is parameter.empty:
                raise LedgerDependencyError(
                    f"{getattr(fn, '__name__', fn)!r} requires an argument {name!r} "
                    "that this CLI cannot supply"
                )
            continue
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            args.append(candidates[name])
        else:
            kwargs[name] = candidates[name]
    return fn(*args, **kwargs)


def _now_iso() -> str:
    """The current instant as an aware ISO-8601 string (the house shape)."""
    try:
        from daemon.services.timestamps import now_utc_iso

        return now_utc_iso()
    except ImportError:  # pragma: no cover - the module is part of the tree
        return datetime.now(timezone.utc).isoformat()


# ─── catalog / engine / repository wiring ───────────────────────────────────


def _load_catalog(catalog_path: str | None):
    """Load + validate + secret-lint the catalog (typed refusal on any problem)."""
    catalog_module = _load_catalog_module()
    path = Path(catalog_path) if catalog_path else None
    try:
        return catalog_module.load_catalog(path)
    except Exception as exc:  # CatalogError and any loader failure
        raise CatalogLoadError(
            f"catalog could not be loaded: {type(exc).__name__}: {exc}"
        ) from exc


def _catalog_tasks(catalog) -> list[dict[str, Any]]:
    """The catalog's task list as plain dicts (the engine's input shape)."""
    return [dict(task) for task in catalog.tasks]


def _find_task(catalog, task_id: str) -> dict[str, Any]:
    """The catalog task with ``task_id`` (typed refusal when absent)."""
    for task in catalog.tasks:
        if isinstance(task, dict) and task.get("id") == task_id:
            return dict(task)
    known = ", ".join(
        sorted(
            str(task.get("id"))
            for task in catalog.tasks
            if isinstance(task, dict) and task.get("id")
        )
    )
    raise OneTimeTasksError(
        f"no task {task_id!r} in the catalog (known tasks: {known or 'none'})"
    )


def _create_engine(dsn: str):
    """Create the SQLAlchemy engine for a resolved DSN."""
    try:
        from sqlalchemy import create_engine
    except ImportError as exc:  # pragma: no cover - sqlalchemy is a dependency
        raise LedgerDependencyError(
            f"sqlalchemy is not importable: {exc}"
        ) from exc
    return create_engine(_engine_dsn(dsn))


def _find_ledger_model(ledger_module) -> Any | None:
    """The ledger's SQLModel table class, if it can be identified."""
    for name in _LEDGER_MODEL_CANDIDATES:
        candidate = getattr(ledger_module, name, None)
        if candidate is not None and hasattr(candidate, "__table__"):
            return candidate
    for name in dir(ledger_module):
        if name.startswith("_"):
            continue
        candidate = getattr(ledger_module, name, None)
        table = getattr(candidate, "__table__", None)
        if table is None:
            continue
        table_name = getattr(table, "name", "")
        if "maintenance" in table_name and (
            "task" in table_name or "one_time" in table_name
        ):
            return candidate
    return None


class _NullLedger:
    """An ALWAYS-EMPTY ledger — the read-only path's stand-in.

    When the ledger table does NOT exist on the target database, a
    read-only command must still answer correctly ("nothing has run yet")
    and must NOT create the table.  This object answers every read with
    the empty answer and REFUSES every write, so a read-only command that
    tries to write fails loudly instead of silently mutating.

    The surface is the repository's published duck-typed surface: the
    reads (``get_row`` / ``list_rows`` / ``latest_success`` / ``count``)
    and the writes (``upsert`` / ``prune``).
    """

    #: The message every refused write raises.
    WRITE_REFUSED = "read-only command attempted a write"

    def get_row(self, task_id: str, window_key: str) -> None:
        """No row — the ledger is empty."""
        return None

    def list_rows(self, task_id: str | None = None) -> list:
        """No rows — the ledger is empty."""
        return []

    def latest_success(self, task_id: str) -> None:
        """No successful run — the ledger is empty."""
        return None

    def count(self) -> int:
        """Zero rows — the ledger is empty."""
        return 0

    def upsert(self, *args: Any, **kwargs: Any) -> None:
        """REFUSE — a read-only command must never write."""
        raise AssertionError(self.WRITE_REFUSED)

    def prune(self, *args: Any, **kwargs: Any) -> None:
        """REFUSE — a read-only command must never write."""
        raise AssertionError(self.WRITE_REFUSED)

    def __getattr__(self, name: str) -> Any:
        """Any UNKNOWN method is refused too (fail closed).

        Dunder probes (``__deepcopy__`` and friends) raise the ordinary
        ``AttributeError`` so protocol lookups behave normally; every
        other unknown method is treated as a possible write.
        """
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        raise AssertionError(
            f"{self.WRITE_REFUSED} (unknown ledger method {name!r})"
        )


def _ledger_table_present(engine) -> bool:
    """Whether the ledger table exists on ``engine`` — READ-ONLY.

    The inspector issues catalog SELECTs only (never DDL).  For SQLite
    the database IS a file, so a MISSING file answers the question
    WITHOUT connecting: connecting would CREATE the file, and a
    read-only command must not write anything at all.
    """
    url = getattr(engine, "url", None)
    if url is not None and url.get_backend_name() == "sqlite":
        database = url.database
        if not database or database == ":memory:":
            return False
        if not Path(database).exists():
            return False
    from sqlalchemy import inspect

    return bool(inspect(engine).has_table(LEDGER_TABLE_NAME))


def _empty_ledger_line(command: str) -> str:
    """The line a read-only command prints when the ledger table is absent."""
    return (
        "ledger table absent on this database — treated as an empty ledger; "
        f"{command} created nothing"
    )


def _open_repository(engine, *, create_tables: bool = True):
    """Open the maintenance-task-ledger repository on ``engine``.

    ``create_tables=True`` (the MUTATING commands) creates the ledger
    table when it is missing: the repository factory is asked to create
    its table (``create_tables`` when it declares that parameter); when it
    does not, the table is created from the ledger model instead.  Either
    way the operation is CHECKFIRST — an already-migrated database is
    never altered.

    ``create_tables=False`` (the READ-ONLY commands) NEVER issues DDL.
    When the table is ABSENT the read-only path returns a NULL ledger (see
    :class:`_NullLedger`): the command still answers correctly and the
    database is left exactly as it was — not even an empty file.
    """
    if not create_tables and not _ledger_table_present(engine):
        return _NullLedger()
    factory_module = _load_factory_module()
    factory = getattr(factory_module, "create_maintenance_task_ledger_repository", None)
    if factory is None or not callable(factory):
        raise LedgerDependencyError(
            "daemon.repositories.factory.create_maintenance_task_ledger_repository "
            "is absent"
        )
    params = _signature_params(factory)
    if "create_tables" in params:
        return _invoke(
            factory, {"engine": engine, "create_tables": create_tables}
        )
    repo = _invoke(factory, {"engine": engine})
    if not create_tables:
        # The factory cannot create the table for us — and the read-only
        # path must never create it either.
        return repo
    ledger_module = _load_ledger_module()
    model = _find_ledger_model(ledger_module)
    if model is not None:
        model.__table__.create(bind=engine, checkfirst=True)
    return repo


# ─── rendering ──────────────────────────────────────────────────────────────


def _decision_to_dict(decision: Any) -> dict[str, Any]:
    """The pinned Decision fields of one decision (never raises)."""
    payload: dict[str, Any] = {}
    for name in _DECISION_FIELDS:
        value = getattr(decision, name, None)
        payload[name] = value
    return payload


def _outcome_to_dict(outcome: Any) -> dict[str, Any]:
    """A generic, JSON-safe view of one RunOutcome (shape is not pinned)."""
    if dataclasses.is_dataclass(outcome) and not isinstance(outcome, type):
        return dict(dataclasses.asdict(outcome))
    if isinstance(outcome, dict):
        return dict(outcome)
    if hasattr(outcome, "__dict__"):
        return {
            key: value for key, value in vars(outcome).items() if not key.startswith("_")
        }
    return {"result": str(outcome)}


def _print_decisions(decisions: Sequence[Any]) -> None:
    """Print one line per task: WHAT would happen and WHY."""
    for decision in decisions:
        fields = _decision_to_dict(decision)
        verdict = "SELECT" if fields.get("selected") else "SKIP"
        print(
            f"[{fields.get('task_id')}] {verdict} "
            f"type={fields.get('task_type')} reason={fields.get('reason')}"
        )
        detail = fields.get("detail")
        if detail:
            print(f"    detail: {detail}")
        print(
            "    window_key={window_key} attempts={attempts} "
            "last_success_at={last_success_at} next_action={next_action}".format(
                window_key=fields.get("window_key"),
                attempts=fields.get("attempts"),
                last_success_at=fields.get("last_success_at"),
                next_action=fields.get("next_action"),
            )
        )


def _print_outcomes(outcomes: Sequence[Any]) -> None:
    """Print one block per outcome."""
    for outcome in outcomes:
        payload = _outcome_to_dict(outcome)
        identifier = (
            payload.get("task_id")
            or payload.get("id")
            or payload.get("task")
            or "?"
        )
        print(f"[{identifier}] outcome")
        for key, value in payload.items():
            if key in ("task_id", "id", "task"):
                continue
            print(f"    {key}: {value}")


# ─── commands ───────────────────────────────────────────────────────────────


def _resolve_and_fence(args) -> DbTarget:
    """Resolve the database target and apply the FAIL-CLOSED fence."""
    target = resolve_db_target(db_url=args.db_url, env=os.environ)
    check_fence(target, args.allow_db)
    return target


def _cmd_catalog(args) -> int:
    catalog = _load_catalog(args.catalog)
    print(f"catalog: {catalog.path}")
    print(f"version: {catalog.version}")
    print(f"sha256: {catalog.sha256}")
    print(f"tasks: {len(catalog.tasks)}")
    for task in catalog.tasks:
        if isinstance(task, dict):
            print(f"  - {task.get('id')} ({task.get('type')}): {task.get('title')}")
    return EXIT_OK


def _cmd_plan(args) -> int:
    # THE FENCE FIRES FIRST — before the catalog is even read.  The
    # fence is the safety mechanism; a refusal must be cheap and must
    # not depend on anything else succeeding first.
    target = _resolve_and_fence(args)
    catalog = _load_catalog(args.catalog)
    engine = _create_engine(target.dsn)
    # READ-ONLY: the ledger table is NEVER created here.  A database whose
    # table is absent is read as an EMPTY ledger (the null ledger).
    repo = _open_repository(engine, create_tables=False)
    engine_module = _load_engine_module()
    decisions = engine_module.plan(
        _catalog_tasks(catalog), repo, now_iso=_now_iso()
    )
    ledger_absent = isinstance(repo, _NullLedger)
    if getattr(args, "json", False):
        # ``--json`` means ONE machine-readable document on stdout and
        # nothing else — a consumer parses stdout, so the human lines
        # would break the parse.
        payload = {
            "command": "plan",
            "catalog": {
                "path": str(catalog.path),
                "version": catalog.version,
                "sha256": catalog.sha256,
            },
            "database": target.name,
            "ledger_table_present": not ledger_absent,
            "decisions": [_decision_to_dict(decision) for decision in decisions],
            "selected_count": sum(
                1 for decision in decisions if _decision_to_dict(decision).get("selected")
            ),
        }
        print(json.dumps(payload, ensure_ascii=False, sort_keys=False))
    else:
        print(f"catalog: {catalog.path} (sha256 {catalog.sha256})")
        print(f"database: {target.name} (resolved from {target.origin})")
        print("PLAN — nothing below is executed; this command mutates nothing.")
        if ledger_absent:
            print(_empty_ledger_line("plan"))
        _print_decisions(decisions)
    return EXIT_OK


def _cmd_check(args) -> int:
    catalog = _load_catalog(args.catalog)
    task = _find_task(catalog, args.task)
    engine_module = _load_engine_module()
    result, repo = _run_single_task_check(engine_module, task, args)
    payload = _outcome_to_dict(result)
    print(f"[{args.task}] check result (nothing recorded)")
    if isinstance(repo, _NullLedger):
        print(_empty_ledger_line("check"))
    for key, value in payload.items():
        print(f"    {key}: {value}")
    return EXIT_OK


def _run_single_task_check(engine_module, task: dict[str, Any], args) -> tuple[Any, Any]:
    """Run ONE task's checks and record NOTHING.

    The engine's single-task check entry point is not pinned by the
    commission briefs, so the CLI looks for the published names in order
    and calls the FIRST one the engine exposes.  If the chosen entry
    point REQUIRES the ledger repository, the repository is opened (behind
    the same fail-closed fence) — ``check`` accepts ``--db-url`` /
    ``--allow-db`` for exactly that case.  That repository is opened
    READ-ONLY (``create_tables=False``): a check records nothing, so it
    must not create the table either.

    Returns:
        The check result and the repository that was handed to the engine
        (``None`` when the entry point needs no repository).
    """
    for name in _SINGLE_CHECK_NAMES:
        fn = getattr(engine_module, name, None)
        if fn is None or not callable(fn):
            continue
        params = _signature_params(fn)
        candidates: dict[str, Any] = {"task": task, "now_iso": _now_iso(), "daemon_pid": getattr(args, "daemon_pid", None)}
        needs_repo = (
            "repo" in params and params["repo"].default is inspect.Parameter.empty
        )
        repo = None
        if needs_repo:
            target = _resolve_and_fence(args)
            engine = _create_engine(target.dsn)
            repo = _open_repository(engine, create_tables=False)
            candidates["repo"] = repo
        return _invoke(fn, candidates), repo
    raise LedgerDependencyError(
        "the task engine exposes no single-task check entry point (looked for: "
        + ", ".join(_SINGLE_CHECK_NAMES)
        + ")"
    )


def _cmd_seed(args) -> int:
    target = _resolve_and_fence(args)
    catalog = _load_catalog(args.catalog)
    engine = _create_engine(target.dsn)
    # MUTATING: the ledger table is created when it is missing.
    repo = _open_repository(engine, create_tables=True)
    engine_module = _load_engine_module()
    outcomes = engine_module.seed(
        _catalog_tasks(catalog), repo, now_iso=_now_iso(),
        daemon_pid=getattr(args, "daemon_pid", None),
    )
    print(f"database: {target.name} (resolved from {target.origin})")
    print("SEED — evidence-gated registration (done | unverified).")
    _print_outcomes(outcomes)
    return EXIT_OK


def _cmd_run(args) -> int:
    if not args.confirm:
        raise OneTimeTasksError(
            "run REFUSES without --confirm — read the plan first "
            "(one_time_tasks.py plan ...), then re-run with --confirm"
        )
    target = _resolve_and_fence(args)
    catalog = _load_catalog(args.catalog)
    engine = _create_engine(target.dsn)
    # MUTATING: the ledger table is created when it is missing.
    repo = _open_repository(engine, create_tables=True)
    engine_module = _load_engine_module()
    outcomes = engine_module.run(
        _catalog_tasks(catalog), repo, now_iso=_now_iso(), dry_run=False,
        daemon_pid=getattr(args, "daemon_pid", None),
    )
    print(f"database: {target.name} (resolved from {target.origin})")
    print("RUN — the selected tasks have been executed.")
    _print_outcomes(outcomes)
    return EXIT_OK


def _cmd_prune(args) -> int:
    target = _resolve_and_fence(args)
    engine = _create_engine(target.dsn)
    # MUTATING: the ledger table is created when it is missing.
    repo = _open_repository(engine, create_tables=True)
    engine_module = _load_engine_module()
    prune_fn = getattr(engine_module, "prune", None)
    if prune_fn is None or not callable(prune_fn):
        raise LedgerDependencyError(
            "the task engine exposes no prune entry point"
        )
    params = _signature_params(prune_fn)
    if "keep_windows" not in params:
        raise LedgerDependencyError(
            "the task engine's prune does not accept keep_windows — refusing "
            "to silently ignore --keep-windows"
        )
    result = _invoke(
        prune_fn,
        {"repo": repo, "keep_windows": args.keep_windows, "now_iso": _now_iso()},
    )
    print(f"database: {target.name} (resolved from {target.origin})")
    print(f"PRUNE — keeping the newest {args.keep_windows} window(s).")
    if isinstance(result, (list, tuple)):
        _print_outcomes(list(result))
    else:
        payload = _outcome_to_dict(result)
        for key, value in payload.items():
            print(f"    {key}: {value}")
    return EXIT_OK


# ─── parser ──────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    """The CLI's argument parser (one sub-command per contract verb)."""
    parser = argparse.ArgumentParser(
        prog="one_time_tasks.py",
        description=(
            "One-time / config-check task ledger — operator CLI. "
            "PLAN MODE FIRST: `plan` mutates nothing; `run` refuses without "
            "--confirm. The database target must be named in --allow-db "
            "(fail closed — never a default production database)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  # read-only: what would this run select, and why?\n"
            "  python3 scripts/maintenance/one_time_tasks.py plan \\\n"
            "      --db-url \"$DATABASE_URL\" --allow-db ensemble_prod\n"
            "  # execute the selected tasks (refuses without --confirm)\n"
            "  python3 scripts/maintenance/one_time_tasks.py run \\\n"
            "      --db-url \"$DATABASE_URL\" --allow-db ensemble_prod --confirm\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add_catalog(subparser) -> None:
        subparser.add_argument(
            "--catalog",
            default=None,
            metavar="PATH",
            help="catalog file (default: the shipped agents/maintenancer/one-time-tasks.yaml)",
        )

    def add_db(subparser) -> None:
        subparser.add_argument(
            "--db-url",
            default=None,
            metavar="URL",
            help="explicit DSN (overrides the ambient DATABASE_URL / POSTGRES_* env)",
        )
        subparser.add_argument(
            "--allow-db",
            action="append",
            default=[],
            metavar="NAME",
            help="database NAME this run may touch (repeatable; default: none => refuse)",
        )

    plan_parser = sub.add_parser(
        "plan", help="READ-ONLY: print what this run would select and WHY"
    )
    add_catalog(plan_parser)
    add_db(plan_parser)
    plan_parser.add_argument(
        "--json", action="store_true", help="emit the plan as JSON on stdout"
    )
    plan_parser.set_defaults(handler=_cmd_plan)

    check_parser = sub.add_parser(
        "check", help="run ONE task's checks and record NOTHING"
    )
    check_parser.add_argument("--task", required=True, metavar="ID", help="task id")
    add_catalog(check_parser)
    add_db(check_parser)
    check_parser.add_argument("--daemon-pid", type=int, default=None, metavar="INT", help="explicit daemon pid")
    check_parser.set_defaults(handler=_cmd_check)

    seed_parser = sub.add_parser(
        "seed", help="evidence-gated registration (done | unverified)"
    )
    add_catalog(seed_parser)
    add_db(seed_parser)
    seed_parser.add_argument("--daemon-pid", type=int, default=None, metavar="INT", help="explicit daemon pid")
    seed_parser.set_defaults(handler=_cmd_seed)

    run_parser = sub.add_parser("run", help="EXECUTE the selected tasks (needs --confirm)")
    add_catalog(run_parser)
    add_db(run_parser)
    run_parser.add_argument(
        "--confirm",
        action="store_true",
        help="required: without it `run` refuses before touching anything",
    )
    run_parser.add_argument("--daemon-pid", type=int, default=None, metavar="INT", help="explicit daemon pid")
    run_parser.set_defaults(handler=_cmd_run)

    prune_parser = sub.add_parser("prune", help="retention prune of the ledger")
    add_db(prune_parser)
    prune_parser.add_argument(
        "--keep-windows",
        type=int,
        default=DEFAULT_KEEP_WINDOWS,
        metavar="N",
        help=f"keep the newest N windows (default: {DEFAULT_KEEP_WINDOWS})",
    )
    prune_parser.set_defaults(handler=_cmd_prune)

    catalog_parser = sub.add_parser(
        "catalog", help="print the catalog and its sha256 (no database)"
    )
    add_catalog(catalog_parser)
    catalog_parser.set_defaults(handler=_cmd_catalog)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point.  Returns 0 on success, 2 on any refusal."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except OneTimeTasksError as exc:
        return _fail(args, exc)
    except Exception as exc:  # never a bare traceback on the operator surface
        return _fail(args, exc)


def _fail(args, exc: BaseException) -> int:
    """Report a refusal: stderr always, stdout as JSON when ``--json``."""
    message = f"{type(exc).__name__}: {exc}"
    if getattr(args, "json", False):
        print(json.dumps({"error": message}, ensure_ascii=False, sort_keys=False))
    sys.stderr.write(f"error: {message}\n")
    sys.stderr.flush()
    return EXIT_REFUSED


if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(main())
