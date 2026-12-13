"""The SYSTEM-OWNED cancel-refusal unit tests (disk-watchdog commission).

Pins the ``task_schedule_cancel`` protection gate
(``daemon/tools/scheduling.py``): an AGENT caller can NEVER cancel a
``system_owned`` schedule row — the refusal is LOUD (names the Emperor's
ruling and the disk-watchdog hourly backstop as the motivating row) and
terminal (the cancel service is never reached). Normal rows cancel as
before, and the operator path (REST DELETE, which calls the SERVICE
directly) is untouched by the tool layer.

Driven via ``await tool.coroutine(...)`` (house convention, mirrors
``tests/unit/tools/test_scheduling_tools.py``). SAFETY FENCE: pure unit
tests — mocks only, the daemon is NEVER booted and no DB is ever
touched.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.services.scheduling_service import ScheduleCancelResponse
from daemon.tools.scheduling import create_scheduling_tools

CALLER_INSTANCE = "inst-agent-1"
CALLER_AGENT = "worker"



def _row(system_owned: bool) -> SimpleNamespace:
    """The raw SourceConfig-shaped row the source_id path reads."""
    return SimpleNamespace(
        source_id="disk-watchdog-backstop",
        name="disk-watchdog-backstop",
        source_type="scheduler",
        status="running",
        system_owned=system_owned,
    )


@pytest.fixture
def tool_env():
    """The four tools bound to a mocked service + source repo."""
    service = MagicMock()
    service.create_schedule = AsyncMock(return_value=None)
    service.list_schedules = AsyncMock(return_value=[])
    service.cancel_schedule = AsyncMock(return_value=None)
    service.update_schedule = AsyncMock(return_value=None)
    service.get_schedule = AsyncMock(return_value=None)
    repo = MagicMock()
    # The source_id path reads the raw row via the repo — default: no
    # row (unknown id; the cancel service then raises not-found).
    repo.get_source_config = MagicMock(return_value=None)
    tools = create_scheduling_tools(
        service,
        source_repo=repo,
        current_instance_id=CALLER_INSTANCE,
        agent_id=CALLER_AGENT,
    )
    by_name = {t.name: t for t in tools}
    assert "task_schedule_cancel" in by_name
    return by_name, service, repo


class TestAgentCancelRefusesSystemOwned:
    """The Emperor's ruling: an agent cancel of the critical disk lane
    in one call must be IMPOSSIBLE."""

    @pytest.mark.asyncio
    async def test_cancel_by_source_id_refuses_system_owned(self, tool_env):
        tools, service, repo = tool_env
        repo.get_source_config = MagicMock(return_value=_row(system_owned=True))
        result = await tools["task_schedule_cancel"].coroutine(
            source_id="disk-watchdog-backstop"
        )
        assert isinstance(result, str), f"expected refusal string, got {result!r}"
        assert result.startswith("ERROR:")
        # LOUD — names the ruling, the protection, and the motivating row.
        assert "SYSTEM-OWNED" in result
        assert "Emperor" in result
        assert "disk-watchdog" in result
        assert "NOT agent-cancellable" in result
        # The cancel service was NEVER reached.
        service.cancel_schedule.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cancel_by_label_refuses_system_owned(self, tool_env):
        tools, service, repo = tool_env
        row = SimpleNamespace(
            source_id="disk-watchdog-backstop",
            name="disk-watchdog-backstop",
            source_type="scheduler",
            status="running",
            system_owned=True,
        )
        repo.get_source_config_by_name = MagicMock(return_value=row)
        result = await tools["task_schedule_cancel"].coroutine(
            label="disk-watchdog-backstop"
        )
        assert isinstance(result, str), f"expected refusal string, got {result!r}"
        assert result.startswith("ERROR:")
        assert "SYSTEM-OWNED" in result
        assert "Emperor" in result
        assert "disk-watchdog" in result
        service.cancel_schedule.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_refusal_never_raises(self, tool_env):
        """House rule: tools NEVER raise — the refusal is an echo."""
        tools, service, repo = tool_env
        repo.get_source_config = MagicMock(return_value=_row(system_owned=True))
        try:
            result = await tools["task_schedule_cancel"].coroutine(
                source_id="disk-watchdog-backstop"
            )
        except Exception as exc:  # pragma: no cover — the assert below fires
            pytest.fail(f"the refusal RAISED: {exc!r}")
        assert isinstance(result, str)


class TestNormalRowsStillCancel:
    """Preserved behavior: non-system rows cancel exactly as before."""

    @pytest.mark.asyncio
    async def test_cancel_by_source_id_normal_row_proceeds(self, tool_env):
        tools, service, repo = tool_env
        repo.get_source_config = MagicMock(return_value=_row(system_owned=False))
        service.cancel_schedule = AsyncMock(
            return_value=ScheduleCancelResponse(
                source_id="disk-watchdog-backstop",
                status="cancelled",
                cancelled_at="2026-12-13T17:00:00+00:00",
                last_execution_id="exec-1",
            )
        )
        result = await tools["task_schedule_cancel"].coroutine(
            source_id="disk-watchdog-backstop"
        )
        assert not isinstance(result, str), f"unexpected error: {result}"
        assert result["status"] == "cancelled"
        service.cancel_schedule.assert_awaited_with("disk-watchdog-backstop")

    @pytest.mark.asyncio
    async def test_cancel_by_label_normal_row_proceeds(self, tool_env):
        tools, service, repo = tool_env
        row = SimpleNamespace(
            source_id="morning-briefing",
            name="morning-briefing",
            source_type="scheduler",
            status="running",
            system_owned=False,
        )
        repo.get_source_config_by_name = MagicMock(return_value=row)
        service.cancel_schedule = AsyncMock(
            return_value=ScheduleCancelResponse(
                source_id="morning-briefing",
                status="cancelled",
                cancelled_at="2026-12-13T17:00:00+00:00",
                last_execution_id=None,
            )
        )
        result = await tools["task_schedule_cancel"].coroutine(
            label="morning-briefing"
        )
        assert not isinstance(result, str), f"unexpected error: {result}"
        assert result["source_id"] == "morning-briefing"
        assert result["label"] == "morning-briefing"
        service.cancel_schedule.assert_awaited_with("morning-briefing")

    @pytest.mark.asyncio
    async def test_legacy_magicmock_row_is_not_refused(self, tool_env):
        """A test-double row (MagicMock attrs are truthy but NOT the
        flag) must NOT trip the gate — the strict ``is True`` check."""
        tools, service, repo = tool_env
        row = MagicMock(source_id="legacy-1", name="legacy-1")
        # system_owned resolves to a MagicMock (truthy) — NOT a real True.
        assert row.system_owned is not True
        repo.get_source_config_by_name = MagicMock(return_value=row)
        service.cancel_schedule = AsyncMock(
            return_value=ScheduleCancelResponse(
                source_id="legacy-1",
                status="cancelled",
                cancelled_at="2026-12-13T17:00:00+00:00",
                last_execution_id=None,
            )
        )
        result = await tools["task_schedule_cancel"].coroutine(label="legacy-1")
        assert not isinstance(result, str), f"unexpected refusal: {result}"
        service.cancel_schedule.assert_awaited_once()


class TestOperatorPathUntouched:
    """The operator/non-agent path (REST DELETE → the SERVICE's
    cancel_schedule directly) has NO tool-layer gate — the service
    remains callable for any row."""

    @pytest.mark.asyncio
    async def test_service_cancel_removes_the_gate(self, tool_env):
        """The tool layer refuses; the SERVICE (what REST calls) is a
        different seam and stays reachable — pinned by driving the
        service mock directly."""
        tools, service, repo = tool_env
        service.cancel_schedule = AsyncMock(
            return_value=ScheduleCancelResponse(
                source_id="disk-watchdog-backstop",
                status="cancelled",
                cancelled_at="2026-12-13T17:00:00+00:00",
                last_execution_id=None,
            )
        )
        result = await service.cancel_schedule("disk-watchdog-backstop")
        assert result.status == "cancelled"
        # And the TOOL's refusal exists independently of the service's
        # reachability:
        repo.get_source_config = MagicMock(return_value=_row(system_owned=True))
        refused = await tools["task_schedule_cancel"].coroutine(
            source_id="disk-watchdog-backstop"
        )
        assert isinstance(refused, str)
        assert "SYSTEM-OWNED" in refused
