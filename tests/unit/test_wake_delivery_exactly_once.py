"""kg1-fix2-m2 (2026-12-12): the sweep half of the "off-loop wake
compensation" cancel path delivers a wake EXACTLY ONCE.

THE THREE DEFECTS (all in ``daemon/services/upgrade_journal_sweep.py``):

(1) DUPLICATE DELIVERY — the per-group ``except asyncio.CancelledError``
    arm rolled the wakes back to ``pending`` whenever ``message_id is
    None``. But the enqueue COMMITS IN A THREAD
    (``daemon/services/instance_messaging.py``: the DB prelude runs under
    ``asyncio.to_thread(self._prepare_enqueued_message, ...)`` and the
    ``session.commit()`` happens INSIDE that thread), so cancelling the
    awaiting task does NOT stop the commit: the MessageQueue/Task rows
    LAND while the caller sees ``CancelledError`` with no ``message_id``.
    The rollback then let the NEXT tick re-claim the record and deliver a
    SECOND wake notification for a wake that was already enqueued.

(2) MISSING LEASE GATE — ``_recover_stranded_delivering`` re-pended EVERY
    ``delivering`` record with no lease/age gate. The CAS gate
    (``status == "pending"``) is the only thing stopping two sweeps from
    delivering one group twice (the boot sweep and the periodic tick have
    NO mutual exclusion).

(3) BLOCKING DB READ ON THE EVENT LOOP — the recovery leg called the
    SYNCHRONOUS ``repo.get_by_instance(...)`` (an unbounded SELECT per
    stranded record) directly on the sweep's event loop.

THE PROOFS (one per defect, plus the recovery-leg wiring pin the reviewer
asked for — the recovery leg had ZERO test references before this file):

* (1) ``test_cancelled_delivery_leaves_the_record_delivering`` + the
      exactly-once twin ``test_cancelled_delivery_is_not_redelivered_on_
      the_next_tick`` — a cancellation with no ``message_id`` leaves the
      record in ``delivering``; the next tick arbitrates it on the
      MessageQueue evidence and delivers NOTHING (one enqueue in total).
* (2) ``test_fresh_lease_is_not_re_pended`` — a ``delivering`` record
      with a FRESH ``delivering_at`` lease is LEFT ALONE. This is the
      M7-DISCRIMINATING test: the "no lease gate" mutant (re-pend every
      ``delivering`` record) goes RED on it. The complementary legs pin
      the expired / absent lease behaviour (re-pend without evidence,
      structural removal WITH evidence).
* (3) ``test_db_evidence_read_does_not_block_the_event_loop`` — a
      repository whose ``get_by_instance`` blocks on ``time.sleep`` must
      not stall the sweep's event loop.

FENCES: scratch ``tmp_path`` installs only — never a live install dir, the
live journal or any DB. The lease stamp is seeded DIRECTLY in the raw
journal record (``raw["delivering_at"] = <ISO>``) so the lease-gate proofs
are meaningful on THIS branch, before the parallel lease module (the
``delivering_at`` stamp + the canonical ``WAKE_DELIVERING_LEASE_S``)
merges. The TTL is read through ``getattr(uj, "WAKE_DELIVERING_LEASE_S",
120.0)`` — the merge-order bridge — and pinned by
``test_lease_ttl_constant_is_pinned``.
"""
from __future__ import annotations

import asyncio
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

RUN_ID = "r-kg1fix2-0001"
ARMED_AT = "2026-10-04T00:00:00Z"  # static past — the commit event is in scope
ARMING_INSTANCE_ID = "i-arm-1"


# ── Fixtures + helpers ──────────────────────────────────────────────────────


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fresh staged-install fixture (scratch only — never a live dir).

    The kill-switch is pinned ON so the arm + the sweep behave identically
    whatever the ambient environment says."""
    monkeypatch.setenv(uj.ARM_NOTIFY_KILL_SWITCH_ENV, "1")
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


def _arm_wake(
    install_dir: Path,
    run_id: str = RUN_ID,
    kind: str = "promote",
) -> PendingWake:
    """Arm a PENDING wake whose grace window is in the FUTURE (the grace
    pass must HOLD it, never abandon it)."""
    wake = PendingWake(
        run_id=run_id,
        kind=kind,
        env="demo",
        arming_instance_id=ARMING_INSTANCE_ID,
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


def _raw_record(install_dir: Path, run_id: str = RUN_ID) -> dict[str, Any]:
    data = journal_read(install_dir)
    pending = data.get("pending_wakes")
    if not isinstance(pending, dict):
        return {}
    rec = pending.get(run_id)
    return rec if isinstance(rec, dict) else {}


def _status(install_dir: Path, run_id: str = RUN_ID) -> str | None:
    """The raw record's ``status`` (``None`` when the record is gone)."""
    return _raw_record(install_dir, run_id).get("status")


def _patch_raw(install_dir: Path, run_id: str, **fields: Any) -> None:
    """Patch fields on the RAW journal record (bypasses the dataclass).

    The lease stamp (``delivering_at``) is written by the PARALLEL lease
    module; on THIS branch the dataclass does not know the field, so the
    raw record is the only place it can be seeded."""
    data = journal_read(install_dir)
    pending = data.get("pending_wakes")
    assert isinstance(pending, dict), "pending_wakes missing"
    rec = pending.get(run_id)
    assert isinstance(rec, dict), "pending record missing"
    rec.update(fields)
    pending[run_id] = rec
    data["pending_wakes"] = pending
    uj.journal_write(install_dir, data)


def _seed_delivering(
    install_dir: Path,
    run_id: str = RUN_ID,
    *,
    delivering_at: str | None = None,
) -> None:
    """Seed a RAW ``delivering`` record (optionally with a lease stamp)."""
    _arm_wake(install_dir, run_id)
    fields: dict[str, Any] = {"status": "delivering"}
    if delivering_at is not None:
        fields["delivering_at"] = delivering_at
    _patch_raw(install_dir, run_id, **fields)


def _msg_result(message_id: str = "m-test-1") -> Any:
    from daemon.services.messaging_types import AsyncMessageResult

    return AsyncMessageResult(
        message_id=message_id,
        instance_id=ARMING_INSTANCE_ID,
        status="queued",
        job_id=None,
        queued=True,
    )


def _queue_row(run_id: str) -> Any:
    """A MessageQueue-shaped row carrying the committed-enqueue evidence.

    ``system_context.run_id`` is stored VERBATIM in the row's
    ``message_metadata`` (``instance_messaging.py``) — that is the
    evidence the recovery leg arbitrates on."""
    row = MagicMock()
    row.message_metadata = {"system_context": {"run_id": run_id}}
    return row


class _FakeQueueRepo:
    """Minimal stand-in for the message-queue repository.

    ``delay_s`` makes ``get_by_instance`` a BLOCKING SELECT (the shape
    the off-loop proof needs)."""

    def __init__(self, rows: list[Any] | None = None, delay_s: float = 0.0):
        self.rows = list(rows or [])
        self.delay_s = delay_s
        self.calls: list[str] = []

    def get_by_instance(self, instance_id: str) -> list[Any]:
        self.calls.append(instance_id)
        if self.delay_s:
            time.sleep(self.delay_s)
        return list(self.rows)


def _manager(
    enqueue_side_effect: Any = None,
    repo: Any = None,
) -> MagicMock:
    manager = MagicMock()
    if enqueue_side_effect is not None:
        manager.enqueue_message = AsyncMock(side_effect=enqueue_side_effect)
    else:
        manager.enqueue_message = AsyncMock(return_value=_msg_result())
    manager.stamp_user_origin_window = MagicMock()
    # Explicit — a bare MagicMock auto-creates the attribute and the
    # recovery leg would then "find" a repository that returns garbage.
    manager._queue_repository = repo
    return manager


# ── (1) the cancel arm: no rollback, no duplicate ───────────────────────────


class TestCancelArm:
    """Defect (1): the cancelled group delivery must NOT roll the record
    back to ``pending`` — the enqueue commits in a worker thread, so a
    rollback re-delivers an already-enqueued wake."""

    async def test_cancelled_delivery_leaves_the_record_delivering(
        self, install: Path
    ) -> None:
        _arm_wake(install)
        _append_history(install, "commit", "promote to 1.2.3")
        entered = asyncio.Event()
        calls: list[dict[str, Any]] = []

        async def _enqueue(**kwargs: Any) -> Any:
            calls.append(kwargs)
            entered.set()
            await asyncio.sleep(3600)  # cancelled inside the enqueue

        manager = _manager(enqueue_side_effect=_enqueue, repo=None)
        service = UpgradeJournalSweepService(install, manager=manager)

        task = asyncio.create_task(service.sweep_wake_records())
        await asyncio.wait_for(entered.wait(), timeout=10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert len(calls) == 1, "the group delivery never reached the enqueue"
        assert _status(install, RUN_ID) == "delivering", (
            "a cancelled group delivery must NOT roll the record back to "
            "'pending' — the enqueue commits in a worker thread, so the "
            "rollback would let the next tick deliver the wake a SECOND time"
        )

    async def test_cancelled_delivery_with_fresh_lease_is_left_alone(
        self, install: Path
    ) -> None:
        """THE EXACTLY-ONCE PROOF (half (a)): FRESH lease.

        Tick 1: the group delivery is cancelled inside the enqueue (no
        ``message_id``). The record is left in ``delivering`` with whatever
        lease the CAS stamped (on the merged tree a FRESH ``delivering_at``).

        We then seed a FRESH lease explicitly (merge-state-independent: on
        the pre-merge branch the CAS does not stamp one, so we stamp it
        ourselves in the raw record) and use a repository that returns NO
        evidence. The next tick's recovery leg must LEAVE the record
        ``delivering`` (the lease gate protects the re-pend branch) and
        deliver NOTHING a second time (the deliver pass skips a
        ``delivering`` record — CAS requires ``pending``)."""
        _arm_wake(install)
        _append_history(install, "commit", "promote to 1.2.3")
        entered = asyncio.Event()
        calls: list[dict[str, Any]] = []

        async def _enqueue(**kwargs: Any) -> Any:
            calls.append(kwargs)
            if len(calls) == 1:
                entered.set()
                await asyncio.sleep(3600)  # cancelled inside the enqueue
            return _msg_result("m-test-1")

        repo = _FakeQueueRepo(rows=[])  # no committed-enqueue evidence
        manager = _manager(enqueue_side_effect=_enqueue, repo=repo)
        service = UpgradeJournalSweepService(install, manager=manager)

        task = asyncio.create_task(service.sweep_wake_records())
        await asyncio.wait_for(entered.wait(), timeout=10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(calls) == 1

        # Seed a FRESH lease (merge-state-independent).
        _patch_raw(install, RUN_ID, delivering_at=now_iso())

        # The next tick — the lease gate must leave it alone.
        await service.sweep_wake_records()

        assert len(calls) == 1, (
            "the wake was delivered TWICE — the next tick re-claimed the "
            "cancelled delivery (the rollback-to-pending defect)"
        )
        assert manager.enqueue_message.await_count == 1
        assert _status(install, RUN_ID) == "delivering", (
            "a delivering record with a FRESH lease and no evidence must be "
            "LEFT ALONE (the lease gate protects the re-pend branch); "
            "re-pending it would hand a SECOND delivery to the other sweep"
        )

    async def test_cancelled_delivery_with_expired_lease_is_arbitrated(
        self, install: Path
    ) -> None:
        """THE EXACTLY-ONCE PROOF (half (b)): EXPIRED lease + evidence.

        Tick 1: the group delivery is cancelled inside the enqueue (no
        ``message_id``) — the enqueue's worker thread still committed the
        MessageQueue row (that is the evidence the repo hands back).

        We then seed an EXPIRED lease explicitly (merge-state-independent)
        so the re-pend branch is eligible, but the evidence branch fires
        FIRST (lease-independent) and structurally removes the record —
        NOTHING is delivered a second time."""
        _arm_wake(install)
        _append_history(install, "commit", "promote to 1.2.3")
        entered = asyncio.Event()
        calls: list[dict[str, Any]] = []

        async def _enqueue(**kwargs: Any) -> Any:
            calls.append(kwargs)
            if len(calls) == 1:
                entered.set()
                await asyncio.sleep(3600)  # cancelled inside the enqueue
            return _msg_result("m-test-1")

        repo = _FakeQueueRepo(rows=[_queue_row(RUN_ID)])
        manager = _manager(enqueue_side_effect=_enqueue, repo=repo)
        service = UpgradeJournalSweepService(install, manager=manager)

        task = asyncio.create_task(service.sweep_wake_records())
        await asyncio.wait_for(entered.wait(), timeout=10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(calls) == 1

        # Seed an EXPIRED lease (merge-state-independent).
        _patch_raw(install, RUN_ID, delivering_at=iso_plus(now_iso(), -200))

        # The next tick — the evidence branch arbitrates on the evidence.
        await service.sweep_wake_records()

        assert len(calls) == 1, (
            "the wake was delivered TWICE — the next tick re-claimed the "
            "cancelled delivery (the rollback-to-pending defect)"
        )
        assert manager.enqueue_message.await_count == 1
        assert _status(install, RUN_ID) is None, (
            "the arbitrated record was not structurally removed"
        )


# ── (2) the recovery leg: the lease gate ───────────────────────────────────


class TestRecoveryLeaseGate:
    """Defect (2): the recovery leg must arbitrate ONLY records whose
    delivery lease is EXPIRED (or absent). A FRESH lease means a live
    holder may still be delivering — re-pending it produces a second
    delivery."""

    async def test_fresh_lease_is_not_re_pended(self, install: Path) -> None:
        """THE M7-DISCRIMINATING PROOF.

        A ``delivering`` record with a FRESH lease is left ALONE. The
        "no lease gate" mutant (re-pend every ``delivering`` record)
        turns this record into ``pending`` ⇒ this test goes RED."""
        _seed_delivering(install, delivering_at=now_iso())
        manager = _manager(repo=_FakeQueueRepo(rows=[]))
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) == "delivering", (
            "a delivering record with a FRESH lease belongs to a live "
            "holder — the recovery leg must leave it alone (re-pending it "
            "hands a SECOND delivery to the other sweep)"
        )

    async def test_expired_lease_without_evidence_is_re_pended(
        self, install: Path
    ) -> None:
        """An EXPIRED lease with no MessageQueue evidence ⇒ the re-delivery
        path: the record goes back to ``pending``."""
        _seed_delivering(install, delivering_at=iso_plus(now_iso(), -200))
        manager = _manager(repo=_FakeQueueRepo(rows=[]))
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) == "pending", (
            "an expired lease with no committed-enqueue evidence must be "
            "re-pended so the next tick delivers it"
        )

    async def test_expired_lease_with_evidence_is_marked_delivered(
        self, install: Path
    ) -> None:
        """An EXPIRED lease WITH the committed-enqueue evidence ⇒ the
        record is structurally removed (NO duplicate)."""
        _seed_delivering(install, delivering_at=iso_plus(now_iso(), -200))
        manager = _manager(repo=_FakeQueueRepo(rows=[_queue_row(RUN_ID)]))
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) is None, (
            "the recovery leg must remove the record when the MessageQueue "
            "evidence proves the wake was already enqueued"
        )

    async def test_absent_lease_is_arbitrated(self, install: Path) -> None:
        """An ABSENT lease ⇒ no lease evidence ⇒ no live holder ⇒ the
        record is arbitrated (re-pended without evidence)."""
        _seed_delivering(install)
        manager = _manager(repo=_FakeQueueRepo(rows=[]))
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) == "pending"

    async def test_unparseable_lease_counts_as_expired(
        self, install: Path
    ) -> None:
        """A garbage lease stamp is NO lease evidence ⇒ arbitrated."""
        _seed_delivering(install, delivering_at="not-a-timestamp")
        manager = _manager(repo=_FakeQueueRepo(rows=[]))
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) == "pending"

    async def test_pending_records_are_untouched(self, install: Path) -> None:
        """The lease gate arbitrates ``delivering`` records ONLY.

        A ``pending`` record is left alone — the normal deliver pass claims
        it (this is the invariant the independent tester pack
        ``kg1_cancel_during_wait_unit_test.sh`` relies on: its record is
        ``pending`` when the sweep pass runs)."""
        _arm_wake(install)
        manager = _manager(repo=_FakeQueueRepo(rows=[]))
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) == "pending"

    async def test_broken_repository_falls_back_to_the_rollback_path(
        self, install: Path
    ) -> None:
        """The evidence lookup is best-effort: an exception ⇒
        ``already_delivered = False`` ⇒ the re-pend path — and the leg
        NEVER raises."""
        _seed_delivering(install, delivering_at=iso_plus(now_iso(), -200))
        repo = _FakeQueueRepo(rows=[])

        def _boom(_instance_id: str) -> list[Any]:
            raise RuntimeError("db down")

        repo.get_by_instance = _boom  # type: ignore[method-assign]
        manager = _manager(repo=repo)
        service = UpgradeJournalSweepService(install, manager=manager)

        await service._recover_stranded_delivering(install)

        assert _status(install, RUN_ID) == "pending"

    def test_lease_ttl_constant_is_pinned(self) -> None:
        """The canonical lease TTL is 120.0 s.

        The parallel lease module owns the constant; this branch reads it
        through ``getattr`` (the merge-order bridge) and the pin keeps the
        fallback honest."""
        assert getattr(uj, "WAKE_DELIVERING_LEASE_S", 120.0) == 120.0


# ── (3) the recovery leg's DB read runs OFF the event loop ─────────────────


class TestRecoveryDbReadIsOffLoop:
    """Defect (3): the recovery leg's evidence lookup is an unbounded
    SELECT per stranded record — it must never run on the sweep's event
    loop."""

    async def test_db_evidence_read_does_not_block_the_event_loop(
        self, install: Path
    ) -> None:
        _seed_delivering(install, delivering_at=iso_plus(now_iso(), -200))
        repo = _FakeQueueRepo(rows=[], delay_s=0.5)
        manager = _manager(repo=repo)
        service = UpgradeJournalSweepService(install, manager=manager)

        ticks = 0

        async def _ticker() -> None:
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0.005)

        ticker = asyncio.create_task(_ticker())
        try:
            await asyncio.sleep(0.05)  # let the ticker settle
            before = ticks
            await asyncio.wait_for(
                service._recover_stranded_delivering(install), timeout=15
            )
            after = ticks
        finally:
            ticker.cancel()
            try:
                await ticker
            except asyncio.CancelledError:
                pass

        assert repo.calls == [ARMING_INSTANCE_ID], (
            "the evidence lookup never ran"
        )
        assert after - before >= 10, (
            "the recovery leg blocked the event loop on the synchronous "
            f"repo.get_by_instance SELECT (loop ticks during the read: "
            f"{after - before})"
        )
