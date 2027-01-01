"""The schedule FIRE-CONDITION update channel — the acceptance legs.

WHAT THIS PINS
--------------
A schedule's fire CONDITION could be CREATED but never CHANGED through any
first-class, agent-visible channel.  This file pins the FIXED surface: the
condition has a FIRST-CLASS update channel on all three surfaces (the agent
tool / the canonical service payload / the REST request model), it routes
into ONE validation path, the VERB derivation fences a condition edit as the
condition-edit family (not the looser update family), and the agent-visible
projection carries the new condition back.

THE TEN ACCEPTANCE LEGS (each RED on the pre-fix tree, GREEN post-fix)
-----------------------------------------------------------------------
(a) set threshold 3 -> 1 on an AGENT-OWNED row through the AGENT TOOL and
    read it back through the AGENT-VISIBLE projection -> shows 1;
(b) an INVALID condition is REFUSED with the typed ``condition_`` code and
    the row is UNCHANGED (NO write happened);
(c) the pre-fix tree CANNOT do it at all (the tool input schema and the
    service payload carry no condition channel);
(d) a condition that was null stays null when the field is OMITTED;
(e) a pre-existing non-null condition is UNCHANGED when the field is OMITTED;
(f) a condition edit on a SYSTEM row (config carries a ``system_key``) is
    REFUSED with the typed ``SYSTEM_SCHEDULE_CONDITION_EDIT`` code and the
    row is UNCHANGED — the REST path's refusal still holds, so the agent
    tool is NOT a hole around it;
(g) RE-ARM: after a condition update the RUNNING ADAPTER holds the new
    condition (REST evicts -> rewrites -> rebuilds; service receipt
    carries the re-arm outcome; a failed re-arm leaves the gate on the
    old condition);
(h) DURABILITY ACROSS THE SEEDER — the boot seeder's convergence path never
    adopts an agent-owned row (no ``system_key`` ⇒ ``find_system_row`` does
    not match it), so a tool-written condition SURVIVES;
(i) THE PROJECTION MUST STOP LYING: a system-owned row's condition is
    CODE-OWNED (read-only) and the owner is NAMED;
(j) ``_update_verb`` yields ``VERB_CONDITION_EDIT`` for a condition edit.

PLUS the supporting pins: the verb derivation, the verb-policy + operator
override verification, the REST first-class channel (typed 400, precedence,
omitted/explicit-null semantics) and the read-back tier.

HARNESS (hermetic)
------------------
A dict-backed fake repository (NO database anywhere), the REAL
``daemon.services.scheduling_service`` module wired through ``configure()``,
the REAL ``daemon.tools.scheduling`` tools, and a fake source registry whose
adapter builder RECORDS the condition each rebuild would arm.  The adapter
recorder is what makes the "the agent-tool path re-arms the adapter, the
REST path does not" difference observable.

The fixture is AGENT-OWNED: its config carries NO ``system_key``.  The LIVE
system row (``b8f04a35-035b-4645-8351-7cdfc41d3fc6``) is NEVER read, never
written and never asserted on — another lane owns it.

SAFETY FENCE: pure unit tests — no daemon boot, no DB, no network, no
systemctl, no live-shaped path.  The POSTGRES_* / DATABASE_URL environment
is scrubbed PER-VARIABLE (the ``env -u POSTGRES_*`` glob idiom is a SILENT
NO-OP in bash) at import time and re-applied per test.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Hermetic env scrub — PER-VARIABLE (a family glob is a silent no-op).
# ---------------------------------------------------------------------------
_SCRUB_ENV_NAMES = (
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "DATABASE_URL",
    "DATABASE_URL_POSTGRES",
    "POSTGRES_URL",
    "ENSEMBLE_DB_DSN",
)

for _name in _SCRUB_ENV_NAMES:
    os.environ.pop(_name, None)


@pytest.fixture(autouse=True)
def _hermetic_db_env(monkeypatch):
    """Re-apply the per-variable DB scrub for the duration of every test."""
    for _name in _SCRUB_ENV_NAMES:
        monkeypatch.delenv(_name, raising=False)


# ---------------------------------------------------------------------------
# The fake repository (dict-backed; NO database anywhere)
# ---------------------------------------------------------------------------
class _FakeRow:
    """A ``source_configs`` row double (the attribute surface only)."""

    def __init__(
        self,
        source_id: str,
        source_type: str,
        name: str,
        config: dict[str, Any],
        *,
        enabled: bool = True,
        autostart: bool = True,
        status: str = "running",
        system_owned: bool = False,
    ) -> None:
        self.source_id = source_id
        self.source_type = source_type
        self.name = name
        self.config = config
        self.credentials = None
        self.enabled = enabled
        self.autostart = autostart
        self.status = status
        self.system_owned = system_owned
        self.error_message = None
        self.created_at = "2027-01-01T00:00:00+00:00"
        self.updated_at = "2027-01-01T00:00:00+00:00"


class _FakeRepo:
    """In-memory source repository double.

    Mirrors the call shapes the service, the router and the boot seeder use:
    ``create_source_config`` (positional, 8 args incl. ``system_owned``),
    ``update_source_config`` (the service calls it POSITIONALLY, the router
    and the seeder call it with kwargs), ``update_source_status``,
    ``cancel_source_config``, ``get_source_config``,
    ``get_source_config_by_name``, ``list_source_configs`` (paged),
    ``get_latest_execution``.
    """

    def __init__(self) -> None:
        self.rows: dict[str, _FakeRow] = {}
        self.update_calls: list[dict[str, Any]] = []
        self.create_calls: list[dict[str, Any]] = []
        self._counter = 0

    # -- writes -------------------------------------------------------------
    def create_source_config(
        self,
        source_type: str,
        name: str,
        config: dict[str, Any],
        credentials: Any = None,
        enabled: bool = True,
        autostart: bool = True,
        source_id: str | None = None,
        system_owned: bool = False,
    ) -> _FakeRow:
        self._counter += 1
        row = _FakeRow(
            source_id=source_id or f"src-{self._counter}",
            source_type=source_type,
            name=name,
            config=config,
            enabled=enabled,
            autostart=autostart,
            status="stopped",
            system_owned=system_owned,
        )
        self.rows[row.source_id] = row
        self.create_calls.append(
            {"source_id": row.source_id, "config": dict(config), "name": name}
        )
        return row

    def update_source_config(
        self,
        source_id: str,
        source_type: str | None = None,
        name: str | None = None,
        config: dict[str, Any] | None = None,
        credentials: Any = None,
        enabled: bool | None = None,
        autostart: bool | None = None,
        system_owned: bool | None = None,
    ) -> _FakeRow | None:
        self.update_calls.append(
            {
                "source_id": source_id,
                "name": name,
                "config": dict(config) if isinstance(config, dict) else config,
                "enabled": enabled,
            }
        )
        row = self.rows.get(source_id)
        if row is None:
            return None
        if source_type is not None:
            row.source_type = source_type
        if name is not None:
            row.name = name
        if config is not None:
            row.config = config
        if credentials is not None:
            row.credentials = credentials
        if enabled is not None:
            row.enabled = enabled
        if autostart is not None:
            row.autostart = autostart
        return row

    def update_source_status(self, source_id: str, status: str, error_message: Any = None):
        row = self.rows.get(source_id)
        if row is not None:
            row.status = status
        return row

    def cancel_source_config(self, source_id: str):
        row = self.rows.get(source_id)
        if row is None:
            return None
        row.status = "cancelled"
        row.enabled = False
        return row

    # -- reads --------------------------------------------------------------
    def get_source_config(self, source_id: str) -> _FakeRow | None:
        return self.rows.get(source_id)

    def get_source_config_by_name(self, name: str) -> _FakeRow | None:
        for row in self.rows.values():
            if row.name == name:
                return row
        return None

    def list_source_configs(
        self,
        source_type: str | None = None,
        status: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[_FakeRow]:
        # Honour the page contract: a SHORT page ends the caller's scan.
        return list(self.rows.values())[offset : offset + limit]

    def get_latest_execution(self, schedule_id: str) -> None:
        return None


class _FakeAdapter:
    """A registered-adapter double (the evict path drains it)."""

    def __init__(self, source_id: str) -> None:
        self.source_id = source_id
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


def _build_real_adapter(row: Any) -> Any:
    """Build a REAL ``SchedulerAdapter`` from a row — the adapter's OWN
    captured ``_condition`` is the assertion surface of leg (g).

    ``SchedulerAdapter`` parses the ``condition`` block ONCE, at
    construction (``daemon/sources/adapters/scheduler.py``), and never
    re-reads it at fire time — so the adapter object IS the gate.  The
    harness builds it exactly the way the production registry does (from
    the row's persisted config), so the leg asserts against the real
    parse, not a stand-in.
    """
    from daemon.sources.adapters.scheduler import SchedulerAdapter
    from daemon.sources.base import SourceConfig

    async def _on_message(_msg: Any) -> None:
        return None

    config = SourceConfig(
        source_id=getattr(row, "source_id", "?"),
        source_type=getattr(row, "source_type", "scheduler"),
        name=getattr(row, "name", "?"),
        config=dict(getattr(row, "config", None) or {}),
        credentials=None,
        enabled=bool(getattr(row, "enabled", True)),
    )
    return SchedulerAdapter(config, _on_message)


class _FakeRegistry:
    """The source registry double.

    ``_create_adapter_from_config`` builds a REAL ``SchedulerAdapter`` from
    the row's persisted config (the way the production registry does) and
    RECORDS it — the adapter's own captured ``_condition`` is the
    assertion surface of leg (g): "the row reads new" and "the RUNNING
    adapter enforces the new condition" are DIFFERENT facts, and only the
    second one is the gate.

    ``fail_rebuild`` makes the builder raise (the re-arm FAILED state);
    ``broken`` makes the registry itself unreadable (``get`` raises — the
    evict FAILED state).
    """

    def __init__(self) -> None:
        self.adapters: dict[str, Any] = {}
        self.built: list[Any] = []
        self.rebuilt_conditions: list[Any] = []
        self.rebuilt_source_ids: list[str] = []
        self.registered: list[Any] = []
        self.started: list[str] = []
        self.fail_rebuild = False
        self.broken = False
        self.evicted: list[str] = []

    def get(self, source_id: str) -> Any:
        if self.broken:
            raise RuntimeError("test harness: the registry is unreadable")
        return self.adapters.get(source_id)

    def unregister(self, source_id: str) -> None:
        self.evicted.append(source_id)
        self.adapters.pop(source_id, None)
        return None

    async def _create_adapter_from_config(self, row: Any) -> Any:
        config = getattr(row, "config", None) or {}
        self.rebuilt_source_ids.append(getattr(row, "source_id", "?"))
        self.rebuilt_conditions.append(config.get("condition"))
        if self.fail_rebuild:
            raise RuntimeError("test harness: the adapter builder failed")
        adapter = _build_real_adapter(row)
        self.built.append(adapter)
        return adapter

    def register(self, adapter: Any) -> None:
        self.registered.append(adapter)
        self.adapters[getattr(adapter, "source_id", "?")] = adapter

    async def start_adapter(self, source_id: str) -> bool:
        self.started.append(source_id)
        return True


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
AGENT_SOURCE_ID = "agent-owned-cond-1"
SYSTEM_SOURCE_ID = "system-owned-cond-1"

_BASE_CONFIG: dict[str, Any] = {
    "agent": "ari",
    "message": "check the gauge",
    "recurrence": "daily",
    "schedule": "0 6 * * *",
    "timezone": "UTC",
    "local_time": "06:00",
    "instance_mode": "new_instance",
    "project_id": "default",
}

_VALID_CONDITION: dict[str, Any] = {
    "type": "metric",
    "metric": "ensemble_disk_watchdog_sustained_breach",
    "op": "gte",
    "threshold": 3,
    "on_no_data": "closed",
}


def _agent_config(**extra: Any) -> dict[str, Any]:
    return {**_BASE_CONFIG, **extra}


@pytest.fixture
def repo() -> _FakeRepo:
    return _FakeRepo()


@pytest.fixture
def registry() -> _FakeRegistry:
    return _FakeRegistry()


@pytest.fixture
def agent_row(repo: _FakeRepo) -> _FakeRow:
    """An AGENT-OWNED row (NO ``system_key``) that carries a condition."""
    row = _FakeRow(
        AGENT_SOURCE_ID,
        "scheduler",
        "agent-owned-cond",
        _agent_config(condition=dict(_VALID_CONDITION)),
    )
    repo.rows[row.source_id] = row
    return row


@pytest.fixture
def agent_row_without_condition(repo: _FakeRepo) -> _FakeRow:
    """An AGENT-OWNED row with NO condition at all."""
    row = _FakeRow(
        AGENT_SOURCE_ID, "scheduler", "agent-owned-cond", _agent_config()
    )
    repo.rows[row.source_id] = row
    return row


@pytest.fixture
def system_row(repo: _FakeRepo) -> _FakeRow:
    """A SYSTEM-OWNED row (its config carries a ``system_key``)."""
    row = _FakeRow(
        SYSTEM_SOURCE_ID,
        "scheduler",
        "system-owned-cond",
        _agent_config(
            system_key="test_system_key_cond",
            condition=dict(_VALID_CONDITION),
        ),
        system_owned=True,
    )
    repo.rows[row.source_id] = row
    return row


@pytest.fixture(autouse=True)
def _wired_service(repo: _FakeRepo, registry: _FakeRegistry):
    """Wire the REAL scheduling-service singleton to the fakes.

    Snapshots and restores the module-level ``_deps`` singleton so the
    module's process-wide state is left exactly as found.
    """
    from daemon.services import scheduling_service as svc

    saved = (
        svc._deps.source_repo,
        svc._deps.source_registry,
        svc._deps.project_repository,
    )
    svc.configure(source_repo=repo, source_registry=registry)
    svc._source_locks = {}
    yield
    (
        svc._deps.source_repo,
        svc._deps.source_registry,
        svc._deps.project_repository,
    ) = saved


@pytest.fixture
def tools(repo: _FakeRepo, registry: _FakeRegistry):
    """The REAL agent tools, bound to the REAL service module."""
    from daemon.services import scheduling_service as svc
    from daemon.tools.scheduling import create_scheduling_tools

    built = create_scheduling_tools(
        svc,
        source_repo=repo,
        current_instance_id="inst-cond-edit",
        agent_id="ari",
    )
    return {t.name: t for t in built}


@pytest.fixture
def manager(repo: _FakeRepo, registry: _FakeRegistry):
    """The InstanceManager double the REST router reads from app state."""
    from daemon.services import scheduling_service as svc

    mgr = SimpleNamespace()
    mgr.is_write_paused = False
    mgr._source_repository = repo
    mgr.source_registry = registry
    mgr.scheduling_service = svc
    return mgr


@pytest.fixture
def client(manager):
    """A FastAPI app carrying ONLY the schedules router."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from daemon.routers.schedules import router as schedules_router

    application = FastAPI()
    application.include_router(schedules_router, prefix="/api")
    application.state.manager = manager
    return TestClient(application)


# ---------------------------------------------------------------------------
# (c) THE PRE-FIX TREE CANNOT DO IT AT ALL
# ---------------------------------------------------------------------------
class TestTheChannelExists:
    """LEG (c) — the pre-fix tree CANNOT do it at all."""

    def test_the_agent_tool_input_schema_carries_a_condition(self):
        """LEG (c): the tool's args_schema has BOTH condition channels."""
        from daemon.tools.scheduling import TaskScheduleUpdateInput

        fields = TaskScheduleUpdateInput.model_fields
        assert "condition" in fields, (
            "the agent tool's input schema has NO condition channel — the "
            "pre-fix tree cannot set a condition at all"
        )
        assert "clear_condition" in fields, (
            "the agent tool's input schema has NO clear channel — the "
            "pre-fix tree cannot CLEAR a condition at all"
        )

    def test_the_canonical_service_payload_carries_a_condition(self):
        """LEG (c): the canonical payload has the condition channel."""
        from daemon.services.scheduling_service import ScheduleUpdatePayload

        assert "condition" in ScheduleUpdatePayload.model_fields

    def test_the_rest_request_model_carries_a_condition(self):
        """LEG (c): the REST request model has the first-class channel."""
        from daemon.models.schedule import ScheduleUpdate

        assert "condition" in ScheduleUpdate.model_fields

    def test_the_service_payload_distinguishes_omitted_from_explicit_null(self):
        """The OMITTED-vs-EXPLICIT-NULL mechanism is ``model_fields_set``."""
        from daemon.services.scheduling_service import ScheduleUpdatePayload

        omitted = ScheduleUpdatePayload()
        explicit_null = ScheduleUpdatePayload(condition=None)
        set_block = ScheduleUpdatePayload(condition=dict(_VALID_CONDITION))

        assert "condition" not in omitted.model_fields_set
        assert "condition" in explicit_null.model_fields_set
        assert explicit_null.condition is None
        assert "condition" in set_block.model_fields_set


# ---------------------------------------------------------------------------
# (a) SET A THRESHOLD THROUGH THE AGENT TOOL AND READ IT BACK
# ---------------------------------------------------------------------------
class TestAgentToolSetsAndReadsBack:
    """LEG (a) — set a condition through the agent tool, read it back."""

    @pytest.mark.asyncio
    async def test_leg_a_threshold_3_to_1_is_read_back_through_the_list(
        self, tools, repo, agent_row
    ):
        """LEG (a): the agent tool sets threshold 1; the LIST projection
        shows 1 (the agent-visible read-back)."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["condition"]["threshold"] == 1

        listed = await tools["task_schedule_list"].coroutine()
        assert not isinstance(listed, str), f"unexpected error string: {listed}"
        item = next(
            s for s in listed["schedules"] if s["source_id"] == AGENT_SOURCE_ID
        )
        assert item["condition"]["threshold"] == 1, (
            "the agent-visible list projection did not carry the NEW "
            "condition"
        )
        assert item["condition_summary"] == (
            "metric ensemble_disk_watchdog_sustained_breach gte 1 "
            "(on_no_data=closed)"
        )

    @pytest.mark.asyncio
    async def test_the_agent_tool_path_re_arms_the_adapter_with_the_new_condition(
        self, tools, repo, agent_row, registry
    ):
        """The AGENT-TOOL path rebuilds the adapter — the new condition is
        what the rebuilt adapter would arm (the write is NOT inert)."""
        await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert registry.rebuilt_conditions, (
            "the service did not rebuild the adapter — the condition edit "
            "would be inert"
        )
        assert registry.rebuilt_conditions[-1]["threshold"] == 1

    @pytest.mark.asyncio
    async def test_the_list_projection_reads_the_DB_tier(self, tools, repo, agent_row):
        """The WRITE tier == the READ tier: the projection reads the DB
        (``source_configs.config`` jsonb), not a code constant."""
        from daemon.services.scheduling_service import condition_summary

        await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        stored = repo.rows[AGENT_SOURCE_ID].config["condition"]
        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == AGENT_SOURCE_ID
        )
        assert item["condition"] == stored, (
            "the projection does not read the DB tier — the write tier and "
            "the read tier have diverged"
        )
        assert item["condition_summary"] == condition_summary(stored)

    @pytest.mark.asyncio
    async def test_the_tool_clear_channel_removes_the_stored_condition(
        self, tools, repo, agent_row
    ):
        """The tool can CLEAR a gate (not only set one)."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID, clear_condition=True
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert "condition" not in repo.rows[AGENT_SOURCE_ID].config
        assert result["condition"] is None

    @pytest.mark.asyncio
    async def test_the_tool_refuses_condition_together_with_clear_condition(
        self, tools, repo, agent_row
    ):
        """The two channels are mutually exclusive — never a silent pick."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition=dict(_VALID_CONDITION),
            clear_condition=True,
        )
        assert isinstance(result, str)
        assert result.startswith("ERROR:")
        assert "mutually exclusive" in result
        assert repo.rows[AGENT_SOURCE_ID].config["condition"] == _VALID_CONDITION


# ---------------------------------------------------------------------------
# LEG (g) — RE-ARM: after a REST `condition` update, THE RUNNING ADAPTER
# HOLDS THE NEW CONDITION.
#
# The assertion is against the ADAPTER, not the row: the adapter's captured
# ``self._condition`` (parsed ONCE at construction) IS the gate.  The
# harness builds a REAL ``SchedulerAdapter`` from the row's persisted
# config — the way the production registry does — so the leg asserts the
# real parse, not a stand-in.
# ---------------------------------------------------------------------------
class TestLegGRearmTheRunningAdapterHoldsTheNewCondition:
    def test_leg_g_the_rest_path_re_arms_the_running_adapter(
        self, client, repo, agent_row, registry
    ):
        """LEG (g) — the REST path: the RUNNING adapter holds the NEW
        condition after the update."""
        # THE NEGATIVE CONTROL (before): the adapter that is running NOW
        # holds the OLD condition — so the after-assertion cannot pass
        # vacuously (it is not reading a condition that was always there).
        running = _build_real_adapter(agent_row)
        registry.register(running)
        assert running._condition is not None, (
            "the harness's adapter did not parse the condition at all — the "
            "leg would be vacuous"
        )
        assert running._condition.threshold == 3.0, (
            f"the negative control is broken: the running adapter holds "
            f"{running._condition.threshold!r}, expected the OLD 3.0"
        )
        assert running._condition.raw == _VALID_CONDITION

        new_condition = {**_VALID_CONDITION, "threshold": 1}
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}", json={"condition": new_condition}
        )
        assert resp.status_code == 200, resp.text

        # THE ADAPTER (the gate): the one the route re-built, registered and
        # started — it holds the NEW condition.
        armed = registry.adapters[AGENT_SOURCE_ID]
        assert armed is not running, (
            "the route did not replace the running adapter — the OLD gate "
            "would still be enforcing the OLD condition"
        )
        assert armed._condition is not None
        assert armed._condition.threshold == 1.0, (
            f"the RUNNING adapter holds threshold "
            f"{armed._condition.threshold!r}, expected the NEW 1.0"
        )
        assert armed._condition.raw == new_condition
        # The evicted adapter still holds the OLD condition (it was
        # REPLACED, never mutated) — the row and the gate were different
        # objects all along.
        assert running._condition.threshold == 3.0

    @pytest.mark.asyncio
    async def test_leg_g_the_service_path_receipt_and_the_running_adapter_agree(
        self, tools, repo, agent_row, registry
    ):
        """LEG (g) — the SERVICE path: the receipt carries the re-arm
        outcome AND the running adapter holds the new condition."""
        running = _build_real_adapter(agent_row)
        registry.register(running)
        assert running._condition.threshold == 3.0  # the negative control

        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "rebuilt_and_started"
        armed = registry.adapters[AGENT_SOURCE_ID]
        assert armed is not running
        assert armed._condition.threshold == 1.0
        assert armed._condition.raw == {**_VALID_CONDITION, "threshold": 1}

    @pytest.mark.asyncio
    async def test_leg_g_a_failed_rearm_leaves_the_running_gate_on_the_old_condition(
        self, tools, repo, agent_row, registry
    ):
        """LEG (g), failure case: "saved" is not "in force" — when the
        re-arm FAILS the receipt says so AND the running adapter still
        holds the OLD condition (the row is written, the gate is not
        moved)."""
        running = _build_real_adapter(agent_row)
        registry.register(running)
        registry.fail_rebuild = True

        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "rearm_failed"
        assert result["last_rearmed_at"] is None, (
            "a failed re-arm stamped a 'last re-armed at' — it implies a "
            "re-arm that did not occur"
        )
        # The gate did NOT move to the new condition: the old adapter was
        # EVICTED and the rebuild failed, so NO adapter holds the new
        # condition (the schedule has no running gate until the next boot).
        assert registry.evicted == [AGENT_SOURCE_ID]
        assert registry.adapters.get(AGENT_SOURCE_ID) is None
        assert running._condition.threshold == 3.0
        # ...but the ROW was written (the write is durable; the gate is not).
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 1


# ---------------------------------------------------------------------------
# LEG (i) — THE PROJECTION MUST STOP LYING: a system-owned row's condition
# is CODE-OWNED (read-only) and the owner is NAMED.
# ---------------------------------------------------------------------------
class TestLegITheProjectionStopsLying:
    @pytest.mark.asyncio
    async def test_leg_i_a_system_row_condition_is_marked_code_owned(
        self, tools, repo
    ):
        """LEG (i): the agent-visible projection marks a ``system_key``-
        bearing row's condition CODE-OWNED and NAMES the owner (the
        registry member)."""
        from daemon.services.system_schedules.registry import (
            DISK_WATCHDOG_BACKSTOP,
        )

        repo.rows[SYSTEM_SOURCE_ID] = _FakeRow(
            SYSTEM_SOURCE_ID,
            "scheduler",
            DISK_WATCHDOG_BACKSTOP.label,
            _agent_config(
                system_key=DISK_WATCHDOG_BACKSTOP.key,
                condition=dict(_VALID_CONDITION),
            ),
            system_owned=True,
        )

        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == SYSTEM_SOURCE_ID
        )
        assert item["condition_code_owned"] is True, (
            "the projection renders a system row's condition like any other "
            "— the operator reads a gate that is not in force"
        )
        assert item["condition_code_owner"], (
            "the code-owned marker does not NAME the owner"
        )
        assert DISK_WATCHDOG_BACKSTOP.key in item["condition_code_owner"]
        assert DISK_WATCHDOG_BACKSTOP.owner in item["condition_code_owner"]

    @pytest.mark.asyncio
    async def test_leg_i_an_agent_row_renders_normally(self, tools, repo, agent_row):
        """LEG (i): an agent-owned row renders NORMALLY (no code-owned
        marker, no owner)."""
        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == AGENT_SOURCE_ID
        )
        assert item["condition_code_owned"] is False
        assert item["condition_code_owner"] is None

    @pytest.mark.asyncio
    async def test_leg_i_the_resolution_fails_soft_and_names_the_system_key(
        self, tools, repo, system_row
    ):
        """LEG (i): a ``system_key`` that is NOT a registry member still gets
        a NAMED owner (the key itself) — never a bare "cannot"."""
        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == SYSTEM_SOURCE_ID
        )
        assert item["condition_code_owned"] is True
        assert item["condition_code_owner"]
        assert "test_system_key_cond" in item["condition_code_owner"]
        assert "cannot" not in item["condition_code_owner"].lower()

    def test_the_code_owner_resolution_fails_soft_when_the_registry_is_unreadable(
        self, monkeypatch
    ):
        """The resolution FAILS SOFT: an unreadable registry names the
        ``system_key`` itself — never a bare "cannot"."""
        import daemon.services.system_schedules as pkg

        class _Broken:
            def __getattr__(self, _name: str) -> Any:
                raise RuntimeError("registry unreadable")

        monkeypatch.setattr(pkg, "registry", _Broken())
        from daemon.services.scheduling_service import condition_code_owner

        note = condition_code_owner("some_system_key")
        assert "some_system_key" in note
        assert "cannot" not in note.lower()


# ---------------------------------------------------------------------------
# LEG (f) STRENGTHENED — the refusal names the CODE OWNER and the column
# is UNCHANGED BYTE-FOR-BYTE.
# ---------------------------------------------------------------------------
class TestLegFTheRefusalNamesTheCodeOwner:
    @pytest.mark.asyncio
    async def test_leg_f_the_refusal_names_the_code_owner_and_the_column_is_unchanged(
        self, tools, repo
    ):
        """LEG (f), strengthened: the typed code stays, the refusal NAMES
        THE CODE OWNER (the registry member), and the stored column is
        UNCHANGED BYTE-FOR-BYTE."""
        import json

        from daemon.services.system_schedules.registry import (
            DISK_WATCHDOG_BACKSTOP,
        )

        repo.rows[SYSTEM_SOURCE_ID] = _FakeRow(
            SYSTEM_SOURCE_ID,
            "scheduler",
            DISK_WATCHDOG_BACKSTOP.label,
            _agent_config(
                system_key=DISK_WATCHDOG_BACKSTOP.key,
                condition=dict(_VALID_CONDITION),
            ),
            system_owned=True,
        )
        before = json.dumps(
            repo.rows[SYSTEM_SOURCE_ID].config, sort_keys=True
        ).encode("utf-8")

        result = await tools["task_schedule_update"].coroutine(
            source_id=SYSTEM_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert isinstance(result, str)
        assert "SYSTEM_SCHEDULE_CONDITION_EDIT" in result
        assert DISK_WATCHDOG_BACKSTOP.key in result, (
            f"the refusal does not NAME the code owner: {result!r}"
        )
        assert DISK_WATCHDOG_BACKSTOP.owner in result
        assert "cannot" not in result.lower(), (
            "the refusal is a bare 'cannot' — the operator is not told whose "
            "gate it is"
        )
        after = json.dumps(
            repo.rows[SYSTEM_SOURCE_ID].config, sort_keys=True
        ).encode("utf-8")
        assert after == before, (
            "the refused edit CHANGED the stored column — it must be "
            "unchanged byte-for-byte"
        )
        assert repo.update_calls == []


# ---------------------------------------------------------------------------
# THE OBSERVABILITY FIELD — "last re-armed at <ts>"
# ---------------------------------------------------------------------------
class TestTheLastRearmedAtField:
    @pytest.mark.asyncio
    async def test_the_receipt_carries_the_time_of_the_re_arm(
        self, tools, repo, agent_row
    ):
        """The receipt carries "last re-armed at <ts>" — the ISO-8601 UTC
        time OF THE RE-ARM."""
        import datetime as _dt

        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "rebuilt_and_started"
        stamp = result["last_rearmed_at"]
        assert stamp, "the receipt carries no 'last re-armed at'"
        parsed = _dt.datetime.fromisoformat(stamp)
        assert parsed.tzinfo is not None, (
            "the re-arm timestamp must carry its timezone"
        )

    @pytest.mark.asyncio
    async def test_no_rearm_means_no_timestamp(self, tools, repo, agent_row):
        """A paused row stamps NO "last re-armed at" — it must never imply a
        re-arm that did not occur."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
            paused=True,
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "not_rearmed_paused"
        assert "paused" in result["rearm_detail"]
        assert result["last_rearmed_at"] is None

    @pytest.mark.asyncio
    async def test_the_timestamp_is_not_persisted_into_the_row_config(
        self, tools, repo, agent_row
    ):
        """The timestamp rides the RECEIPT only — it is NOT written into
        ``source_configs.config``: on a system row such a key is outside
        the registry's drift contract, so the boot seeder would treat it as
        DRIFT and REPAIR IT AWAY."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert result["last_rearmed_at"]
        stored = repo.rows[AGENT_SOURCE_ID].config
        assert not any("rearm" in str(key).lower() for key in stored), (
            f"a re-arm timestamp was persisted into the row config: {stored!r}"
        )


# ---------------------------------------------------------------------------
# R1 — THE RECEIPT MUST NAME THE TIER
# ---------------------------------------------------------------------------
class TestTheReceiptNamesTheTier:
    @pytest.mark.asyncio
    async def test_the_tool_receipt_names_the_agent_row_tier(
        self, tools, repo, agent_row
    ):
        """R1: on an AGENT-OWNED row the receipt names the DB tier."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["condition_tier"] == "row — DB-authoritative, agent-owned"

    @pytest.mark.asyncio
    async def test_the_tool_refusal_names_the_spec_tier(
        self, tools, repo, system_row
    ):
        """R1: on a SYSTEM-OWNED row the refusal names the OWNING SPEC TIER."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=SYSTEM_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert isinstance(result, str)
        assert "SYSTEM_SCHEDULE_CONDITION_EDIT" in result
        assert "CONDITION TIER" in result, (
            f"the refusal does not name the tier: {result!r}"
        )
        assert "the registry spec owns it" in result
        assert "the boot seeder repairs this value" in result


# ---------------------------------------------------------------------------
# R2 — THE RECEIPT CARRIES THE RE-ARM OUTCOME (three states, never a
# boolean that silently lies)
# ---------------------------------------------------------------------------
class TestTheReceiptCarriesTheRearmOutcome:
    @pytest.mark.asyncio
    async def test_the_receipt_reports_rebuilt_and_started(
        self, tools, repo, agent_row
    ):
        """R2: an enabled row — the adapter was rebuilt AND started."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "rebuilt_and_started"
        assert result["rearm_detail"]

    @pytest.mark.asyncio
    async def test_the_receipt_reports_not_rearmed_paused(
        self, tools, repo, agent_row
    ):
        """R2: a PAUSED row that CARRIES a condition — the gate exists but
        the row is paused, so there is no running gate to update."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
            paused=True,
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "not_rearmed_paused"
        assert "paused" in result["rearm_detail"]
        assert result["last_rearmed_at"] is None

    @pytest.mark.asyncio
    async def test_a_no_condition_update_reports_not_applicable(
        self, tools, repo, agent_row
    ):
        """FIX 2 (rev-3): a request that carried NO condition is NOT a gate
        re-arm — the service receipt must not claim 'rebuilt_and_started'.
        ``REARM_NOT_APPLICABLE`` + ``last_rearmed_at=None``."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID, label="renamed"
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "not_applicable"
        assert result["last_rearmed_at"] is None
        assert result["condition_tier"] is None

    @pytest.mark.asyncio
    async def test_the_two_surfaces_agree_for_a_no_condition_write(
        self, client, repo, agent_row
    ):
        """FIX 3 (rev-3): the two surfaces AGREE for the same no-condition
        write — both report ``not_applicable`` / ``None`` tier.  The REST
        surface is the reference; the tool/service is brought into line."""
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}", json={"name": "renamed"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["rearm_status"] == "not_applicable"
        assert resp.json()["condition_tier"] is None
        # The service path (the tool) agrees.
        from daemon.services.scheduling_service import ScheduleUpdatePayload

        svc_result = __import__(
            "asyncio"
        ).get_event_loop().run_until_complete  # not used; below uses await
        # Mirror the REST write through the service path to prove agreement.
        import asyncio as _asyncio

        async def _call():
            from daemon.services import scheduling_service as _svc

            r = await _svc.update_schedule(
                AGENT_SOURCE_ID, ScheduleUpdatePayload(label="renamed")
            )
            return r

        svc_echo = await _call()
        assert svc_echo.rearm_status == "not_applicable"
        assert svc_echo.last_rearmed_at is None

    @pytest.mark.asyncio
    async def test_the_receipt_reports_rearm_failed(
        self, tools, repo, agent_row, registry
    ):
        """R2: a FAILED re-arm is REPORTED, never reported as a success."""
        registry.fail_rebuild = True
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert result["rearm_status"] == "rearm_failed"
        # The ROW still persisted — the write is durable even when the
        # re-arm failed (the schedule starts on the next boot).
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 1

    @pytest.mark.asyncio
    async def test_the_four_rearm_states_are_distinguishable(
        self, tools, repo, agent_row, registry
    ):
        """R2: the four states are DISTINCT values — a single boolean that
        cannot tell them apart does NOT satisfy the leg."""
        states = set()
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        states.add(result["rearm_status"])
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
            paused=True,
        )
        states.add(result["rearm_status"])
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 3},
            paused=False,
        )
        states.add(result["rearm_status"])
        registry.fail_rebuild = True
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 2},
        )
        states.add(result["rearm_status"])
        registry.fail_rebuild = False
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID,
            label="renamed-for-na",
        )
        states.add(result["rearm_status"])
        assert states == {
            "rebuilt_and_started",
            "not_rearmed_paused",
            "rearm_failed",
            "not_applicable",
        }


# ---------------------------------------------------------------------------
# R4 — THE PRIORITY THE WRITE PATH COULD SET IS NOW VISIBLE
# ---------------------------------------------------------------------------
class TestTheProjectionCarriesThePriority:
    @pytest.mark.asyncio
    async def test_the_priority_the_tool_wrote_is_visible_in_the_list(
        self, tools, repo, agent_row
    ):
        """R4: the write path could always set ``config["priority"]``; the
        projection could NEVER show it.  Now it can."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID, priority=7
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert repo.rows[AGENT_SOURCE_ID].config["priority"] == 7

        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == AGENT_SOURCE_ID
        )
        assert item["priority"] == 7, (
            "the projection does not carry the priority the write path set — "
            "a write nobody can verify"
        )

    @pytest.mark.asyncio
    async def test_the_projection_reads_the_stored_priority(
        self, tools, repo, agent_row
    ):
        """R4: the projection reads the STORED value (the DB tier)."""
        repo.rows[AGENT_SOURCE_ID].config["priority"] = 3
        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == AGENT_SOURCE_ID
        )
        assert item["priority"] == 3

    @pytest.mark.asyncio
    async def test_a_malformed_stored_priority_renders_as_none(
        self, tools, repo, agent_row
    ):
        """R4: a malformed stored value (the free-form REST config write can
        plant a string) must not raise inside the projection."""
        repo.rows[AGENT_SOURCE_ID].config["priority"] = "not-a-number"
        listed = await tools["task_schedule_list"].coroutine()
        item = next(
            s for s in listed["schedules"] if s["source_id"] == AGENT_SOURCE_ID
        )
        assert item["priority"] is None


# ---------------------------------------------------------------------------
# (b) AN INVALID CONDITION IS REFUSED WITH THE TYPED CODE — AND NO WRITE
# ---------------------------------------------------------------------------
class TestInvalidConditionIsRefused:
    """LEG (b) — an invalid condition is refused with the typed code."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "bad,expected_code",
        [
            ({"type": "metric", "metric": "m", "op": "approximately",
              "threshold": 1}, "condition_op_unknown"),
            ({"type": "metric", "op": "gte", "threshold": 1},
             "condition_metric_missing"),
            ({"type": "metric", "metric": "m", "op": "gte",
              "threshold": "high"}, "condition_threshold_not_numeric"),
        ],
    )
    async def test_leg_b_invalid_condition_is_refused_and_the_row_is_unchanged(
        self, tools, repo, agent_row, bad, expected_code
    ):
        """LEG (b): the typed ``condition_`` code, and NO write happened."""
        before = dict(repo.rows[AGENT_SOURCE_ID].config)
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID, condition=bad
        )
        assert isinstance(result, str), (
            f"an invalid condition was ACCEPTED: {result!r}"
        )
        assert result.startswith("ERROR:")
        assert expected_code in result, (
            f"the refusal does not carry the typed code {expected_code!r}: "
            f"{result!r}"
        )
        assert repo.update_calls == [], (
            "a refused condition edit STILL WROTE the row"
        )
        assert repo.rows[AGENT_SOURCE_ID].config == before

    @pytest.mark.asyncio
    async def test_the_service_refuses_an_invalid_condition_with_the_typed_code(
        self, repo, agent_row, registry
    ):
        """The SERVICE raises the typed code (the tool merely echoes it)."""
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            update_schedule,
        )

        with pytest.raises(ValueError) as ei:
            await update_schedule(
                AGENT_SOURCE_ID,
                ScheduleUpdatePayload(
                    condition={"type": "metric", "metric": "m", "op": "nope",
                               "threshold": 1}
                ),
            )
        assert str(ei.value).startswith("condition_op_unknown"), str(ei.value)
        assert repo.update_calls == []


# ---------------------------------------------------------------------------
# (d) / (e) OMITTED = UNCHANGED
# ---------------------------------------------------------------------------
class TestOmittedLeavesTheStoredConditionUnchanged:
    """LEGS (d)/(e) — an OMITTED field leaves the stored condition alone."""

    @pytest.mark.asyncio
    async def test_leg_d_a_null_condition_stays_null_when_the_field_is_omitted(
        self, tools, repo, agent_row_without_condition
    ):
        """LEG (d): a row with NO condition keeps having none."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID, message="a new message"
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert "condition" not in repo.rows[AGENT_SOURCE_ID].config
        assert result["condition"] is None

    @pytest.mark.asyncio
    async def test_leg_e_a_non_null_condition_is_unchanged_when_the_field_is_omitted(
        self, tools, repo, agent_row
    ):
        """LEG (e): an unrelated edit NEVER clears a live gate."""
        result = await tools["task_schedule_update"].coroutine(
            source_id=AGENT_SOURCE_ID, message="a new message"
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert repo.rows[AGENT_SOURCE_ID].config["condition"] == _VALID_CONDITION
        assert result["condition"] == _VALID_CONDITION

    @pytest.mark.asyncio
    async def test_omitting_the_condition_through_the_LANGCHAIN_path_keeps_it(
        self, tools, repo, agent_row
    ):
        """The REAL tool-call path (langchain ``_parse_input``) hands the
        function the field's DEFAULT for every field that has one — so an
        omitted condition and an explicit null are INDISTINGUISHABLE there.
        The omission must still mean "unchanged"."""
        result = await tools["task_schedule_update"].ainvoke(
            {"source_id": AGENT_SOURCE_ID, "message": "a new message"}
        )
        assert not isinstance(result, str), f"unexpected error string: {result}"
        assert repo.rows[AGENT_SOURCE_ID].config["condition"] == _VALID_CONDITION

    @pytest.mark.asyncio
    async def test_the_service_payload_omission_leaves_the_condition_alone(
        self, repo, agent_row
    ):
        """The service-level OMITTED semantics (the canonical channel)."""
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            update_schedule,
        )

        await update_schedule(
            AGENT_SOURCE_ID, ScheduleUpdatePayload(message="a new message")
        )
        assert repo.rows[AGENT_SOURCE_ID].config["condition"] == _VALID_CONDITION

    @pytest.mark.asyncio
    async def test_the_service_payload_explicit_null_clears_the_condition(
        self, repo, agent_row
    ):
        """The service-level EXPLICIT-NULL semantics (the canonical channel)."""
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            update_schedule,
        )

        await update_schedule(
            AGENT_SOURCE_ID, ScheduleUpdatePayload(condition=None)
        )
        assert "condition" not in repo.rows[AGENT_SOURCE_ID].config


# ---------------------------------------------------------------------------
# (f) THE SYSTEM-ROW FENCE
# ---------------------------------------------------------------------------
class TestSystemRowFence:
    """LEG (f) — the SYSTEM-row fence (the agent tool inherits it)."""

    @pytest.mark.asyncio
    async def test_leg_f_the_agent_tool_refuses_a_condition_edit_on_a_system_row(
        self, tools, repo, system_row
    ):
        """LEG (f): the agent tool INHERITS the system-row fence THROUGH the
        service — it is NOT a hole around the REST refusal."""
        before = dict(repo.rows[SYSTEM_SOURCE_ID].config)
        result = await tools["task_schedule_update"].coroutine(
            source_id=SYSTEM_SOURCE_ID,
            condition={**_VALID_CONDITION, "threshold": 1},
        )
        assert isinstance(result, str), (
            f"the agent tool WROTE a system row's condition: {result!r}"
        )
        assert result.startswith("ERROR:")
        assert "SYSTEM_SCHEDULE_CONDITION_EDIT" in result, (
            f"the refusal does not carry the condition-edit code: {result!r}"
        )
        assert repo.update_calls == [], (
            "a refused condition edit STILL WROTE the system row"
        )
        assert repo.rows[SYSTEM_SOURCE_ID].config == before

    @pytest.mark.asyncio
    async def test_the_agent_tool_refuses_a_condition_CLEAR_on_a_system_row(
        self, tools, repo, system_row
    ):
        """An EXPLICIT CLEAR is the condition-edit family too."""
        before = dict(repo.rows[SYSTEM_SOURCE_ID].config)
        result = await tools["task_schedule_update"].coroutine(
            source_id=SYSTEM_SOURCE_ID, clear_condition=True
        )
        assert isinstance(result, str)
        assert "SYSTEM_SCHEDULE_CONDITION_EDIT" in result
        assert repo.update_calls == []
        assert repo.rows[SYSTEM_SOURCE_ID].config == before

    def test_the_rest_path_still_refuses_with_the_same_typed_code(
        self, client, repo, system_row
    ):
        """LEG (f), REST half: the refusal still holds (and still names the
        condition-edit code, not the looser update code)."""
        resp = client.put(
            f"/api/schedules/{SYSTEM_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 403, resp.text
        assert resp.json()["detail"]["code"] == "SYSTEM_SCHEDULE_CONDITION_EDIT"
        assert repo.update_calls == []

    def test_the_rest_config_blob_path_still_refuses_with_the_same_typed_code(
        self, client, repo, system_row
    ):
        """The legacy config-blob channel keeps its refusal."""
        resp = client.put(
            f"/api/schedules/{SYSTEM_SOURCE_ID}",
            json={"config": {"condition": {**_VALID_CONDITION, "threshold": 1}}},
        )
        assert resp.status_code == 403, resp.text
        assert resp.json()["detail"]["code"] == "SYSTEM_SCHEDULE_CONDITION_EDIT"
        assert repo.update_calls == []

    def test_the_operator_override_covers_the_condition_edit_verb(self, monkeypatch):
        """The single operator override covers EVERY verb family — the
        condition-edit verb included (it is checked BEFORE the verb's code
        is resolved)."""
        from daemon.services.schedule_row_class import (
            SYSTEM_OWNED_WRITE_OVERRIDE_ENV,
            VERB_CONDITION_EDIT,
            assert_row_mutable,
        )

        row = SimpleNamespace(
            source_id="sys-1",
            name="sys",
            system_owned=True,
            config={"system_key": "k"},
        )
        with pytest.raises(Exception) as ei:
            assert_row_mutable(row, verb=VERB_CONDITION_EDIT)
        assert "SYSTEM_SCHEDULE_CONDITION_EDIT" in str(ei.value)

        monkeypatch.setenv(SYSTEM_OWNED_WRITE_OVERRIDE_ENV, "1")
        # No raise: the ONE explicit operator-only override.
        assert_row_mutable(row, verb=VERB_CONDITION_EDIT)


# ---------------------------------------------------------------------------
# THE VERB DERIVATION (the fence the brief calls MANDATORY)
# ---------------------------------------------------------------------------
class TestVerbDerivation:
    """LEG (j) — ``_update_verb`` must yield VERB_CONDITION_EDIT."""

    def test_a_condition_payload_is_the_condition_edit_family(self):
        from daemon.services.schedule_row_class import VERB_CONDITION_EDIT
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            _update_verb,
        )

        assert _update_verb(
            ScheduleUpdatePayload(condition=dict(_VALID_CONDITION))
        ) == VERB_CONDITION_EDIT

    def test_an_explicit_CLEAR_is_the_condition_edit_family(self):
        """The EXPLICIT CLEAR must not fall back to the looser update family
        — that would fence a condition edit as an ordinary update."""
        from daemon.services.schedule_row_class import VERB_CONDITION_EDIT
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            _update_verb,
        )

        assert _update_verb(ScheduleUpdatePayload(condition=None)) == (
            VERB_CONDITION_EDIT
        )

    def test_a_condition_edit_alongside_other_fields_is_still_condition_edit(self):
        from daemon.services.schedule_row_class import VERB_CONDITION_EDIT
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            _update_verb,
        )

        assert _update_verb(
            ScheduleUpdatePayload(
                label="renamed", condition=dict(_VALID_CONDITION)
            )
        ) == VERB_CONDITION_EDIT

    def test_an_ordinary_update_is_still_the_update_family(self):
        from daemon.services.schedule_row_class import VERB_UPDATE
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            _update_verb,
        )

        assert _update_verb(ScheduleUpdatePayload(label="x")) == VERB_UPDATE
        assert _update_verb(ScheduleUpdatePayload()) == VERB_UPDATE

    def test_the_pause_and_resume_families_are_unchanged(self):
        from daemon.services.schedule_row_class import VERB_PAUSE, VERB_RESUME
        from daemon.services.scheduling_service import (
            ScheduleUpdatePayload,
            _update_verb,
        )

        assert _update_verb(ScheduleUpdatePayload(paused=True)) == VERB_PAUSE
        assert _update_verb(ScheduleUpdatePayload(paused=False)) == VERB_RESUME


# ---------------------------------------------------------------------------
# THE REST FIRST-CLASS CHANNEL
# ---------------------------------------------------------------------------
class TestRestFirstClassConditionChannel:
    def test_the_first_class_field_sets_the_condition(self, client, repo, agent_row):
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 200, resp.text
        # The REST read model carries the condition inside ``config`` (and
        # the one-line ``condition_summary``).
        assert resp.json()["config"]["condition"]["threshold"] == 1
        assert "gte 1" in resp.json()["condition_summary"]
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 1

    def test_an_invalid_first_class_condition_is_a_typed_400(
        self, client, repo, agent_row
    ):
        before = dict(repo.rows[AGENT_SOURCE_ID].config)
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "op": "approximately"}},
        )
        assert resp.status_code == 400, resp.text
        detail = resp.json()["detail"]
        assert detail["code"] == "condition_op_unknown"
        assert "condition_op_unknown" in detail["message"]
        assert repo.update_calls == []
        assert repo.rows[AGENT_SOURCE_ID].config == before

    def test_an_omitted_first_class_field_preserves_the_stored_condition(
        self, client, repo, agent_row
    ):
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}", json={"name": "renamed"}
        )
        assert resp.status_code == 200, resp.text
        assert repo.rows[AGENT_SOURCE_ID].config["condition"] == _VALID_CONDITION

    def test_an_explicit_null_first_class_field_removes_the_condition(
        self, client, repo, agent_row
    ):
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}", json={"condition": None}
        )
        assert resp.status_code == 200, resp.text
        assert "condition" not in repo.rows[AGENT_SOURCE_ID].config

    def test_the_first_class_field_wins_over_the_config_blob(self, client, repo, agent_row):
        """PRECEDENCE (documented): the FIRST-CLASS field wins."""
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={
                "condition": {**_VALID_CONDITION, "threshold": 1},
                "config": {"condition": {**_VALID_CONDITION, "threshold": 99}},
            },
        )
        assert resp.status_code == 200, resp.text
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 1

    def test_the_config_blob_still_works_and_is_still_validated(
        self, client, repo, agent_row
    ):
        """The legacy free-form channel keeps its behaviour (typed 400)."""
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"config": {"condition": {**_VALID_CONDITION, "threshold": 7}}},
        )
        assert resp.status_code == 200, resp.text
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 7

        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"config": {"condition": {**_VALID_CONDITION, "op": "approximately"}}},
        )
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["code"] == "condition_op_unknown"

    def test_the_rest_path_rearms_the_adapter_when_a_condition_is_carried(
        self, client, repo, agent_row, registry
    ):
        """R3: the REST condition write RE-ARMS the adapter — the running
        gate picks the new condition up (the adapter parses the condition
        ONCE, at construction)."""
        # A RUNNING adapter (the thing the re-arm must replace).
        running = _build_real_adapter(agent_row)
        registry.register(running)

        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 200, resp.text
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 1
        assert registry.evicted == [AGENT_SOURCE_ID], (
            "the REST condition write did not EVICT the running adapter"
        )
        assert registry.rebuilt_conditions, (
            "the REST condition write did not REBUILD the adapter — the row "
            "would read new while the running gate enforces the old "
            "condition"
        )
        assert registry.rebuilt_conditions[-1]["threshold"] == 1
        assert resp.json()["rearm_status"] == "rebuilt_and_started"

    def test_the_rest_config_blob_path_rearms_too(
        self, client, repo, agent_row, registry
    ):
        """R3: the LEGACY config-blob channel re-arms as well — dropping the
        re-arm would leave the SAME hazard on the older channel."""
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"config": {"condition": {**_VALID_CONDITION, "threshold": 2}}},
        )
        assert resp.status_code == 200, resp.text
        assert registry.rebuilt_conditions[-1]["threshold"] == 2
        assert resp.json()["rearm_status"] == "rebuilt_and_started"

    def test_the_rest_path_does_not_rearm_without_a_condition(
        self, client, repo, agent_row, registry
    ):
        """R3 BOUNDARY: a PUT that carries NO condition keeps its CURRENT
        behaviour exactly — no evict, no rebuild."""
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}", json={"message": "reworded"}
        )
        assert resp.status_code == 200, resp.text
        assert registry.evicted == []
        assert registry.rebuilt_conditions == []
        assert resp.json()["rearm_status"] == "not_applicable"
        assert resp.json()["condition_tier"] is None

    def test_the_rest_receipt_reports_not_rearmed_paused(
        self, client, repo, agent_row, registry
    ):
        """R2/R3: a PAUSED row has no running gate to update — the receipt
        says so explicitly instead of claiming a re-arm."""
        repo.rows[AGENT_SOURCE_ID].enabled = False
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["rearm_status"] == "not_rearmed_paused"
        assert "paused" in (resp.json()["rearm_detail"] or "")
        assert registry.rebuilt_conditions == []

    def test_the_rest_receipt_reports_rearm_failed(
        self, client, repo, agent_row, registry
    ):
        """R2/R3: a FAILED re-arm is REPORTED (the row still persists) — the
        receipt never claims the running gate was updated."""
        registry.broken = True
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["rearm_status"] == "rearm_failed"
        assert repo.rows[AGENT_SOURCE_ID].config["condition"]["threshold"] == 1

    def test_the_rest_receipt_names_the_tier(self, client, repo, agent_row):
        """R1: the write receipt NAMES THE TIER the condition landed in."""
        resp = client.put(
            f"/api/schedules/{AGENT_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["condition_tier"] == (
            "row — DB-authoritative, agent-owned"
        )

    def test_the_rest_refusal_names_the_spec_tier(
        self, client, repo, system_row
    ):
        """R1: the SYSTEM-row refusal NAMES THE OWNING SPEC TIER and THE
        CODE OWNER (the ``system_key`` — here not a registry member, so the
        key itself is named; the resolution fails SOFT, never a bare
        "cannot")."""
        resp = client.put(
            f"/api/schedules/{SYSTEM_SOURCE_ID}",
            json={"condition": {**_VALID_CONDITION, "threshold": 1}},
        )
        assert resp.status_code == 403, resp.text
        detail = resp.json()["detail"]
        assert detail["code"] == "SYSTEM_SCHEDULE_CONDITION_EDIT"
        assert detail["condition_tier"] == (
            "condition is derived — the registry spec owns it (the registry "
            "spec member 'test_system_key_cond'); the boot seeder repairs "
            "this value"
        )
        assert "CONDITION TIER" in detail["message"]


# ---------------------------------------------------------------------------
# (h) DURABILITY ACROSS THE SEEDER
# ---------------------------------------------------------------------------
class TestDurabilityAcrossTheSeeder:
    """LEG (h) — DURABILITY, TWO SHAPES: an agent-owned condition SURVIVES the
    convergence path; a system-owned condition IS overwritten by it."""

    def test_find_system_row_does_not_match_an_agent_owned_row(
        self, repo, agent_row
    ):
        """The MECHANISM: a row with no ``system_key`` is not matched by
        ``find_system_row`` — the identity scan keys on the system key AND
        the protection flag."""
        from daemon.services.system_schedules.seeder import find_system_row

        assert find_system_row(repo, "disk_watchdog_backstop_v1") is None

    def test_the_agent_owned_row_is_not_in_any_system_drift_contract(
        self, repo, agent_row
    ):
        """The agent row carries NO system key — the seeder's drift contract
        (``expected_config()``) belongs to the CODE-CONSTANT tier and is
        only ever applied to a row the identity scan adopted."""
        from daemon.services.system_schedules.registry import (
            DISK_WATCHDOG_BACKSTOP,
        )
        from daemon.services.system_schedules.seeder import find_system_row

        assert "condition" in DISK_WATCHDOG_BACKSTOP.expected_config(), (
            "the system-row drift contract no longer carries the condition — "
            "the code-constant tier changed"
        )
        assert find_system_row(repo, DISK_WATCHDOG_BACKSTOP.key) is None

    @pytest.mark.asyncio
    async def test_leg_g_the_seeder_leaves_the_agent_owned_condition_alone(
        self, repo, agent_row, manager
    ):
        """LEG (h): running the boot seeder against a repository that holds
        ONLY the agent-owned fixture leaves the fixture's condition
        untouched (the seeder mints its OWN system row instead)."""
        from daemon.services.system_schedules.registry import (
            DISK_WATCHDOG_BACKSTOP,
        )
        from daemon.services.system_schedules.seeder import ensure_system_schedule

        before = dict(agent_row.config)
        outcome = await ensure_system_schedule(
            manager, DISK_WATCHDOG_BACKSTOP, start=False
        )
        assert outcome.action == "minted", outcome
        assert agent_row.config == before, (
            "the boot seeder MUTATED the agent-owned row"
        )
        assert agent_row.config["condition"] == _VALID_CONDITION
        # The seeder minted its OWN row (a different source_id) — the
        # agent-owned row was never adopted.
        assert len(repo.rows) == 2
        minted = next(r for r in repo.rows.values() if r.source_id != AGENT_SOURCE_ID)
        assert minted.config.get("system_key") == DISK_WATCHDOG_BACKSTOP.key
        assert minted.config["condition"] == dict(
            DISK_WATCHDOG_BACKSTOP.expected_config()["condition"]
        )

    @pytest.mark.asyncio
    async def test_a_system_row_condition_is_the_code_constant_tier(
        self, repo, manager
    ):
        """The TIER ANSWER: on a SYSTEM row the CODE-CONSTANT tier wins —
        the seeder REPAIRS a divergent stored condition back to the constant
        at every boot, so a tool write there would be erased (which is why
        the tool refuses there in the first place)."""
        from daemon.services.system_schedules.registry import (
            DISK_WATCHDOG_BACKSTOP,
        )
        from daemon.services.system_schedules.seeder import (
            _expected_drift,
            ensure_system_schedule,
        )

        # A row the identity scan ADOPTS: it carries the member's system key
        # AND the protection flag.
        drifted = _agent_config(
            system_key=DISK_WATCHDOG_BACKSTOP.key,
            condition={**_VALID_CONDITION, "threshold": 999},
        )
        system_row = _FakeRow(
            "sys-owned-cond",
            "scheduler",
            DISK_WATCHDOG_BACKSTOP.label,
            drifted,
            system_owned=True,
        )
        repo.rows[system_row.source_id] = system_row

        drift = _expected_drift(DISK_WATCHDOG_BACKSTOP, system_row)
        assert "condition" in drift, (
            "the system row's condition left the drift contract — the "
            "code-constant tier no longer repairs it"
        )

        outcome = await ensure_system_schedule(
            manager, DISK_WATCHDOG_BACKSTOP, start=False
        )
        assert outcome.action == "converged", outcome
        assert "condition" in outcome.drift
        assert system_row.config["condition"] == dict(
            DISK_WATCHDOG_BACKSTOP.expected_config()["condition"]
        ), (
            "the seeder did NOT repair the divergent system condition back "
            "to the code constant"
        )
