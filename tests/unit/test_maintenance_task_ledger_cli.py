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
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _write_catalog(path: Path, task_id: str, target: Path) -> None:
    """A minimal, schema-shaped catalog with ONE run-once task.

    The task's check reads ``target`` — the file's presence decides
    whether the check passes, which is how the two negative controls
    (a done task / a failed task) are staged.
    """
    path.write_text(
        "version: 1\n"
        "tasks:\n"
        f"  - id: {task_id}\n"
        "    type: run-once\n"
        '    title: "self-test task"\n'
        '    description: "a task used by the delivery module\'s own unit test"\n'
        "    checks:\n"
        "      - kind: json_key\n"
        f"        path: {target}\n"
        "        key: idleTimeout\n"
        '        expected: "7200000"\n'
        "        expected_present: true\n"
        "    apply:\n"
        "      kind: json_key_write\n"
        f"      path: {target}\n"
        "      key: idleTimeout\n"
        '      value: "7200000"\n',
        encoding="utf-8",
    )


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
        target = scratch / "missing.json"  # never created ⇒ the check FAILS
        task_id = "otl-selftest-failed"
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
        # Either the engine refuses the failing task or it records a
        # failure — but it must NEVER record a done/verified row.
        dump = _dump_tables(db)
        hits = _tables_mentioning(dump, task_id)
        if not hits:
            return  # nothing recorded at all — a failure is not a success
        blob = repr(hits).lower()
        assert not any(token in blob for token in _DONE_TOKENS), (
            f"a FAILED task was recorded as done: {blob}"
        )
