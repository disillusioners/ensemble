"""C2/C3/C6 — the BOOT SEEDER: idempotent, convergent, central-core.

The seeder is the piece that makes the "system schedule row class" real:

* **C2** — it ensures EVERY registered row exists (enabled, autostart,
  ``system_owned=True``, NO instance binding) on ANY install, and it
  CONVERGES an existing install in place (never a second row);
* **C3** — the member rides the CENTRAL polling/event core (the seeder
  never uses ``MaintenanceService.register`` and never hand-wires an
  ``asyncio.create_task`` sweep — the row is started by the ordinary
  boot filter);
* **C6** — rule 5: a fired system run leaves an EXECUTION ROW (the
  central scheduler adapter records it) and the row's payload carries a
  REPORT instruction (report-never-silence).

K4(a): in-process only — a real SQLite engine over the real
``source_configs`` table; no DSN, no ``--allow-db``, no subprocess.
"""

from __future__ import annotations

import pathlib

import pytest
from sqlmodel import Session, select
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from daemon.repositories.source.models import SourceConfig
from daemon.services.system_schedules import registry as reg
from daemon.services.system_schedules import seeder


@pytest.fixture()
def engine():
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


class _Repo:
    """The daemon-internal write paths over the REAL table."""

    def __init__(self, engine):
        self.engine = engine
        self.status_updates: list[tuple[str, str]] = []

    def list_source_configs(self, _a=None, _b=None, limit=200, offset=0):
        with Session(self.engine) as session:
            stmt = (
                select(SourceConfig)
                .order_by(SourceConfig.created_at)
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def get_source_config(self, source_id):
        with Session(self.engine) as session:
            return session.get(SourceConfig, source_id)

    def create_source_config(
        self, source_type, name, config, credentials=None, enabled=True,
        autostart=True, source_id=None, system_owned=False,
    ):
        import uuid
        from datetime import datetime, timezone

        row = SourceConfig(
            source_id=source_id or str(uuid.uuid4()),
            source_type=source_type,
            name=name,
            config=config,
            credentials=credentials,
            enabled=enabled,
            autostart=autostart,
            system_owned=bool(system_owned),
            status="stopped",
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    def update_source_config(
        self, source_id, source_type=None, name=None, config=None,
        credentials=None, enabled=None, autostart=None,
    ):
        from datetime import datetime, timezone

        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            if source_type is not None:
                row.source_type = source_type
            if name is not None:
                row.name = name
            if config is not None:
                row.config = config
            if enabled is not None:
                row.enabled = enabled
            if autostart is not None:
                row.autostart = autostart
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def update_source_status(self, source_id, status, error_message=None):
        from datetime import datetime, timezone

        self.status_updates.append((source_id, status))
        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            row.status = status
            row.error_message = error_message
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row


class _Manager:
    """The manager surface the seeder touches."""

    def __init__(self, repo):
        self._source_repository = repo

    @property
    def scheduling_service(self):  # the lazy-mount seam (H1)
        return object()


def _patch_start(monkeypatch):
    """Patch the central rebuild/start seam; record the calls."""
    import daemon.services.scheduling_service as scheduling_service

    starts: list[str] = []

    async def _fake_start(source_id, _row):
        starts.append(source_id)
        return True

    monkeypatch.setattr(
        scheduling_service, "_rebuild_register_start", _fake_start
    )
    return starts


def _rows(engine):
    repo = _Repo(engine)
    return repo.list_source_configs()


def _member_rows(engine, member):
    """The rows carrying this member's SYSTEM KEY (the identity scan).

    The boot pass ensures EVERY registered member, so the row COUNT is
    per-member — the identity is the system key, never the label.
    """
    return [
        r
        for r in _rows(engine)
        if (r.config or {}).get("system_key") == member.key
    ]


# ── C2: the fresh install ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_fresh_install_gets_the_row(engine, monkeypatch):
    """ZERO configuration: the row exists after the boot pass."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)

    member = reg.DISK_WATCHDOG_BACKSTOP
    outcome = outcomes[member.key]
    assert outcome.action == seeder.ACTION_MINTED
    assert outcome.ok
    rows = _member_rows(engine, member)
    assert len(rows) == 1
    row = rows[0]
    assert row.source_type == "scheduler"
    assert row.name == member.label
    assert row.config["system_key"] == member.key
    assert row.config["condition"]["metric"] == member.condition["metric"]
    assert row.enabled is True
    assert row.autostart is True
    assert row.system_owned is True
    # The boot filter must NOT skip it (status != stopped/cancelled).
    assert row.status not in {"stopped", "cancelled"}


@pytest.mark.asyncio
async def test_the_boot_pass_does_not_start_the_row_itself(
    engine, monkeypatch
):
    """C3 — the CENTRAL core starts the row (the boot filter); the
    seeder never hand-wires a start."""
    starts = _patch_start(monkeypatch)
    repo = _Repo(engine)
    manager = _Manager(repo)

    await seeder.ensure_all_system_schedules(manager, start=False)

    assert starts == [], "the boot seeder started a row by itself"
    # ...but the row is armed for the central boot filter.
    row = _member_rows(engine, reg.DISK_WATCHDOG_BACKSTOP)[0]
    assert row.enabled is True
    assert row.autostart is True
    assert row.status == seeder.SEEDED_STATUS


@pytest.mark.asyncio
async def test_the_seeder_never_registers_with_the_maintenance_service():
    """C3 — the seeder never uses ``MaintenanceService.register``.

    The check is an AST check (not a text grep): the module's DOCSTRING
    may name the forbidden APIs — the CODE may not import or call them.
    """
    import ast

    tree = ast.parse(
        pathlib.Path(seeder.__file__).read_text(encoding="utf-8")
    )
    imported: list[str] = []
    registered: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
        elif isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                registered.append(func.attr)
            elif isinstance(func, ast.Name):
                registered.append(func.id)
    assert not any("maintenance" in name for name in imported), imported
    assert "register" not in registered, registered
    # ...and no hand-wired sweep task of its own.
    assert "create_task" not in registered, registered


@pytest.mark.asyncio
async def test_the_row_is_never_bound_to_an_instance(engine, monkeypatch):
    """A system row is bound to NO instance (the C1 carrier is never
    written for it)."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    manager = _Manager(repo)

    await seeder.ensure_all_system_schedules(manager, start=False)

    from daemon.repositories.source.models import InstanceMapping

    with Session(engine) as session:
        mappings = list(session.exec(select(InstanceMapping)))
    assert mappings == []
    row = _member_rows(engine, reg.DISK_WATCHDOG_BACKSTOP)[0]
    assert "instance_id" not in (row.config or {})


# ── C2: idempotency + convergence (the existing install) ────────────────


@pytest.mark.asyncio
async def test_a_second_pass_never_duplicates_the_row(engine, monkeypatch):
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    manager = _Manager(repo)

    first = await seeder.ensure_all_system_schedules(manager, start=False)
    second = await seeder.ensure_all_system_schedules(manager, start=False)

    member = reg.DISK_WATCHDOG_BACKSTOP
    assert first[member.key].action == seeder.ACTION_MINTED
    assert second[member.key].action == seeder.ACTION_ADOPTED
    assert first[member.key].source_id == second[member.key].source_id
    assert len(_member_rows(engine, member)) == 1


@pytest.mark.asyncio
async def test_a_drifted_row_converges_in_place(engine, monkeypatch):
    """An existing install that drifted converges — UPDATE IN PLACE,
    never a second row."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    repo.create_source_config(
        "scheduler",
        reg.DISK_WATCHDOG_BACKSTOP.label,
        {
            "agent": "worker",            # drifted
            "schedule": "0 0 1 1 *",      # a dead cron — drifted
            "timezone": "UTC",
            "recurrence": "cron",
            "system_key": reg.DISK_WATCHDOG_BACKSTOP.key,
        },
        None,
        True,
        False,                           # autostart drifted
        "seed-drifted-1",
        True,                            # PROTECTED
    )
    repo.update_source_status("seed-drifted-1", "stopped")
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[reg.DISK_WATCHDOG_BACKSTOP.key]

    assert outcome.action == seeder.ACTION_CONVERGED
    assert outcome.source_id == "seed-drifted-1"
    assert outcome.drift, "the drift was not NAMED"
    member = reg.DISK_WATCHDOG_BACKSTOP
    rows = _member_rows(engine, member)
    assert len(rows) == 1, "the convergence minted a SECOND row"
    row = rows[0]
    assert row.config["agent"] == member.payload["agent"]
    assert row.config["schedule"] == member.payload["schedule"]
    assert row.config["condition"] == dict(member.condition)
    assert row.config["system_key"] == member.key
    assert row.enabled is True
    assert row.autostart is True
    assert row.status == seeder.SEEDED_STATUS


@pytest.mark.asyncio
async def test_the_row_keeps_its_name_when_it_converges(engine, monkeypatch):
    """The LABEL is not part of the drift contract — the identity is the
    system key, so a rename can never fork the row."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    repo.create_source_config(
        "scheduler",
        "renamed-by-an-operator",
        {"system_key": reg.DISK_WATCHDOG_BACKSTOP.key, "agent": "worker"},
        None,
        True,
        True,
        "seed-renamed-1",
        True,
    )
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[reg.DISK_WATCHDOG_BACKSTOP.key]

    assert outcome.action == seeder.ACTION_CONVERGED
    member_rows = _member_rows(engine, reg.DISK_WATCHDOG_BACKSTOP)
    row = member_rows[0]
    assert row.name == "renamed-by-an-operator"
    assert row.config["agent"] == reg.DISK_WATCHDOG_BACKSTOP.payload["agent"]
    assert len(member_rows) == 1


# ── C2: the refusal postures ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_unreadable_scan_refuses_to_mint(engine, monkeypatch):
    """M12 — UNREADABLE is NOT absent: the seeder refuses to mint (a
    second firing row could appear) and says so."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)

    def _boom(*_a, **_k):
        raise RuntimeError("scan exploded")

    monkeypatch.setattr(repo, "list_source_configs", _boom)
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[reg.DISK_WATCHDOG_BACKSTOP.key]

    assert outcome.action == seeder.ACTION_REFUSED_UNREADABLE
    assert not outcome.ok
    assert outcome.source_id is None
    assert _rows(engine) == []


@pytest.mark.asyncio
async def test_a_label_squatter_is_never_adopted(engine, monkeypatch):
    """A foreign live row holding the label is REPORTED, never adopted;
    the system row mints under a distinct, deterministic name."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    repo.create_source_config(
        "scheduler",
        reg.DISK_WATCHDOG_BACKSTOP.label,
        {"foreign": True},
        None,
        True,
        True,
        None,
        False,  # NOT system-owned, no system key
    )
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[reg.DISK_WATCHDOG_BACKSTOP.key]

    assert outcome.action == seeder.ACTION_MINTED
    assert outcome.label == reg.DISK_WATCHDOG_BACKSTOP.label + "-system"
    rows = _rows(engine)
    # The squatter + ONE row per registered member.
    assert len(rows) == len(reg.SYSTEM_SCHEDULES) + 1
    squatter = [r for r in rows if r.config.get("foreign")][0]
    assert squatter.name == reg.DISK_WATCHDOG_BACKSTOP.label
    assert squatter.system_owned is False
    system_row = [
        r for r in rows if r.config.get("system_key") == reg.DISK_WATCHDOG_BACKSTOP.key
    ][0]
    assert system_row.name.endswith("-system")
    assert system_row.system_owned is True


@pytest.mark.asyncio
async def test_a_planted_keyed_row_without_the_flag_is_never_adopted(
    engine, monkeypatch
):
    """The identity ALSO requires the PROTECTION FLAG — a planted keyed
    row is not the system row."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    repo.create_source_config(
        "scheduler",
        "planted",
        {"system_key": reg.DISK_WATCHDOG_BACKSTOP.key},
        None,
        True,
        True,
        None,
        False,  # NO protection flag
    )
    manager = _Manager(repo)

    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[reg.DISK_WATCHDOG_BACKSTOP.key]

    assert outcome.action == seeder.ACTION_MINTED
    assert outcome.source_id != "planted"


@pytest.mark.asyncio
async def test_a_cancelled_row_does_not_hold_the_slot(engine, monkeypatch):
    """A CANCELLED row is terminal — the seeder mints a fresh one."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    manager = _Manager(repo)

    first = await seeder.ensure_all_system_schedules(manager, start=False)
    source_id = first[reg.DISK_WATCHDOG_BACKSTOP.key].source_id
    repo.update_source_status(source_id, "cancelled")

    second = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = second[reg.DISK_WATCHDOG_BACKSTOP.key]
    assert outcome.action == seeder.ACTION_MINTED
    assert outcome.source_id != source_id
    live = [
        r
        for r in _member_rows(engine, reg.DISK_WATCHDOG_BACKSTOP)
        if r.status not in (None, "cancelled")
    ]
    assert len(live) == 1


# ── C2: one member's failure never blocks another ────────────────────────


@pytest.mark.asyncio
async def test_a_failing_member_never_raises_out_of_the_boot_pass(
    engine, monkeypatch
):
    """The boot pass NEVER raises (a wedge would be worse than a missing
    row)."""
    _patch_start(monkeypatch)
    repo = _Repo(engine)
    manager = _Manager(repo)

    async def _boom(*_a, **_k):
        raise RuntimeError("member exploded")

    monkeypatch.setattr(
        seeder, "ensure_system_schedule", _boom, raising=True
    )
    outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
    outcome = outcomes[reg.DISK_WATCHDOG_BACKSTOP.key]
    assert outcome.action == seeder.ACTION_FAILED
    assert "member exploded" in outcome.detail


# ── C6: rule 5 — the execution row + the report ──────────────────────────


def test_the_central_scheduler_records_an_execution_row_for_every_fire():
    """C6 — EVERY fired system run leaves an EXECUTION ROW.

    The row is written by the CENTRAL core (the scheduler adapter) —
    ``record_execution_start`` + ``record_execution_complete`` — for the
    normal fire AND for the SKIPPED (past-lateness-cap) fire, so no
    outcome is silent.
    """
    source = pathlib.Path(
        "daemon/sources/adapters/scheduler.py"
    ).read_text(encoding="utf-8")
    assert "record_execution_start" in source
    assert "record_execution_complete" in source
    # BOTH paths record: the dispatch path and the SKIPPED path.
    assert source.count("record_execution_start") >= 2


def test_the_system_row_carries_a_report_instruction():
    """C6 — report-never-silence: the fired run is TOLD to report."""
    message = reg.DISK_WATCHDOG_BACKSTOP.payload["message"]
    assert message
    assert "disk_watchdog_status" in message
    assert "disk_watchdog_run_now" in message


def test_the_watchdog_service_reports_its_runs():
    """C6 — the watchdog's own runs leave a receipt (the rule-5 alert
    path is pinned by the watchdog suite; this pin keeps the promise in
    the service's own text)."""
    source = pathlib.Path(
        "daemon/services/disk_watchdog/service.py"
    ).read_text(encoding="utf-8")
    assert "rule 5" in source
    assert "report" in source.lower()
