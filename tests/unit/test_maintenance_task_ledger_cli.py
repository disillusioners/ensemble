"""Unit pins for the one-time-task-ledger OPERATOR CLI.

WHY THIS FILE EXISTS
---------------------
The CLI (``scripts/maintenance/one_time_tasks.py``) is the DELIVERY half of
the one-time / config-check task ledger: it loads the catalog, opens the
ledger behind a fail-closed database fence and drives the engine.  These
pins cover the half of the CLI that is ITS OWN — the fence, the target
resolution, the ``--confirm`` refusal and the plan-mode no-mutation
promise — plus the end-to-end ledger semantics once the three sibling
modules are in the tree.

THE SKIP RULE (and it is a RULE, not a convenience)
----------------------------------------------------
The CLI's sibling modules land in their own branches and merge AFTER this
delivery module.  So:

* a dependency module FILE that is ABSENT from the tree ⇒ the test SKIPS,
  with an explicit reason naming the missing path;
* a dependency module FILE that EXISTS but whose IMPORT fails ⇒ the test
  FAILS.  A broken sibling is a defect, never a skip.

The imports of the three sibling modules are LAZY — inside the test
functions, after the presence check — so that an absent sibling never
breaks the collection of this file.

THE SCRATCH DISCIPLINE
-----------------------
Every write in this file lands in a short ``mktemp`` directory under
``/tmp`` (never the live install, never ``$HOME``).  ``HOME`` itself is
redirected into that scratch tree for the duration of the test so that a
``~`` expansion inside the engine can never reach the real home.  The
scratch path is SHORT on purpose: the catalog's secret lint scans for
opaque runs of 32+ characters, and a pytest ``tmp_path`` is long enough to
trip it.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Sequence

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_PATH = REPO_ROOT / "scripts" / "maintenance" / "one_time_tasks.py"

#: The sibling modules' candidate locations.  A package directory (the
#: house shape for a repository) OR a single module file both count.
CATALOG_MODULE_PATHS = (
    REPO_ROOT / "daemon" / "services" / "maintenance_task_catalog.py",
)
ENGINE_MODULE_PATHS = (
    REPO_ROOT / "daemon" / "services" / "maintenance_task_engine.py",
)
LEDGER_MODULE_PATHS = (
    REPO_ROOT / "daemon" / "repositories" / "maintenance_task_ledger" / "__init__.py",
    REPO_ROOT / "daemon" / "repositories" / "maintenance_task_ledger.py",
)

#: The live install paths this file must NEVER touch.
FORBIDDEN_PREFIXES = (
    "/home/nea/agents-ensemble",
    "/home/nea/ensemble-src",
    "/home/nea/.agent-browser",
)

_DONE_TOKENS = ("done", "verified", "success", "succeeded", "complete", "completed")


# ─── helpers ────────────────────────────────────────────────────────────────


def _require_module(candidates: Sequence[Path], label: str) -> Path:
    """Return the sibling module's path, or SKIP with an explicit reason.

    A missing FILE is the ONLY skip condition.  An existing file whose
    import fails is a FAILURE (see the module docstring).
    """
    for path in candidates:
        if path.exists():
            return path
    pytest.skip(
        f"{label} is not in this tree yet "
        f"({', '.join(str(p) for p in candidates)}) — the sibling modules "
        "merge AFTER this delivery module"
    )


def _import_sibling(module_path: str, candidates: Sequence[Path], label: str):
    """Import a sibling module lazily; FAIL (never skip) when it breaks."""
    _require_module(candidates, label)
    try:
        return importlib.import_module(module_path)
    except Exception as exc:  # the file EXISTS — a broken import is a defect
        pytest.fail(
            f"{module_path} EXISTS on this tree but the import failed "
            f"({type(exc).__name__}: {exc}) — that is a FAILURE, never a skip"
        )


@pytest.fixture(scope="module")
def cli():
    """The CLI module, loaded from its own path (it imports no sibling at
    module level, so this works on a tree without the siblings)."""
    if not CLI_PATH.exists():
        pytest.fail(f"the CLI is absent: {CLI_PATH}")
    spec = importlib.util.spec_from_file_location("otl_cli_under_test", CLI_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered BEFORE exec: the dataclass machinery resolves
    # ``sys.modules[cls.__module__]`` while the class body is evaluated.
    sys.modules["otl_cli_under_test"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def scratch(monkeypatch):
    """A short scratch tree under /tmp with a FAKE_HOME inside it."""
    base = Path(tempfile.mkdtemp(prefix="otl-", dir="/tmp"))
    resolved = str(base.resolve())
    for forbidden in FORBIDDEN_PREFIXES:
        assert not resolved.startswith(forbidden), (
            f"the scratch tree resolved to a live-shaped path: {resolved}"
        )
    home = base / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _write_catalog(
    path: Path,
    task_id: str,
    target: Path,
    *,
    check_path: Path | None = None,
    apply_path: str | Path = "__same__",
    include_apply: bool = True,
) -> None:
    """A minimal, schema-shaped catalog with ONE run-once task.

    The task's check reads ``check_path`` (default ``target``); the apply
    block (when ``include_apply``) writes ``apply_path`` (default: the
    same path the check reads).  ``target`` is kept for backwards
    compatibility with the existing callers.

    The default shape (apply writes the same path the check reads) is the
    FIXABLE case used by the "done" control.  To stage a genuine failure
    the caller must make the apply unable to fix the check — e.g. by
    pointing ``apply_path`` at a DIFFERENT file, or by dropping the apply
    block entirely (``include_apply=False``).
    """
    check = check_path if check_path is not None else target
    if apply_path == "__same__":
        apply_path = check

    lines = [
        "version: 1",
        "tasks:",
        f"  - id: {task_id}",
        "    type: run-once",
        '    title: "self-test task"',
        '    description: "a task used by the delivery module\'s own unit test"',
        "    checks:",
        "      - kind: json_key",
        f"        path: {check}",
        "        key: idleTimeout",
        '        expected: "7200000"',
        "        expected_present: true",
    ]
    if include_apply:
        lines += [
            "    apply:",
            "      kind: json_key_write",
            f"      path: {apply_path}",
            "      key: idleTimeout",
            '      value: "7200000"',
        ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def _dump_tables(db_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Every table's rows in the scratch SQLite database."""
    from sqlalchemy import create_engine, inspect, text

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        inspector = inspect(engine)
        dump: dict[str, list[tuple[Any, ...]]] = {}
        with engine.connect() as conn:
            for name in inspector.get_table_names():
                try:
                    rows = conn.execute(text(f'SELECT * FROM "{name}"')).fetchall()
                except Exception:
                    continue
                dump[name] = [tuple(row) for row in rows]
        return dump
    finally:
        engine.dispose()


def _tables_mentioning(dump: dict[str, list[tuple[Any, ...]]], needle: str) -> dict[str, list[tuple[Any, ...]]]:
    """The tables whose content mentions ``needle``."""
    hits: dict[str, list[tuple[Any, ...]]] = {}
    for name, rows in dump.items():
        blob = repr(rows)
        if needle in blob:
            hits[name] = rows
    return hits


# ─── the fence + target resolution (no sibling needed) ───────────────────────


class TestDatabaseFence:
    """The fail-closed fence — the CLI never guesses a database."""

    def test_refuses_without_allow_db(self, cli) -> None:
        target = cli.DbTarget(name="ensemble_prod", dsn="postgresql://h/db", origin="--db-url")
        with pytest.raises(cli.FenceRefused):
            cli.check_fence(target, [])

    def test_refuses_a_foreign_database_name(self, cli) -> None:
        target = cli.DbTarget(name="ensemble_prod", dsn="postgresql://h/db", origin="--db-url")
        with pytest.raises(cli.FenceRefused):
            cli.check_fence(target, ["ensemble_dev"])

    def test_allows_the_explicitly_named_database(self, cli) -> None:
        target = cli.DbTarget(name="ensemble_dev", dsn="postgresql://h/db", origin="--db-url")
        cli.check_fence(target, ["ensemble_prod", "ensemble_dev"])

    def test_the_refusal_message_names_the_database_but_never_the_dsn(
        self, cli
    ) -> None:
        target = cli.DbTarget(
            name="ensemble_prod", dsn="postgresql://user:hunter2@h/db", origin="--db-url"
        )
        with pytest.raises(cli.FenceRefused) as excinfo:
            cli.check_fence(target, [])
        message = str(excinfo.value)
        assert "ensemble_prod" in message
        assert "hunter2" not in message
        assert "postgresql://" not in message


class TestTargetResolution:
    """``--db-url`` wins; then ``DATABASE_URL``; then ``POSTGRES_*``."""

    def test_explicit_db_url_wins_over_the_ambient_env(self, cli) -> None:
        env = {"DATABASE_URL": "postgresql://h/ambient", "POSTGRES_DB": "ambient_pg"}
        target = cli.resolve_db_target(db_url="postgresql://h/explicit", env=env)
        assert target.name == "explicit"
        assert target.origin == "--db-url"

    def test_ambient_database_url_wins_over_postgres_vars(self, cli) -> None:
        env = {"DATABASE_URL": "postgresql://h/ambient", "POSTGRES_DB": "ambient_pg"}
        target = cli.resolve_db_target(db_url=None, env=env)
        assert target.name == "ambient"
        assert target.origin == "DATABASE_URL"

    def test_postgres_vars_are_the_last_resort(self, cli) -> None:
        env = {
            "POSTGRES_HOST": "db.local",
            "POSTGRES_DB": "ensemble_dev",
            "POSTGRES_USER": "u",
            "POSTGRES_PASSWORD": "p",
        }
        target = cli.resolve_db_target(db_url=None, env=env)
        assert target.name == "ensemble_dev"
        assert target.origin == "POSTGRES_* env"

    def test_no_target_is_a_refusal_never_a_default(self, cli) -> None:
        with pytest.raises(cli.DbResolutionError):
            cli.resolve_db_target(db_url=None, env={})

    def test_the_resolved_name_never_carries_a_credential(self, cli) -> None:
        target = cli.resolve_db_target(
            db_url="postgresql://user:hunter2@db.local:5432/ensemble_prod",
            env={},
        )
        assert target.name == "ensemble_prod"
        assert "hunter2" not in target.name
        assert "user" not in target.name

    def test_a_sqlite_target_is_named_by_its_absolute_path(self, cli) -> None:
        target = cli.resolve_db_target(
            db_url="sqlite:////tmp/otl-abcdefgh/ledger.db", env={}
        )
        assert target.name == "/tmp/otl-abcdefgh/ledger.db"

    def test_a_libpq_conninfo_target_yields_the_database_name(self, cli) -> None:
        target = cli.resolve_db_target(
            db_url="host=db.local port=5432 dbname=ensemble_dev user=u", env={}
        )
        assert target.name == "ensemble_dev"


# ─── the CLI surface (no sibling needed) ────────────────────────────────────


class TestCliSurface:
    """The commands that must work (or refuse) without any sibling."""

    def test_help_is_available_without_the_siblings(self, cli, capsys) -> None:
        with pytest.raises(SystemExit) as excinfo:
            cli.main(["--help"])
        assert excinfo.value.code == 0
        out = capsys.readouterr().out
        for command in ("plan", "check", "seed", "run", "prune", "catalog"):
            assert command in out

    def test_run_refuses_without_confirm_and_touches_nothing(
        self, cli, capsys, scratch
    ) -> None:
        db = scratch / "ledger.db"
        db.write_bytes(b"sentinel")
        rc = cli.main(
            [
                "run",
                "--db-url",
                f"sqlite:///{db}",
                "--allow-db",
                str(db),
            ]
        )
        assert rc == 2
        assert "confirm" in capsys.readouterr().err.lower()
        assert db.read_bytes() == b"sentinel"

    def test_plan_refuses_without_allow_db(self, cli, capsys, scratch) -> None:
        db = scratch / "ledger.db"
        rc = cli.main(["plan", "--db-url", f"sqlite:///{db}"])
        assert rc == 2
        assert "allow-db" in capsys.readouterr().err

    def test_plan_refuses_a_foreign_database_name(self, cli, capsys, scratch) -> None:
        db = scratch / "ledger.db"
        rc = cli.main(
            ["plan", "--db-url", f"sqlite:///{db}", "--allow-db", "ensemble_prod"]
        )
        assert rc == 2
        assert "allow-db" in capsys.readouterr().err

    def test_an_unresolvable_target_is_a_refusal(self, cli, capsys, monkeypatch) -> None:
        for name in ("DATABASE_URL", "POSTGRES_HOST", "POSTGRES_DB"):
            monkeypatch.delenv(name, raising=False)
        rc = cli.main(["plan", "--allow-db", "ensemble_prod"])
        assert rc == 2
        assert "no database target" in capsys.readouterr().err


# ─── the engine-backed legs (need the siblings) ─────────────────────────────


class TestPlanModeIsReadOnly:
    """``plan`` mutates NOTHING: no ledger row, no file, no apply."""

    def test_plan_writes_no_row_and_no_file(self, cli, scratch, monkeypatch) -> None:
        _import_sibling(
            "daemon.services.maintenance_task_catalog", CATALOG_MODULE_PATHS, "the catalog module"
        )
        _import_sibling(
            "daemon.services.maintenance_task_engine", ENGINE_MODULE_PATHS, "the engine module"
        )
        _import_sibling(
            "daemon.repositories.maintenance_task_ledger",
            LEDGER_MODULE_PATHS,
            "the ledger module",
        )

        db = scratch / "ledger.db"
        catalog = scratch / "c.yaml"
        target = scratch / "t.json"
        target.write_text('{"idleTimeout": "7200000"}', encoding="utf-8")
        _write_catalog(catalog, "otl-selftest-run-once", target)

        before_files = {
            path.name: path.read_bytes() for path in scratch.iterdir() if path.is_file()
        }
        rc = cli.main(
            [
                "plan",
                "--catalog",
                str(catalog),
                "--db-url",
                f"sqlite:///{db}",
                "--allow-db",
                str(db),
                "--json",
            ]
        )
        assert rc == 0, "plan must succeed against the scratch database"

        after_files = {
            path.name: path.read_bytes() for path in scratch.iterdir() if path.is_file()
        }
        # The catalog + the task target are byte-identical: no file write.
        for name in ("c.yaml", "t.json"):
            assert after_files.get(name) == before_files.get(name)

        # The ledger gained no row.
        dump = _dump_tables(db)
        rows_total = sum(len(rows) for rows in dump.values())
        assert rows_total == 0, f"plan wrote rows: {dump}"


class TestLedgerNegativeControls:
    """The two negative controls, re-proved end to end through the CLI."""

    def test_a_done_task_is_never_re_selected(self, cli, scratch, capsys) -> None:
        _import_sibling(
            "daemon.services.maintenance_task_catalog", CATALOG_MODULE_PATHS, "the catalog module"
        )
        _import_sibling(
            "daemon.services.maintenance_task_engine", ENGINE_MODULE_PATHS, "the engine module"
        )
        _import_sibling(
            "daemon.repositories.maintenance_task_ledger",
            LEDGER_MODULE_PATHS,
            "the ledger module",
        )

        db = scratch / "ledger.db"
        catalog = scratch / "c.yaml"
        target = scratch / "t.json"
        target.write_text('{"idleTimeout": "7200000"}', encoding="utf-8")
        task_id = "otl-selftest-done"
        _write_catalog(catalog, task_id, target)

        rc = cli.main(
            [
                "run",
                "--catalog",
                str(catalog),
                "--db-url",
                f"sqlite:///{db}",
                "--allow-db",
                str(db),
                "--confirm",
            ]
        )
        assert rc == 0, "the confirmed run must succeed"

        dump = _dump_tables(db)
        hits = _tables_mentioning(dump, task_id)
        assert hits, f"the run recorded no row for {task_id}: {dump}"
        blob = repr(hits)
        assert any(token in blob.lower() for token in _DONE_TOKENS), (
            f"the run did not record a done/verified row: {blob}"
        )

        # The second plan must NOT select it again.
        capsys.readouterr()  # drain the run's output — only the plan's stdout is parsed
        rc = cli.main(
            [
                "plan",
                "--catalog",
                str(catalog),
                "--db-url",
                f"sqlite:///{db}",
                "--allow-db",
                str(db),
                "--json",
            ]
        )
        assert rc == 0
        import json

        payload = json.loads(capsys.readouterr().out)
        decisions = payload.get("decisions", [])
        assert decisions, "the plan returned no decisions"
        selected = [d for d in decisions if d.get("selected")]
        assert not selected, f"a done task was re-selected: {decisions}"

    def test_a_failed_task_is_never_recorded_as_done(self, cli, scratch) -> None:
        """A task whose checks FAIL is never recorded as done — two legs.

        LEG A — an apply that CANNOT fix the check: the check reads a MISSING
        file, the apply writes a DIFFERENT file.  The apply must not be able
        to turn a failing check into a passing one, so the row must be
        recorded with status 'failed' (never 'done'), with at least one check
        reporting ok=false in the evidence.

        LEG B — NO apply block at all: a run-once whose check fails and which
        declares no apply.  A pure failure must be recorded as 'failed'.
        """
        _import_sibling(
            "daemon.services.maintenance_task_catalog", CATALOG_MODULE_PATHS, "the catalog module"
        )
        _import_sibling(
            "daemon.services.maintenance_task_engine", ENGINE_MODULE_PATHS, "the engine module"
        )
        _import_sibling(
            "daemon.repositories.maintenance_task_ledger",
            LEDGER_MODULE_PATHS,
            "the ledger module",
        )

        # ── LEG A: an apply that cannot fix the check ────────────────────
        db = scratch / "ledger.db"
        catalog = scratch / "c.yaml"
        target = scratch / "missing.json"          # never created -> check FAILS
        apply_target = scratch / "elsewhere.json"  # apply writes here, not to target
        task_id = "otl-selftest-failed"
        _write_catalog(
            catalog, task_id, target, check_path=target, apply_path=apply_target
        )

        rc = cli.main(
            [
                "run",
                "--catalog",
                str(catalog),
                "--db-url",
                f"sqlite:///{db}",
                "--allow-db",
                str(db),
                "--confirm",
            ]
        )
        assert rc == 0, "the confirmed run must succeed (failures are recorded, not aborted)"
        dump = _dump_tables(db)
        hits = _tables_mentioning(dump, task_id)
        assert hits, f"the run recorded no row for {task_id}: {dump}"
        blob = repr(hits)
        # The row must exist and its status must be 'failed' — never 'done'.
        assert "'failed'" in blob, (
            f"a failed task (unfixable apply) was not recorded as 'failed': {blob}"
        )
        assert not any(token in blob.lower() for token in _DONE_TOKENS), (
            f"a FAILED task (unfixable apply) was recorded as done: {blob}"
        )
        # The evidence must record at least one check with ok=false.
        assert '"ok": false' in blob.lower(), (
            f"the failed run's evidence did not record a failing check: {blob}"
        )

        # ── LEG B: no apply block at all ─────────────────────────────────
        db2 = scratch / "ledger2.db"
        catalog2 = scratch / "c2.yaml"
        target2 = scratch / "missing2.json"
        task_id2 = "otl-selftest-failed-noapply"
        _write_catalog(catalog2, task_id2, target2, include_apply=False)

        rc = cli.main(
            [
                "run",
                "--catalog",
                str(catalog2),
                "--db-url",
                f"sqlite:///{db2}",
                "--allow-db",
                str(db2),
                "--confirm",
            ]
        )
        assert rc == 0, "the confirmed run must succeed (failures are recorded, not aborted)"
        dump2 = _dump_tables(db2)
        hits2 = _tables_mentioning(dump2, task_id2)
        assert hits2, f"the run recorded no row for {task_id2}: {dump2}"
        blob2 = repr(hits2)
        assert "'failed'" in blob2, (
            f"a failed task (no apply) was not recorded as 'failed': {blob2}"
        )
        assert not any(token in blob2.lower() for token in _DONE_TOKENS), (
            f"a FAILED task (no apply) was recorded as done: {blob2}"
        )
        assert '"ok": false' in blob2.lower(), (
            f"the failed run's (no apply) evidence did not record a failing check: {blob2}"
        )


# ─── the read-only contract: a read-only command NEVER creates the table ─────
#
# WHY THESE LIVES HERE AND NOT BEHIND THE SIBLING SKIP
# ----------------------------------------------------
# The sibling modules (catalog / engine / ledger) land in their own
# branches, so every leg that needs them SKIPS in this worktree (see the
# module docstring).  The READ-ONLY CONTRACT, though, is the CLI's OWN
# half: the fence, the repository opening and the printing.  So the three
# sibling SEAMS are stubbed here and the CLI's own code is exercised for
# real: a read-only command against a database whose ledger table is
# ABSENT must still work, must SAY that it read an empty ledger, and must
# leave the database byte-identical — no CREATE TABLE, not even an empty
# database file.


class _StubCatalog:
    """A catalog stand-in (the sibling module is not in this tree yet)."""

    path = "stub-catalog.yaml"
    version = "1.0.0"
    sha256 = "0" * 64
    tasks = (
        {"id": "otl-selftest-run-once", "type": "run-once", "title": "stub task"},
        {"id": "otl-selftest-check-config", "type": "check-config", "title": "stub task"},
    )


class _StubRepo:
    """A ledger stand-in — the reads answer 'empty', the writes are counted."""

    def __init__(self) -> None:
        self.writes: list[str] = []

    def get_row(self, task_id: str, window_key: str) -> None:
        return None

    def list_rows(self, task_id: str | None = None) -> list:
        return []

    def latest_success(self, task_id: str) -> None:
        return None

    def count(self) -> int:
        return 0

    def upsert(self, *args: Any, **kwargs: Any) -> None:
        self.writes.append("upsert")
        return None

    def prune(self, *args: Any, **kwargs: Any) -> int:
        self.writes.append("prune")
        return 0


class _StubFactoryModule:
    """The repository factory stand-in.

    It mirrors the REAL sibling factory's contract: ``create_tables=True``
    CREATES the ledger table (the sibling runs ``SQLModel.metadata
    .create_all``), ``create_tables=False`` creates nothing.  The flag is
    recorded so the test can see what the CLI asked for.
    """

    def __init__(self) -> None:
        self.create_tables_flags: list[bool] = []

    def create_maintenance_task_ledger_repository(self, engine, create_tables=True):
        from sqlalchemy import text

        self.create_tables_flags.append(bool(create_tables))
        if create_tables:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "CREATE TABLE IF NOT EXISTS maintenance_task_ledger ("
                        "task_id TEXT, window_key TEXT, status TEXT, "
                        "completed_at TEXT, attempts INTEGER)"
                    )
                )
        return _StubRepo()


class _StubEngineModule:
    """The engine stand-in — it reads the ledger exactly like the real one."""

    def __init__(self) -> None:
        self.repo: Any = None

    def plan(self, tasks, repo, *, now_iso: str) -> list:
        self.repo = repo
        decisions = []
        for task in tasks:
            latest = repo.latest_success(task["id"])
            row = repo.get_row(task["id"], "once")
            decisions.append(
                SimpleNamespace(
                    task_id=task["id"],
                    task_type=task["type"],
                    selected=latest is None,
                    reason="never-verified" if latest is None else "verified-done",
                    detail="stub decision",
                    window_key="once",
                    attempts=int((row or {}).get("attempts") or 0),
                    last_success_at=None,
                    next_action="run",
                )
            )
        return decisions

    def seed(self, tasks, repo, *, now_iso: str, daemon_pid=None) -> list:
        self.repo = repo
        self.daemon_pid = daemon_pid
        return []

    def run(self, tasks, repo, *, now_iso: str, dry_run: bool = False, daemon_pid=None) -> list:
        self.repo = repo
        self.daemon_pid = daemon_pid
        return []

    def check_task(self, task, *, now_iso: str = "", repo=None, daemon_pid=None, **kwargs):
        self.daemon_pid = daemon_pid
        return SimpleNamespace(task_id=task.get("id"), status="done", reason="verified", detail="")


def _stub_siblings(cli, monkeypatch) -> tuple[_StubEngineModule, _StubFactoryModule]:
    """Stub the three sibling seams; return the engine + factory stand-ins."""
    engine = _StubEngineModule()
    factory = _StubFactoryModule()
    monkeypatch.setattr(cli, "_load_catalog", lambda path: _StubCatalog())
    monkeypatch.setattr(cli, "_load_engine_module", lambda: engine)
    monkeypatch.setattr(cli, "_load_factory_module", lambda: factory)
    return engine, factory


def _dump_hash(dump: dict[str, list[tuple[Any, ...]]]) -> str:
    """A content hash of a table dump (the row count + the content)."""
    import hashlib

    blob = repr(sorted((name, sorted(map(repr, rows))) for name, rows in dump.items()))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class TestReadOnlyCommandsNeverCreateTheLedgerTable:
    """A read-only command must not CREATE the ledger table — no DDL at all."""

    def test_plan_against_a_database_without_the_table_creates_nothing(
        self, cli, scratch, capsys, monkeypatch
    ) -> None:
        engine, factory = _stub_siblings(cli, monkeypatch)
        db = scratch / "ledger.db"
        assert not db.exists()

        rc = cli.main(["plan", "--db-url", f"sqlite:///{db}", "--allow-db", str(db)])
        out = capsys.readouterr().out

        assert rc == 0, "plan must succeed against a database with no ledger table"
        assert "ledger table absent on this database" in out
        assert "plan created nothing" in out
        # The engine was handed the NULL ledger — not a repository that
        # had to create the table in order to exist.
        assert isinstance(engine.repo, cli._NullLedger)
        # The factory was never asked to create anything.
        assert factory.create_tables_flags == []
        # The database FILE was never created either: a read-only command
        # must not even open (and thereby create) a missing SQLite file.
        assert not db.exists(), "plan created the database file"

    def test_the_ledger_table_is_absent_after_a_plan_against_a_fresh_database(
        self, cli, scratch, monkeypatch
    ) -> None:
        from sqlalchemy import create_engine, inspect

        _stub_siblings(cli, monkeypatch)
        db = scratch / "ledger.db"
        rc = cli.main(["plan", "--db-url", f"sqlite:///{db}", "--allow-db", str(db)])
        assert rc == 0

        # The inspector is the TEST's own inspection (it opens the file).
        sql_engine = create_engine(f"sqlite:///{db}")
        try:
            assert inspect(sql_engine).has_table("maintenance_task_ledger") is False
            assert "maintenance_task_ledger" not in inspect(sql_engine).get_table_names()
        finally:
            sql_engine.dispose()

    def test_plan_against_an_existing_database_without_the_table_leaves_the_file_unchanged(
        self, cli, scratch, capsys, monkeypatch
    ) -> None:
        db = scratch / "ledger.db"
        db.write_bytes(b"")  # an existing, EMPTY sqlite database
        before_bytes = db.read_bytes()
        before_mtime = db.stat().st_mtime_ns

        _stub_siblings(cli, monkeypatch)
        rc = cli.main(["plan", "--db-url", f"sqlite:///{db}", "--allow-db", str(db)])
        out = capsys.readouterr().out

        assert rc == 0
        assert "ledger table absent on this database" in out
        assert db.read_bytes() == before_bytes, "plan wrote to the database file"
        assert db.stat().st_mtime_ns == before_mtime, "plan touched the database file"

    def test_plan_against_a_database_that_has_the_table_mutates_nothing(
        self, cli, scratch, capsys, monkeypatch
    ) -> None:
        from sqlalchemy import create_engine, text

        db = scratch / "ledger.db"
        sql_engine = create_engine(f"sqlite:///{db}")
        try:
            with sql_engine.begin() as conn:
                conn.execute(
                    text(
                        "CREATE TABLE maintenance_task_ledger ("
                        "task_id TEXT, window_key TEXT, status TEXT, "
                        "completed_at TEXT, attempts INTEGER)"
                    )
                )
                conn.execute(
                    text(
                        "INSERT INTO maintenance_task_ledger VALUES "
                        "('otl-selftest-run-once', 'once', 'done', "
                        "'2026-12-01T00:00:00+00:00', 1)"
                    )
                )
        finally:
            sql_engine.dispose()

        before = _dump_tables(db)
        before_hash = _dump_hash(before)
        assert before, "the fixture must have created the ledger table"

        engine, factory = _stub_siblings(cli, monkeypatch)
        rc = cli.main(["plan", "--db-url", f"sqlite:///{db}", "--allow-db", str(db)])
        out = capsys.readouterr().out

        assert rc == 0
        assert "ledger table absent" not in out, (
            "the table IS present — the empty-ledger line must not be printed"
        )
        # The read-only path asks the factory for create_tables=False.
        assert factory.create_tables_flags == [False]
        assert not isinstance(engine.repo, cli._NullLedger)

        after = _dump_tables(db)
        assert sum(len(rows) for rows in after.values()) == sum(
            len(rows) for rows in before.values()
        ), "plan changed the row count"
        assert _dump_hash(after) == before_hash, "plan changed the row content"

    def test_the_json_mode_reports_the_absent_table_instead_of_printing_a_line(
        self, cli, scratch, capsys, monkeypatch
    ) -> None:
        import json

        _stub_siblings(cli, monkeypatch)
        db = scratch / "ledger.db"
        rc = cli.main(
            ["plan", "--db-url", f"sqlite:///{db}", "--allow-db", str(db), "--json"]
        )
        out = capsys.readouterr().out

        assert rc == 0
        payload = json.loads(out)  # stdout is ONE json document
        assert payload.get("ledger_table_present") is False

    def test_the_null_ledger_refuses_every_write(self, cli) -> None:
        ledger = cli._NullLedger()
        assert ledger.get_row("t", "once") is None
        assert ledger.list_rows() == []
        assert ledger.list_rows("t") == []
        assert ledger.latest_success("t") is None
        assert ledger.count() == 0

        writes = (
            lambda: ledger.upsert(task_id="t", window_key="once"),
            lambda: ledger.prune(keep_windows=12, now_iso="2026-12-06T00:00:00+00:00"),
            lambda: ledger.some_unseen_write(),
        )
        for write in writes:
            with pytest.raises(AssertionError, match="read-only command attempted a write"):
                write()

    def test_the_mutating_commands_still_ask_for_the_table(self, cli, scratch, monkeypatch) -> None:
        _engine, factory = _stub_siblings(cli, monkeypatch)
        db = scratch / "ledger.db"
        rc = cli.main(["seed", "--db-url", f"sqlite:///{db}", "--allow-db", str(db)])
        assert rc == 0
        assert factory.create_tables_flags == [True], (
            "the mutating path must keep create_tables=True"
        )

    def test_run_without_confirm_still_refuses_on_a_database_without_the_table(
        self, cli, scratch, capsys
    ) -> None:
        db = scratch / "ledger.db"
        rc = cli.main(["run", "--db-url", f"sqlite:///{db}", "--allow-db", str(db)])
        assert rc == 2
        assert "confirm" in capsys.readouterr().err.lower()
        assert not db.exists(), "the refused run created the database file"
