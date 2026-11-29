"""Seam A4 — loud id-bearing loss on BOTH delivery paths.

Drives the REAL ``SourceRegistry._handle_message`` with fakes: durable
enqueue (the mint path) and live injection (the follow-up path). No live
daemon, no live DB, no payload text in any NEW log line.

AC-A4.1 … AC-A4.8 + AC-A2.7. Mutation legs are documented inline.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
SID = "tg-1"
EID = "m-42"
SECRET = "SECRET-PAYLOAD-MARKER-42"
INTENT_KIND = "inbound-message"


class _Spool:
    def __init__(self, decision: str = "new"):
        self.decision = decision
        self.state: dict[str, str] = {}
        self.payloads: dict[str, object] = {}
        self.calls: list[tuple] = []
        self.fail_mark_enqueued = False

    def spool_inbound(self, source_id, external_message_id, *, payload, edit_token=None):
        self.calls.append(("spool_inbound", source_id, external_message_id))
        if external_message_id in self.state:
            self.calls.append(("spool_inbound", source_id, external_message_id))
            return "dedup" if self.state[external_message_id] == "enqueued" else "redrive"
        self.calls.append(("spool_inbound", source_id, external_message_id))
        self.state[external_message_id] = "marked"
        self.payloads[external_message_id] = payload
        return "new"

    def mark_enqueued(self, source_id, external_message_id, *, instance_id=None):
        self.calls.append(("mark_enqueued", source_id, external_message_id, instance_id))
        if self.fail_mark_enqueued:
            raise RuntimeError("mark_enqueued boom")
        self.state[external_message_id] = "enqueued"
        self.payloads[external_message_id] = None

    def mark_lost(self, source_id, external_message_id, *, instance_id=None, error_class=None):
        self.calls.append(("mark_lost", source_id, external_message_id, instance_id, error_class))
        self.state[external_message_id] = "lost"


class _Manager:
    def __init__(
        self,
        *,
        status="idle",
        live=False,
        enqueue_error=None,
        enqueue_hang=False,
        inject_error=None,
        inject_hang=False,
        inject_cancel=False,
    ):
        self.config = SimpleNamespace(agents=SimpleNamespace(directory="/agents"))
        self.mission_record_service = None
        self.status = status
        self.live = live
        self.enqueue_error = enqueue_error
        self.enqueue_hang = enqueue_hang
        self.inject_error = inject_error
        self.inject_hang = inject_hang
        self.inject_cancel = inject_cancel
        self.enqueue_calls: list[dict] = []
        self.injection_calls: list[tuple] = []

    def get_instance_info(self, _iid):
        return {"status": self.status}

    def has_live_graph_task(self, _iid):
        return self.live

    def set_injection(self, instance_id, content, **kwargs):
        self.injection_calls.append((instance_id, content, kwargs))
        if self.inject_cancel:
            raise asyncio.CancelledError()
        if self.inject_error:
            raise self.inject_error
        if self.inject_hang:
            time.sleep(1.0)
        return None

    async def enqueue_message_job(self, **kwargs):
        self.enqueue_calls.append(kwargs)
        if self.enqueue_error:
            raise self.enqueue_error
        if self.enqueue_hang:
            await asyncio.sleep(1.0)
        return SimpleNamespace(message_id="mq-1")


def _registry(monkeypatch, spool, manager, *, source_type="telegram"):
    from daemon.sources.mapper import InstanceMapper
    from daemon.sources.registry import SourceRegistry

    monkeypatch.setattr(
        "daemon.sources.registry.resolve_or_mint_fail_open", lambda *a, **k: None
    )
    monkeypatch.setattr(
        "daemon.sources.registry.attach_founding_message_fail_open",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        InstanceMapper, "get_or_create_instance", AsyncMock(return_value="inst-1")
    )
    reg = SourceRegistry(spool, manager)
    reg.get = lambda _sid: SimpleNamespace(source_type=source_type)
    return reg


def _msg():
    from daemon.sources.base import IncomingMessage

    return IncomingMessage(
        external_user_id="u-1",
        content=SECRET,
        source_id=SID,
        metadata={"telegram": {"message_id": EID}},
    )


def _loss_recorder(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        "daemon.sources.registry.record_intake_loss",
        lambda **kwargs: calls.append(kwargs),
    )
    return calls


# ── AC-A4.1 / A4.5 — durable-path exception is id-bearing + loud ───────


@pytest.mark.asyncio
async def test_a4_1_durable_failure_has_ids_stage_and_one_loss_row(monkeypatch, caplog):
    """M-A4-a (id-less except) and M-A4-d (skip mark_lost) RED here."""
    spool = _Spool()
    manager = _Manager(enqueue_error=RuntimeError(f"write-pause {SECRET}"))
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    with caplog.at_level("ERROR"):
        await reg._handle_message(SID, _msg())
    error_lines = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    assert len(error_lines) == 1
    line = error_lines[0]
    for token in ("inst-1", SID, EID, "enqueue", INTENT_KIND):
        assert token in line
    assert SECRET not in line
    assert "write-pause" not in line  # raw exception text NEVER logged
    assert len(losses) == 1
    assert losses[0]["instance_id"] == "inst-1"
    assert losses[0]["source_id"] == SID
    assert losses[0]["external_msg_id"] == EID
    assert losses[0]["stage"] == "enqueue"
    assert losses[0]["intent_kind"] == INTENT_KIND
    assert spool.state[EID] == "lost"
    assert spool.payloads[EID] is not None  # lost keeps the payload


@pytest.mark.asyncio
async def test_a4_5_write_pause_runtime_error_surfaces_with_enqueue_stage(monkeypatch, caplog):
    spool = _Spool()
    manager = _Manager(enqueue_error=RuntimeError("write paused (instance_messaging.py:2596)"))
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    with caplog.at_level("ERROR"):
        await reg._handle_message(SID, _msg())
    assert any("stage=enqueue" in r.getMessage() for r in caplog.records)
    assert losses[0]["stage"] == "enqueue"


# ── AC-A4.2 — CancelledError recorded AND re-raised ────────────────────


@pytest.mark.asyncio
async def test_a4_2_cancelled_error_is_recorded_and_reraised(monkeypatch):
    """M-A4-b (swallow CancelledError) RED here."""
    spool = _Spool()
    manager = _Manager(enqueue_error=asyncio.CancelledError())
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    with pytest.raises(asyncio.CancelledError):
        await reg._handle_message(SID, _msg())
    assert len(losses) == 1
    assert losses[0]["stage"] == "enqueue"
    assert spool.state[EID] == "lost"


# ── AC-A4.3 — bounded awaits on BOTH delivery shapes ───────────────────


@pytest.mark.asyncio
async def test_a4_3_durable_hung_await_times_out(monkeypatch):
    from daemon.sources import registry as regmod

    monkeypatch.setattr(regmod, "INTAKE_DEADLINE_S", 0.05)
    spool = _Spool()
    manager = _Manager(enqueue_hang=True)
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        await reg._handle_message(SID, _msg())
    assert time.monotonic() - started < 1.0
    assert losses[0]["stage"] == "enqueue"
    assert spool.state[EID] == "lost"


@pytest.mark.asyncio
async def test_a4_3_followup_hung_await_times_out(monkeypatch):
    """M-A4-c (remove wait_for on the FOLLOW-UP/inject path) RED here."""
    from daemon.sources import registry as regmod

    monkeypatch.setattr(regmod, "INTAKE_DEADLINE_S", 0.05)
    spool = _Spool()
    manager = _Manager(status="running", live=True, inject_hang=True)
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        await reg._handle_message(SID, _msg())
    assert time.monotonic() - started < 1.0
    assert losses[0]["stage"] == "inject"
    assert spool.state[EID] == "lost"
    assert manager.enqueue_calls == []  # never pretend success


def test_a4_3_pre_resolution_waits_are_not_wrapped():
    """F3: no wait_for before the mint commit."""
    import ast
    import inspect
    import textwrap

    from daemon.sources.registry import SourceRegistry

    src = textwrap.dedent(inspect.getsource(SourceRegistry._handle_message))
    tree = ast.parse(src)
    handler = tree.body[0]
    mint_line = next(
        n.lineno
        for n in ast.walk(handler)
        if isinstance(n, ast.Await)
        and isinstance(n.value, ast.Call)
        and isinstance(n.value.func, ast.Attribute)
        and n.value.func.attr == "get_or_create_instance"
    )
    wrapped = [
        n.lineno
        for n in ast.walk(handler)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "_bounded_intake"
    ]
    assert wrapped and min(wrapped) > mint_line


# ── AC-A4.4 — happy paths are silent ───────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("inject", [False, True])
async def test_a4_4_happy_path_has_no_loss_and_no_error(monkeypatch, caplog, inject):
    spool = _Spool()
    manager = _Manager(status="running" if inject else "idle", live=inject)
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    with caplog.at_level("ERROR"):
        await reg._handle_message(SID, _msg())
    assert losses == []
    assert [r for r in caplog.records if r.levelname == "ERROR"] == []
    assert spool.state[EID] == "enqueued"
    assert spool.payloads[EID] is None


# ── AC-A4.6 / A4.7 / A2.7 / A4.8 — the injection branch (CG-3) ─────────


@pytest.mark.asyncio
async def test_a4_6_set_injection_failure_falls_back_to_durable_enqueue(monkeypatch):
    """M-A4-f (no fallback) RED here."""
    spool = _Spool()
    manager = _Manager(
        status="running", live=True, inject_error=RuntimeError("FIFO unavailable")
    )
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    await reg._handle_message(SID, _msg())
    assert len(manager.enqueue_calls) == 1
    assert manager.enqueue_calls[0]["idempotency_key"] == f"inbound:{SID}:{EID}"
    assert spool.state[EID] == "enqueued"
    assert losses == []  # the message was NOT lost


@pytest.mark.asyncio
async def test_a4_7_cancel_during_inject_is_loud_and_reraised(monkeypatch):
    """M-A4-g (swallow cancellation during inject) RED here."""
    spool = _Spool()
    manager = _Manager(status="running", live=True, inject_cancel=True)
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    with pytest.raises(asyncio.CancelledError):
        await reg._handle_message(SID, _msg())
    assert len(losses) == 1
    assert losses[0]["stage"] == "inject"
    assert spool.state[EID] == "lost"
    assert manager.enqueue_calls == []


@pytest.mark.asyncio
async def test_a2_7_injection_delivery_clears_payload_and_dedups_redelivery(monkeypatch):
    """M-A4-e (no mark_enqueued after set_injection) RED here."""
    spool = _Spool()
    manager = _Manager(status="running", live=True)
    reg = _registry(monkeypatch, spool, manager)
    await reg._handle_message(SID, _msg())
    assert manager.injection_calls and not manager.enqueue_calls
    assert spool.state[EID] == "enqueued"
    assert spool.payloads[EID] is None
    assert ("mark_enqueued", SID, EID, "inst-1") in spool.calls
    before = len(manager.injection_calls)
    await reg._handle_message(SID, _msg())
    assert len(manager.injection_calls) == before  # redelivery is a dedup


def test_a4_8_every_set_injection_success_path_marks_enqueued():
    import ast
    import inspect
    import textwrap

    from daemon.sources.registry import SourceRegistry

    src = textwrap.dedent(inspect.getsource(SourceRegistry._handle_message))
    lines = src.splitlines()
    inject_lines = [i for i, ln in enumerate(lines) if "set_injection(" in ln]
    assert inject_lines
    for i in inject_lines:
        following = "\n".join(lines[i : i + 45])
        assert "mark_enqueued(" in following


# ── A4 boot wiring — the loss sink is installed at manager init ────────


def test_a4_loss_sink_is_wired_at_manager_init():
    import ast
    import inspect
    import textwrap

    from daemon.manager import InstanceManager

    src = textwrap.dedent(inspect.getsource(InstanceManager.__init__))
    tree = ast.parse(src)
    calls = [
        ast.unparse(n)
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "configure_loss_repository"
    ]
    assert len(calls) == 1
    assert "HuskRecoveryLedgerRepository" in calls[0]


@pytest.mark.asyncio
async def test_a4_wired_sink_writes_one_intake_loss_row():
    from sqlalchemy import create_engine, inspect as sa_inspect
    from sqlmodel import SQLModel

    from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
    from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository
    from daemon.services import dispatch_loss

    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(
        engine, tables=[HuskRecoveryLedger.__table__]
    )
    repo = HuskRecoveryLedgerRepository(engine)
    try:
        dispatch_loss.configure_loss_repository(repo)
        dispatch_loss.record_intake_loss(
            instance_id="inst-1",
            source_id=SID,
            external_msg_id=EID,
            stage="enqueue",
            intent_kind=INTENT_KIND,
            error_class="RuntimeError",
        )
        with engine.connect() as conn:
            rows = list(conn.exec_driver_sql("SELECT kind, actor FROM husk_recovery_ledger"))
        assert rows == [("loss", "intake")]
    finally:
        dispatch_loss.configure_loss_repository(None)


# ── F2 — injection-path mark_enqueued is best-effort (R1) ──────────────


@pytest.mark.asyncio
async def test_f2_injection_mark_enqueued_failure_is_best_effort(monkeypatch, caplog):
    spool = _Spool()
    spool.fail_mark_enqueued = True
    manager = _Manager(status="running", live=True)
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)
    with caplog.at_level("WARNING"):
        await reg._handle_message(SID, _msg())
    assert len(manager.injection_calls) == 1
    assert manager.enqueue_calls == []
    assert losses == []
    assert spool.state[EID] == "marked"  # mark failed -> not enqueued
    mark_warnings = [
        r for r in caplog.records
        if r.levelname == "WARNING" and "mark_enqueued" in r.getMessage()
    ]
    assert len(mark_warnings) == 1


# ── F3 — record_intake_loss runs off the event loop ────────────────────


@pytest.mark.asyncio
async def test_f3_record_intake_loss_runs_in_worker_thread(monkeypatch):
    import threading

    from sqlalchemy import create_engine
    from sqlmodel import SQLModel

    from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
    from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository
    from daemon.services import dispatch_loss

    class _ThreadRecordingRepo(HuskRecoveryLedgerRepository):
        def __init__(self, engine):
            super().__init__(engine)
            self.append_threads: list[int] = []

        def append(self, row):
            self.append_threads.append(threading.get_ident())
            return super().append(row)

    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[HuskRecoveryLedger.__table__])
    repo = _ThreadRecordingRepo(engine)
    dispatch_loss.configure_loss_repository(repo)
    try:
        loop_thread = threading.get_ident()

        # Exception path.
        spool = _Spool()
        manager = _Manager(enqueue_error=RuntimeError("boom"))
        reg = _registry(monkeypatch, spool, manager)
        try:
            await reg._handle_message(SID, _msg())
        except Exception:
            pass
        assert repo.append_threads, "append not called on exception path"
        assert all(t != loop_thread for t in repo.append_threads)

        # Cancellation path: records AND re-raises.
        repo2 = _ThreadRecordingRepo(engine)
        # reuse same engine but fresh repo instance for clean thread list
        dispatch_loss.configure_loss_repository(repo2)
        spool2 = _Spool()
        manager2 = _Manager(enqueue_error=asyncio.CancelledError())
        reg2 = _registry(monkeypatch, spool2, manager2)
        with pytest.raises(asyncio.CancelledError):
            await reg2._handle_message(SID, _msg())
        assert repo2.append_threads, "append not called on cancellation path"
        assert all(t != loop_thread for t in repo2.append_threads)
    finally:
        dispatch_loss.configure_loss_repository(None)


# ── F4 — fail-closed spool decision ────────────────────────────────────


@pytest.mark.asyncio
async def test_f4_unknown_spool_decision_is_loud_loss(monkeypatch, caplog):
    class _SpoolWeird(_Spool):
        def spool_inbound(self, *a, **k):
            super().spool_inbound(*a, **k)
            return "weird"

    spool = _SpoolWeird()
    manager = _Manager()
    reg = _registry(monkeypatch, spool, manager)
    losses = _loss_recorder(monkeypatch)

    # Capture the exception reaching the loss path to assert it names "weird".
    captured: list[BaseException] = []
    import daemon.sources.registry as regmod

    orig = regmod._record_intake_failure

    async def _capture(envelope, exc, source_repo):
        captured.append(exc)
        return await orig(envelope, exc, source_repo)

    monkeypatch.setattr(regmod, "_record_intake_failure", _capture)
    monkeypatch.setattr("daemon.sources.registry._record_intake_failure", _capture)

    with caplog.at_level("ERROR"):
        await reg._handle_message(SID, _msg())

    assert manager.enqueue_calls == []
    from daemon.sources.mapper import InstanceMapper
    assert InstanceMapper.get_or_create_instance.call_count == 0
    assert len(losses) == 1
    assert losses[0]["error_class"] == "RuntimeError"
    assert captured and "weird" in str(captured[0])
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1
