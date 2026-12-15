"""A2/A4 — the scheduling TOOLS on system rows (typed refusals + run-now).

Pins the agent-tool surface:

* ``task_schedule_run_now`` — the NEW verb. Agent rows delegate to the
  service (its manual-trigger path); a TYPED refusal surfaces as the house
  ``ERROR: ...`` echo carrying the closed-vocabulary code; the both/neither
  source_id/label guard; label resolution through the injected repo.
* ``task_schedule_update`` on a system row — the SERVICE raises the typed
  refusal and the tool maps it into an ``ERROR:`` echo carrying the code.
* ``task_schedule`` (create) — a create-as-system refusal (defense in
  depth; the typed payload cannot carry ``system_key``) maps to an echo.

SAFETY FENCE: pure unit tests — mocks only; no DB, no daemon boot.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.services.schedule_row_class import SystemScheduleRefused
from daemon.tools.scheduling import create_scheduling_tools

CALLER_INSTANCE = "inst-agent-9"
CALLER_AGENT = "worker"


def _tools(service, repo):
    tools = create_scheduling_tools(
        service,
        source_repo=repo,
        current_instance_id=CALLER_INSTANCE,
        agent_id=CALLER_AGENT,
    )
    return {t.name: t for t in tools}


@pytest.fixture
def env():
    service = MagicMock()
    service.run_schedule_now = AsyncMock(return_value={})
    service.update_schedule = AsyncMock(return_value=None)
    service.create_schedule = AsyncMock(return_value=None)
    repo = MagicMock()
    return _tools(service, repo), service, repo


# ── task_schedule_run_now: happy paths ─────────────────────────────────


@pytest.mark.asyncio
async def test_run_now_requires_exactly_one_reference(env):
    tools, service, repo = env
    result = await tools["task_schedule_run_now"].coroutine()
    assert isinstance(result, str) and result.startswith("ERROR:")
    result = await tools["task_schedule_run_now"].coroutine(
        source_id="a", label="b"
    )
    assert isinstance(result, str) and result.startswith("ERROR:")
    service.run_schedule_now.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_now_by_source_id_delegates_to_the_service(env):
    tools, service, repo = env
    service.run_schedule_now = AsyncMock(
        return_value={"owner": "agent", "execution_id": "exec-1"}
    )
    out = await tools["task_schedule_run_now"].coroutine(
        source_id="sched-1", reason="catch up"
    )
    service.run_schedule_now.assert_awaited_once()
    kwargs = service.run_schedule_now.await_args.kwargs
    assert kwargs["caller_agent_id"] == CALLER_AGENT
    assert kwargs["caller_instance_id"] == CALLER_INSTANCE
    assert kwargs["reason"] == "catch up"
    assert out["execution_id"] == "exec-1"


@pytest.mark.asyncio
async def test_run_now_by_label_resolves_through_the_repo(env, monkeypatch):
    tools, service, repo = env
    row = SimpleNamespace(source_id="sched-1", name="morning", source_type="scheduler")
    monkeypatch.setattr(
        "daemon.services.scheduling_service.resolve_label_row",
        lambda repo_, label: row,
    )
    service.run_schedule_now = AsyncMock(
        return_value={"owner": "agent", "execution_id": "exec-2"}
    )
    out = await tools["task_schedule_run_now"].coroutine(label="morning")
    assert out["execution_id"] == "exec-2"
    assert out["label"] == "morning"


@pytest.mark.asyncio
async def test_run_now_unknown_label_is_an_error_echo(env, monkeypatch):
    tools, service, repo = env
    monkeypatch.setattr(
        "daemon.services.scheduling_service.resolve_label_row",
        lambda repo_, label: None,
    )
    result = await tools["task_schedule_run_now"].coroutine(label="ghost")
    assert isinstance(result, str) and "No schedule found" in result
    service.run_schedule_now.assert_not_awaited()


# ── task_schedule_run_now: typed refusal mapping ───────────────────────


@pytest.mark.asyncio
async def test_run_now_typed_refusal_maps_to_the_echo_code(env):
    tools, service, repo = env
    service.run_schedule_now = AsyncMock(
        side_effect=SystemScheduleRefused(
            "SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT",
            "run-now",
            message=(
                "REFUSED [SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT] — a "
                "cleanup lane is in flight"
            ),
        )
    )
    result = await tools["task_schedule_run_now"].coroutine(source_id="sched-1")
    assert isinstance(result, str)
    assert result.startswith("ERROR:")
    assert "SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT" in result


@pytest.mark.asyncio
async def test_run_now_unexpected_error_is_an_echo(env):
    tools, service, repo = env
    service.run_schedule_now = AsyncMock(side_effect=RuntimeError("boom"))
    result = await tools["task_schedule_run_now"].coroutine(source_id="sched-1")
    assert isinstance(result, str) and result.startswith("ERROR:")


# ── task_schedule_update on a system row ───────────────────────────────


@pytest.mark.asyncio
async def test_update_typed_refusal_maps_to_the_echo_code(env):
    tools, service, repo = env
    service.update_schedule = AsyncMock(
        side_effect=SystemScheduleRefused(
            "SYSTEM_SCHEDULE_PAUSE",
            "pause",
            message="REFUSED [SYSTEM_SCHEDULE_PAUSE] — system row",
        )
    )
    result = await tools["task_schedule_update"].coroutine(
        source_id="sched-1", paused=True
    )
    assert isinstance(result, str)
    assert result.startswith("ERROR:")
    assert "SYSTEM_SCHEDULE_PAUSE" in result


# ── task_schedule (create) — create-as-system echo ─────────────────────


@pytest.mark.asyncio
async def test_create_as_system_refusal_maps_to_the_echo_code(env):
    tools, service, repo = env
    service.create_schedule = AsyncMock(
        side_effect=SystemScheduleRefused(
            "SYSTEM_SCHEDULE_CREATE_AS_SYSTEM",
            "create-as-system",
            message="REFUSED [SYSTEM_SCHEDULE_CREATE_AS_SYSTEM] — reserved",
        )
    )
    result = await tools["task_schedule"].coroutine(
        label="x",
        message="m",
        when="06:00",
        recurrence="daily",
        timezone="UTC",
        weekday=None,
        cron_expression=None,
        agent_id=None,
        project_id=None,
        priority=5,
        instance_mode="new_instance",
    )
    assert isinstance(result, str)
    assert result.startswith("ERROR:")
    assert "SYSTEM_SCHEDULE_CREATE_AS_SYSTEM" in result


# ── A4 registration: the run-now verb is in the frozen universe ────────
#
# (The legacy registration test ``tests/unit/test_scheduling_registration``
# carries a PRE-EXISTING red on its CATEGORY_MODULES string equality —
# unrelated to this lane; this pin keeps the A4 registration contract green
# independently.)


def test_run_now_is_registered_in_both_frozen_name_sets():
    from daemon.tools._tool_registry import (
        CATEGORY_MODULES,
        DYNAMIC_TOOL_NAMES,
        KNOWN_TOOL_NAMES,
    )

    assert "task_schedule_run_now" in DYNAMIC_TOOL_NAMES
    assert "task_schedule_run_now" in KNOWN_TOOL_NAMES
    scheduling_modules = CATEGORY_MODULES.get("scheduling")
    if isinstance(scheduling_modules, str):
        scheduling_modules = [scheduling_modules]
    assert "daemon.tools.scheduling" in scheduling_modules
