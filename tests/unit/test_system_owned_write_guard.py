"""C2 (fix-round 2) — SYSTEM-OWNED schedule protection at the SERVICE layer.

The defect: only the agent TOOL guarded cancel. ``update_schedule`` (and
the REST surfaces that write a schedule row directly: PUT config-merge,
POST /stop, sources purge) could pause / re-message / rename / stop a
system-owned row, and the boot filter honours the written flags.

The fix moves the guard INTO the service (``assert_system_owned_writable``)
so tools AND REST inherit it; default-REFUSE; ONE operator-only override
(the daemon env ``ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE``).

SAFETY FENCE: pure unit tests — fakes/monkeypatches only; the daemon is
NEVER booted and no DB is touched.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

import daemon.services.scheduling_service as scheduling_service
from daemon.models.schedule import ScheduleUpdate
from daemon.services.scheduling_service import (
    SYSTEM_OWNED_WRITE_OVERRIDE_ENV,
    ScheduleUpdatePayload,
    SystemOwnedScheduleError,
    assert_system_owned_writable,
    _is_system_owned,
)

SOURCE_ID = "disk-watchdog-backstop"


def _row(*, system_owned: bool = True, status: str = "running", name: str = SOURCE_ID):
    return SimpleNamespace(
        source_id=SOURCE_ID,
        name=name,
        source_type="scheduler",
        status=status,
        enabled=True,
        system_owned=system_owned,
        config={"agent": "ari", "message": "backstop", "schedule": "0 * * * *"},
        updated_at="2026-12-13T00:00:00",
    )


@pytest.fixture(autouse=True)
def _no_override(monkeypatch):
    """Default posture for every test: the operator override is OFF."""
    monkeypatch.delenv(SYSTEM_OWNED_WRITE_OVERRIDE_ENV, raising=False)


@pytest.fixture
def repo(monkeypatch):
    fake = MagicMock()
    fake.get_source_config = MagicMock(return_value=_row())
    fake.cancel_source_config = MagicMock(return_value=_row(status="cancelled"))
    fake.update_source_config = MagicMock(return_value=_row())
    monkeypatch.setattr(scheduling_service._deps, "source_repo", fake)
    return fake


@pytest.fixture
def registry(monkeypatch):
    fake = MagicMock()
    fake.get = MagicMock(return_value=None)
    monkeypatch.setattr(scheduling_service._deps, "source_registry", fake)
    return fake


def _request(manager):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(manager=manager))
    )


# ── the guard itself ────────────────────────────────────────────────────


def test_guard_is_strict_is_true():
    """Only a literal True is the flag (a truthy mock attr is not)."""
    assert _is_system_owned(_row(system_owned=True)) is True
    assert _is_system_owned(_row(system_owned=False)) is False
    assert _is_system_owned(SimpleNamespace(system_owned="yes")) is False
    assert _is_system_owned(None) is False


def test_guard_refuses_by_default_and_names_the_override():
    with pytest.raises(SystemOwnedScheduleError) as ei:
        assert_system_owned_writable(_row(), operation="unit")
    msg = str(ei.value)
    assert "SYSTEM-OWNED" in msg
    assert "operation=unit" in msg
    assert SYSTEM_OWNED_WRITE_OVERRIDE_ENV in msg


def test_guard_passes_a_normal_row():
    assert_system_owned_writable(_row(system_owned=False), operation="unit")


def test_guard_honours_the_operator_override(monkeypatch):
    monkeypatch.setenv(SYSTEM_OWNED_WRITE_OVERRIDE_ENV, "1")
    # No raise: the ONE explicit operator-only override.
    assert_system_owned_writable(_row(), operation="unit")


# ── the SERVICE layer (tools + REST inherit) ────────────────────────────


@pytest.mark.asyncio
async def test_cancel_schedule_refuses_system_owned(repo, registry):
    with pytest.raises(SystemOwnedScheduleError):
        await scheduling_service.cancel_schedule(SOURCE_ID)
    # The row was never cancelled (the guard fired before the write).
    repo.cancel_source_config.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload,label",
    [
        (ScheduleUpdatePayload(paused=True), "update(paused)"),
        (ScheduleUpdatePayload(label="renamed"), "update(label)"),
        (ScheduleUpdatePayload(message="hijacked"), "update(message)"),
        (ScheduleUpdatePayload(when="03:00", timezone="UTC"), "update(when)"),
    ],
)
async def test_update_schedule_refuses_system_owned(repo, registry, payload, label):
    """Every update flavour is a mutation and is refused by DEFAULT."""
    with pytest.raises(SystemOwnedScheduleError):
        await scheduling_service.update_schedule(SOURCE_ID, payload)
    repo.update_source_config.assert_not_called()


@pytest.mark.asyncio
async def test_update_schedule_still_works_for_a_normal_row(monkeypatch, registry):
    """CONTROL: the guard does not over-block an ordinary schedule."""
    row = _row(system_owned=False)
    fake = MagicMock()
    fake.get_source_config = MagicMock(return_value=row)
    fake.update_source_config = MagicMock(return_value=row)
    fake.list_instance_mappings_by_instance = MagicMock(return_value=[])
    monkeypatch.setattr(scheduling_service._deps, "source_repo", fake)
    # Reach past the guard: the next failure (if any) is NOT the guard.
    try:
        await scheduling_service.update_schedule(
            SOURCE_ID, ScheduleUpdatePayload(paused=True)
        )
    except SystemOwnedScheduleError:  # pragma: no cover — must not happen
        raise AssertionError("normal row must not be refused by the guard")
    except (ValueError, AttributeError, TypeError):
        # Downstream scaffolding may be incomplete in this pure-unit
        # harness; what matters is the guard did not fire.
        pass


# ── REST surfaces (must inherit the refusal) ────────────────────────────


@pytest.mark.asyncio
async def test_rest_delete_refuses_system_owned(repo, registry):
    """DELETE /api/schedules/{id} calls the SERVICE → inherits the guard."""
    from daemon.routers.schedules import cancel_schedule as delete_route

    manager = SimpleNamespace(
        is_write_paused=False,
        scheduling_service=scheduling_service,
    )
    with pytest.raises(HTTPException) as ei:
        await delete_route(SOURCE_ID, _request(manager))
    assert ei.value.status_code == 403
    # The TYPED per-verb reason reaches the wire; the historical literal
    # survives as the ``legacy_code`` alias (system-schedule-row-class A1).
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_CANCEL"
    assert ei.value.detail["legacy_code"] == "SCHEDULE_SYSTEM_OWNED"


@pytest.mark.asyncio
async def test_rest_put_config_merge_refuses_system_owned():
    """PUT writes a FREE-FORM config merge directly — explicitly guarded."""
    from daemon.routers.schedules import update_schedule as put_route

    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=MagicMock(
            get_source_config=MagicMock(return_value=_row())
        ),
    )
    body = ScheduleUpdate(config={"condition": {"type": "metric"}})
    with pytest.raises(HTTPException) as ei:
        await put_route(SOURCE_ID, body, _request(manager))
    assert ei.value.status_code == 403
    # A ``condition`` in the incoming config is the CONDITION-EDIT family.
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_CONDITION_EDIT"
    assert ei.value.detail["legacy_code"] == "SCHEDULE_SYSTEM_OWNED"


@pytest.mark.asyncio
async def test_rest_stop_refuses_system_owned():
    """POST /api/schedules/{id}/stop is a lifecycle write — guarded."""
    from daemon.routers.schedules import stop_schedule as stop_route

    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=MagicMock(
            get_source_config=MagicMock(return_value=_row())
        ),
    )
    with pytest.raises(HTTPException) as ei:
        await stop_route(SOURCE_ID, _request(manager))
    assert ei.value.status_code == 403
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_STOP"
    assert ei.value.detail["legacy_code"] == "SCHEDULE_SYSTEM_OWNED"


@pytest.mark.asyncio
async def test_rest_rename_squat_refused():
    """A RENAME of a normal row onto the protected label is refused by the
    guard when the ROW being renamed is system-owned; and a normal row
    renamed away cannot steal the identity (system_key, not name)."""
    from daemon.routers.schedules import update_schedule as put_route

    # (a) renaming a SYSTEM-OWNED row is refused outright.
    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=MagicMock(
            get_source_config=MagicMock(return_value=_row(system_owned=True))
        ),
    )
    with pytest.raises(HTTPException) as ei:
        await put_route(SOURCE_ID, ScheduleUpdate(name="freed"), _request(manager))
    assert ei.value.status_code == 403


@pytest.mark.asyncio
async def test_sources_purge_cannot_delete_a_system_owned_schedule():
    """DELETE /api/sources/{id} purges rows — scheduler rows are rejected
    outright (so a system-owned scheduler can never be purged there)."""
    from daemon.routers.sources import delete_source

    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=MagicMock(
            get_source_config=MagicMock(return_value=_row())
        ),
        source_registry=MagicMock(),
    )
    with pytest.raises(HTTPException) as ei:
        await delete_source(SOURCE_ID, _request(manager))
    assert ei.value.status_code == 400
    assert (
        ei.value.detail["code"] == "SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED"
    )
    # The row was NOT deleted.
    manager._source_repository.delete_source_config.assert_not_called()


# ── backstop identity: system key, never the human label ────────────────


def test_backstop_finder_ignores_a_label_squatter():
    """A foreign row renamed to the protected label is NOT adopted."""
    from daemon.services.disk_watchdog.service import (
        BACKSTOP_LABEL,
        BACKSTOP_SYSTEM_KEY,
        DiskWatchdogService,
    )

    squatter = SimpleNamespace(
        source_id="squatter-1",
        name=BACKSTOP_LABEL,
        status="running",
        system_owned=False,
        config={"agent": "worker", "message": "not the backstop"},
    )
    ours = SimpleNamespace(
        source_id="backstop-1",
        name="disk-watchdog-backstop-system",
        status="running",
        system_owned=True,
        config={"system_key": BACKSTOP_SYSTEM_KEY},
    )
    repo = MagicMock()
    repo.list_source_configs = MagicMock(return_value=[squatter, ours])

    svc = DiskWatchdogService.__new__(DiskWatchdogService)  # no __init__ side effects
    found = svc._find_system_row(repo)
    assert found is ours
    assert found.source_id != "squatter-1"


def test_backstop_finder_returns_none_when_only_a_squatter_exists():
    from daemon.services.disk_watchdog.service import (
        BACKSTOP_LABEL,
        DiskWatchdogService,
    )

    squatter = SimpleNamespace(
        source_id="squatter-1",
        name=BACKSTOP_LABEL,
        status="running",
        system_owned=False,
        config={},
    )
    repo = MagicMock()
    repo.list_source_configs = MagicMock(return_value=[squatter])
    svc = DiskWatchdogService.__new__(DiskWatchdogService)
    assert svc._find_system_row(repo) is None
