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
ARRIVING_RUN_ID = "r-kgl-0002-arriving"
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
    *,
    expires_at: str | None = None,
    abandon_after: str | None = None,
) -> PendingWake:
    """Arm a PENDING wake whose grace window is in the FUTURE (the grace
    pass must HOLD it, never abandon it — the skip path under test).

    ``expires_at`` / ``abandon_after`` may be overridden to seed a
    PAST-grace record (the grace-abandon path under test)."""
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
        expires_at=expires_at or iso_plus(now_iso(), 3600),
        abandon_after=abandon_after
        or iso_plus(now_iso(), 3600 + PENDING_WAKE_GRACE_S),
        status="pending",
    )
    arm_pending_wake(install_dir, wake)
    return wake


def _manager_recording_state(
    install_dir: Path,
    *,
    enqueue_delay_s: float = 0.0,
) -> tuple[MagicMock, dict[str, Any]]:
    """A manager mock whose ``enqueue_message`` RECORDS the wake's journal
    state at delivery time.

    The sweep calls ``enqueue_message`` AFTER the CAS (the record is
    ``delivering``) and BEFORE the structural removal — so the recorded
    status is the DIRECT proof that the wake was MARKED (``pending →
    delivering``) at the moment it was handed over.

    ``enqueue_delay_s`` holds the enqueue open for a moment: the wake
    then stays ``delivering`` WHILE a second pass probes the lock — the
    window in which the CAS gate (not the structural removal) is the only
    thing that can reject the second entry.
    """
    seen: dict[str, Any] = {}

    async def _enqueue(**kwargs: Any) -> Any:
        records = {r.run_id: r.status for r in uj.list_pending_wakes(install_dir)}
        seen["status_at_enqueue"] = records.get(
            kwargs.get("metadata", {})
            .get("system_context", {})
            .get("run_id")
        )
        seen["run_ids_enqueued"] = list(seen.get("run_ids_enqueued", [])) + [
            kwargs.get("metadata", {}).get("system_context", {}).get("run_id")
        ]
        if enqueue_delay_s:
            await asyncio.sleep(enqueue_delay_s)
        return _msg_result("m-test-1")

    manager = MagicMock()
    manager.enqueue_message = AsyncMock(side_effect=_enqueue)
    manager.stamp_user_origin_window = MagicMock()
    return manager, seen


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


# ── NO WAKE IS LOST — the contract the function NAME carries ─────────────────


class _Ticker:
    """A ticker task that records its own timestamps — the loop-liveness
    probe. ``max_gap`` is the sharpest number: the longest the event loop
    went without running a scheduled task (the blocking defect showed up
    as a ~30 s gap)."""

    def __init__(self) -> None:
        self.stamps: list[float] = []
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            self.stamps.append(time.monotonic())
            await asyncio.sleep(0.005)

    @property
    def count(self) -> int:
        return len(self.stamps)

    @property
    def max_gap(self) -> float:
        if len(self.stamps) < 2:
            return 0.0
        return max(b - a for a, b in zip(self.stamps, self.stamps[1:]))

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass


class TestNoWakeLost:
    """``mark_wake_delivering`` DELIVERS a wake — the name carries the
    contract. The off-loop wait must not trade the stall for a deferral,
    and the CAS must keep the delivery EXACTLY-ONCE across a re-entry."""

    async def test_wake_is_marked_and_delivered_in_the_same_pass(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """NOT a deferral: the wake the sweep picked up is MARKED (the CAS
        ``pending → delivering``) and DELIVERED in the SAME pass — the
        moment the journal lock frees. The journal state recorded at
        enqueue time is the direct proof of the MARK (the sweep enqueues
        AFTER the CAS and BEFORE the structural removal)."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _append_history(install, "commit", "promote to 1.2.3")
        _hold_lock_as_foreign_run(install)
        manager, seen = _manager_recording_state(install)
        service = UpgradeJournalSweepService(install, manager=manager)
        task = asyncio.create_task(service.sweep_wake_records())
        try:
            await asyncio.sleep(0.2)
            # While the lock is contended: no partial CAS, no delivery.
            assert not task.done()
            assert uj.list_pending_wakes(install)[0].status == "pending"
            assert manager.enqueue_message.await_count == 0
            # The lock frees ⇒ the wake is marked AND delivered NOW (not
            # handed to a later tick).
            assert uj.lock_release(install) is True
            result = await asyncio.wait_for(task, timeout=5)
            assert result.delivered == 1
            assert manager.enqueue_message.await_count == 1
            assert seen["status_at_enqueue"] == "delivering"
            # DELIVERED: the record was structurally removed.
            assert uj.list_pending_wakes(install) == []
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    async def test_wake_arriving_during_the_wait_is_not_lost(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A wake armed WHILE the sweep waits for the journal lock is not
        lost: the next pass picks it up and MARKS + DELIVERS it — the
        SAME next-tick mechanism today's other await points (the
        ``enqueue_message`` await) already use. It is never stranded in
        ``delivering`` and never dropped."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _append_history(install, "commit", "promote to 1.2.3")
        _hold_lock_as_foreign_run(install)
        manager, seen = _manager_recording_state(install)
        service = UpgradeJournalSweepService(install, manager=manager)
        task = asyncio.create_task(service.sweep_wake_records())
        try:
            await asyncio.sleep(0.15)
            # A wake ARRIVES during the wait (the arming lane can run
            # again — the loop is not blocked).
            _make_wake(install, run_id=ARRIVING_RUN_ID)
            # The in-flight wake is delivered in THIS pass.
            assert uj.lock_release(install) is True
            result = await asyncio.wait_for(task, timeout=5)
            assert result.delivered == 1
            assert seen["run_ids_enqueued"] == [RUN_ID]
            # The arriving wake is NOT lost: the next pass marks and
            # delivers it.
            result2 = await service.sweep_wake_records()
            assert result2.delivered == 1
            assert seen["run_ids_enqueued"] == [RUN_ID, ARRIVING_RUN_ID]
            assert seen["status_at_enqueue"] == "delivering"
            assert uj.list_pending_wakes(install) == []
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    async def test_concurrent_reentry_delivers_exactly_once(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The DUPLICATION race an off-loop wait opens: two sweep passes
        over the SAME group (the second re-enters before the first wait
        settles). The CAS ITSELF must reject the second entry — exactly
        ONE delivery, no double-deliver.

        The gate is proven directly by
        ``TestCasExactlyOnce::test_cas_transition_happens_exactly_once``
        (the CAS returns ``None`` unless the record is ``pending``); here
        it is proven END-TO-END: the losing pass skips CLEANLY (no
        delivery, no error) and the journal ends with the record removed
        exactly once."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _append_history(install, "commit", "promote to 1.2.3")
        _hold_lock_as_foreign_run(install)
        # The enqueue is held open: the winner's record then stays
        # ``delivering`` (NOT yet removed) while the loser probes the
        # lock — so the CAS GATE, not the structural removal, is what
        # rejects the second entry.
        manager, seen = _manager_recording_state(
            install, enqueue_delay_s=0.5
        )
        service_a = UpgradeJournalSweepService(install, manager=manager)
        service_b = UpgradeJournalSweepService(install, manager=manager)
        task_a = asyncio.create_task(service_a.sweep_wake_records())
        task_b = asyncio.create_task(service_b.sweep_wake_records())
        try:
            await asyncio.sleep(0.2)
            assert uj.lock_release(install) is True
            res_a = await asyncio.wait_for(task_a, timeout=10)
            res_b = await asyncio.wait_for(task_b, timeout=10)
            # EXACTLY ONE delivery across the re-entry.
            assert manager.enqueue_message.await_count == 1
            assert res_a.delivered + res_b.delivered == 1
            assert seen["run_ids_enqueued"] == [RUN_ID]
            # The winner MARKED the wake (the record was ``delivering``
            # when it was handed over).
            assert seen["status_at_enqueue"] == "delivering"
            # The losing pass skipped CLEANLY (a CAS-loser is not an
            # error — the wake is delivered, not retried).
            assert res_a.errors + res_b.errors == 0
            # The record is removed exactly once.
            assert uj.list_pending_wakes(install) == []
        finally:
            for t in (task_a, task_b):
                if not t.done():
                    t.cancel()
                    try:
                        await t
                    except asyncio.CancelledError:
                        pass


# ── the CLASS is closed: the three sibling transitions too ─────────────────


class TestSiblingPathsOffLoop:
    """``mark_wake_pending`` / ``mark_wake_delivered`` / ``mark_wake_abandoned``
    took the SAME 30 s lock wait on the SAME event loop — the class
    closure. Each twin keeps the same deadline, cadence and journal
    content; only the wait's location changes."""

    async def test_delivered_twin_does_not_block_the_loop(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``mark_wake_delivered`` — the structural removal the sweep runs
        right after the enqueue."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _hold_lock_as_foreign_run(install)
        ticker = _Ticker()
        await ticker.start()
        try:
            task = asyncio.create_task(
                uj.mark_wake_delivered_async(install, RUN_ID, "m-test-1")
            )
            await asyncio.sleep(0.4)
            assert ticker.count >= 20, (
                f"the loop was blocked by the delivered-twin wait "
                f"(ticks={ticker.count})"
            )
            assert ticker.max_gap < 0.5, (
                f"the loop gap was {ticker.max_gap:.3f}s"
            )
            assert not task.done()
            # The removal was skipped — the record is untouched.
            assert uj.list_pending_wakes(install)[0].status == "pending"
            # The lock frees ⇒ the removal happens.
            assert uj.lock_release(install) is True
            await asyncio.wait_for(task, timeout=5)
            assert uj.list_pending_wakes(install) == []
        finally:
            await ticker.stop()

    async def test_pending_twin_does_not_block_the_loop(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``mark_wake_pending`` — the ``delivering → pending`` rollback
        the sweep runs when ``enqueue_message`` fails."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        # The rollback only applies to a ``delivering`` record.
        assert uj.mark_wake_delivering(install, RUN_ID) is not None
        _hold_lock_as_foreign_run(install)
        ticker = _Ticker()
        await ticker.start()
        try:
            task = asyncio.create_task(
                uj.mark_wake_pending_async(install, RUN_ID)
            )
            await asyncio.sleep(0.4)
            assert ticker.count >= 20, (
                f"the loop was blocked by the pending-twin wait "
                f"(ticks={ticker.count})"
            )
            assert ticker.max_gap < 0.5
            assert not task.done()
            # The rollback was skipped — the record stays ``delivering``.
            assert uj.list_pending_wakes(install)[0].status == "delivering"
            assert uj.lock_release(install) is True
            rolled = await asyncio.wait_for(task, timeout=5)
            assert rolled is not None
            assert rolled.status == "pending"
            assert uj.list_pending_wakes(install)[0].status == "pending"
        finally:
            await ticker.stop()

    async def test_abandoned_twin_does_not_block_the_loop(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``mark_wake_abandoned`` — the terminal cleanup + history event
        the grace pass / kill-switch pass / ari fall-back run."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        _make_wake(install, run_id=RUN_ID)
        _hold_lock_as_foreign_run(install)
        ticker = _Ticker()
        await ticker.start()
        try:
            task = asyncio.create_task(
                uj.mark_wake_abandoned_async(install, RUN_ID, "grace_expired")
            )
            await asyncio.sleep(0.4)
            assert ticker.count >= 20, (
                f"the loop was blocked by the abandoned-twin wait "
                f"(ticks={ticker.count})"
            )
            assert ticker.max_gap < 0.5
            assert not task.done()
            # The abandon was skipped — the record is untouched.
            assert uj.list_pending_wakes(install)[0].status == "pending"
            assert uj.lock_release(install) is True
            await asyncio.wait_for(task, timeout=5)
            # The abandon ran: the record is gone and the history event
            # was written.
            assert uj.list_pending_wakes(install) == []
            events = [
                (e["event"], e["detail"])
                for e in (journal_read(install).get("history") or [])
            ]
            assert any(
                ev == "wake_abandoned" and RUN_ID in detail
                for ev, detail in events
            )
        finally:
            await ticker.stop()

    async def test_grace_pass_does_not_block_the_loop(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The sweep's GRACE pass runs INSIDE the tick — with the journal
        lock contended it must not stall the loop either (it used to
        burn the same 30 s wait on the loop thread)."""
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)
        monkeypatch.setattr(uj, "now_iso", lambda: "2026-10-04T00:30:00Z")
        # A PAST-GRACE wake with NO terminal event (not deliverable) ⇒
        # the grace pass abandons it.
        _make_wake(
            install,
            run_id=RUN_ID,
            expires_at="2026-10-04T00:10:00Z",
            abandon_after="2026-10-04T00:20:00Z",
        )
        _hold_lock_as_foreign_run(install)
        manager = _mock_manager()
        service = UpgradeJournalSweepService(install, manager=manager)
        ticker = _Ticker()
        await ticker.start()
        task = asyncio.create_task(service.sweep_wake_records())
        try:
            await asyncio.sleep(0.4)
            assert ticker.count >= 20, (
                f"the loop was blocked by the grace pass "
                f"(ticks={ticker.count})"
            )
            assert ticker.max_gap < 0.5
            assert not task.done()
            assert uj.lock_release(install) is True
            result = await asyncio.wait_for(task, timeout=5)
            assert result.abandoned == 1
            assert uj.list_pending_wakes(install) == []
            events = [
                (e["event"], e["detail"])
                for e in (journal_read(install).get("history") or [])
            ]
            assert any(
                ev == "wake_abandoned" and "grace_expired" in detail
                for ev, detail in events
            )
        finally:
            await ticker.stop()
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass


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
        off-loop twins changed WHERE the wait runs, never its budget)."""
        assert uj.WAKE_CAS_LOCK_WAIT_S == 30.0
        assert uj.WAKE_CAS_LOCK_POLL_S == 1.0

    def test_offloop_wait_helper_never_blocks(self) -> None:
        """The shared off-loop wait helper: ``asyncio.sleep`` between
        NON-BLOCKING probes (``wait_s=0.0``) — never a blocking sleep and
        never a blocking acquire."""
        fn = _fn_ast(uj._wake_lock_acquire_async)
        names = _call_names(fn)
        assert "asyncio.sleep" in names
        assert "time.sleep" not in names
        waits = _lock_acquire_wait_values(fn)
        assert waits, "the helper never probes the lock"
        assert all(w == 0.0 for w in waits), (
            f"the helper has a blocking acquire (wait_s={waits})"
        )

    def test_async_twins_never_call_the_blocking_twins(self) -> None:
        """NONE of the FOUR off-loop twins calls its synchronous twin (the
        blocking 30 s acquire) — the whole class is closed."""
        twins = (
            uj.mark_wake_delivering_async,
            uj.mark_wake_pending_async,
            uj.mark_wake_delivered_async,
            uj.mark_wake_abandoned_async,
        )
        blocking = (
            "mark_wake_delivering",
            "mark_wake_pending",
            "mark_wake_delivered",
            "mark_wake_abandoned",
        )
        for twin in twins:
            callees = _callee_names(_fn_ast(twin))
            for name in blocking:
                assert name not in callees, (
                    f"{twin.__name__} calls the blocking {name}"
                )

    def test_sweep_uses_only_the_offloop_twins(self) -> None:
        """Every wake-marking call the sweep makes is an OFF-LOOP twin —
        a regression to a synchronous call would re-introduce the
        event-loop stall on that path."""
        methods = (
            UpgradeJournalSweepService.sweep_wake_records,
            UpgradeJournalSweepService._grace_pass,
            UpgradeJournalSweepService._deliver_wake_ari_fallback,
        )
        blocking = (
            "mark_wake_delivering",
            "mark_wake_pending",
            "mark_wake_delivered",
            "mark_wake_abandoned",
        )
        for method in methods:
            callees = _callee_names(_fn_ast(method))
            for name in blocking:
                assert name not in callees, (
                    f"{method.__qualname__} calls the blocking {name}"
                )
            assert any(
                c.startswith("mark_wake_") and c.endswith("_async")
                for c in callees
            ), f"{method.__qualname__} calls no off-loop twin"

    def test_grace_pass_is_async(self) -> None:
        """The grace pass runs INSIDE the tick — it must be awaitable, or
        its abandon would block the loop again."""
        assert inspect.iscoroutinefunction(
            UpgradeJournalSweepService._grace_pass
        )


# ── (e) cancellation during the rollback lock-wait (kg1-journallock-r1) ─────


class TestCancelMidRollbackLockWait:
    """REQUIRED (kg1-journallock-r1): cancel mid-rollback-lock-wait.

    Hold the journal lock with another run, start the rollback
    (``mark_wake_pending_async`` on a ``delivering`` record), CANCEL the
    task while it waits, then assert the record is NOT stuck ``delivering``
    AND the wake is deliverable EXACTLY ONCE (the next pass delivers it
    once, no duplicate).
    """

    async def test_cancel_mid_rollback_lock_wait_leaves_pending_and_delivers_once(
        self,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_WAIT_S", 5.0)
        monkeypatch.setattr(uj, "WAKE_CAS_LOCK_POLL_S", 0.02)

        _make_wake(install)
        # Flip the record into ``delivering`` (the pre-condition for a
        # rollback) via the synchronous CAS twin.
        cas = uj.mark_wake_delivering(install, RUN_ID)
        assert cas is not None and cas.status == "delivering"
        # A terminal event so the wake is deliverable on the next pass.
        _append_history(install, "commit", "promote to 1.2.3")

        # Hold the lock in ANOTHER run's name (foreign holder, alive pid).
        _hold_lock_as_foreign_run(install)

        # Start the rollback; it must wait for the foreign holder.
        task = asyncio.create_task(
            uj.mark_wake_pending_async(install, RUN_ID)
        )
        try:
            await asyncio.sleep(0.2)
            assert not task.done(), "rollback finished before the cancel landed"

            # Cancel mid-wait.
            task.cancel()
            # Release the foreign holder from the main coroutine so the
            # cancellation-time completion can acquire the lock.
            assert uj.lock_release(install) is True

            try:
                await asyncio.wait_for(task, timeout=5)
            except asyncio.CancelledError:
                pass

            # The record must NOT be stuck ``delivering``.
            recs = uj.list_pending_wakes(install)
            assert len(recs) == 1, f"expected 1 record, got {len(recs)}"
            assert recs[0].status == "pending", (
                f"record stuck in {recs[0].status!r}, expected 'pending'"
            )

            # The wake must be deliverable EXACTLY ONCE on the next pass.
            manager = _mock_manager()
            service = UpgradeJournalSweepService(install, manager=manager)
            result = await asyncio.wait_for(service.sweep_wake_records(), timeout=10)
            assert result.delivered == 1, f"expected delivered=1, got {result.delivered}"
            assert result.errors == 0
            assert manager.enqueue_message.await_count == 1
            assert uj.list_pending_wakes(install) == []
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
