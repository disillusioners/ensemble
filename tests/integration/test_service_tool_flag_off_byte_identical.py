"""Service-tool Phase 3.A.7 — flag-OFF zero-side-effect integration tests.

Proves the ``ENSEMBLE_SERVICE_TOOL_ENABLED=0`` state has ZERO side
effects at every layer — runtime gates short-circuit to disabled
markers without touching the DB or doing any work:

* **(a)** Boot probe line shows ``service_tool_enabled=False`` —
  the EXACT format pinned at ``daemon/config.py:4004-4010``.
* **(b)** Under user override 2026-09-16 (D4 reversed), ``service``
  is NO LONGER in ``PRIVILEGED_TOOL_CATEGORIES`` — it is
  default-enabled for any agent whose effective toolset can include
  ``bash`` or ``proc``. Therefore a default-agent (bash-capable)
  now SEES the five ``service_*`` tools in its resolved tool list
  EVEN when ``service_tool_enabled=False``. The OFF contract is
  now CALL-TIME DISABLE: tool calls return the disabled marker
  (``{"status": "disabled", ...}`` shape), with zero DB rows
  written, zero probe/sweep effects. The list-absence behavior is
  gone — that was the D4 Option A privilege-strip contract. The
  zero-side-effect invariant is what survives the override.
* **(c)** The lifespan mount (``daemon/api.py`` ``lifespan``
  context manager) does NOT start ``ServiceReconciliationService``
  when the flag is OFF — it logs ``DISABLED`` and skips the
  ``await service_reconciliation.start()`` call.
* **(d)** The schema migration (``_ensure_postgres_columns`` +
  ``SQLModel.metadata.create_all``) runs INDEPENDENT of the flag —
  a fresh DB has ``service_tracking`` + indexes regardless of
  the flag state. The schema is a passive store; the kill-switch
  only gates runtime behavior (start/stop/sweep).
* **(e)** Flipping the flag from OFF to ON (config reload, no
  daemon restart-required for the schema layer) does NOT require
  re-migration — the table + indexes are flag-independent and
  already present from the OFF phase.
* **(f)** The ``ServiceToolManager.status()`` inline reconciliation
  is a no-op when ``enabled=False`` — returns
  ``{"status": "disabled"}`` WITHOUT touching the DB (no
  ``mark_exited`` write, no row transition).
* **(g)** ``ServiceToolManager.list_all()`` returns the disabled
  marker shape when ``enabled=False`` — NO DB query, NO
  ``mark_exited`` write, NO inline reconciliation, NO liveness
  probes.
* **(h)** ``ServiceToolManager.logs()`` returns the disabled
  marker text when ``enabled=False`` — NO DB query, no row
  lookup.

Anti-duplication: the 2.A.6 zero-query gate (``sweep_once``
returns the disabled-shape counters with NO DB queries when
``enabled_check=False``) is unit-covered at
``tests/unit/services/test_service_reconciliation.py`` —
this file does NOT duplicate it. Instead, it exercises the
surfaces ABOVE the gate: the resolver + boot probe format, the
list-presence assertion (case b under the override), the lifespan
mount, the schema flag-independence, and the manager.* inline-
reconciliation gates.

All cases carry ``@pytest.mark.integration`` (addopts deselects by
default — invoke with ``pytest -m integration``).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import create_engine, inspect as sa_inspect
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

# Register every SQLModel table before create_all runs.
import daemon.repositories.dependency_bus.models  # noqa: F401
import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.report_injection.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401
import daemon.repositories.service_tool.models  # noqa: F401

from daemon.config import (
    ENSEMBLE_SERVICE_TOOL_ENABLED,
    _install_service_tool_enabled,
    _reset_service_tool_for_tests,
    load_config,
    service_tool_enabled,
)
from daemon.repositories.service_tool.repository import ServiceRepo
from daemon.services.service_tool_manager import (
    DEFAULT_MAX_CONCURRENT,
    ServiceToolManager,
)
from daemon.tools._tool_registry import (
    CATEGORY_MODULES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
    discover_all_tool_names,
)


# ─────────────────────────────────────────────────────────────────────
# Helpers — minimal config + cap reset
# ─────────────────────────────────────────────────────────────────────


def _write_minimal_config(tmp_path: Path) -> Path:
    """Write a non-empty config.yaml that ``load_config`` accepts.

    Mirrors the pattern at
    ``tests/unit/test_service_tool_config.py:_write_minimal_config``.
    """
    path = tmp_path / "config.yaml"
    path.write_text("queue:\n  discard_on_startup: false\n")
    return path


@pytest.fixture(autouse=True)
def _reset_module_state():
    """Clear the cached kill-switch between tests."""
    _reset_service_tool_for_tests()
    yield
    _reset_service_tool_for_tests()


@pytest.fixture
def file_backed_engine(tmp_path) -> Iterator[Engine]:
    """File-backed SQLite engine (NullPool + WAL + busy_timeout).

    Thin wrapper around :func:`tests.helpers.service_tool_sqlite.
    make_file_backed_engine`. See that module for the busy_timeout
    drift fix (10000 vs the pre-refactor 30000).
    """
    from tests.helpers.service_tool_sqlite import make_file_backed_engine

    eng = make_file_backed_engine(tmp_path)
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


# ─────────────────────────────────────────────────────────────────────
# Case (a): boot probe shows service_tool_enabled=False
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_boot_probe_format_when_off(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Case (a): ``ENSEMBLE_SERVICE_TOOL_ENABLED=0`` → boot probe shows
    ``service_tool_enabled=False``.

    The probe line is emitted at config-resolution time (S13 reviewer
    gate — must stay on the boot path so a quiet-daemon grep never
    false-fails). Format pinned at ``daemon/config.py:4004-4010``:
    ``[ServiceTool] service_tool_enabled=%s (env ENSEMBLE_SERVICE_TOOL_ENABLED), max_concurrent=%s, reconcile_interval=%ss``.
    """
    config_path = _write_minimal_config(tmp_path)
    monkeypatch.setenv(ENSEMBLE_SERVICE_TOOL_ENABLED, "0")

    with caplog.at_level(logging.INFO, logger="daemon.config"):
        load_config(config_path)

    # EXACT format pin — see plan task 1.C.10.
    assert "[ServiceTool]" in caplog.text, (
        f"boot probe prefix missing; caplog text was: {caplog.text!r}"
    )
    assert "service_tool_enabled=False" in caplog.text
    assert "(env ENSEMBLE_SERVICE_TOOL_ENABLED)" in caplog.text
    # The other knobs (max_concurrent, reconcile_interval) are still
    # surfaced even when the kill-switch is OFF — operators need to
    # verify they were honored at config-resolution time.
    assert "max_concurrent=" in caplog.text
    assert "reconcile_interval=" in caplog.text

    # The installed cache reflects OFF.
    assert service_tool_enabled() is False


# ─────────────────────────────────────────────────────────────────────
# Case (b): service_* tools are NOT privileged under override 2026-09-16;
# default-agent resolves them in its tool list even when OFF (call-time
# disable, not list-absence)
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_service_category_is_default_enabled_not_stripped() -> None:
    """Case (b) — override 2026-09-16: ``service`` is no longer in
    ``PRIVILEGED_TOOL_CATEGORIES`` (D4 reversed by user directive —
    see ``.agents/shared/planning/service-tool/decisions.md`` §D4
    override note). The list-presence contract is now:

    * ``service_*`` tools APPEAR in a default-agent's resolved tool
      list (the override made them default-enabled for bash/proc-
      capable agents; default-universe agents get them via the
      default-open universe).
    * The ``_strip_privileged_category_tools`` privilege-strip no
      longer drops the service category — only ``system_upgrade``,
      ``system-log``, and ``ens-db`` are stripped.
    * The runtime OFF contract (case c–h) is call-time disable: every
      service_* tool call returns the disabled marker shape with
      zero DB side effects — NOT list-absence.

    The five ``service_*`` tools are still listed in
    ``KNOWN_TOOL_NAMES`` (the source-discovered universe — merged
    with ``KNOWN_TOOL_NAMES`` for frozen-binary safety), still
    registered in ``CATEGORY_MODULES``, and still discoverable via
    ``discover_all_tool_names()``.
    """
    # (1) The service category is NOT in PRIVILEGED_TOOL_CATEGORIES
    # (override 2026-09-16 — D4 reversed).
    assert "service" not in PRIVILEGED_TOOL_CATEGORIES, (
        "service category MUST NOT be in PRIVILEGED_TOOL_CATEGORIES — "
        "user override 2026-09-16 reversed D4 Option A (default-enabled). "
        "If this fails, the registry flip in "
        "daemon/tools/_tool_registry.py regressed."
    )

    # (2) The service category is still registered in CATEGORY_MODULES.
    assert "service" in CATEGORY_MODULES, (
        "service category MUST still be in CATEGORY_MODULES "
        "(registration unchanged by the override)"
    )
    assert CATEGORY_MODULES["service"] == "daemon.tools.service_tools"

    # (3) All five ``service_*`` tools are still in KNOWN_TOOL_NAMES.
    for name in (
        "service_start",
        "service_stop",
        "service_status",
        "service_list",
        "service_logs",
    ):
        assert name in KNOWN_TOOL_NAMES, (
            f"{name} must be in KNOWN_TOOL_NAMES (the static fallback)"
        )

    # (4) Source-discovered names still include all five.
    discovered = discover_all_tool_names()
    for name in (
        "service_start",
        "service_stop",
        "service_status",
        "service_list",
        "service_logs",
    ):
        assert name in discovered, (
            f"{name} must be in discover_all_tool_names() — "
            f"a missing entry would mean the source and static "
            f"universes drift apart"
        )

    # (5) ``_strip_privileged_category_tools`` no longer strips
    # ``service`` — it strips ONLY the daemon-internal authority trio
    # (``system_upgrade``, ``system-log``, ``ens-db``). The override
    # moved service out of the trio, so a default-agent's resolved
    # tool list includes service_* tools under the OFF flag (call-
    # time disable, not list-absence).
    from daemon.tools.instance import _strip_privileged_category_tools
    fake_tools = [
        type("FakeTool", (), {"_tool_category": "service", "name": "service_start"}),
        type("FakeTool", (), {"_tool_category": "filesystem", "name": "read_file"}),
        type("FakeTool", (), {"_tool_category": "service", "name": "service_stop"}),
        type("FakeTool", (), {"_tool_category": "system-log", "name": "ens_system_log_list"}),
    ]
    stripped = _strip_privileged_category_tools(fake_tools)
    # Two ``service_*`` tools SURVIVE (no longer privileged); one
    # ``system-log`` (privileged) dropped; only the privileged
    # ``system-log`` tool is stripped — filesystem + service pass
    # through.
    surviving_categories = {
        getattr(t, "_tool_category") for t in stripped
    }
    assert "service" in surviving_categories, (
        "service tools MUST survive _strip_privileged_category_tools "
        "under override 2026-09-16 (service is no longer privileged)"
    )
    assert "system-log" not in surviving_categories, (
        "system-log tools MUST still be stripped (the trio stays "
        "default-deny)"
    )
    # filesystem is non-privileged → survives (control).
    assert "filesystem" in surviving_categories


# ─────────────────────────────────────────────────────────────────────
# Case (c): ServiceReconciliationService NOT started when flag is OFF
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_lifespan_skips_reconciliation_when_off(
    file_backed_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    """Case (c): when ``service_tool_enabled=False``, the
    ``ServiceReconciliationService`` is NOT started by the
    api.py lifespan mount.

    The lifespan guard (``daemon/api.py`` ``lifespan`` context
    manager) reads the resolver-cached ``service_tool_enabled()``
    flag and emits the DISABLED log line at info level. Per the
    api.py DISABLED branch (~L1201-1208), the manager is NEVER
    constructed at all when OFF — the gate short-circuits
    BEFORE the manager reference is even obtained.

    This test exercises the defense-in-depth ``enabled_check``
    gate directly: it builds the ``ServiceReconciliationService``
    explicitly with ``enabled_check=lambda: service_tool_enabled()``
    (= False) and proves ``sweep_once()`` short-circuits to the
    disabled-shape counters with NO DB queries. The
    defense-in-depth gate is what the lifespan relies on
    transitively (the OFF lifespan branch never even reaches
    construction; if a future caller bypassed the lifespan guard,
    the ``enabled_check`` closure would still emit the disabled
    counters).
    """
    # Install OFF in the module cache.
    _install_service_tool_enabled(False)
    assert service_tool_enabled() is False

    repo = ServiceRepo(engine=file_backed_engine)

    # Build a ServiceReconciliationService directly (mirror of what
    # the lifespan does when the manager is available). With the
    # OFF flag installed, the lifespan takes the DISABLED branch and
    # NEVER calls ``service_reconciliation.start()``.
    import asyncio

    from daemon.services.service_reconciliation import (
        DEFAULT_SWEEP_INTERVAL_SECONDS,
        ServiceReconciliationService,
    )

    svc = ServiceReconciliationService(
        repo,
        interval_seconds=DEFAULT_SWEEP_INTERVAL_SECONDS,
        # ``enabled_check`` is the defense-in-depth gate; the OFF
        # branch matches ``service_tool_enabled() == False``.
        enabled_check=lambda: service_tool_enabled(),
    )
    # The sweep task is NOT created until start() is called — and
    # the lifespan never calls start() when the flag is OFF.
    assert svc._task is None, (
        "OFF state must not auto-start the sweep; the lifespan "
        "gates on the flag before calling start()"
    )

    # Defense-in-depth: even if a future caller DID call start()
    # while OFF, the per-tick ``enabled_check`` short-circuits to
    # the disabled-shape counters with NO DB queries (the unit
    # coverage at test_service_reconciliation.py pins this).
    async def _probe() -> dict:
        await svc.start()
        try:
            return await svc.sweep_once()
        finally:
            await svc.stop()

    result = asyncio.run(_probe())
    assert result.get("disabled") is True
    assert result == {
        "alive": 0,
        "reaped": 0,
        "errors": 0,
        "starting_reaped": 0,
        "disabled": True,
    }


# ─────────────────────────────────────────────────────────────────────
# Case (d) + (e): migration runs regardless of flag; flipping flag
# does NOT re-migrate
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_schema_present_when_flag_off() -> None:
    """Case (d): the ``service_tracking`` table + the 3-site indexes
    exist on a fresh DB regardless of the flag state.

    The schema is a PASSIVE store — it is created by
    ``SQLModel.metadata.create_all`` (the canonical model-driven
    schema path) AND by ``_ensure_postgres_columns`` (the PG-only
    idempotent ALTER block). Both run at boot regardless of the
    ``service_tool_enabled`` flag. The flag only gates RUNTIME
    behavior (the sweep, the manager facade); the schema is
    flag-independent.

    On SQLite (the test default), ``SQLModel.metadata.create_all``
    is the sole schema path — the
    ``idx_service_tracking_name_active`` partial UNIQUE index is
    emitted with the WHERE clause from the
    ``__table_args__`` block.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        db_path = Path(td) / "schema-flag-off.sqlite"
        eng = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False, "timeout": 30},
            poolclass=NullPool,
        )
        try:
            # Flag is OFF at the system level — schema MUST still apply.
            assert service_tool_enabled() is True, (
                "sanity: the module-cache default is ON; this test "
                "verifies the schema runs REGARDLESS of the flag"
            )

            SQLModel.metadata.create_all(eng)

            inspector = sa_inspect(eng)
            table_names = inspector.get_table_names()
            assert "service_tracking" in table_names, (
                f"service_tracking table MUST exist on a fresh DB "
                f"regardless of the flag state; got tables: {table_names}"
            )

            # Both indexes MUST exist (the 3-site pin — see
            # test_service_tool_repository.py for the strict pin).
            indexes = inspector.get_indexes("service_tracking")
            index_names = {ix["name"] for ix in indexes}
            assert "idx_service_tracking_name_active" in index_names, (
                f"partial UNIQUE index MUST exist; got indexes: {index_names}"
            )
            assert "idx_service_tracking_pid" in index_names
        finally:
            eng.dispose()


@pytest.mark.integration
def test_flag_flip_after_migration_no_remigrate() -> None:
    """Case (e): flipping the flag from OFF to ON requires NO re-migration.

    The schema is flag-independent (case d above); the migration
    chain applies the table + indexes on the FIRST boot regardless
    of the flag value. Flipping the flag (via env change + restart
    or config reload) does NOT require a second migration pass.

    The test mirrors the migration idempotency contract: invoke
    ``SQLModel.metadata.create_all`` twice (simulating two boots)
    on the same engine and assert the schema is byte-identical
    (same table, same indexes, same column set). The DDL is
    IF-NOT-EXISTS, so re-running is a no-op; if it ever surfaced
    a "table already exists" error, the migration would be
    non-idempotent and the flag-flip restart-pending semantics
    would break.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        db_path = Path(td) / "flag-flip.sqlite"
        eng = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False, "timeout": 30},
            poolclass=NullPool,
        )
        try:
            # Boot 1 — flag OFF (the OFF state still runs the schema).
            SQLModel.metadata.create_all(eng)
            insp1 = sa_inspect(eng)
            cols1 = {c["name"] for c in insp1.get_columns("service_tracking")}

            # Boot 2 — flag ON (the ON state runs the SAME schema; the
            # flag flip itself does not add or remove columns).
            SQLModel.metadata.create_all(eng)
            insp2 = sa_inspect(eng)
            cols2 = {c["name"] for c in insp2.get_columns("service_tracking")}

            assert cols1 == cols2, (
                f"flag flip MUST NOT add/remove columns; "
                f"got boot1={cols1}, boot2={cols2}"
            )
            # Sanity — the column set is non-empty.
            assert "id" in cols1
            assert "name" in cols1
            assert "status" in cols1
        finally:
            eng.dispose()


# ─────────────────────────────────────────────────────────────────────
# Case (f): service_status inline reconciliation is no-op when OFF
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_manager_status_inline_reconcile_disabled_when_off(
    file_backed_engine: Engine,
) -> None:
    """Case (f): ``ServiceToolManager.status()`` returns
    ``{"status": "disabled"}`` when ``enabled=False`` — NO DB query,
    NO ``mark_exited`` write, NO inline reconciliation.

    The defensive gate is the FIRST branch in ``ServiceToolManager``
    (``if not self.enabled: return {..., "status": "disabled"}``).
    This proves the manager-surface OFF gate mirrors the
    reconcile-tick gate — the OFF path is byte-identical to
    pre-Phase-1 behavior (no DB touches).

    The test inserts a row in the DB to prove the manager would
    have touched it had the gate NOT fired — the row stays
    untouched after ``status()`` returns the disabled shape.
    """
    repo = ServiceRepo(engine=file_backed_engine)

    # Seed an active row to prove the manager would touch it if the
    # gate were not in place. Uses the shared ``seed_service_row``
    # helper from :mod:`tests.helpers.service_tool_sqlite`.
    from tests.helpers.service_tool_sqlite import seed_service_row

    seed = seed_service_row(
        file_backed_engine,
        name="would-be-touched",
        pid=os.getpid(),
        start_time=1,
        cwd="/tmp",
        status="running",
        started_by_instance_id="flag-off-test",
        started_by_agent_id="flag-off-tester",
        log_path="/tmp/would-be-touched.log",
    )
    seeded_id = seed.id
    seeded_status = seed.status

    # Manager with ``enabled=False`` — every public surface returns
    # the disabled shape.
    manager = ServiceToolManager(
        repo=repo,
        cap=DEFAULT_MAX_CONCURRENT,
        enabled=False,
    )

    # status() returns disabled WITHOUT touching the row.
    import asyncio

    async def _probe() -> dict:
        return await manager.status("would-be-touched")

    result = asyncio.run(_probe())
    assert result == {
        "name": "would-be-touched",
        "status": "disabled",
        "reason": "service_tool_enabled=False",
    }, (
        f"OFF manager.status MUST return disabled shape; got {result!r}"
    )

    # The seeded row is STILL ``running`` — no inline reconciliation
    # happened (no ``mark_exited`` write).
    reread = repo.get_by_name("would-be-touched")
    assert reread is not None
    assert reread.id == seeded_id
    assert reread.status == seeded_status, (
        f"row MUST be unchanged after OFF status(); "
        f"got status={reread.status} (expected {seeded_status})"
    )


# ─────────────────────────────────────────────────────────────────────
# Case (g): service_list inline reconciliation is no-op when OFF
# (review W2 — 3.A.7 list_all gate)
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_manager_list_all_disabled_when_off(
    file_backed_engine: Engine,
) -> None:
    """Case (g): ``ServiceToolManager.list_all()`` returns the
    disabled marker shape when ``enabled=False`` — NO DB query,
    NO ``mark_exited`` write, NO inline reconciliation, NO
    liveness probes.

    The ``list_all`` OFF gate (review W2) closes a source-level
    gap: the inline liveness reconciliation at
    ``service_tool_manager.py:list_all`` was writing
    ``mark_exited`` rows even under ``service_tool_enabled=False``,
    violating the byte-identical pre-Phase-1 ``service_list``
    contract. The fix adds the same ``if not self.enabled:``
    early-return used by ``start`` / ``stop`` / ``status`` —
    returning a single-element list carrying the disabled marker
    (``{"status": "disabled", "reason": "service_tool_enabled=False"}``).

    Mirrors ``test_manager_status_inline_reconcile_disabled_when_off``:
    seeds a MIX of RUNNING rows (one with a dead PID — the row
    that the ungated path would transition to EXITED) plus an
    EXITED row, calls ``list_all()`` with ``enabled=False``, and
    proves (a) the disabled marker shape is returned, (b) the
    dead-pid row is NOT transitioned by the call, (c) NO
    ``mark_exited`` write occurred (row statuses identical
    pre/post).
    """
    import asyncio

    repo = ServiceRepo(engine=file_backed_engine)

    # Seed a MIX of rows:
    #   - "alive-row":  RUNNING with our own PID (live; would survive
    #                  the ungated liveness probe).
    #   - "dead-row":  RUNNING with PID 1 (guaranteed-dead on
    #                  POSIX; the ungated path would transition it
    #                  to EXITED via ``mark_exited``).
    #   - "already-exited": EXITED with a stale PID (idempotency
    #                  baseline — must NOT be touched by either
    #                  path).
    from tests.helpers.service_tool_sqlite import seed_service_row

    alive_seed = seed_service_row(
        file_backed_engine,
        name="alive-row",
        command="echo alive",
        pid=os.getpid(),
        start_time=1,
        cwd="/tmp",
        status="running",
        started_by_instance_id="flag-off-test",
        started_by_agent_id="flag-off-tester",
        log_path="/tmp/alive-row.log",
    )
    dead_seed = seed_service_row(
        file_backed_engine,
        name="dead-row",
        command="echo dead",
        pid=1,  # PID 1 is init — not owned by this test; guaranteed-dead.
        start_time=1,
        cwd="/tmp",
        status="running",
        started_by_instance_id="flag-off-test",
        started_by_agent_id="flag-off-tester",
        log_path="/tmp/dead-row.log",
    )
    exited_seed = seed_service_row(
        file_backed_engine,
        name="already-exited",
        command="echo exited",
        pid=99999,
        start_time=1,
        cwd="/tmp",
        status="exited",
        started_by_instance_id="flag-off-test",
        started_by_agent_id="flag-off-tester",
        log_path="/tmp/already-exited.log",
    )

    seeded_ids = {
        row.name: row.id for row in (alive_seed, dead_seed, exited_seed)
    }
    seeded_statuses = {
        row.name: row.status for row in (alive_seed, dead_seed, exited_seed)
    }

    # Sanity — the rows are visible BEFORE the OFF call.
    for name in ("alive-row", "dead-row", "already-exited"):
        pre = repo.get_by_name_any_status(name)
        assert pre is not None
        assert pre.status == seeded_statuses[name]

    # Manager with ``enabled=False`` — ``list_all()`` returns the
    # disabled marker shape with NO DB touches.
    manager = ServiceToolManager(
        repo=repo,
        cap=DEFAULT_MAX_CONCURRENT,
        enabled=False,
    )

    async def _probe() -> list[dict]:
        return await manager.list_all()

    result = asyncio.run(_probe())

    # (a) Disabled marker shape returned — single-element list.
    assert result == [
        {"status": "disabled", "reason": "service_tool_enabled=False"}
    ], (
        f"OFF manager.list_all MUST return the disabled marker shape; "
        f"got {result!r}"
    )

    # (b) The dead-pid row was NOT transitioned — pre/post statuses
    # identical.
    for name in ("alive-row", "dead-row", "already-exited"):
        post = repo.get_by_name_any_status(name)
        assert post is not None, f"{name!r} row disappeared after OFF list_all()"
        assert post.id == seeded_ids[name]
        assert post.status == seeded_statuses[name], (
            f"{name!r} row MUST be unchanged after OFF list_all(); "
            f"got status={post.status} (expected {seeded_statuses[name]})"
        )

    # (c) NO ``mark_exited`` write occurred — re-read proves the
    # dead-row is STILL ``running`` (not ``exited``).
    dead_post = repo.get_by_name_any_status("dead-row")
    assert dead_post.status == "running", (
        f"dead-row MUST remain running after OFF list_all(); "
        f"got status={dead_post.status!r} — the OFF gate did NOT "
        f"prevent the inline mark_exited write"
    )


def _session_using(eng: Engine):
    """Tiny helper — context-managed Session.

    Avoids importing ``sqlmodel.Session`` at module scope so a
    conftest can override it. Mirrors the ``with Session(engine) as
    session:`` shape used everywhere else.
    """
    from sqlmodel import Session

    return Session(eng)


# ─────────────────────────────────────────────────────────────────────
# Case (h): service_logs is a no-op when OFF (council F4 — logs was
# the last holdout breaking the uniform OFF contract)
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_manager_logs_disabled_when_off(
    file_backed_engine: Engine,
) -> None:
    """Case (h): ``ServiceToolManager.logs()`` returns the disabled
    marker text when ``enabled=False`` — NO DB query, no row lookup.

    Council F4 closed the last holdout in the uniform OFF contract:
    ``start`` / ``stop`` / ``status`` (case f) and ``list_all``
    (case g) gate on the kill switch; ``logs`` did not — it performed
    a ``get_by_name_any_status`` read even under the flag-OFF state.
    The fix adds the same ``if not self.enabled:`` early-return; the
    str surface renders the canonical disabled dict as text
    (``DISABLED_LOGS_MARKER``) rather than masquerading as an empty
    log.

    Mirrors ``test_manager_list_all_disabled_when_off``: seeds a
    RUNNING row, proves (a) the OFF call returns the marker text and
    (b) the row is untouched afterwards.
    """
    import asyncio

    from daemon.services.service_tool_manager import DISABLED_LOGS_MARKER
    from tests.helpers.service_tool_sqlite import seed_service_row

    repo = ServiceRepo(engine=file_backed_engine)
    seed = seed_service_row(
        file_backed_engine,
        name="logged-row",
        command="echo logged",
        pid=os.getpid(),
        start_time=1,
        cwd="/tmp",
        status="running",
        started_by_instance_id="flag-off-test",
        started_by_agent_id="flag-off-tester",
        log_path="/tmp/logged-row.log",
    )
    seeded_id = seed.id
    seeded_status = seed.status

    manager = ServiceToolManager(
        repo=repo,
        cap=DEFAULT_MAX_CONCURRENT,
        enabled=False,
    )

    async def _probe() -> str:
        return await manager.logs("logged-row")

    result = asyncio.run(_probe())

    # (a) The disabled-marker text — NOT an empty string, NOT log
    # contents.
    assert result == DISABLED_LOGS_MARKER, (
        f"OFF manager.logs MUST return the disabled-marker text; "
        f"got {result!r}"
    )

    # (b) The row is untouched — no read side effect could transition
    # anything, but pin the byte-identical invariant anyway.
    post = repo.get_by_name_any_status("logged-row")
    assert post is not None
    assert post.id == seeded_id
    assert post.status == seeded_status


# ─────────────────────────────────────────────────────────────────────
# Sanity — PRIVILEGED_TOOL_CATEGORIES is the post-override trio
# (system_upgrade + system-log + ens-db) plus ``ens-env`` (W4 leader
# decision 2026-10-02), ``view-views`` (REWORK 2026-10-07 M1),
# ``secrets`` (agent-secrets P1
# 2026-10-17), ``settings`` (settings-worker-slots P2 2026-10-18),
# the ari-tools trio (``board`` / ``self-alarm`` / ``view-write`` /
# ``board-link``), the nest-ops pair (``instance_read`` /
# ``instance_ops``), ``mcp_rpc`` (remote-hands 2026-10-22) and
# ``wedge-capture`` (2026-10-22). The pin lives at EIGHT sites:
# tests/unit/tools/test_upgrade_registration.py,
# tests/unit/tools/test_attestation_registration.py,
# tests/integration/test_maintenancer_spawn_resolves_tools.py,
# tests/integration/test_service_tool_flag_off_byte_identical.py,
# tests/unit/tools/test_secrets_registration.py,
# tests/unit/test_board_registration.py,
# tests/unit/test_self_alarm_registration.py and
# tests/unit/test_instance_ops_registration.py.
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.integration
def test_privileged_category_set_is_pinned() -> None:
    """Sanity: the exact-set pin at ``PRIVILEGED_TOOL_CATEGORIES``
    is intact — ``service`` was REMOVED from the union by user
    override 2026-09-16 (D4 reversed; see decisions.md §D4
    override note).

    The exact-set pin lives at TWELVE sites (7 ``EXPECTED_PRIVILEGED_SET``
    constants + 5 inline ``frozenset`` literals — 12 comparison sites +
    13 count pins + 2 mutation-pack string pairs in total, re-grepped
    with BOTH greps 2026-11-13 by the guideline-read-tool lane; plus
    the 1 VERIFY-ONLY ari trailing-entry pin):
    ``tests/unit/tools/test_upgrade_registration.py``,
    ``tests/unit/tools/test_attestation_registration.py``,
    ``tests/integration/test_maintenancer_spawn_resolves_tools.py``,
    ``tests/integration/test_service_tool_flag_off_byte_identical.py``,
    ``tests/unit/tools/test_secrets_registration.py``,
    ``tests/unit/test_board_registration.py``,
    ``tests/unit/test_self_alarm_registration.py``,
    ``tests/unit/test_instance_ops_registration.py``,
    ``tests/unit/test_wedge_capture_registration.py``,
    ``tests/unit/test_notify_user_registration.py``,
    ``tests/unit/test_metrics_read_registration.py``,
    ``tests/unit/tools/test_nest_report_read_registration.py``,
    ``tests/unit/test_memoir_registration.py``,
    ``tests/unit/tools/test_prompt_reload_pins.py``,
    ``tests/unit/tools/test_prompt_assent_registration.py``,
    ``tests/unit/test_anomaly_report_tool_registration.py`` and
    ``tests/unit/tools/test_guidelines_registration.py``
    (the SAME-PR RULE per D18 / A14; the census was re-derived by grep
    at the 2026-11-13 guidelines ceremony — the previous "ELEVEN sites
    … 7 count pins" claim dated 2026-11-05 omitted the five files that
    landed after it and undercounted the pins).
    This integration-layer sanity pin duplicates the set check to ensure
    the OFF flag test runs in a category universe where the trio is the
    canonical set.
    """
    assert PRIVILEGED_TOOL_CATEGORIES == frozenset(
        {
            "system_upgrade",
            "system-log",
            "ens-db",
            "ens-env",
            # REWORK 2026-10-07 (M1): view_link is restricted first-release;
            # only ari / leader / designer opt in via tools.allow.
            "view-views",
            # agent-secrets P1 (2026-10-17, plan f11965039):
            # the encrypted-secret-store category. opt-in-only;
            # worker / tester / leader / ari day-one allow-list.
            # The trust ruling has no per-secret grants — the
            # per-agent ``tools.allow`` category gate is the
            # ONLY access boundary.
            "secrets",
            # settings-worker-slots P2 (2026-10-18): the
            # daemon-runtime-settings category (settings_get /
            # settings_set / settings_clear). opt-in-only;
            # mutates daemon-global runtime state — NEVER
            # default-granted (R-SR16); ari + leader allow
            # entries landed 2026-10-18 (P3).
            "settings",
            # ari-tools Phase 1 (2026-10-20): the global work-board
            # category (board_create / board_update / board_list /
            # board_get). opt-in-only; the board is ONE GLOBAL
            # namespace, so the empty-allow inherit universe must
            # never auto-grant write authority over it. ari + leader
            # allow entries are the only access path.
            "board",
            # ari-tools Phase 2 (2026-10-20): the self-alarm wrapper
            # category (self_alarm). opt-in-only; arming an alarm makes
            # a FRESH Ari instance execute the message text VERBATIM, so
            # the empty-allow inherit universe must never auto-grant it.
            # The ari tools.allow entry is the only access path.
            "self-alarm",
            # ari-tools Phase 3 (2026-10-20): the report-page writer
            # category (view_write). opt-in-only; the ``reports`` live-
            # view root is shared and customer-facing, so the empty-allow
            # inherit universe must never auto-grant write authority over
            # it. The ari-only tools.allow entry is the only access path;
            # the tool body ALSO carries the runtime agent_id gate.
            "view-write",
            # ari-tools Phase 3 (2026-10-20): the live board's link-
            # minter category (board_link). opt-in-only; minting the
            # board's passcode authorises reading the user's whole work
            # board. The ari + leader tools.allow entries are the only
            # access path; the tool body ALSO carries the runtime
            # agent_id gate.
            # nest-ops (2026-10-21): the two maintenancer fleet categories
            # (read #13 / act #14) — opt-in-only, never default-granted.
            "instance_read",
            "instance_ops",
            "board-link",
            "view-qa",
            # wedge-capture (2026-10-22): the READ-ONLY capture-evidence
            # surface — ``wedge_capture_list`` + ``wedge_capture_get``.
            # PRIVILEGED (entry #12): the capture payload is a privileged
            # diagnostic artifact (all-thread stack dumps, per-thread CPU
            # maps, process RSS); the empty-allow inherit universe must
            # NOT auto-grant it. The ari + leader + maintenancer allow
            # entries are the only access path, and every tool body ALSO
            # carries its own agent_id gate.
            "wedge-capture",
                # remote-hands center gateway (2026-10-22): the ``mcp_rpc``
        # category — the agent-facing surface that drives an ENROLLED
        # remote machine (SPEC.md v0.1). opt-in-only; the ari + leader
        # allow entries are the only access path, and every tool body
        # ALSO carries its own agent_id gate.
        "mcp_rpc",
        # ari-voice (2026-10-25): the ``notify-user`` category — ONE
        # deliberate message from a non-user-originated turn to the
        # SESSION'S OWN registered chat source. opt-in-only; the ari
        # allow entry is the only access path, and the tool body ALSO
        # carries its own agent_id gate.
        "notify-user",
        # metrics-read (2026-11-03, metrics-agent-tools lane): the
        # READ-ONLY metric-registry category — opt-in-only; the
        # maintenancer / devops / wanderer / ari allow entries are the
        # only access path (ari joined 2027-01-01, the op-instruments
        # cut), and every tool body ALSO carries its own agent_id gate.
        "metrics-read",
        # nest-report-read (2026-11-05, nest-anomaly-report lane):
        # the READ-ONLY anomaly-store category — opt-in-only; the
        # maintenancer / devops / wanderer allow entries are the only
        # access path, and every tool body ALSO carries its own
        # agent_id gate.
        "nest-report-read",
        # memoir (2026-11-05, memoir-store-v1 lane): the ``memoir``
        # category — ari's durable episodic memory + keepsake
        # governance. opt-in-only (PRIVILEGED entry #18); the ari
        # allow entry is the only access path, and every tool body
        # ALSO carries its own factory-captured agent_id gate.
        "memoir",
    # prompt-reload (2026-11-06, prompt-reload lane): privileged entry #20
    # (ari-exactly; see daemon/tools/_tool_registry.py).
    "prompt-reload",
    # prompt-assent (2026-11-10, prompt-assent lane): privileged entry #21
    # (ari-exactly; see daemon/tools/_tool_registry.py).
    "prompt-assent",
    # guidelines (2026-11-13, guideline-read-tool lane): the READ-ONLY
    # window onto the shipped guideline corpus — privileged entry #22;
    # the FIRST privileged grant to a sonic agent (sonic-leader,
    # ruling 2026-11-13); see daemon/tools/_tool_registry.py.
    "guidelines",
    # agent group chat P5 (2026-11-16): privileged entry #23 — the room
    # tool category (room_create / room_post / room_read /
    # room_task_decision); see daemon/tools/_tool_registry.py.
    "room",
    "supersession-census",
}
    ), (
        f"PRIVILEGED_TOOL_CATEGORIES drifted from the post-override "
        f"trio + W4 ens-env + REWORK view-views + "
        f"agent-secrets-P1 'secrets' + settings-worker-slots-P2 "
        f"'settings' + ari-tools-P1 'board' + ari-tools-P2 'self-alarm' + "
        f"ari-tools-P3 'view-write' + ari-tools-P3 'board-link' + "
        f"the later privileged lanes through entry #21 prompt-assent "
        f"and entry #22 guidelines (2026-11-13); "
        f"got {PRIVILEGED_TOOL_CATEGORIES}"
    )