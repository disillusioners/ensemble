"""Scheduled-fire supervisor pins (Addendum A.4, SCOPE b3).

Every disposition is pinned with a fake repo/manager harness — no live DB,
no daemon boot. Kill-switch and lookback are exercised via env monkeypatch.

THE BLOCKER PINS (Addendum A.4 remediation pass) are fail-honest: each one
REDs against the pre-remediation HEAD (049424873) and GREENs after:

* **B1** — the REAL api.py re-drive callback (the module-level factory the
  lifespan wiring passes to the supervisor) is driven with a manager whose
  F2 methods carry the REAL production signatures. The old call site used
  the KEYWORD-ONLY ``_schedule_explicit_handle_resume`` positionally → a
  real ``TypeError`` on EVERY attempt → the leg never repaired anything.
* **B2** — a claimed-then-REFUSED row must NOT rest at ``dispatched`` with
  a NULL instance handle (the CAS is COUNT-ONLY; the status advances only
  after a successful re-drive).
* **B3** — the adapter's execution semaphore value is IDENTICAL before and
  after a supervisor re-dispatch (the cap is never inflated).

The fake's verdict ladder lives in the SHARED support module
``tests/unit/services/_supervisor_v5_fakes.py`` (shared with
``test_supervisor_riders_b4_pins.py``) — ONE copy, so the two pin files can
never disagree about what the REAL classifier means.
"""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from daemon.repositories.source.models import ExecutionStatus, ScheduleExecution
from daemon.repositories.source.repository import (
    DeliveryVerdict,
    LineageVerdict,
    SQLModelSourceRepository,
)
from daemon.services import scheduled_fire_supervisor as sup
from tests.unit.services._supervisor_v5_fakes import _verdict_from_evidence


class FakeSourceRepo:
    def __init__(self, candidates: list[dict[str, Any]], claim: str = "claimed",
                 *, evidence: list[dict[str, Any]] | None = None,
                 verdict: DeliveryVerdict | None = None,
                 verdict_raises: Exception | None = None,
                 heal_result: tuple[Any, int] | None = None) -> None:
        self.candidates = candidates
        self.claim = claim
        self.claimed: list[str] = []
        self.terminalized: list[tuple[str, str, bool]] = []
        self.selection_args: tuple | None = None
        self.advanced: list[tuple[str, str | None, str | None]] = []
        self.evidence = evidence if evidence is not None else []
        self.verdict = verdict
        self.verdict_raises = verdict_raises
        self.resolve_queries: list[tuple[Any, Any, Any]] = []
        self.healed: list[tuple[str, str, str | None]] = []
        #: The heal seam's ``(row, rowcount)`` tuple — the default is a REAL
        #: heal (the seam wrote the row). A pin overrides it to drive the
        #: non-heal dispositions (already-closed / vanished / refused).
        self.heal_result = heal_result

    def select_supervisor_candidates(self, stale_before, lookback_cutoff, limit):
        self.selection_args = (stale_before, lookback_cutoff, limit)
        return self.candidates

    def claim_execution_redrive(self, eid, stamp, cap, *, max_redrive_attempts=None):
        self.claimed.append(eid)
        return self.claim

    def terminalize_execution_redrive_failed(self, eid, reason, *, fire_began=False):
        self.terminalized.append((eid, reason, fire_began))
        return None, 1

    def resolve_execution_delivery(self, execution_id, job_item_id=None, *, lookback_cutoff=None):
        self.resolve_queries.append((execution_id, job_item_id, lookback_cutoff))
        if self.verdict_raises is not None:
            raise self.verdict_raises
        if self.verdict is not None:
            return self.verdict
        return _verdict_from_evidence(self.evidence)

    def heal_execution_receipt_executed(self, execution_id, outcome, instance_id=None):
        self.healed.append((execution_id, outcome, instance_id))
        if self.heal_result is not None:
            return self.heal_result
        # The REAL seam returns ``(row, rowcount)`` — rowcount 1 means THIS
        # call WROTE the row (a real heal).
        return SimpleNamespace(status="executed"), 1

    def advance_execution_redrive_dispatched(self, eid, instance_id, *, outcome=None):
        self.advanced.append((eid, instance_id, outcome))
        return object()


class FakeTaskRepo:
    def __init__(self, running: set[str] | None = None) -> None:
        self.running = running or set()

    def find_running_by_instance(self, iid):
        return object() if iid in self.running else None

    def get_by_work_id(self, work_id):
        return None


class FakeInstanceRepo:
    def __init__(self, statuses: dict[str, str] | None = None) -> None:
        self.statuses = statuses or {}

    def get(self, iid):
        status = self.statuses.get(iid)
        if status is None:
            return None
        row = type("Row", (), {})()
        row.status = status
        return row


def _supervisor(repo, *, task_repo=None, instance_repo=None, callback=None, claim="claimed"):
    if claim != "claimed":
        repo.claim = claim
    return sup.ScheduledFireSupervisor(
        object(),
        source_repo=repo,
        task_repo=task_repo or FakeTaskRepo(),
        instance_repo=instance_repo or FakeInstanceRepo(),
        redrive_callback=callback or _accept,
    )


async def _accept(candidate):
    return {"status": "pending_redrive", "instance_id": candidate.get("instance_id"),
            "task_id": "task-x"}


@pytest.fixture(autouse=True)
def _kill_switch_on(monkeypatch):
    monkeypatch.setenv(sup.KILL_SWITCH_ENV, "1")
    yield
    monkeypatch.delenv(sup.KILL_SWITCH_ENV, raising=False)


# ---------------------------------------------------------------------------
# Supervisor pins
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_never_started_redriven_row_to_dispatched():
    repo = FakeSourceRepo([{"execution_id": "e1", "schedule_id": "s",
                            "instance_id": None, "status": "never-started"}])
    out = await _supervisor(repo).sweep_once()
    assert out.redriven == 1 and out.errors == 0
    assert repo.claimed == ["e1"]   # CAS advanced the row to dispatched


@pytest.mark.asyncio
async def test_failed_to_dispatch_redriven():
    repo = FakeSourceRepo([{"execution_id": "e2", "schedule_id": "s",
                            "instance_id": None, "status": "failed-to-dispatch"}])
    out = await _supervisor(repo).sweep_once()
    assert out.redriven == 1 and repo.claimed == ["e2"]


@pytest.mark.asyncio
async def test_dispatched_stale_recovered_found_task_on_instance():
    repo = FakeSourceRepo([{"execution_id": "e3", "schedule_id": "s",
                            "instance_id": "inst-3", "status": "dispatched"}])
    out = await _supervisor(repo).sweep_once()
    assert out.recovered == 1 and out.redriven == 0
    assert repo.claimed == ["e3"]


@pytest.mark.asyncio
async def test_slow_start_task_processing_not_redriven():
    repo = FakeSourceRepo([{"execution_id": "e4", "schedule_id": "s",
                            "instance_id": "inst-4", "status": "dispatched"}])
    out = await _supervisor(repo, task_repo=FakeTaskRepo(running={"inst-4"})).sweep_once()
    assert out.skipped_processing == 1
    assert out.redriven == 0 and out.recovered == 0
    assert repo.claimed == []   # never CAS-stamped a slow start


@pytest.mark.asyncio
async def test_terminal_instance_failed_loud_no_resurrection():
    repo = FakeSourceRepo([{"execution_id": "e5", "schedule_id": "s",
                            "instance_id": "inst-5", "status": "dispatched"}])
    out = await _supervisor(
        repo, instance_repo=FakeInstanceRepo({"inst-5": "terminated"})
    ).sweep_once()
    assert out.terminal_dead_lineage == 1
    assert repo.terminalized and "dead_lineage" in repo.terminalized[0][1]
    assert repo.claimed == []   # never re-driven a dead instance


@pytest.mark.asyncio
async def test_redrive_cap_loud_terminal_no_loop():
    repo = FakeSourceRepo([{"execution_id": "e6", "schedule_id": "s",
                            "instance_id": None, "status": "never-started"}], claim="cap-exceeded")
    out = await _supervisor(repo).sweep_once()
    assert out.terminal_cap == 1
    assert repo.terminalized and "redrive_cap" in repo.terminalized[0][1]
    assert out.redriven == 0


@pytest.mark.asyncio
async def test_kill_switch_off_zero_actions(monkeypatch):
    monkeypatch.setenv(sup.KILL_SWITCH_ENV, "0")
    repo = FakeSourceRepo([{"execution_id": "e7", "schedule_id": "s",
                            "instance_id": None, "status": "never-started"}])
    out = await _supervisor(repo).sweep_once()
    assert out.skipped_kill_switch == 1 and out.candidates == 0
    assert repo.claimed == [] and repo.selection_args is None


@pytest.mark.asyncio
async def test_lookback_bound_legacy_rows_untouched(monkeypatch):
    """The selector is always called with a recency cutoff — legacy rows that
    fall outside it are excluded by the repo query, not re-driven en masse."""
    monkeypatch.setenv(sup.LOOKBACK_ENV, "24")
    repo = FakeSourceRepo([])
    out = await _supervisor(repo).sweep_once()
    assert out.candidates == 0
    stale_before, lookback_cutoff, limit = repo.selection_args
    # The deadline (now-180s) is NEWER than the lookback floor (now-24h), so
    # rows older than the lookback are excluded by the selector.
    assert stale_before > lookback_cutoff
    assert limit == sup.DEFAULT_BATCH_LIMIT


@pytest.mark.asyncio
async def test_refused_redrive_is_surfaced_not_silent():
    async def refuse(candidate):
        return {"status": "refused", "error": "no_work"}

    repo = FakeSourceRepo([{"execution_id": "e8", "schedule_id": "s",
                            "instance_id": None, "status": "never-started"}])
    out = await _supervisor(repo, callback=refuse).sweep_once()
    assert out.skipped_redrive_refused == 1 and out.redriven == 0


# ---------------------------------------------------------------------------
# BLOCKER 1 — the REAL api.py re-drive callback path
# ---------------------------------------------------------------------------


def _load_api_redrive_factory():
    """Import the REAL callback factory from ``daemon.api``.

    A clean FAIL (not an ImportError at collection time) when the module
    does not expose it — the pin then says what production must expose.
    """
    try:
        from daemon.api import _make_scheduled_fire_redrive
    except ImportError as exc:  # pragma: no cover — the pre-fix shape
        pytest.fail(
            "daemon.api must expose the scheduled-fire re-drive callback "
            f"factory so the REAL callback path can be pinned: {exc}"
        )
    return _make_scheduled_fire_redrive


class _RealSignatureManager:
    """A manager whose F2 methods carry the REAL production signatures.

    ``_schedule_explicit_handle_resume`` is bound FROM the production
    class: it is KEYWORD-ONLY and carries FOUR MORE required kwargs, so
    the old positional call raised the REAL ``TypeError`` (not a simulated
    one). ``resume_processing_job`` is the F2 entry the callback must use.
    """

    def __init__(self) -> None:
        from daemon.manager import InstanceManager

        self.calls: list[dict[str, Any]] = []

        class _Holder:
            pass

        _Holder._schedule_explicit_handle_resume = (
            InstanceManager._schedule_explicit_handle_resume
        )
        self._schedule_explicit_handle_resume = (
            _Holder._schedule_explicit_handle_resume.__get__(self)
        )

    async def resume_processing_job(
        self, instance_id, message="resume", silent=False, images=None, *, image_refs=None
    ):
        self.calls.append(
            {
                "instance_id": instance_id,
                "message": message,
                "silent": silent,
                "images": images,
            }
        )
        return {
            "instance_id": instance_id,
            "job_id": "job-1",
            "message_id": None,
            "status": "pending_redrive",
            "task_id": 7,
        }


@pytest.mark.asyncio
async def test_blocker1_real_api_callback_drives_the_f2_entry():
    """B1 — the instance-bearing re-drive leg NEVER worked.

    The callback called the KEYWORD-ONLY ``_schedule_explicit_handle_resume``
    with POSITIONAL args (four required kwargs missing) → a real
    ``TypeError`` on EVERY attempt → the supervisor logged
    ``[SCHEDULED_SUPERVISOR_REDRIVE_REFUSED]`` and repaired nothing.

    The pin drives the REAL api.py callback (the module-level factory the
    lifespan wiring passes to the supervisor) and asserts the F2 entry is
    called with the correct signature.
    """
    mgr = _RealSignatureManager()

    # The premise, proven against the REAL signature: the old call shape
    # cannot bind (this is the TypeError the old call site hit).
    from daemon.manager import InstanceManager

    params = inspect.signature(
        InstanceManager._schedule_explicit_handle_resume
    ).parameters
    kwonly = [
        name
        for name, p in params.items()
        if p.kind is inspect.Parameter.KEYWORD_ONLY and name != "self"
    ]
    assert len(kwonly) >= 4, (
        "the premise: the F2 internal entry is keyword-only with several "
        f"required kwargs — got {kwonly!r}"
    )
    with pytest.raises(TypeError):
        await mgr._schedule_explicit_handle_resume(
            "inst-1", message="", silent=True, images=None
        )

    # The REAL callback path (the module-level factory the lifespan wiring
    # passes to the supervisor).
    factory = _load_api_redrive_factory()
    cb = factory(mgr)

    out = await cb(
        {"execution_id": "e-b1", "schedule_id": "s-1", "instance_id": "inst-1"}
    )

    # The callback must use the F2 ENTRY (resume_processing_job) — and the
    # outcome must be a truthful re-drive, not a refusal.
    assert out.get("status") == "pending_redrive", (
        f"the F2 leg must actually re-drive — got {out!r}"
    )
    assert mgr.calls == [
        {"instance_id": "inst-1", "message": "", "silent": True, "images": None}
    ], (
        "the F2 entry must be called with the silent-resume signature "
        f"(got {mgr.calls!r})"
    )


@pytest.mark.asyncio
async def test_blocker1_no_task_found_is_a_truthful_refusal():
    """A missing durable task is a REFUSAL — never a fake dispatch."""
    factory = _load_api_redrive_factory()

    class _NoTaskManager:
        async def resume_processing_job(self, instance_id, message="resume",
                                        silent=False, images=None, *, image_refs=None):
            return None

    cb = factory(_NoTaskManager())
    out = await cb({"execution_id": "e-b1b", "schedule_id": "s-1",
                    "instance_id": "inst-1"})
    assert out.get("status") == "refused"
    assert out.get("error") == "no_task_found"


# ---------------------------------------------------------------------------
# BLOCKER 2 — the CAS is COUNT-ONLY; the status advances only on success
# ---------------------------------------------------------------------------


@pytest.fixture()
def receipt_repo(tmp_path):
    """A FILE-backed SQLite source repo — the REAL receipt writes."""
    engine = create_engine(f"sqlite:///{tmp_path / 'supervisor_receipts.db'}")
    SQLModel.metadata.create_all(engine)
    return SQLModelSourceRepository(engine=engine)


def test_blocker2_claimed_refused_row_keeps_its_truthful_status(receipt_repo):
    """B2 — the CAS must NOT manufacture a false ``dispatched``.

    The old CAS stamped ``status='dispatched'`` BEFORE the re-drive was
    attempted: a claimed-then-refused row rested at ``dispatched`` with a
    NULL instance handle (A.1: ``dispatched`` means a turn started).
    """
    receipt_repo.record_execution_never_started(
        "sched-b2", "exec-b2", "no turn began"
    )
    before = receipt_repo.get_latest_execution("sched-b2")
    assert before.status == ExecutionStatus.NEVER_STARTED.value
    assert before.instance_id is None

    claim = receipt_repo.claim_execution_redrive(
        "exec-b2", "2026-11-24T00:00:00+00:00", 2
    )
    assert claim == "claimed"

    after = receipt_repo.get_latest_execution("sched-b2")
    assert after.status == ExecutionStatus.NEVER_STARTED.value, (
        "a claimed row keeps its truthful status until a re-drive dispatches "
        f"— got {after.status!r}"
    )
    assert after.instance_id is None, (
        "a claimed row never carries a handle it did not earn"
    )
    # R-A: the CLAIM spends redrive_attempts, never the re-drive budget;
    # redrive_count moves only at acceptance.
    assert after.redrive_count == 0
    assert after.redrive_attempts == 1
    assert after.redriven_at == "2026-11-24T00:00:00+00:00"


def test_blocker2_status_advances_only_after_a_successful_redrive(receipt_repo):
    """The successful re-drive advances the row — with a NON-NULL handle."""
    receipt_repo.record_execution_never_started(
        "sched-b2c", "exec-b2c", "no turn began"
    )
    receipt_repo.claim_execution_redrive(
        "exec-b2c", "2026-11-24T00:00:00+00:00", 2
    )
    row = receipt_repo.advance_execution_redrive_dispatched(
        "exec-b2c", "inst-b2c"
    )
    assert row is not None
    assert row.status == ExecutionStatus.DISPATCHED.value
    assert row.instance_id == "inst-b2c"
    assert row.task_id is None and row.job_item_id is None


def test_blocker2_advance_refuses_a_null_instance_handle(receipt_repo):
    """A.1 — no path may leave ``dispatched`` with a NULL instance_id."""
    receipt_repo.record_execution_never_started(
        "sched-b2d", "exec-b2d", "no turn began"
    )
    receipt_repo.claim_execution_redrive(
        "exec-b2d", "2026-11-24T00:00:00+00:00", 2
    )
    receipt_repo.advance_execution_redrive_dispatched("exec-b2d", None)
    row = receipt_repo.get_latest_execution("sched-b2d")
    assert row.status == ExecutionStatus.NEVER_STARTED.value, (
        "the advance must refuse a handle-less dispatch — the row keeps its "
        f"truthful status (got {row.status!r})"
    )
    assert row.instance_id is None


@pytest.mark.asyncio
async def test_blocker2_supervisor_advances_only_on_success():
    """The supervisor advances the row ONLY when the re-drive succeeded."""
    async def accept_with_handle(candidate):
        # The adapter's re-dispatch names the instance it dispatched to.
        return {
            "status": "redriven",
            "instance_id": candidate.get("instance_id") or "inst-new",
        }

    repo = FakeSourceRepo([{"execution_id": "e9", "schedule_id": "s",
                            "instance_id": None, "status": "never-started"}])
    out = await _supervisor(repo, callback=accept_with_handle).sweep_once()
    assert out.redriven == 1
    assert repo.advanced == [("e9", "inst-new", None)], (
        "a successful re-drive advances the row with the handle it earned — "
        f"got {repo.advanced!r}"
    )

    # A REFUSED re-drive advances nothing (the prior status stays).
    async def refuse(candidate):
        return {"status": "refused", "error": "no_work"}

    repo2 = FakeSourceRepo([{"execution_id": "e10", "schedule_id": "s",
                             "instance_id": None, "status": "never-started"}])
    out2 = await _supervisor(repo2, callback=refuse).sweep_once()
    assert out2.skipped_redrive_refused == 1
    assert repo2.advanced == [], (
        "a refused re-drive must not advance the row to 'dispatched'"
    )


@pytest.mark.asyncio
async def test_blocker2_handle_less_dispatch_is_never_advanced():
    """A re-drive that names NO instance handle never advances the row."""
    async def accept_without_handle(candidate):
        return {"status": "redriven"}   # no instance_id — nothing was proven

    repo = FakeSourceRepo([{"execution_id": "e11", "schedule_id": "s",
                            "instance_id": None, "status": "never-started"}])
    out = await _supervisor(repo, callback=accept_without_handle).sweep_once()
    assert out.redriven == 1
    assert repo.advanced == [], (
        "a 'dispatched' receipt must never be written without the instance "
        "handle (A.1) — got "
        f"{repo.advanced!r}"
    )


# ---------------------------------------------------------------------------
# BLOCKER 3 — the concurrency cap is never inflated by a re-dispatch
# ---------------------------------------------------------------------------


def _semaphore_value(sem: Any) -> int:
    """The semaphore's free-slot count (the cap's current headroom)."""
    value = getattr(sem, "_value", None)
    if value is None:  # pragma: no cover — defensive
        pytest.fail("the adapter's execution semaphore exposes no _value")
    return value


def _adapter_with_semaphore(monkeypatch, source_id: str = "sched-b3"):
    """A REAL SchedulerAdapter with a live execution semaphore."""
    from unittest.mock import MagicMock

    from daemon.sources.adapters.scheduler import SchedulerAdapter
    from tests.conftest import make_config

    config = make_config(source_id, {
        "interval_seconds": 3600,
        "agent": "./agents/developer",
        "message": "B3 fire",
    })
    manager = _B3Manager()
    source_repo = MagicMock()
    source_repo.get_instance_mapping = MagicMock(return_value=None)
    adapter = SchedulerAdapter(
        config, _noop_on_message, None, source_repo=source_repo,
        manager=manager,
    )
    adapter._manager = manager
    return adapter, manager


async def _noop_on_message(*args, **kwargs):
    return None


class _B3Manager:
    """A manager whose enqueue lands a durable dispatch."""

    def __init__(self) -> None:
        from unittest.mock import AsyncMock, MagicMock

        self.spawn_instance_with_mcp = AsyncMock(return_value="inst-b3")
        self.enqueue_message_job = AsyncMock(
            return_value=MagicMock(
                job_id="job-b3", message_id="msg-b3",
                instance_id="inst-b3", status="queued",
            )
        )

    def get_source_registry(self):
        registry = _B3Registry(self)
        return registry


class _B3Registry:
    def __init__(self, manager: _B3Manager) -> None:
        self._manager = manager

    def get(self, source_id):
        return getattr(self._manager, "_adapter", None)


@pytest.mark.asyncio
async def test_blocker3_redrive_never_inflates_the_adapter_cap(monkeypatch):
    """B3 — the instance-less re-dispatch must not grow the cap.

    The old path called ``adapter._execute_run(...)`` directly: the
    ``finally`` RELEASED a slot that was never acquired, and an
    ``asyncio.Semaphore`` over-release does NOT raise — so the cap grew by
    one per re-drive, forever (the verifier measured 1 → 2).
    """
    adapter, manager = _adapter_with_semaphore(monkeypatch)
    await adapter.start()
    try:
        sem = adapter._execution_semaphore
        assert sem is not None
        before = _semaphore_value(sem)

        out = await adapter.redrive_execution("exec-b3")

        after = _semaphore_value(sem)
        assert after == before, (
            "the execution semaphore value must be IDENTICAL before and "
            f"after a re-dispatch (before={before}, after={after})"
        )
        assert out.get("status") == "redriven", (
            f"the guarded re-dispatch must report the dispatch — got {out!r}"
        )
        assert out.get("instance_id") == "inst-b3"
    finally:
        await adapter.stop()


@pytest.mark.asyncio
async def test_blocker3_execute_run_acquires_the_slot_it_releases(monkeypatch):
    """B3 — ``_execute_run`` balances acquire/release for EVERY caller.

    The over-release proof: a caller that does NOT hold the slot used to
    leave the ``finally``'s release unbalanced — the cap grew by one per
    call (the verifier measured 1 → 2). The default path (no slot held)
    must now acquire its own slot, so the value is IDENTICAL afterwards.
    """
    adapter, manager = _adapter_with_semaphore(monkeypatch)
    await adapter.start()
    try:
        sem = adapter._execution_semaphore
        before = _semaphore_value(sem)
        # No slot held by the caller → _execute_run acquires its own.
        await adapter._execute_run("exec-b3b", "scheduled")
        after = _semaphore_value(sem)
        assert after == before, (
            "an unheld caller must not release a slot it never took "
            f"(before={before}, after={after})"
        )
    finally:
        await adapter.stop()


@pytest.mark.asyncio
async def test_blocker3_supervisor_callback_never_inflates_the_cap(monkeypatch):
    """B3 — the REAL supervisor callback path keeps the cap intact."""
    factory = _load_api_redrive_factory()
    adapter, manager = _adapter_with_semaphore(monkeypatch)
    manager._adapter = adapter
    await adapter.start()
    try:
        sem = adapter._execution_semaphore
        before = _semaphore_value(sem)
        cb = factory(manager)
        out = await cb({"execution_id": "exec-b3c", "schedule_id": "sched-b3",
                        "instance_id": None})
        after = _semaphore_value(sem)
        assert out.get("status") == "redriven", (
            f"the instance-less leg must re-dispatch — got {out!r}"
        )
        assert after == before, (
            "the supervisor's re-dispatch must not inflate the adapter cap "
            f"(before={before}, after={after})"
        )
    finally:
        await adapter.stop()


# ---------------------------------------------------------------------------
# FIX (iv) — resting-'triggered' rows are selectable + terminalize at cap
# ---------------------------------------------------------------------------


def _seed_triggered(repo, execution_id: str, schedule_id: str, triggered_at: str):
    """Seed a legacy ``triggered`` row (the receipt write never landed)."""
    from daemon.repositories.source.models import ScheduleExecution
    from sqlmodel import Session

    with Session(repo.engine) as session:
        session.add(
            ScheduleExecution(
                execution_id=execution_id,
                schedule_id=schedule_id,
                status=ExecutionStatus.TRIGGERED.value,
                triggered_at=triggered_at,
            )
        )
        session.commit()


def test_triggered_rows_join_the_stale_class(receipt_repo):
    """A resting ``triggered`` row past the deadline IS a candidate."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    stale = (now - timedelta(hours=3)).isoformat()
    fresh = (now - timedelta(seconds=5)).isoformat()
    _seed_triggered(receipt_repo, "exec-trg-stale", "sched-trg", stale)
    _seed_triggered(receipt_repo, "exec-trg-fresh", "sched-trg", fresh)

    stale_before = (now - timedelta(seconds=180)).isoformat()
    lookback = (now - timedelta(hours=24)).isoformat()
    rows = receipt_repo.select_supervisor_candidates(
        stale_before, lookback, 50
    )
    ids = {r["execution_id"] for r in rows}
    assert "exec-trg-stale" in ids, (
        "a resting 'triggered' row past the deadline must be selectable — "
        f"got {sorted(ids)!r}"
    )
    assert "exec-trg-fresh" not in ids, (
        "the stale deadline still bounds the selection — a fresh row is not "
        "a candidate"
    )


def test_triggered_rows_are_claimable_and_bounded_by_the_attempt_cap(receipt_repo):
    """The 'triggered' class is re-drive-able, and the ATTEMPT bound is
    enforced INSIDE the atomic UPDATE.

    The ACCEPTED re-drive budget (``redrive_count``) has its own pin —
    ``test_redrive_count_cap_returns_cap_exceeded`` below. This node
    covers the refusal-loop bound (``redrive_attempts``) only; the two
    counters are distinct by design (R-A: exactly one moves per tick)."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    stale = (now - timedelta(hours=3)).isoformat()
    _seed_triggered(receipt_repo, "exec-trg-cap", "sched-trg-cap", stale)

    assert receipt_repo.claim_execution_redrive(
        "exec-trg-cap", "2026-11-24T00:00:00+00:00", 2
    ) == "claimed"
    row = receipt_repo.get_latest_execution("sched-trg-cap")
    assert row.status == ExecutionStatus.TRIGGERED.value, (
        "the count-only CAS keeps the truthful status — got "
        f"{row.status!r}"
    )
    # A second claim at a later tick is still allowed: only ACCEPTED
    # re-drives spend redrive_count (R-A).
    assert receipt_repo.claim_execution_redrive(
        "exec-trg-cap", "2026-11-24T00:05:00+00:00", 2
    ) == "claimed"
    # The attempt bound (DG-N1) is enforced INSIDE the atomic UPDATE.
    assert receipt_repo.claim_execution_redrive(
        "exec-trg-cap", "2026-11-24T00:10:00+00:00", 2,
        max_redrive_attempts=2,
    ) == "attempts-exceeded"
    row = receipt_repo.get_latest_execution("sched-trg-cap")
    assert row.redrive_attempts == 2 and row.redrive_count == 0
    # The cap terminalizes the row LOUDLY (never a silent loop).
    row, rowcount = receipt_repo.terminalize_execution_redrive_failed(
        "exec-trg-cap", "redrive_cap: exceeded 2 re-drives"
    )
    assert rowcount == 1
    row = receipt_repo.get_latest_execution("sched-trg-cap")
    assert row.status == ExecutionStatus.FAILED_TO_DISPATCH.value
    assert "redrive_cap" in (row.redrive_reason or "")
    assert row.completed_at is not None


def test_redrive_count_cap_returns_cap_exceeded(receipt_repo):
    """W4 — the ACCEPTED re-drive budget is a HARD cap on the REAL
    repository: once ``redrive_count >= max_redrives`` the claim REFUSES
    with ``cap-exceeded`` and writes nothing.

    The v5 rewrite replaced this coverage with the ATTEMPT bound only, so
    the ``redrive_count`` cap was left unpinned on the real substrate (the
    supervisor's ``terminal_cap`` disposition had no real-substrate proof).
    The budget is spent ONLY by an ACCEPTED re-drive (``redrive_count``),
    never by a claim (``redrive_attempts``) — so the cap is driven here
    through the real acceptance path.
    """
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    stale = (now - timedelta(hours=3)).isoformat()
    _seed_triggered(receipt_repo, "exec-trg-budget", "sched-trg-budget", stale)

    # Two ACCEPTED re-drives spend the budget of max_redrives=2.
    for stamp in ("2026-11-24T00:00:00+00:00", "2026-11-24T00:05:00+00:00"):
        assert receipt_repo.claim_execution_redrive(
            "exec-trg-budget", stamp, 2
        ) == "claimed"
        accepted = receipt_repo.advance_execution_redrive_dispatched(
            "exec-trg-budget", "inst-budget",
        )
        assert accepted is not None
        assert accepted.status == ExecutionStatus.DISPATCHED.value
    row = receipt_repo.get_latest_execution("sched-trg-budget")
    assert row.redrive_count == 2 and row.redrive_attempts == 2

    # The budget is spent: the claim REFUSES with the loud cap verdict.
    assert receipt_repo.claim_execution_redrive(
        "exec-trg-budget", "2026-11-24T00:10:00+00:00", 2
    ) == "cap-exceeded"
    # A refused claim writes NOTHING (the counters do not move).
    row = receipt_repo.get_latest_execution("sched-trg-budget")
    assert row.redrive_count == 2 and row.redrive_attempts == 2
    assert row.redriven_at == "2026-11-24T00:05:00+00:00"


# ---------------------------------------------------------------------------
# v5 RECEIPT TRUTH — fake-repo flow through the REAL supervisor (design §8.3)
# ---------------------------------------------------------------------------


class TestReceiptTruthLane:
    """Every test here drives the REAL ``ScheduledFireSupervisor.sweep_once()``
    with a fake repo that exposes the v5 verdict surface. Assertions are on
    OBSERVABLE WRITES (claimed / terminalized / healed / callback calls)."""

    @staticmethod
    def _candidate(eid="exec-L", *, status="failed-to-dispatch",
                   instance_id=None, **extra):
        row = {
            "execution_id": eid, "schedule_id": "sched-1",
            "instance_id": instance_id, "status": status,
            "job_item_id": None, "redrive_count": 0, "redrive_attempts": 0,
            "supervisor_terminalized_at": None,
        }
        row.update(extra)
        return row

    @pytest.mark.asyncio
    async def test_probe_unavailable_fails_closed(self):
        """(i) a raising lineage read ⇒ SKIP; no claim, no terminalize.

        M2 — the raised read is an ERROR class: it bumps ``errors`` (the
        wiring fault already did) so a failed lineage read can never hide
        behind a zero error count.
        """
        repo = FakeSourceRepo(
            [self._candidate()],
            verdict_raises=RuntimeError("lineage store down"),
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.skipped_lineage_unavailable == 1, out
        assert out.errors == 1, out
        assert out.skipped_lineage_verdict_not_no_delivery == 0, out
        assert repo.claimed == [] and repo.terminalized == [] and calls == []

    @pytest.mark.asyncio
    async def test_dead_lineage_ignores_the_reusable_completed_status(self):
        """(j) 'completed' is a reusable between-turns status, NOT dead."""
        repo = FakeSourceRepo([self._candidate(instance_id="inst-1")])
        out = await _supervisor(
            repo, instance_repo=FakeInstanceRepo({"inst-1": "completed"})
        ).sweep_once()
        assert repo.terminalized == [], out
        assert out.terminal_dead_lineage == 0
        assert out.redriven + out.recovered == 1  # a usable instance is re-driven

        repo2 = FakeSourceRepo([self._candidate(instance_id="inst-2")])
        out2 = await _supervisor(
            repo2, instance_repo=FakeInstanceRepo({"inst-2": "terminated"})
        ).sweep_once()
        # W5 — the candidate's PRIOR status is 'failed-to-dispatch', so this
        # terminalization is a REPEAT (the repository admits
        # 'failed-to-dispatch' in its WHERE, so the write lands with
        # rowcount == 1). The WRITE is the proof that the dead-lineage
        # branch fired; the COUNTER deliberately does not advance for a
        # repeat, so one terminalization event is counted exactly once.
        assert repo2.terminalized, out2
        assert repo2.terminalized[0][1].startswith("dead_lineage")
        assert out2.terminal_dead_lineage == 0, out2

    @pytest.mark.asyncio
    async def test_false_terminalized_row_with_handles_mints_no_second_delivery(self):
        """(g) counter-path A: LANDED evidence heals the row; callback silent."""
        repo = FakeSourceRepo(
            [self._candidate(instance_id="inst-1", job_item_id="job-1")],
            evidence=[{"admission_state": "done", "terminal_reason": "completed",
                       "instance_id": "inst-1"}],
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.healed_receipt == 1 and out.redriven == 0, out
        assert repo.healed == [("exec-L", "completed", "inst-1")]
        assert repo.claimed == [] and calls == []

    @pytest.mark.asyncio
    async def test_already_executed_receipt_is_not_counted_as_a_heal(self, caplog):
        """M1 — the heal's ROWCOUNT is the truth, not the row's status.

        An already-``executed`` receipt is READ BACK with
        ``status == 'executed'`` but ``rowcount == 0`` (the seam wrote
        nothing). Inferring "healed" from the status alone counted a heal
        that never happened and logged the heal marker for it.
        """
        import logging

        repo = FakeSourceRepo(
            [self._candidate(instance_id="inst-1", job_item_id="job-1")],
            evidence=[{"admission_state": "done", "terminal_reason": "completed",
                       "instance_id": "inst-1"}],
            heal_result=(SimpleNamespace(status="executed"), 0),
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        with caplog.at_level(
            logging.INFO, logger="daemon.services.scheduled_fire_supervisor"
        ):
            out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.healed_receipt == 0, out
        assert out.heal_already_closed == 1, out
        assert out.heal_not_healed == 0 and out.heal_vanished_row == 0, out
        assert not [
            r for r in caplog.records
            if "LANDED_DELIVERY_HEALED" in r.message
        ], [r.message for r in caplog.records]
        assert any(
            "HEAL_ALREADY_CLOSED" in r.message for r in caplog.records
        ), [r.message for r in caplog.records]
        assert repo.claimed == [] and calls == []

    @pytest.mark.asyncio
    async def test_heal_disposition_log_levels_are_not_demoted(self, caplog):
        """The A.1 refusal stays WARNING; the already-closed stays INFO.

        The pre-change code logged the A.1 NULL-handle refusal at WARNING
        (``[SCHEDULED_SUPERVISOR_HEAL_REFUSED]``) — the ONE diagnostic that
        says "the receipt is still open". The M1 split must not demote it
        to INFO: the row keeps its open state either way, but the level is
        the operator's signal.
        """
        import logging

        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        with caplog.at_level(
            logging.INFO, logger="daemon.services.scheduled_fire_supervisor"
        ):
            # (1) the A.1 REFUSAL — the row is present, OPEN, not closed.
            refused = FakeSourceRepo(
                [self._candidate(instance_id="inst-1", job_item_id="job-1")],
                evidence=[{"admission_state": "done",
                           "terminal_reason": "completed",
                           "instance_id": "inst-1"}],
                heal_result=(SimpleNamespace(status="triggered"), 0),
            )
            out = await _supervisor(refused, callback=cb).sweep_once()
            assert out.heal_not_healed == 1, out
            assert out.healed_receipt == 0, out
            refused_records = [
                r for r in caplog.records if "HEAL_NOT_HEALED" in r.message
            ]
            assert len(refused_records) == 1, [r.message for r in caplog.records]
            assert refused_records[0].levelname == "WARNING", (
                "the A.1 NULL-handle refusal must stay WARNING — got "
                f"{refused_records[0].levelname}"
            )

            # (2) the ALREADY-CLOSED receipt — an INFO disposition.
            caplog.clear()
            closed = FakeSourceRepo(
                [self._candidate(instance_id="inst-1", job_item_id="job-1")],
                evidence=[{"admission_state": "done",
                           "terminal_reason": "completed",
                           "instance_id": "inst-1"}],
                heal_result=(SimpleNamespace(status="executed"), 0),
            )
            out2 = await _supervisor(closed, callback=cb).sweep_once()
            assert out2.heal_already_closed == 1, out2
            assert out2.heal_not_healed == 0 and out2.healed_receipt == 0, out2
            closed_records = [
                r for r in caplog.records if "HEAL_ALREADY_CLOSED" in r.message
            ]
            assert len(closed_records) == 1, [r.message for r in caplog.records]
            assert closed_records[0].levelname == "INFO", (
                "an already-closed receipt is an expected disposition — got "
                f"{closed_records[0].levelname}"
            )
        assert calls == []

    @pytest.mark.asyncio
    async def test_began_fire_is_never_redriven(self):
        """(f) an MQ terminal row with no Task/JobItem is BEGAN, not
        NO_DELIVERY — the GC of a Task can never open a second delivery."""
        repo = FakeSourceRepo(
            [self._candidate()],
            verdict=DeliveryVerdict(LineageVerdict.BEGAN, evidence_nonempty=True),
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.skipped_delivery_began == 1, out
        assert repo.claimed == [] and repo.terminalized == [] and calls == []

    @pytest.mark.asyncio
    async def test_explicit_unknown_verdict_is_skipped_fail_closed(self):
        """W7 — an EXPLICIT ``UNKNOWN`` verdict NEVER re-drives.

        The ladder's fail-closed contract: only an EXPLICIT ``no_delivery``
        verdict may fall through to the re-drive. Before the exhaustive
        guard, an explicit ``unknown`` verdict fell through to the
        ``no_delivery`` branch and minted a SECOND delivery for a fire
        whose fate was unknown.

        M3 — the benign skip has its OWN counter (the two ERROR classes —
        the wiring fault and the raised read — own
        ``skipped_lineage_unavailable``), so an explicit verdict can never
        be mistaken for a failed read.
        """
        repo = FakeSourceRepo(
            [self._candidate()],
            verdict=DeliveryVerdict(LineageVerdict.UNKNOWN),
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.skipped_lineage_verdict_not_no_delivery == 1, out
        assert out.skipped_lineage_unavailable == 0, out
        assert out.errors == 0, out
        assert repo.claimed == [] and repo.terminalized == [] and calls == []
        assert out.redriven == 0 and out.recovered == 0
        assert out.terminal_cap == 0 and out.terminal_dead_lineage == 0

    @pytest.mark.asyncio
    async def test_service_layer_skip_after_supervisor_terminalized(self):
        """R-C: the sticky marker stops repeat re-drives/terminalizations."""
        repo = FakeSourceRepo([self._candidate(
            supervisor_terminalized_at="2026-11-27T00:00:00+00:00")])
        out = await _supervisor(repo).sweep_once()
        assert out.skipped_supervisor_terminalized == 1, out
        assert repo.claimed == [] and repo.terminalized == [], out

    @pytest.mark.asyncio
    async def test_first_terminalization_warning_repeat_info(self, caplog):
        """§2.5: first write WARNING, repeat INFO, no-op INFO.

        W5 — the REPEAT write is LOGGED at INFO but NOT COUNTED: the
        repository admits 'failed-to-dispatch' in its WHERE, so a repeat
        terminalization still returns rowcount == 1. Counting it would
        double-count the SAME terminalization event, so the counter
        advances only on a FIRST write.
        """
        import logging

        repo = FakeSourceRepo([
            self._candidate("exec-FIRST", status="dispatched", instance_id="i1"),
            self._candidate("exec-REPEAT", status="failed-to-dispatch", instance_id="i2"),
        ])
        with caplog.at_level(logging.INFO, logger="daemon.services.scheduled_fire_supervisor"):
            out = await _supervisor(
                repo,
                instance_repo=FakeInstanceRepo({"i1": "terminated", "i2": "terminated"}),
            ).sweep_once()
        # ONE terminalization event ⇒ ONE count (the repeat is not counted).
        assert out.terminal_dead_lineage == 1, out
        marked = [
            r for r in caplog.records
            if "SCHEDULED_SUPERVISOR_DEAD_LINEAGE" in r.message
        ]
        assert len(marked) == 2, [r.message for r in marked]
        assert sorted(r.levelno for r in marked) == [logging.INFO, logging.WARNING]
        assert "first write" in next(r.message for r in marked if r.levelno == logging.WARNING)
        assert "repeat" in next(r.message for r in marked if r.levelno == logging.INFO)

    @pytest.mark.asyncio
    async def test_repeat_terminalization_is_never_double_counted(self):
        """W5 — a REPEAT terminalization (the row was already
        'failed-to-dispatch' before this sweep) is NOT counted again.

        The repository's ``terminalize_execution_redrive_failed`` admits
        'failed-to-dispatch' in its WHERE, so the repeat write returns
        rowcount == 1 exactly like a first write — the rowcount alone
        cannot separate them. The PRIOR status is what separates them.
        """
        repo = FakeSourceRepo([
            self._candidate("exec-RPT", status="failed-to-dispatch", instance_id="i1"),
        ])
        out = await _supervisor(
            repo, instance_repo=FakeInstanceRepo({"i1": "terminated"}),
        ).sweep_once()
        # The row was ALREADY 'failed-to-dispatch' ⇒ a REPEAT ⇒ no count.
        assert len(repo.terminalized) == 1, repo.terminalized
        assert repo.terminalized[0][0] == "exec-RPT"
        assert out.terminal_dead_lineage == 0, out
        assert out.errors == 0, out
        # The FIRST write (a row that was NOT yet terminal) IS counted.
        repo2 = FakeSourceRepo([
            self._candidate("exec-FIRST2", status="dispatched", instance_id="i2"),
        ])
        out2 = await _supervisor(
            repo2, instance_repo=FakeInstanceRepo({"i2": "terminated"}),
        ).sweep_once()
        assert out2.terminal_dead_lineage == 1, out2

    @pytest.mark.asyncio
    async def test_fire_began_keyword_is_carried_to_the_terminalize(self, receipt_repo):
        """§2.7: fire_began comes from the verdict object, never a column."""
        repo = FakeSourceRepo([self._candidate(instance_id="inst-1")])
        await _supervisor(
            repo, instance_repo=FakeInstanceRepo({"inst-1": "terminated"})
        ).sweep_once()
        assert len(repo.terminalized) == 1
        assert repo.terminalized[0][2] is False  # NO_DELIVERY ⇒ evidence empty

        # The verdict-aware WRITE arm: a caller that KNOWS the fire began
        # writes the truthful OPEN 'dispatched', never the false verdict.
        from sqlmodel import Session

        with Session(receipt_repo.engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-ARM", schedule_id="sched-arm",
                status=ExecutionStatus.NEVER_STARTED.value,
            ))
            session.commit()
        row, rowcount = receipt_repo.terminalize_execution_redrive_failed(
            "exec-ARM", "operator: known began", fire_began=True,
        )
        assert rowcount == 1
        assert row.status == ExecutionStatus.DISPATCHED.value

    def test_find_live_by_id_is_delivery_scoped(self, receipt_repo):
        """§2.1.2: the delivery-scoped liveness helper is KEPT alongside
        ``find_running_by_instance`` (different scopes, both needed)."""
        from datetime import datetime, timezone

        from sqlalchemy import text
        from daemon.repositories.message_queue.models import MessageQueue
        from daemon.repositories.task.repository import TaskRepository
        from sqlmodel import Session

        eng = receipt_repo.engine
        with Session(eng) as session:
            session.add(MessageQueue(
                message_id="msg-live", instance_id="inst-live", content="fire",
                source="scheduler", status="pending",
                message_metadata={"scheduler": {"execution_id": "exec-live"}},
                enqueued_at=datetime.now(timezone.utc).replace(tzinfo=None),
            ))
            session.commit()
        task_repo = TaskRepository(eng)
        assert task_repo.find_live_by_id("exec-live") is True
        with eng.begin() as conn:
            conn.execute(text(
                "UPDATE message_queue SET status = 'completed' "
                "WHERE message_id = 'msg-live'"
            ))
        assert task_repo.find_live_by_id("exec-live") is False


# ---------------------------------------------------------------------------
# M5 — the lineage cutoff parse is GUARDED (fail closed, never a guess)
# ---------------------------------------------------------------------------


def test_lineage_cutoff_parse_is_guarded_and_z_normalised(receipt_repo):
    """M5 — the cutoff parse never raises and never guesses.

    * a trailing ``"Z"`` is normalised (the house pattern) — the cutoff
      ``2026-11-27T00:00:00Z`` means the same instant as ``+00:00``;
    * an unparseable stamp returns ``None`` (never a guess);
    * the resolver maps that ``None`` to the EXPLICIT-UNKNOWN verdict, so a
      garbage cutoff can never mint a second delivery (the supervisor skips
      an UNKNOWN verdict).
    """
    from datetime import datetime

    from daemon.repositories.source import repository as source_repository

    parse = source_repository._naive_utc
    assert parse("2026-11-27T00:00:00Z") == datetime(2026, 11, 27, 0, 0, 0)
    assert parse("2026-11-27T00:00:00Z") == parse("2026-11-27T00:00:00+00:00")
    assert parse("not-a-timestamp") is None
    assert parse("") is None

    verdict = receipt_repo.resolve_execution_delivery(
        "exec-garbage", lookback_cutoff="not-a-timestamp",
    )
    assert verdict.state.value == "unknown"
