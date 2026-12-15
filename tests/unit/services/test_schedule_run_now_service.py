"""A4 — the SERVICE run-now path (``scheduling_service.run_schedule_now``).

Two authority shapes by owner class:

* AGENT row — the live adapter's ``manual_trigger()`` (the classic REST
  ``/trigger`` semantics);
* SYSTEM row — the owning disk-watchdog service's ``run_now()`` (the SAME
  ``pre_dispatch`` fence path an automatic fire uses), CALLED not
  reimplemented; every fence/evaluator refusal becomes a TYPED
  ``SystemScheduleRefused`` carrying the closed run-now taxonomy.

SAFETY FENCE: pure unit tests — fakes/monkeypatches only; no DB, no
daemon boot, no subprocess.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import daemon.services.scheduling_service as scheduling_service
from daemon.services.schedule_row_class import (
    CODE_RUN_NOW_BACKOFF,
    CODE_RUN_NOW_CONFIG_DEGRADED,
    CODE_RUN_NOW_LANE_IN_FLIGHT,
    CODE_RUN_NOW_NOT_AUTHORISED,
    CODE_RUN_NOW_NOT_PERMITTED,
    CODE_RUN_NOW_UNAVAILABLE,
    SystemScheduleRefused,
)

SID = "sched-1"


def _agent_row() -> SimpleNamespace:
    return SimpleNamespace(
        source_id=SID,
        name="my-schedule",
        source_type="scheduler",
        status="running",
        enabled=True,
        system_owned=False,
        config={"agent": "ari", "message": "m"},
    )


def _system_row() -> SimpleNamespace:
    return SimpleNamespace(
        source_id=SID,
        name="disk-watchdog-backstop",
        source_type="scheduler",
        status="running",
        enabled=True,
        system_owned=True,
        config={"agent": "ari", "system_key": "disk_watchdog_backstop_v1"},
    )


@pytest.fixture
def env(monkeypatch):
    repo = MagicMock()
    registry = MagicMock()
    monkeypatch.setattr(scheduling_service._deps, "source_repo", repo)
    monkeypatch.setattr(scheduling_service._deps, "source_registry", registry)
    return repo, registry


def _wire_watchdog(monkeypatch, svc):
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.get_disk_watchdog", lambda: svc
    )


# ── AGENT row ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_agent_row_runs_through_the_adapter(env):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=_agent_row())
    adapter = SimpleNamespace(manual_trigger=AsyncMock(return_value="exec-9"))
    registry.get = MagicMock(return_value=adapter)
    out = await scheduling_service.run_schedule_now(SID, caller_agent_id="worker")
    adapter.manual_trigger.assert_awaited_once()
    assert out["owner"] == "agent"
    assert out["execution_id"] == "exec-9"


@pytest.mark.asyncio
async def test_agent_row_without_an_adapter_raises_value_error(env):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=_agent_row())
    registry.get = MagicMock(return_value=None)
    with pytest.raises(ValueError):
        await scheduling_service.run_schedule_now(SID)


@pytest.mark.asyncio
async def test_unknown_schedule_raises_not_found(env):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=None)
    # resolve_label_row also scans → [] via the MagicMock iterable; then
    # get_source_config_by_name returns a MagicMock → _scheduler_row_or_none
    # rejects it (no scheduler type) → not found.
    repo.get_source_config_by_name = MagicMock(return_value=None)
    with pytest.raises(ValueError):
        await scheduling_service.run_schedule_now("nope")


@pytest.mark.asyncio
async def test_cancelled_row_cannot_be_run(env):
    repo, registry = env
    row = _agent_row()
    row.status = "cancelled"
    repo.get_source_config = MagicMock(return_value=row)
    with pytest.raises(ValueError):
        await scheduling_service.run_schedule_now(SID)


# ── SYSTEM row — the fence path ────────────────────────────────────────


@pytest.mark.asyncio
async def test_system_row_without_permission_is_refused_typed(env):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=_system_row())
    with pytest.raises(SystemScheduleRefused) as ei:
        await scheduling_service.run_schedule_now(SID, caller_agent_id="worker")
    assert ei.value.code == CODE_RUN_NOW_NOT_PERMITTED


@pytest.mark.asyncio
async def test_system_row_unarmed_owner_is_refused_typed(env, monkeypatch):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=_system_row())
    _wire_watchdog(monkeypatch, None)
    with pytest.raises(SystemScheduleRefused) as ei:
        await scheduling_service.run_schedule_now(SID, caller_agent_id="ari")
    assert ei.value.code == CODE_RUN_NOW_UNAVAILABLE


@pytest.mark.asyncio
async def test_system_row_dispatched_returns_the_owner_outcome(env, monkeypatch):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=_system_row())
    svc = SimpleNamespace(
        run_now=AsyncMock(
            return_value={"dispatched": True, "lane_ref": "job-1", "verdict": {}}
        )
    )
    _wire_watchdog(monkeypatch, svc)
    out = await scheduling_service.run_schedule_now(
        SID, caller_agent_id="ari", reason="test"
    )
    svc.run_now.assert_awaited_once()
    assert out["owner"] == "system"
    assert out["lane_ref"] == "job-1"
    assert out["dispatched"] is True


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (
            {
                "dispatched": False,
                "refused": "refused by fences: rule 3 (in-flight census): "
                "1 live same-kind lane",
            },
            CODE_RUN_NOW_LANE_IN_FLIGHT,
        ),
        (
            {
                "dispatched": False,
                "refused": "post-void backoff: a retry for this population "
                "is refused until 2026-12-15T20:00:00",
            },
            CODE_RUN_NOW_BACKOFF,
        ),
        (
            {
                "dispatched": False,
                "result": "not authorised: no sustained breach (two-sample "
                "rule unmet)",
            },
            CODE_RUN_NOW_NOT_AUTHORISED,
        ),
        (
            {
                "dispatched": False,
                "result": "config degraded (NEUTRAL): destructive trigger "
                "fail-closed",
            },
            CODE_RUN_NOW_CONFIG_DEGRADED,
        ),
    ],
)
@pytest.mark.asyncio
async def test_system_row_fence_refusals_map_to_typed_codes(
    env, monkeypatch, outcome, expected
):
    repo, registry = env
    repo.get_source_config = MagicMock(return_value=_system_row())
    svc = SimpleNamespace(run_now=AsyncMock(return_value=outcome))
    _wire_watchdog(monkeypatch, svc)
    with pytest.raises(SystemScheduleRefused) as ei:
        await scheduling_service.run_schedule_now(SID, caller_agent_id="ari")
    assert ei.value.code == expected
    # The owner's refusal text is carried in the message.
    assert "REFUSED" in str(ei.value)


@pytest.mark.asyncio
async def test_run_now_never_reimplements_the_fence():
    """Source pin: the service DELEGATES to the owner's run_now; it does
    not call pre_dispatch / dispatch_reclaim_lane directly."""
    import inspect

    src = inspect.getsource(scheduling_service.run_schedule_now)
    assert "svc.run_now(" in src
    assert "pre_dispatch(" not in src
    assert "dispatch_reclaim_lane" not in src
