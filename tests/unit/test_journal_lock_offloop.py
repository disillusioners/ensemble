"""kg1-journallock (2026-12-11): the upgrade-journal lock wait runs OFF the
sweep's event loop.

THE DEFECT (measured): ``UpgradeJournalSweepService.sweep_wake_records``
called the SYNCHRONOUS ``uj.mark_wake_delivering`` — whose contended path
is ``lock_acquire(..., wait_s=30.0)``, a ``time.sleep(1.0)`` busy-wait —
DIRECTLY ON THE EVENT LOOP. Every task in the daemon stalled for the
duration of the wait (live capture 20261211T111104Z: max 20.916 s, p50
1.0015 s).

THE FIX (shape (b) — an async probe loop): the sweep now awaits
``uj.mark_wake_delivering_async`` — a step-for-step twin of the synchronous
CAS that probes the SAME lock with the SAME non-blocking
``lock_acquire(..., wait_s=0.0)`` call and YIELDS (``asyncio.sleep``)
between probes, keeping the SAME 30 s deadline and the SAME 1 s cadence.
The CAS body itself still runs on the loop thread (it holds the lock for
milliseconds and performs ONE atomic journal write — moving it off-loop
would only add a cross-thread read-modify-write race).

THE PROOFS (one per requirement):

* (a) ``test_busy_lock_does_not_block_the_event_loop`` — with the lock
  held by ANOTHER run, a ticker task in the SAME loop keeps ticking while
  the delivery waits ⇒ the loop is NOT blocked.
* (b) ``test_own_open_txn_returns_none_without_waiting`` — the
  own-open-txn identity early-return still returns ``None`` WITHOUT
  waiting (the incident-2026-10-31 livelock class).
* (c) ``test_cas_transition_happens_exactly_once`` — the CAS
  ``pending → delivering`` transition still happens EXACTLY once.
* (d) ``test_busy_window_never_clears_skips_and_retries_next_tick`` — a
  busy window that never clears ends in the skip-and-retry path (the group
  is skipped this tick; the next tick delivers).

Plus the failure-semantics leg (``test_async_failure_is_loud_and_skips``)
and the structural/deadline pins.

FENCES: scratch ``tmp_path`` installs only — never a live install dir, the
live journal or any DB. The wait budget is shortened through the
module-level constants (``WAKE_CAS_LOCK_WAIT_S`` / ``WAKE_CAS_LOCK_POLL_S``)
so the suite never burns 30 s of wall clock.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import logging
import os
import textwrap
import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.services.upgrade_journal_sweep import UpgradeJournalSweepService
from daemon.tools import upgrade_journal as uj
from daemon.tools.upgrade_journal import (
    PENDING_WAKE_GRACE_S,
    PendingWake,
    arm_pending_wake,
    iso_plus,
    journal_init,
    journal_read,
    now_iso,
)

RUN_ID = "r-kgl-0001"
FOREIGN_RUN_ID = "r-foreign-holder"
ARMED_AT = "2026-10-04T00:00:00Z"  # static past — the commit event is in scope


# ── Fixtures + helpers ──────────────────────────────────────────────────────


@pytest.fixture
def install(tmp_path: Path) -> Path:
    """Fresh staged-install fixture (scratch only — never a live dir)."""
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


def _make_wake(
    install_dir: Path,
    run_id: str = RUN_ID,
    kind: str = "promote",
) -> PendingWake:
    """Arm a PENDING wake whose grace window is in the FUTURE (the grace
    pass must HOLD it, never abandon it — the skip path under test)."""
    wake = PendingWake(
        run_id=run_id,
        kind=kind,
        env="demo",
        arming_instance_id="i-arm-1",
        arming_agent_id="ari",
        source="discord:user123",
        message_id="m-1",
        message_metadata={"k": "v"},
        target_version="1.2.3",
        mode=None,
        armed_at=ARMED_AT,
        expires_at=iso_plus(now_iso(), 3600),
        abandon_after=iso_plus(now_iso(), 3600 + PENDING_WAKE_GRACE_S),
        status="pending",
    )
    arm_pending_wake(install_dir, wake)
    return wake


def _append_history(
    install_dir: Path,
    event: str,
    detail: str,
    ts: str = "2026-10-04T00:01:00Z",
) -> None:
    """Append a real-shape history entry (``{ts, event, detail}``)."""
    data = journal_read(install_dir)
    history = data.get("history") or []
    history.append({"ts": ts, "event": event, "detail": detail})
    data["history"] = history
    uj.journal_write(install_dir, data)


def _msg_result(message_id: str = "m-test-1") -> Any:
    from daemon.services.messaging_types import AsyncMessageResult

    return AsyncMessageResult(
        message_id=message_id,
        instance_id="i-arm-1",
        status="queued",
        job_id=None,
        queued=True,
    )


def _mock_manager() -> MagicMock:
    manager = MagicMock()
    manager.enqueue_message = AsyncMock(return_value=_msg_result("m-test-1"))
    manager.stamp_user_origin_window = MagicMock()
    return manager


def _hold_lock_as_foreign_run(install_dir: Path) -> None:
    """Take the journal pipeline lock in ANOTHER run's name. The owner pid
    is THIS (alive) process ⇒ the stale-break legs can never fire ⇒ the
    lock stays busy for the whole test (the contended shape)."""
    acquired, busy = uj.lock_acquire(
        install_dir, FOREIGN_RUN_ID, owner_pid=os.getpid()
    )
    assert acquired, f"seed failed: journal lock busy ({busy})"


# ── (a) the loop is NOT blocked by the lock wait ────────────────────────────


class TestLoopNotBlocked:
    """The measured defect: a contended journal lock must never stall the
    event loop the sweep runs on."""

    async def test_busy_lock_does_not_block_the_event_loop(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A ticker task in the SAME loop keeps ticking while the wake
        waits for a lock held by ANOTHER run; the delivery then completes
        as soon as the holder releases."""
        # A short wait window: the PROOF is the loop's liveness, not the
        # wall-clock length of the wait.
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install)
        _append_history(install, "commit", "promote to 1.2.3")
        _hold_lock_as_foreign_run(install)

        manager = _mock_manager()
        service = UpgradeJournalSweepService(install, manager=manager)

        ticks = 0

        async def _ticker() -> None:
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0.005)

        ticker = asyncio.create_task(_ticker())
        sweep_task = asyncio.create_task(service.sweep_wake_records())
        try:
            await asyncio.sleep(0.5)
            # THE PROOF: the loop kept running while the CAS waited for
            # the contended lock. Under the old synchronous call the loop
            # was blocked inside ``lock_acquire``'s ``time.sleep`` loop
            # and this counter would not move.
            assert ticks >= 20, (
                "event loop was blocked during the journal-lock wait "
                f"(ticks={ticks})"
            )
            # The delivery is still WAITING (the lock is busy) and NO
            # partial CAS happened — the record is still ``pending``.
            assert not sweep_task.done(), (
                "the sweep finished before the busy lock was released"
            )
            records = uj.list_pending_wakes(install)
            assert len(records) == 1
            assert records[0].status == "pending"
            assert manager.enqueue_message.await_count == 0

            # Release the foreign holder ⇒ the probe takes the lock ⇒ the
            # CAS runs and the wake is delivered.
            assert uj.lock_release(install) is True
            result = await asyncio.wait_for(sweep_task, timeout=5)
            assert result.delivered == 1
            assert result.errors == 0
            assert manager.enqueue_message.await_count == 1
            assert uj.list_pending_wakes(install) == []
        finally:
            ticker.cancel()
            try:
                await ticker
            except asyncio.CancelledError:
                pass
            if not sweep_task.done():
                sweep_task.cancel()
                try:
                    await sweep_task
                except asyncio.CancelledError:
                    pass

    async def test_helper_yields_while_waiting(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The helper itself yields: a concurrent task in the same loop
        runs WHILE the helper waits for the contended lock."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 1.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install)
        _hold_lock_as_foreign_run(install)

        ticks = 0

        async def _ticker() -> None:
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0.005)

        ticker = asyncio.create_task(_ticker())
        try:
            cas_task = asyncio.create_task(
                uj.mark_wake_delivering_async(install, RUN_ID)
            )
            await asyncio.sleep(0.3)
            assert ticks >= 10, (
                f"helper blocked the loop while waiting (ticks={ticks})"
            )
            assert not cas_task.done()
            assert uj.lock_release(install) is True
            cas = await asyncio.wait_for(cas_task, timeout=5)
            assert cas is not None
            assert cas.status == "delivering"
        finally:
            ticker.cancel()
            try:
                await ticker
            except asyncio.CancelledError:
                pass


# ── (b) the identity early-return still skips WITHOUT waiting ───────────────


class TestIdentityEarlyReturn:
    """The incident-2026-10-31 livelock class: THIS run's own open
    (unflipped) ``in_flight`` txn holds the lock ⇒ retryable skip, NO
    wait at all."""

    async def test_own_open_txn_returns_none_without_waiting(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.5)
        acquired, busy = uj.lock_acquire(
            install, RUN_ID, owner_pid=os.getpid()
        )
        assert acquired, f"seed failed: journal lock busy ({busy})"
        uj.journal_update_field(
            install,
            "in_flight",
            {
                "kind": "restart",
                "target": "0.28.0",
                "started_at": now_iso(),
                "flipped": False,
                "owner_pid": os.getpid(),
                "run_id": RUN_ID,
            },
        )
        _make_wake(install, run_id=RUN_ID)

        started = time.monotonic()
        result = await uj.mark_wake_delivering_async(install, RUN_ID)
        elapsed = time.monotonic() - started
        assert result is None
        # No wait: the budget was 5 s — an entered wait loop would have
        # burned at least the poll interval (0.5 s) and the whole budget.
        assert elapsed < 0.5, f"the identity skip waited {elapsed:.3f}s"
        # Retryable skip: the wake stays pending and the holder's lock is
        # untouched (a skip must never release someone else's lock).
        records = uj.list_pending_wakes(install)
        assert len(records) == 1
        assert records[0].status == "pending"
        assert uj.lock_run_id(install) == RUN_ID


# ── (c) the CAS still happens exactly once ──────────────────────────────────


class TestCasExactlyOnce:
    async def test_cas_transition_happens_exactly_once(
        self, install: Path
    ) -> None:
        _make_wake(install, run_id=RUN_ID)
        first = await uj.mark_wake_delivering_async(install, RUN_ID)
        assert first is not None
        assert first.status == "delivering"
        data = journal_read(install)
        assert data["pending_wakes"][RUN_ID]["status"] == "delivering"
        # The second CAS is a LOSER (the gate requires status == pending)
        # ⇒ the transition happened EXACTLY once.
        second = await uj.mark_wake_delivering_async(install, RUN_ID)
        assert second is None
        data = journal_read(install)
        assert data["pending_wakes"][RUN_ID]["status"] == "delivering"
        assert len(data["pending_wakes"]) == 1

    async def test_cas_records_nothing_extra_in_the_journal(
        self, install: Path
    ) -> None:
        """The off-loop twin records EXACTLY what the synchronous twin
        records: one status flip, no history event, no extra field."""
        _make_wake(install, run_id=RUN_ID)
        before = journal_read(install)
        await uj.mark_wake_delivering_async(install, RUN_ID)
        after = journal_read(install)
        assert len(after.get("history") or []) == len(before.get("history") or [])
        assert set(after["pending_wakes"][RUN_ID]) == set(
            before["pending_wakes"][RUN_ID]
        )
        assert after["pending_wakes"][RUN_ID]["status"] == "delivering"
        assert after["pending_wakes"][RUN_ID]["run_id"] == RUN_ID


# ── (d) a busy window that never clears ⇒ skip and retry next tick ─────────


class TestBusyWindowSkipAndRetry:
    async def test_busy_window_never_clears_skips_and_retries_next_tick(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 0.3)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install)
        _append_history(install, "commit", "promote to 1.2.3")
        _hold_lock_as_foreign_run(install)

        manager = _mock_manager()
        service = UpgradeJournalSweepService(install, manager=manager)

        # Tick 1 — the lock never clears ⇒ the group is skipped, the wake
        # stays pending, nothing is enqueued, NO error is counted (the
        # busy window is a normal, documented outcome).
        result = await service.sweep_wake_records()
        assert result.delivered == 0
        assert result.errors == 0
        assert result.pending_at_end == 1
        assert manager.enqueue_message.await_count == 0
        records = uj.list_pending_wakes(install)
        assert len(records) == 1
        assert records[0].status == "pending"

        # Tick 2 — the holder released ⇒ the retry delivers.
        assert uj.lock_release(install) is True
        result2 = await service.sweep_wake_records()
        assert result2.delivered == 1
        assert result2.errors == 0
        assert manager.enqueue_message.await_count == 1
        assert uj.list_pending_wakes(install) == []

    async def test_busy_window_logs_the_skip_warning(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The busy-window outcome is LOGGED (the operator sees why the
        wake did not fire) with the synchronous twin's wording."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 0.2)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _hold_lock_as_foreign_run(install)
        with caplog.at_level(logging.WARNING):
            result = await uj.mark_wake_delivering_async(install, RUN_ID)
        assert result is None
        assert "lock NOT acquired" in caplog.text
        assert RUN_ID in caplog.text

    async def test_frozen_clock_still_terminates_the_wait(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A FROZEN monotonic clock must not spin forever. The suite's
        virtual-clock shim advances ``time.monotonic`` only on
        ``time.sleep`` — which the off-loop twin never calls — so the
        POLL budget (not the wall clock) ends the wait."""

        class _FrozenClock:
            def sleep(self, _seconds: float) -> None:
                return None

            def monotonic(self) -> float:
                return 1000.0

            def time(self) -> float:
                return time.time()

        monkeypatch.setattr(uj, "time", _FrozenClock(), raising=True)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 0.3)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _hold_lock_as_foreign_run(install)
        started = time.monotonic()
        result = await uj.mark_wake_delivering_async(install, RUN_ID)
        elapsed = time.monotonic() - started
        assert result is None
        assert elapsed < 5.0, (
            f"the frozen-clock wait did not terminate ({elapsed:.2f}s)"
        )


# ── failure semantics: an async failure is loud and skips the group ────────


class TestAsyncFailureSemantics:
    async def test_async_failure_is_loud_and_skips(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A failing lock probe ⇒ a loud WARNING, the group is skipped this
        tick (errors += 1), and NO partial CAS is possible."""
        _make_wake(install)
        _append_history(install, "commit", "promote to 1.2.3")

        def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise OSError("journal lock unavailable")

        monkeypatch.setattr(uj, "lock_acquire", _boom)
        manager = _mock_manager()
        service = UpgradeJournalSweepService(install, manager=manager)
        with caplog.at_level(logging.WARNING):
            result = await service.sweep_wake_records()
        assert result.delivered == 0
        assert result.errors == 1
        assert manager.enqueue_message.await_count == 0
        assert "mark_wake_delivering_async FAILED" in caplog.text
        # No partial CAS: the record is untouched (still ``pending``).
        records = uj.list_pending_wakes(install)
        assert len(records) == 1
        assert records[0].status == "pending"


# ── pins: the deadline, the shape and the call site ─────────────────────────


def _dotted(node: ast.AST) -> str:
    """Dotted name of a call target (``asyncio.sleep`` / ``uj.foo``)."""
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _fn_ast(func: Any) -> ast.AST:
    """AST of a function/method source (dedented)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    return tree.body[0]


def _call_names(fn: ast.AST) -> set[str]:
    """Dotted names of every call inside ``fn``."""
    names: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            dotted = _dotted(node.func)
            if dotted:
                names.add(dotted)
    return names


def _callee_names(fn: ast.AST) -> set[str]:
    """The bare (last-component) name of every call inside ``fn``."""
    return {name.split(".")[-1] for name in _call_names(fn)}


def _lock_acquire_wait_values(fn: ast.AST) -> list[float | None]:
    """The ``wait_s`` keyword of every ``lock_acquire`` call inside ``fn``
    (``None`` when the call relies on the default)."""
    values: list[float | None] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        if not _dotted(node.func).endswith("lock_acquire"):
            continue
        found: float | None = None
        for kw in node.keywords:
            if kw.arg == "wait_s":
                found = (
                    float(kw.value.value)
                    if isinstance(kw.value, ast.Constant)
                    else None
                )
        values.append(found)
    return values


class TestPins:
    def test_default_wait_budget_and_cadence_are_unchanged(self) -> None:
        """The 30 s deadline + 1 s cadence are the PRE-EXISTING ones (the
        off-loop twin changed WHERE the wait runs, never its budget)."""
        assert uj.WAKE_CAS_LOCK_WAIT_S == 30.0
        assert uj.WAKE_CAS_LOCK_POLL_S == 1.0

    def test_async_twin_never_blocks(self) -> None:
        """The async twin has no blocking sleep and no blocking acquire:
        every lock probe is non-blocking (``wait_s=0.0``) and the wait is
        an ``asyncio.sleep``."""
        fn = _fn_ast(uj.mark_wake_delivering_async)
        names = _call_names(fn)
        assert "asyncio.sleep" in names
        assert "time.sleep" not in names
        # Every lock_acquire call in the twin is NON-blocking.
        waits = _lock_acquire_wait_values(fn)
        assert waits, "the twin never probes the lock"
        assert all(w == 0.0 for w in waits), (
            f"the twin has a blocking acquire (wait_s={waits})"
        )
        # The blocking twin is NOT called from the async twin.
        assert "mark_wake_delivering" not in _callee_names(fn)

    def test_sweep_call_site_uses_the_async_twin(self) -> None:
        """The sweep's wake delivery awaits the OFF-LOOP twin — a
        regression to the synchronous call would re-introduce the
        event-loop stall."""
        fn = _fn_ast(UpgradeJournalSweepService.sweep_wake_records)
        callees = _callee_names(fn)
        assert "mark_wake_delivering_async" in callees
        assert "mark_wake_delivering" not in callees
