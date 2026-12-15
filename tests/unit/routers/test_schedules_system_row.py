"""A2/A3/A4 — the HTTP surfaces on system rows.

Pins:

* A3 owner marker — the LIST route emits ``owner`` ("system" | "agent"),
  ``system_key`` and a condition summary; the DETAIL route carries them
  through ScheduleDetailRestResponse; the PUT echo carries them too.
* A2 /start — a SYSTEM row is REFUSED with the TYPED ``reason_code``.
* A2 sources PUT — the enable/disable toggle and a config replace on a
  system row are row-class-refused with their typed codes (``enabled`` is
  now a guarded field).
* A4 /trigger — a SYSTEM row routes through the service run-now path; a
  fence refusal reaches the wire as a TYPED ``code`` + message in the
  ``extractApiErrorCode`` / ``extractApiErrorMessage`` envelope shape (ONE
  pinned refusal shape), and an ALLOWED run returns the trigger response.

SAFETY FENCE: pure unit tests — SimpleNamespace managers/mocks; no DB.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from daemon.services.schedule_row_class import SystemScheduleRefused
from daemon.services.scheduling_service import ScheduleDetail

SYS_ID = "backstop-1"


def _request(manager):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(manager=manager, credential_manager=MagicMock())
        )
    )


def _system_row(**over):
    row = SimpleNamespace(
        source_id=SYS_ID,
        name="disk-watchdog-backstop",
        source_type="scheduler",
        status="running",
        enabled=True,
        autostart=True,
        credentials=None,
        system_owned=True,
        config={
            "agent": "ari",
            "message": "hourly backstop",
            "schedule": "0 * * * *",
            "recurrence": "cron",
            "timezone": "UTC",
            "system_key": "disk_watchdog_backstop_v1",
            "condition": {
                "type": "metric",
                "metric": "ensemble_disk_watchdog_sustained_breach",
                "op": "gte",
                "threshold": 1,
                "on_no_data": "closed",
            },
        },
        created_at="2026-12-13T00:00:00+00:00",
        updated_at="2026-12-13T00:00:00+00:00",
    )
    for k, v in over.items():
        setattr(row, k, v)
    return row


def _agent_row(**over):
    row = SimpleNamespace(
        source_id="agent-1",
        name="morning",
        source_type="scheduler",
        status="running",
        enabled=True,
        autostart=True,
        credentials=None,
        system_owned=False,
        config={"agent": "ari", "message": "hi", "recurrence": "daily",
                "local_time": "06:00", "timezone": "UTC", "schedule": "0 6 * * *"},
        created_at="2026-12-13T00:00:00+00:00",
        updated_at="2026-12-13T00:00:00+00:00",
    )
    for k, v in over.items():
        setattr(row, k, v)
    return row


# ── A3: list route owner marker ────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_route_emits_owner_system_key_and_condition_summary():
    from daemon.routers.schedules import list_schedules as list_route

    repo = MagicMock()
    repo.list_source_configs = MagicMock(return_value=[_system_row(), _agent_row()])
    repo.get_latest_execution = MagicMock(return_value=None)
    manager = SimpleNamespace(_source_repository=repo)
    response = await list_route(_request(manager), include_cancelled=False)
    by_id = {s.id: s for s in response.schedules}

    sysrow = by_id[SYS_ID]
    assert sysrow.owner == "system"
    assert sysrow.system_key == "disk_watchdog_backstop_v1"
    assert sysrow.condition_summary is not None
    assert "ensemble_disk_watchdog_sustained_breach" in sysrow.condition_summary

    agentrow = by_id["agent-1"]
    assert agentrow.owner == "agent"
    assert agentrow.system_key is None
    assert agentrow.condition_summary is None


def test_owner_vocabulary_is_the_closed_set():
    """The FE classifies on ``owner === 'system'`` — the wire emits the
    repo's closed set (system | agent) and nothing else."""
    from daemon.services.schedule_row_class import OWNER_AGENT, OWNER_SYSTEM

    assert {OWNER_SYSTEM, OWNER_AGENT} == {"system", "agent"}


# ── A3: detail route carries the marker ────────────────────────────────


@pytest.mark.asyncio
async def test_detail_route_carries_owner_system_key_and_summary():
    from daemon.routers.schedules import get_schedule_by_id as detail_route

    detail = ScheduleDetail(
        source_id=SYS_ID,
        label="disk-watchdog-backstop",
        status="running",
        recurrence="cron",
        local_time=None,
        timezone="UTC",
        weekday=None,
        cron_expression="0 * * * *",
        instance_mode="new_instance",
        next_run_at_local=None,
        next_run_at_utc=None,
        agent="ari",
        project_id=None,
        last_run_at=None,
        system_owned=True,
        owner="system",
        system_key="disk_watchdog_backstop_v1",
        condition_summary="metric ensemble_disk_watchdog_sustained_breach gte 1 "
        "(on_no_data=closed)",
        condition={"type": "metric"},
    )
    service = SimpleNamespace(get_schedule=AsyncMock(return_value=detail))
    manager = SimpleNamespace(scheduling_service=service)
    response = await detail_route(SYS_ID, _request(manager))
    assert response.owner == "system"
    assert response.system_key == "disk_watchdog_backstop_v1"
    assert "sustained_breach" in response.condition_summary


# ── A2: /start refuses a system row (typed code) ───────────────────────


@pytest.mark.asyncio
async def test_start_route_refuses_typed_system_row():
    from daemon.routers.schedules import start_schedule as start_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_system_row())
    manager = SimpleNamespace(is_write_paused=False, _source_repository=repo)
    with pytest.raises(HTTPException) as ei:
        await start_route(SYS_ID, _request(manager))
    assert ei.value.status_code == 403
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_START"
    assert ei.value.detail["legacy_code"] == "SCHEDULE_SYSTEM_OWNED"


# ── A4: /trigger on a system row — ONE pinned refusal wire shape ───────


@pytest.mark.asyncio
async def test_trigger_system_row_refusal_wire_shape():
    """The FE parses ``detail.code`` + ``detail.message``. A fence refusal
    is a 409 (state refuses, not authorization) carrying the TYPED code."""
    from daemon.routers.schedules import trigger_schedule as trigger_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_system_row())
    service = SimpleNamespace(
        run_schedule_now=AsyncMock(
            side_effect=SystemScheduleRefused(
                "SYSTEM_SCHEDULE_RUN_NOW_BACKOFF",
                "run-now",
                message="REFUSED [SYSTEM_SCHEDULE_RUN_NOW_BACKOFF] — backoff",
            )
        )
    )
    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=repo,
        scheduling_service=service,
    )
    with pytest.raises(HTTPException) as ei:
        await trigger_route(SYS_ID, _request(manager))
    detail = ei.value.detail
    assert ei.value.status_code == 409
    assert detail["code"] == "SYSTEM_SCHEDULE_RUN_NOW_BACKOFF"
    assert detail["legacy_code"] == "SCHEDULE_SYSTEM_OWNED"
    assert "backoff" in detail["message"]


@pytest.mark.asyncio
async def test_trigger_system_row_not_permitted_is_403():
    from daemon.routers.schedules import trigger_schedule as trigger_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_system_row())
    service = SimpleNamespace(
        run_schedule_now=AsyncMock(
            side_effect=SystemScheduleRefused(
                "SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED", "run-now",
                message="nope",
            )
        )
    )
    manager = SimpleNamespace(
        is_write_paused=False, _source_repository=repo, scheduling_service=service
    )
    with pytest.raises(HTTPException) as ei:
        await trigger_route(SYS_ID, _request(manager))
    assert ei.value.status_code == 403
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED"


@pytest.mark.asyncio
async def test_trigger_system_row_dispatched_returns_response():
    from daemon.routers.schedules import trigger_schedule as trigger_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_system_row())
    service = SimpleNamespace(
        run_schedule_now=AsyncMock(
            return_value={"owner": "system", "dispatched": True, "lane_ref": "job-7"}
        )
    )
    manager = SimpleNamespace(
        is_write_paused=False, _source_repository=repo, scheduling_service=service
    )
    resp = await trigger_route(SYS_ID, _request(manager))
    assert resp.schedule_id == SYS_ID
    assert resp.execution_id == "job-7"


@pytest.mark.asyncio
async def test_trigger_agent_row_keeps_the_adapter_path():
    from daemon.routers.schedules import trigger_schedule as trigger_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_agent_row())
    adapter = SimpleNamespace(manual_trigger=AsyncMock(return_value="exec-3"))
    registry = MagicMock()
    registry.get = MagicMock(return_value=adapter)
    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=repo,
        source_registry=registry,
    )
    resp = await trigger_route("agent-1", _request(manager))
    adapter.manual_trigger.assert_awaited_once()
    assert resp.execution_id == "exec-3"


# ── A2: sources PUT row-class guards (enabled + config) ────────────────


def _webhook_system_row():
    return SimpleNamespace(
        source_id="hook-1",
        name="hook",
        source_type="webhook",
        status="running",
        enabled=True,
        autostart=True,
        credentials=None,
        system_owned=True,
        config={"system_key": "some_system_key"},
        created_at="2026-12-13T00:00:00+00:00",
        updated_at="2026-12-13T00:00:00+00:00",
    )


@pytest.mark.asyncio
async def test_sources_put_enabled_toggle_on_a_system_row_is_refused():
    from daemon.models.source import SourceUpdate
    from daemon.routers.sources import update_source as put_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_webhook_system_row())
    manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=repo,
    )
    with pytest.raises(HTTPException) as ei:
        await put_route(
            "hook-1", SourceUpdate(enabled=False), _request(manager)
        )
    assert ei.value.status_code == 403
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_ENABLE_DISABLE"
    assert ei.value.detail["legacy_code"] == "SYSTEM_OWNED_WRITE_REFUSED"


@pytest.mark.asyncio
async def test_sources_put_config_replace_on_a_system_row_is_refused():
    from daemon.models.source import SourceUpdate
    from daemon.routers.sources import update_source as put_route

    repo = MagicMock()
    repo.get_source_config = MagicMock(return_value=_webhook_system_row())
    manager = SimpleNamespace(is_write_paused=False, _source_repository=repo)
    with pytest.raises(HTTPException) as ei:
        await put_route(
            "hook-1", SourceUpdate(config={"polling_enabled": False}), _request(manager)
        )
    assert ei.value.status_code == 403
    assert ei.value.detail["code"] == "SYSTEM_SCHEDULE_CONFIG_REPLACE"
