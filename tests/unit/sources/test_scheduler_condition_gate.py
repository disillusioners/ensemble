"""Scheduler metric-condition GATE tests (module sched-metric-gate).

Commission ``schedule-metric-conditions`` — the gate lives in
``SchedulerAdapter._emit_scheduled_message`` (FIRST statement after the
execution id is minted, BEFORE ``_resolve_deferrable_target`` / the age cap /
the semaphore / ``_execute_run``). These tests exercise the gate CONTRACT
using the REAL ``daemon.services.schedule_condition`` evaluator (merge slot 1)
— the evaluator is imported at runtime and the file SKIPS LOUDLY when it has
not landed in this tree (the behavioural verdict belongs to the INTEGRATION
TIP, not to this module tree; see ``.agents/tester/PACKS.md``).

Every behavioural leg is driven through a REAL scratch SQLite store — never
a live Postgres path. Per-variable POSTGRES_* scrub is enforced by the
pack (``tests/packs/schedule_metric_conditions_acceptance.sh``).
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, select

import daemon.repositories.instance.models  # noqa: F401 — register tables
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.message_queue.models  # noqa: F401
import daemon.repositories.project.models  # noqa: F401
import daemon.repositories.source.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.source.models import ScheduleExecution
from daemon.repositories.source.repository import SQLModelSourceRepository
from daemon.repositories.task.models import Task
from daemon.sources.adapters.scheduler import SchedulerAdapter
from daemon.sources.base import SourceConfig as AdapterSourceConfig
from daemon.sources.registry import SourceRegistry

TAG = "schedcondgate"


def _try_load_sc():
    """Return the REAL evaluator module or None (never raises)."""
    try:
        from daemon.services import schedule_condition as _sc
        return _sc
    except Exception:
        return None


def _load_sc():
    """Skip LOUDLY when the evaluator (merge slot 1) has not landed."""
    sc = _try_load_sc()
    if sc is None:
        pytest.skip(
            "daemon.services.schedule_condition is built by module "
            "sched-metric-condition (merge slot 1); the behavioural verdict "
            "belongs to the integration tip, not to this tree",
            allow_module_level=False,
        )
    return sc


def _inject_reader(monkeypatch, sc, value, age_s=0.1):
    """Inject a controlled metric reader under the FROZEN reader contract.

    ``reader(metric) -> (value, age_s)``. The gate calls the module's
    ``evaluate`` with no reader (its own default), so the injection wraps
    ``evaluate`` and passes the reader through — the REAL evaluation logic
    (boundaries, no_data, detail construction) still runs.
    """
    real_evaluate = sc.evaluate

    def _reader(metric):
        return value, age_s, None

    def _evaluate_with_reader(cond, **kwargs):
        kwargs.pop("reader", None)
        return real_evaluate(cond, reader=_reader, **kwargs)

    monkeypatch.setattr(sc, "evaluate", _evaluate_with_reader)
    return _reader


# ---------------------------------------------------------------------------
# Hermetic engine + adapter builder
# ---------------------------------------------------------------------------


@pytest.fixture
def gate_engine(tmp_path):
    eng = create_engine(
        f"sqlite:///{tmp_path}/sched_cond_gate.db",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


def _rows(engine, model):
    with Session(engine) as session:
        return list(session.exec(select(model)).all())


def _executions(engine, schedule_id):
    with Session(engine) as session:
        return list(
            session.exec(
                select(ScheduleExecution).where(
                    ScheduleExecution.schedule_id == schedule_id
                )
            ).all()
        )


async def _wait_for_row(engine, execution_id, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with Session(engine) as session:
            row = session.get(ScheduleExecution, execution_id)
        if row is not None:
            return row
        await asyncio.sleep(0.05)
    return None


def _build_adapter(engine, *, condition=None, on_message=None, source_id=None):
    source_id = source_id or f"{TAG}-{uuid.uuid4().hex[:8]}"
    repo = SQLModelSourceRepository(engine)
    events = []

    def _cb(execution_id, schedule_id, status, instance_id=None, error_message=None):
        events.append(
            {
                "execution_id": execution_id,
                "status": status,
                "instance_id": instance_id,
                "error_message": error_message,
            }
        )
        try:
            if status == "triggered":
                repo.record_execution_start(
                    schedule_id=schedule_id,
                    instance_id=instance_id,
                    execution_id=execution_id,
                    detail=error_message,
                )
            elif status in (
                "completed",
                "failed",
                "skipped",
                "queued",
                "deferred",
                "executed",
                "dispatched",
                "never-started",
                "failed-to-dispatch",
                "suppressed",
            ):
                repo.record_execution_complete(
                    execution_id=execution_id,
                    status=status,
                    error_message=error_message,
                )
        except Exception:
            pass

    scheduler_config = {
        "interval_seconds": 60,
        "agent": "developer",
        "message": "gate probe",
        "max_concurrent": 1,
    }
    if condition is not None:
        scheduler_config["condition"] = condition

    cfg = AdapterSourceConfig(
        source_id=source_id,
        source_type="scheduler",
        name=f"gate probe {source_id}",
        config=scheduler_config,
        credentials={},
        enabled=True,
    )
    adapter = SchedulerAdapter(
        cfg,
        on_message=on_message if on_message is not None else AsyncMock(),
        execution_callback=_cb,
        source_repo=repo,
    )
    adapter._execution_semaphore = asyncio.Semaphore(1)
    return adapter, repo, events, source_id


async def _fire(adapter, timeout_s=15.0):
    await asyncio.wait_for(adapter._emit_scheduled_message(), timeout=timeout_s)


# ===========================================================================
# 1. SKIP-WITHOUT-INSTANCE (load-bearing)
# ===========================================================================


class TestSkipWithoutInstance:
    async def test_false_condition_writes_one_ledger_row_and_no_side_effects(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        _inject_reader(monkeypatch, sc, value=50.0)  # 50.0 < 10 is False -> skip
        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "metric", "metric": "task.queue.depth", "op": "lt", "threshold": 10},
            on_message=on_message,
        )
        await _fire(adapter)

        # NO side effects of any kind.
        assert on_message.await_count == 0, "a skipped condition must not emit a turn"
        assert _rows(gate_engine, Instance) == [], "no instance row"
        assert _rows(gate_engine, MessageQueue) == [], "no message_queue row"
        assert _rows(gate_engine, Task) == [], "no Task row"

        # Exactly ONE terminal ledger row, with the detail.
        rows = _executions(gate_engine, source_id)
        assert len(rows) == 1, f"expected exactly ONE schedule_executions row, got {len(rows)}"
        row = rows[0]
        assert row.status == "skipped_by_condition"
        assert row.instance_id is None
        assert row.completed_at is not None
        detail = sc.parse_detail(row.error_message)
        assert detail is not None, "the row must carry the condition detail"
        assert detail["metric"] == "task.queue.depth"
        assert detail["op"] == "lt"
        assert detail["threshold"] == 10
        assert detail["observed"] == 50.0
        assert detail["decision"] == "skipped"

        # The adapter's execution callback never fired (no callback rows).
        assert events == [], "no execution callback must fire on a skip"


# ===========================================================================
# 2. FIRE-WHEN-TRUE
# ===========================================================================


class TestFireWhenTrue:
    async def test_true_condition_runs_today_path_and_row_carries_detail(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        _inject_reader(monkeypatch, sc, value=5.0)  # 5.0 < 10 is True -> fire
        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "metric", "metric": "task.queue.depth", "op": "lt", "threshold": 10},
            on_message=on_message,
        )
        await _fire(adapter)

        # Today's fire path ran: a message was emitted.
        assert on_message.await_count == 1, "a fired condition must run the fire path"

        # The ledger carries the detail on the fire's own row.
        rows = _executions(gate_engine, source_id)
        fired_detail_rows = [
            r for r in rows
            if r.error_message and r.error_message.startswith('{"condition":')
            and sc.parse_detail(r.error_message).get("decision") == "fired"
        ]
        assert len(fired_detail_rows) >= 1, "the fire's row must carry the condition detail"

        # The recorded statuses include the today's sequence (triggered then completed).
        assert any(e["status"] == "triggered" for e in events)
        assert any(e["status"] == "completed" for e in events)


# ===========================================================================
# 3. NEGATIVE CONTROLS — one per operator, boundary flip
# ===========================================================================


class TestOperatorBoundaryFlips:
    @pytest.mark.parametrize(
        "op,pass_value,fail_value,threshold",
        [
            ("lt", 9.0, 10.0, 10.0),
            ("lte", 10.0, 10.0001, 10.0),
            ("gt", 10.0001, 10.0, 10.0),
            ("gte", 10.0, 9.9999, 10.0),
            ("eq", 10.0, 10.0001, 10.0),
        ],
    )
    def test_same_observed_value_flips_outcome_at_boundary(self, op, pass_value, fail_value, threshold):
        sc = _load_sc()
        cond = sc.parse_condition(
            {"type": "metric", "metric": "task.queue.depth", "op": op, "threshold": threshold}
        )
        for value, expect_fire in ((pass_value, True), (fail_value, False)):
            decision = sc.evaluate(cond, reader=lambda m, v=value: (v, 0.1, None))
            assert decision.decision == ("fire" if expect_fire else "skip"), (
                f"op={op} value={value} threshold={threshold}: "
                f"expected {'fire' if expect_fire else 'skip'}, got {decision.decision}"
            )


# ===========================================================================
# 4. TIMEOUT-DOES-NOT-STALL
# ===========================================================================


class TestTimeoutDoesNotStall:
    async def test_hanging_reader_returns_within_bound_and_stays_usable(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        release = threading.Event()

        def _hanging_reader(metric):
            release.wait(timeout=30)
            return (0.0, 0.1)

        real_evaluate = sc.evaluate

        def _evaluate_hang(cond, **kwargs):
            kwargs.pop("reader", None)
            return real_evaluate(cond, reader=_hanging_reader, **kwargs)

        monkeypatch.setattr(sc, "evaluate", _evaluate_hang)

        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "metric", "metric": "task.queue.depth", "op": "lt", "threshold": 10},
            on_message=on_message,
        )

        t0 = time.monotonic()
        try:
            await _fire(adapter, timeout_s=sc.DEFAULT_TIMEOUT_S + 10)
        finally:
            release.set()
        elapsed = time.monotonic() - t0
        bound = sc.DEFAULT_TIMEOUT_S + 0.5 + 3
        assert elapsed < bound, (
            f"the tick must not stall: elapsed={elapsed:.2f}s bound={bound:.2f}s"
        )

        # Outcome: condition_error, reason evaluation_timeout.
        rows = _executions(gate_engine, source_id)
        assert len(rows) == 1
        row = rows[0]
        assert row.status == "condition_error"
        detail = sc.parse_detail(row.error_message)
        assert detail is not None
        assert detail["decision"] == "error"
        assert detail.get("reason") == "evaluation_timeout"
        assert on_message.await_count == 0

        # A subsequent fire works (the loop object is still usable).
        release.set()
        # Re-inject a FAST reader against the ORIGINAL evaluate (not the
        # hang wrapper), so the subsequent tick actually fires.
        original_evaluate = real_evaluate

        def _fast_reader(metric):
            return (5.0, 0.1, None)

        def _evaluate_fast(cond, **kwargs):
            kwargs.pop("reader", None)
            return original_evaluate(cond, reader=_fast_reader, **kwargs)

        monkeypatch.setattr(sc, "evaluate", _evaluate_fast)
        await _fire(adapter, timeout_s=15)
        rows2 = _executions(gate_engine, source_id)
        assert any(r.status == "completed" for r in rows2), (
            "a subsequent fire must run after a timed-out tick"
        )
        assert on_message.await_count >= 1


# ===========================================================================
# 5. no_data=open / no_data=closed
# ===========================================================================


class TestNoDataHandling:
    async def test_no_data_open_fires_closed_skips(self, monkeypatch, gate_engine):
        sc = _load_sc()
        condition = {"type": "metric", "metric": "task.queue.depth", "op": "lt", "threshold": 10}

        # open: a stale/missing metric FIRES (with loud detail).
        _inject_reader(monkeypatch, sc, value=None, age_s=10**6)
        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={**condition, "on_no_data": "open"},
            on_message=on_message,
        )
        await _fire(adapter)
        assert on_message.await_count == 1, "no_data=open must fire"
        rows = _executions(gate_engine, source_id)
        assert any(r.status == "completed" for r in rows)
        fired_details = [
            sc.parse_detail(r.error_message)
            for r in rows
            if r.error_message and r.error_message.startswith('{"condition":')
        ]
        assert any(d and d.get("decision") == "fired" for d in fired_details), (
            "no_data=open must record a fired detail"
        )

        # closed: a stale/missing metric SKIPS (with detail).
        _inject_reader(monkeypatch, sc, value=None, age_s=10**6)
        adapter2, repo2, events2, source_id2 = _build_adapter(
            gate_engine,
            condition={**condition, "on_no_data": "closed"},
            on_message=AsyncMock(),
        )
        await _fire(adapter2)
        rows2 = _executions(gate_engine, source_id2)
        assert len(rows2) == 1
        assert rows2[0].status == "skipped_by_condition"
        detail = sc.parse_detail(rows2[0].error_message)
        assert detail is not None
        assert detail["decision"] == "skipped"


# ===========================================================================
# 6. BACKWARD-COMPAT: no condition => legacy path unchanged
# ===========================================================================


class TestBackwardCompatNoCondition:
    async def test_evaluate_is_never_called_and_legacy_statuses(self, monkeypatch, gate_engine):
        sc = _try_load_sc()
        if sc is not None:
            def _boom(*a, **k):
                raise AssertionError("evaluate must NEVER be called without a condition")
            monkeypatch.setattr(sc, "evaluate", _boom)

        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine, condition=None, on_message=on_message
        )

        # The no-condition branch is a pure (True, None) with NO evaluator call.
        proceed, condition_detail = await adapter._condition_gate("probe-exec")
        assert proceed is True
        assert condition_detail is None

        await _fire(adapter)
        assert on_message.await_count == 1
        statuses = [e["status"] for e in events]
        assert statuses == ["triggered", "completed"], (
            f"legacy status sequence changed: {statuses}"
        )
        rows = _executions(gate_engine, source_id)
        assert not any(
            r.status in ("skipped_by_condition", "condition_error") for r in rows
        ), "no condition-outcome rows may exist for a condition-less schedule"
        assert any(r.status == "completed" for r in rows), (
            "a condition-less fire must still run the legacy path"
        )
        # The triggered row carries NO condition detail (None).
        triggered_rows = [r for r in rows if r.status == "triggered"]
        assert all(r.error_message is None for r in triggered_rows), (
            "a condition-less fire must not carry a condition detail"
        )


# ===========================================================================
# 7. METRIC-NAME TYPO => condition_error (never a silent skip)
# ===========================================================================


class TestMetricTypo:
    async def test_typo_records_condition_error_never_fires(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "metric", "metric": "task.queue.deptg", "op": "lt", "threshold": 10},
            on_message=on_message,
        )
        await _fire(adapter)
        assert on_message.await_count == 0, "a typo must never fire"
        rows = _executions(gate_engine, source_id)
        assert len(rows) == 1
        assert rows[0].status == "condition_error"
        detail = sc.parse_detail(rows[0].error_message)
        assert detail is not None
        assert detail.get("decision") == "error"


# ===========================================================================
# 8. NO-EXECUTION PROOF (command-bearing conditions never spawn)
# ===========================================================================


class TestNoExecutionProof:
    @pytest.mark.parametrize(
        "forbidden",
        [
            {"type": "command", "command": "rm -rf /"},
            {"type": "command", "argv": ["rm", "-rf", "/"]},
            {"type": "command", "shell_command": "rm -rf /"},
        ],
    )
    async def test_command_condition_never_spawns_subprocess(
        self, monkeypatch, gate_engine, forbidden
    ):
        sc = _load_sc()
        spawns = []

        async def _exec_recorder(*a, **k):
            spawns.append(("exec", a, k))
            raise RuntimeError("subprocess spawned from the condition path")

        async def _shell_recorder(*a, **k):
            spawns.append(("shell", a, k))
            raise RuntimeError("subprocess spawned from the condition path")

        def _popen_recorder(*a, **k):
            spawns.append(("popen", a, k))
            raise RuntimeError("subprocess spawned from the condition path")

        import subprocess as _sp

        monkeypatch.setattr(asyncio, "create_subprocess_exec", _exec_recorder)
        monkeypatch.setattr(asyncio, "create_subprocess_shell", _shell_recorder)
        monkeypatch.setattr(_sp, "Popen", _popen_recorder)

        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine, condition=forbidden, on_message=on_message
        )
        # The schedule STILL ARMS (the requirement: arming is not a failure).
        assert adapter._condition is None
        assert adapter._condition_error is not None

        await _fire(adapter)
        assert spawns == [], "NO subprocess may be spawned by a condition path"
        assert on_message.await_count == 0

        rows = _executions(gate_engine, source_id)
        assert len(rows) == 1
        assert rows[0].status == "condition_error"
        detail = sc.parse_detail(rows[0].error_message)
        assert detail is not None
        assert detail.get("code") == "condition_command_forbidden"

        # Every tick records condition_error (not a one-shot).
        await _fire(adapter)
        rows2 = _executions(gate_engine, source_id)
        assert len(rows2) == 2
        assert all(r.status == "condition_error" for r in rows2)


# ===========================================================================
# 9. DETAIL SURVIVES COMPLETION
# ===========================================================================


class TestDetailSurvivesCompletion:
    async def test_condition_detail_survives_completion_and_plain_row_clears(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        _inject_reader(monkeypatch, sc, value=5.0)  # fires
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "metric", "metric": "task.queue.depth", "op": "lt", "threshold": 10},
        )
        await _fire(adapter)

        rows = _executions(gate_engine, source_id)
        surviving = [
            r for r in rows
            if r.error_message and r.error_message.startswith('{"condition":')
        ]
        assert len(surviving) >= 1, "at least one row carries the condition detail"
        for r in surviving:
            detail = sc.parse_detail(r.error_message)
            assert detail is not None
            assert detail.get("decision") == "fired"

        # Negative control: a row WITHOUT the sentinel still clears to None.
        repo.record_execution_start(
            schedule_id=source_id,
            instance_id=None,
            execution_id="plain-exec",
        )
        repo.record_execution_complete(
            execution_id="plain-exec",
            status="completed",
            error_message=None,
        )
        with Session(gate_engine) as session:
            plain = session.get(ScheduleExecution, "plain-exec")
        assert plain is not None
        assert plain.error_message is None, (
            "a row without the condition sentinel must still clear to None"
        )


# ===========================================================================
# 10. MANUAL TRIGGER BYPASS
# ===========================================================================


class TestManualTriggerBypass:
    async def test_execute_trigger_fires_despite_false_condition(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        _inject_reader(monkeypatch, sc, value=50.0)  # would skip if evaluated
        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "metric", "metric": "task.queue.depth", "op": "lt", "threshold": 10},
            on_message=on_message,
        )

        execution_id = str(uuid.uuid4())
        await adapter._execute_trigger(execution_id)

        # Manual fires DESPITE the false condition.
        assert on_message.await_count == 1, "manual trigger bypasses the condition"

        rows = _executions(gate_engine, source_id)
        fired = [
            r for r in rows
            if r.error_message and r.error_message.startswith('{"condition":')
        ]
        assert len(fired) >= 1, "the manual fire's row must carry the bypass detail"
        for r in fired:
            detail = sc.parse_detail(r.error_message)
            assert detail is not None
            assert detail.get("bypassed") == "manual"
            assert detail.get("decision") == "fired"

    async def test_execute_trigger_bypasses_config_error_too(
        self, monkeypatch, gate_engine
    ):
        sc = _load_sc()
        on_message = AsyncMock()
        adapter, repo, events, source_id = _build_adapter(
            gate_engine,
            condition={"type": "command", "command": "rm -rf /"},
            on_message=on_message,
        )
        assert adapter._condition_error is not None

        execution_id = str(uuid.uuid4())
        await adapter._execute_trigger(execution_id)
        assert on_message.await_count == 1, "manual trigger bypasses even a config error"

        rows = _executions(gate_engine, source_id)
        fired = [
            r for r in rows
            if r.error_message and r.error_message.startswith('{"condition":')
        ]
        assert len(fired) >= 1
        for r in fired:
            detail = sc.parse_detail(r.error_message)
            assert detail is not None
            assert detail.get("bypassed") == "manual"
            assert detail.get("decision") == "fired"
            assert detail.get("code") is not None


# ===========================================================================
# Registry-level: the _safe_sync_callback detail pass-through
# ===========================================================================


class TestRegistryDetailPassthrough:
    async def test_triggered_callback_passes_detail_to_record_execution_start(
        self, gate_engine
    ):
        sc = _load_sc()
        detail = sc.detail_json({"decision": "fired", "metric": "task.queue.depth"})

        repo = SQLModelSourceRepository(gate_engine)
        registry = SourceRegistry(repo, MagicMock())
        source_id = f"{TAG}-reg-{uuid.uuid4().hex[:6]}"
        config = {
            "source_id": source_id,
            "source_type": "scheduler",
            "name": "reg probe",
            "config": {"interval_seconds": 60, "agent": "developer", "message": "m"},
            "credentials": {},
            "enabled": True,
        }
        adapter = await registry._create_adapter_from_config(config)
        assert adapter is not None
        adapter._execution_semaphore = asyncio.Semaphore(1)

        execution_id = f"reg-{uuid.uuid4().hex[:8]}"
        adapter._execution_callback(
            execution_id=execution_id,
            schedule_id=source_id,
            status="triggered",
            instance_id=None,
            error_message=detail,
        )
        row = await _wait_for_row(gate_engine, execution_id)
        assert row is not None, "the registry callback must write the row"
        assert row.status == "triggered"
        assert row.error_message == detail, (
            "registry._safe_sync_callback must pass detail=error_message through"
        )
