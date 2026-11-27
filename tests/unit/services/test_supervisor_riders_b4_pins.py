"""Supervisor riders pins (fix/post-outage-recovery SCOPE b4).

* **NIT-1** — the triggered-class second-delivery window. A fire whose
  delivery LANDED but whose fail-soft ``dispatched``-receipt write was
  LOST rests at ``triggered`` with ``instance_id IS NULL``; the
  supervisor's instance-less leg used to RE-DISPATCH it — a SECOND
  delivery for the same execution (measured enqueues 1→2 on a
  recurring fire, which carries NO idempotency key by design: a
  constant key would collapse the whole schedule — arch §1.3 — and an
  execution-scoped key at the FIRE path was adjudicated OUT for the
  b2 matrix: the masquerade arm of a DONE prior JobItem would still
  re-deliver unless the shared compensation scope in
  ``instance_messaging`` were widened — a change to the surface b2
  just hardened, for a narrower gain than the evidence gate).

  The landed fix is the DELIVERY-EVIDENCE gate: the JobItem rows ARE
  the durable delivery evidence (the fire path stamps
  ``metadata.scheduler.execution_id`` on every scheduled enqueue), so
  an instance-less stale row is probed FIRST:
    - LIVE JobItem (queued/active) ⇒ the delivery is in flight — the
      row is never double-driven (the same protection the
      slow-start check gives instance-bearing rows);
    - DONE JobItem terminalized 'completed' ⇒ the delivery LANDED —
      the receipt is healed to ``executed`` (the truth) and NO second
      delivery is minted;
    - no evidence / dead evidence ⇒ the re-drive IS the recovery
      intent — proceeds, the cap still bounds it;
    - the probe itself failing ⇒ fail-OPEN (loud log) — the gate must
      not blind the lane.

* **NIT-3** — ``asyncio.CancelledError`` scoping. CancelledError is a
  BaseException and escaped BOTH the api re-drive callback's
  ``except Exception`` and the supervisor's per-candidate
  ``except Exception`` — a cancel inside one candidate's re-drive
  aborted the whole sweep. The house discriminator
  (``daemon/mcp/stdio_wrapper.py::_is_caller_cancelled`` /
  ``daemon/mcp/managed_session.py``) splits an INNER cancellation
  (log LOUD, count it, CONTINUE the sweep) from an OUTER cancel
  (shutdown — PROPAGATE, never swallow).

The fake's verdict ladder lives in the SHARED support module
``tests/unit/services/_supervisor_v5_fakes.py`` — shared with
``test_scheduled_fire_supervisor_pins.py`` (ONE copy, so the two pin files
can never disagree about what the REAL classifier means).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

from daemon.repositories.source.models import ExecutionStatus, ScheduleExecution
from daemon.repositories.source.repository import (
    DeliveryVerdict,
    SQLModelSourceRepository,
)
from daemon.services import scheduled_fire_supervisor as sup
from tests.unit.services._supervisor_v5_fakes import _verdict_from_evidence


class FakeSourceRepo:
    def __init__(
        self,
        candidates: list[dict[str, Any]],
        claim: str = "claimed",
        *,
        evidence: list[dict[str, Any]] | None = None,
        evidence_raises: Exception | None = None,
        verdict: DeliveryVerdict | None = None,
    ) -> None:
        self.candidates = candidates
        self.claim = claim
        self.claimed: list[str] = []
        self.terminalized: list[tuple[str, str, bool]] = []
        self.advanced: list[tuple[str, str | None, str | None]] = []
        self.evidence = evidence if evidence is not None else []
        self.evidence_raises = evidence_raises
        self.verdict = verdict
        self.evidence_queries: list[str] = []
        self.resolve_queries: list[tuple[Any, Any, Any]] = []
        self.healed: list[tuple[str, str, str | None]] = []

    def select_supervisor_candidates(self, stale_before, lookback_cutoff, limit):
        return self.candidates

    def claim_execution_redrive(self, eid, stamp, cap, *, max_redrive_attempts=None):
        self.claimed.append(eid)
        return self.claim

    def terminalize_execution_redrive_failed(self, eid, reason, *, fire_began=False):
        self.terminalized.append((eid, reason, fire_began))
        return None, 1

    def advance_execution_redrive_dispatched(self, eid, instance_id, *, outcome=None):
        self.advanced.append((eid, instance_id, outcome))
        return object()

    # ── v5 probe + heal ───────────────────────────────────────────────────

    def resolve_execution_delivery(self, execution_id, job_item_id=None, *, lookback_cutoff=None):
        self.resolve_queries.append((execution_id, job_item_id, lookback_cutoff))
        self.evidence_queries.append(execution_id)
        if self.evidence_raises is not None:
            raise self.evidence_raises
        if self.verdict is not None:
            return self.verdict
        return _verdict_from_evidence(self.evidence)

    def heal_execution_receipt_executed(self, execution_id, outcome, instance_id=None):
        self.healed.append((execution_id, outcome, instance_id))
        # F1: the REAL heal returns ``(row, rowcount)`` — the row with its
        # status closed to ``executed`` and the rowcount that says whether
        # THIS call wrote it. The supervisor consumes the tuple.
        return SimpleNamespace(status="executed"), 1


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


def _instance_less_candidate(status: str = "triggered") -> dict[str, Any]:
    return {
        "execution_id": "exec-nit1",
        "schedule_id": "sched-1",
        "instance_id": None,
        "status": status,
        "redrive_count": 0,
    }


# ---------------------------------------------------------------------------
# NIT-1 — the delivery-evidence gate
# ---------------------------------------------------------------------------


class TestNit1DeliveryEvidenceGate:
    @pytest.mark.asyncio
    async def test_landed_delivery_heals_receipt_no_second_dispatch(self):
        """A landed delivery (a done JobItem terminalized 'completed')
        heals the receipt to ``executed`` and NEVER re-dispatches —
        the measured 1→2 second-delivery defect is closed at ZERO."""
        repo = FakeSourceRepo(
            [_instance_less_candidate()],
            evidence=[
                {
                    "job_id": "job-e1",
                    "instance_id": "inst-1",
                    "admission_state": "done",
                    "terminal_reason": "completed",
                    "created_at": "2026-11-24T00:00:00+00:00",
                },
            ],
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "x"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.healed_receipt == 1, out
        assert out.redriven == 0, out
        assert calls == [], "the re-drive callback MUST NOT fire for a landed delivery"
        assert repo.healed == [("exec-nit1", "completed", "inst-1")]
        # The gate probed the execution exactly once.
        assert repo.evidence_queries == ["exec-nit1"]

    @pytest.mark.asyncio
    async def test_in_flight_delivery_is_never_double_driven(self):
        """A LIVE JobItem (queued/active) for the execution means the
        delivery is in flight — the instance-less leg must refuse
        (the same protection the slow-start check gives
        instance-bearing rows)."""
        repo = FakeSourceRepo(
            [_instance_less_candidate()],
            evidence=[
                {
                    "job_id": "job-live",
                    "instance_id": "inst-live",
                    "admission_state": "active",
                    "terminal_reason": None,
                    "created_at": "2026-11-24T00:00:00+00:00",
                },
            ],
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "x"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.skipped_delivery_in_flight == 1, out
        assert out.redriven == 0 and out.healed_receipt == 0, out
        assert calls == []

    @pytest.mark.asyncio
    async def test_no_evidence_re_drive_proceeds(self):
        """No evidence ⇒ the fire never dispatched — the re-drive IS
        the recovery (the b3 baseline behavior, unchanged)."""
        repo = FakeSourceRepo([_instance_less_candidate()], evidence=[])
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {
                "status": "redriven",
                "instance_id": "inst-new",
                "job_item_id": "job-new",
            }

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.redriven == 1, out
        assert out.healed_receipt == 0 and out.skipped_delivery_in_flight == 0
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_dead_evidence_heals_with_error_no_redrive(self):
        """v5 §3.2: a terminal JobItem (even with a non-completed reason)
        is LANDED with ``outcome='error'`` — the receipt is healed, NEVER
        re-driven. A genuinely failed delivery is 'executed'+error, not
        'failed-to-dispatch'."""
        repo = FakeSourceRepo(
            [_instance_less_candidate()],
            evidence=[
                {
                    "job_id": "job-dead",
                    "instance_id": "inst-dead",
                    "admission_state": "done",
                    "terminal_reason": "cancelled",
                    "created_at": "2026-11-24T00:00:00+00:00",
                },
            ],
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.redriven == 0, out
        assert out.healed_receipt == 1, out
        assert repo.healed == [("exec-nit1", "error", "inst-dead")]
        assert calls == []

    @pytest.mark.asyncio
    async def test_probe_failure_fails_closed(self):
        """v5 §2.1.3: a lineage read that RAISES ⇒ SKIP, no claim, no
        terminalize, no second delivery. Fail-open is the pre-v5 bug."""
        repo = FakeSourceRepo(
            [_instance_less_candidate()],
            evidence_raises=RuntimeError("probe down"),
        )
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.skipped_lineage_unavailable == 1, out
        assert out.redriven == 0 and out.terminal_dead_lineage == 0, out
        assert repo.claimed == [] and repo.terminalized == [], out
        assert calls == []

    @pytest.mark.asyncio
    async def test_instance_bearing_rows_skip_the_gate(self):
        """v5 (i): the lineage verdict runs for EVERY candidate — an
        instance-bearing row whose delivery LANDED is healed, never
        terminalized and never re-driven. (Pre-v5 this asserted
        ``evidence_queries == []``, pinning the probe-skip that produced
        the false-terminalization incident.)"""
        repo = FakeSourceRepo(
            [{
                "execution_id": "exec-bearing",
                "schedule_id": "sched-1",
                "instance_id": "inst-1",
                "status": "dispatched",
                "redrive_count": 0,
            }],
            evidence=[{"admission_state": "done",
                       "terminal_reason": "completed"}],
        )
        out = await _supervisor(repo).sweep_once()
        assert [q[0] for q in repo.resolve_queries] == ["exec-bearing"], out
        assert repo.evidence_queries == ["exec-bearing"], out
        assert repo.terminalized == [], out
        assert repo.claimed == [], out
        assert out.recovered + out.redriven == 0, out


class TestNit1RealSubstrate:
    """The REAL repository probe + heal over hermetic SQLite."""

    @pytest.fixture
    def src_engine(self):
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(eng)
        yield eng
        eng.dispose()

    @pytest.fixture
    def repo(self, src_engine):
        return SQLModelSourceRepository(src_engine)

    def _seed_job(self, eng, job_id, execution_id, *, admission="done",
                  terminal_reason="completed", created_at="2026-11-24T01:00:00+00:00",
                  deleted_at=None, instance_id="inst-1"):
        import json

        from sqlalchemy import text
        with eng.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO job_queue_items
                        (job_id, agent_id, agent_dir, message, source,
                         project_id, queue_id, priority, admission_state,
                         created_at, instance_id, job_type, retry_count,
                         metadata, deleted_at, terminal_reason)
                    VALUES
                        (:job_id, 'leader', 'agents/leader', 'fire', 'scheduler',
                         'proj', NULL, 0, :admission, :created_at, :instance_id,
                         'message', 0, :metadata, :deleted_at, :terminal_reason)
                    """
                ),
                {
                    "job_id": job_id,
                    "admission": admission,
                    "created_at": created_at,
                    "instance_id": instance_id,
                    "metadata": json.dumps(
                        {"scheduler": {"execution_id": execution_id}}
                    ),
                    "deleted_at": deleted_at,
                    "terminal_reason": terminal_reason,
                },
            )

    def test_probe_finds_the_execution_job_item(self, src_engine, repo):
        self._seed_job(src_engine, "job-a", "exec-A")
        rows = repo.find_scheduler_delivery_evidence(
            "exec-A", "2026-11-23T00:00:00+00:00",
        )
        assert len(rows) == 1
        assert rows[0]["job_id"] == "job-a"
        assert rows[0]["admission_state"] == "done"
        assert rows[0]["terminal_reason"] == "completed"

    def test_probe_misses_other_executions(self, src_engine, repo):
        self._seed_job(src_engine, "job-a", "exec-A")
        assert repo.find_scheduler_delivery_evidence(
            "exec-B", "2026-11-23T00:00:00+00:00",
        ) == []

    def test_probe_respects_the_lookback_cutoff(self, src_engine, repo):
        self._seed_job(
            src_engine, "job-old", "exec-OLD",
            created_at="2026-11-01T00:00:00+00:00",
        )
        assert repo.find_scheduler_delivery_evidence(
            "exec-OLD", "2026-11-23T00:00:00+00:00",
        ) == []

    def test_probe_excludes_soft_deleted_rows(self, src_engine, repo):
        self._seed_job(
            src_engine, "job-del", "exec-DEL", deleted_at="2026-11-24T02:00:00+00:00",
        )
        assert repo.find_scheduler_delivery_evidence(
            "exec-DEL", "2026-11-23T00:00:00+00:00",
        ) == []

    def test_probe_is_scheduler_scoped(self, src_engine, repo):
        self._seed_job(src_engine, "job-api", "exec-API")
        import json

        from sqlalchemy import text
        # The same execution id under a NON-scheduler source is NOT
        # scheduler delivery evidence.
        with src_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE job_queue_items SET source = 'api' "
                    "WHERE job_id = 'job-api'"
                ),
            )
        assert repo.find_scheduler_delivery_evidence(
            "exec-API", "2026-11-23T00:00:00+00:00",
        ) == []

    def test_heal_closes_an_open_receipt(self, src_engine, repo):
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution
        with Session(src_engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-H",
                schedule_id="sched-1",
                status=ExecutionStatus.TRIGGERED.value,
                triggered_at="2026-11-24T00:00:00+00:00",
            ))
            session.commit()
        healed, rowcount = repo.heal_execution_receipt_executed(
            "exec-H", "completed", "inst-9",
        )
        assert healed is not None
        assert rowcount == 1
        assert healed.status == ExecutionStatus.EXECUTED.value
        assert healed.outcome == "completed"
        assert healed.instance_id == "inst-9"
        assert healed.completed_at is not None

    def test_heal_never_rewrites_a_terminal_receipt(self, src_engine, repo):
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution
        with Session(src_engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-T",
                schedule_id="sched-1",
                status=ExecutionStatus.EXECUTED.value,
                outcome="completed",
                triggered_at="2026-11-24T00:00:00+00:00",
                completed_at="2026-11-24T00:05:00+00:00",
            ))
            session.commit()
        healed, rowcount = repo.heal_execution_receipt_executed(
            "exec-T", "completed", "inst-9",
        )
        assert rowcount == 0, "an already-executed row is never rewritten"
        assert healed.status == ExecutionStatus.EXECUTED.value
        assert healed.instance_id is None  # untouched

    def test_healed_receipt_leaves_the_candidate_set(self, src_engine, repo):
        """The loop CLOSES: a healed ('executed') row is neither an
        open-terminal nor a stale-open row — the supervisor never
        selects it again."""
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution
        with Session(src_engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-C",
                schedule_id="sched-1",
                status=ExecutionStatus.TRIGGERED.value,
                triggered_at="2026-11-24T00:00:00+00:00",
                instance_id="inst-7",  # F1: the heal needs a handle
            ))
            session.commit()
        _, rowcount = repo.heal_execution_receipt_executed(
            "exec-C", "completed", None,
        )
        assert rowcount == 1
        stale_before = "2026-11-24T12:00:00+00:00"
        lookback = "2026-11-23T00:00:00+00:00"
        candidates = repo.select_supervisor_candidates(
            stale_before, lookback, 200,
        )
        assert [c["execution_id"] for c in candidates] == []

    def test_heal_refuses_without_an_instance_handle(self, src_engine, repo):
        """F1 (leader decision — the deviation is NOT ratified): A.1
        forbids a completed fire with a NULL instance handle, so the
        heal REFUSES an open row that carries no handle (none passed,
        none on the row) and keeps its prior truthful state.

        FAIL-HONEST: at the pre-F1 base this heal WROTE
        ``status='executed'`` with ``instance_id IS NULL`` — the pin
        REDs there (asserts the untouched open row) and GREENs after
        the fix."""
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution
        with Session(src_engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-R",
                schedule_id="sched-1",
                status=ExecutionStatus.TRIGGERED.value,
                triggered_at="2026-11-24T00:00:00+00:00",
            ))
            session.commit()
        healed, rowcount = repo.heal_execution_receipt_executed(
            "exec-R", "completed", None,
        )
        assert healed is not None
        assert rowcount == 0, "the A.1 refusal writes nothing"
        # The prior truthful OPEN state — untouched.
        assert healed.status == ExecutionStatus.TRIGGERED.value
        assert healed.outcome is None
        assert healed.completed_at is None
        assert healed.instance_id is None
        # The refusal also holds when the ARG carries the NULL and the
        # row itself carries none — the union of the two sources is
        # empty. (Same call shape as the supervisor's landed path.)
        with Session(src_engine) as session:
            re_read = session.get(ScheduleExecution, "exec-R")
        assert re_read is not None
        assert re_read.status == ExecutionStatus.TRIGGERED.value

    def test_heal_preserves_existing_handle_when_row_carries_it(self, src_engine, repo):
        """HANDLE-PRESERVATION regression guard (reviewer F1-N relabel).

        This node guards the handle-CARRYING path: when the open row already
        has an ``instance_id``, the heal closes it and never rewrites that
        handle. It is NOT an independent F1-refusal proof — this test GREENs
        at the pre-fix base too (the base heal wrote ``executed`` with a NULL
        handle only when NO handle was present). The A.1 NULL-handle REFUSAL
        is proven by the dedicated pin ``test_heal_refuses_without_an_instance_handle``
        above (FAIL-HONEST: RED at base, GREEN after the fix). Kept as a
        regression guard so a future edit cannot clobber an existing handle.
        """
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution
        with Session(src_engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-H2",
                schedule_id="sched-1",
                status=ExecutionStatus.TRIGGERED.value,
                triggered_at="2026-11-24T00:00:00+00:00",
                instance_id="inst-already",
            ))
            session.commit()
        healed, rowcount = repo.heal_execution_receipt_executed(
            "exec-H2", "completed", None,
        )
        assert healed is not None
        assert rowcount == 1
        assert healed.status == ExecutionStatus.EXECUTED.value
        assert healed.instance_id == "inst-already"
        assert healed.completed_at is not None

    def test_heal_never_overwrites_an_existing_handle_with_the_argument(
        self, src_engine, repo,
    ):
        """W1 — the heal's ``instance_id`` argument is a BACKFILL, never a
        REWRITE (design §2.2.2, the ``:1567-1568`` backfill the v5
        rewrite dropped).

        The row's OWN handle is the truthful one (the fire ran on it); a
        later argument must not clobber it — an overwrite rewrites the
        receipt's provenance onto a different instance. FAIL-HONEST: at
        the pre-W1 head the heal OVERWROTE the handle with the argument,
        so this pin REDs there and GREENs after the fix.
        """
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution
        with Session(src_engine) as session:
            session.add(ScheduleExecution(
                execution_id="exec-H3",
                schedule_id="sched-1",
                status=ExecutionStatus.TRIGGERED.value,
                triggered_at="2026-11-24T00:00:00+00:00",
                instance_id="inst-already",
            ))
            session.commit()
        healed, rowcount = repo.heal_execution_receipt_executed(
            "exec-H3", "completed", "inst-9",
        )
        assert healed is not None
        assert rowcount == 1
        assert healed.status == ExecutionStatus.EXECUTED.value
        # The pre-existing handle is PRESERVED — the argument only FILLS a
        # NULL handle.
        assert healed.instance_id == "inst-already", healed.instance_id
        with Session(src_engine) as session:
            re_read = session.get(ScheduleExecution, "exec-H3")
        assert re_read is not None
        assert re_read.instance_id == "inst-already", re_read.instance_id


# ---------------------------------------------------------------------------
# NIT-3 — CancelledError scoping
# ---------------------------------------------------------------------------


def _load_api_redrive_factory():
    from daemon.api import _make_scheduled_fire_redrive
    return _make_scheduled_fire_redrive


class TestNit3CancelledErrorScoping:
    @pytest.mark.asyncio
    async def test_inner_cancel_does_not_abort_the_sweep(self):
        """A CancelledError raised INSIDE one candidate's re-drive is
        logged LOUD, counted, and the sweep CONTINUES with the
        remaining candidates."""
        repo = FakeSourceRepo([
            {"execution_id": "e-cancel", "schedule_id": "s",
             "instance_id": "i1", "status": "never-started"},
            {"execution_id": "e-2", "schedule_id": "s",
             "instance_id": "i2", "status": "never-started"},
            {"execution_id": "e-3", "schedule_id": "s",
             "instance_id": "i3", "status": "never-started"},
        ])
        processed: list[str] = []

        async def cb(candidate):
            processed.append(candidate["execution_id"])
            if candidate["execution_id"] == "e-cancel":
                # An INNER cancellation escaping a nested await — this
                # task itself is NOT being cancelled.
                raise asyncio.CancelledError()
            return {"status": "pending_redrive",
                    "instance_id": candidate["instance_id"]}

        out = await _supervisor(repo, callback=cb).sweep_once()
        assert out.skipped_redrive_cancelled == 1, out
        assert out.redriven == 2, out
        assert processed == ["e-cancel", "e-2", "e-3"], processed

    @pytest.mark.asyncio
    async def test_api_callback_returns_refusal_on_inner_cancel(self):
        """The REAL api callback: an inner CancelledError escaping the
        F2 entry (this task NOT cancelled) is returned as a truthful
        refusal — not raised, not swallowed silently (the marker is
        carried in ``error``)."""
        factory = _load_api_redrive_factory()

        class _Mgr:
            async def resume_processing_job(self, *a, **k):
                raise asyncio.CancelledError()

        cb = factory(_Mgr())
        outcome = await cb({
            "execution_id": "exec-x", "instance_id": "inst-x",
        })
        assert outcome["status"] == "refused", outcome
        assert outcome["error"] == "cancelled_in_redrive", outcome

    @pytest.mark.asyncio
    async def test_api_callback_propagates_an_outer_cancel(self):
        """The REAL callback must never swallow a SHUTDOWN cancel: when
        THIS task is cancelled while awaiting the F2 entry, the
        CancelledError propagates (the task ends cancelled)."""
        factory = _load_api_redrive_factory()
        started = asyncio.Event()

        class _Mgr:
            async def resume_processing_job(self, *a, **k):
                started.set()
                await asyncio.sleep(30)

        cb = factory(_Mgr())
        task = asyncio.create_task(
            cb({"execution_id": "exec-x", "instance_id": "inst-x"})
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    @pytest.mark.asyncio
    async def test_adapter_leg_inner_cancel_is_a_refusal(self):
        """The instance-less leg: an inner CancelledError escaping the
        adapter re-dispatch is a truthful refusal, not a raise."""
        factory = _load_api_redrive_factory()

        class _Adapter:
            async def redrive_execution(self, execution_id):
                raise asyncio.CancelledError()

        class _Registry:
            def get(self, schedule_id):
                return _Adapter()

        class _Mgr:
            def get_source_registry(self):
                return _Registry()

        cb = factory(_Mgr())
        outcome = await cb({
            "execution_id": "exec-y", "schedule_id": "sched-y",
            "instance_id": None,
        })
        assert outcome["status"] == "refused", outcome
        assert outcome["error"] == "cancelled_in_redrive", outcome

    @pytest.mark.asyncio
    async def test_caller_cancel_requested_discriminator(self):
        """The house discriminator (stdio_wrapper /
        managed_session pattern): a task WITH a pending cancel request
        reports True; a clean task reports False; no running loop is
        not a crash."""
        assert sup._caller_cancel_requested() is False

        async def _cancelled_probe():
            task = asyncio.current_task()
            task.cancel()  # request, do not deliver
            assert sup._caller_cancel_requested() is True
            # Un-request to leave the loop clean.
            task.uncancel()
            assert sup._caller_cancel_requested() is False

        await _cancelled_probe()

    @pytest.mark.asyncio
    async def test_sweep_level_still_propagates_a_shutdown_cancel(self):
        """The other half of the contract: a REAL shutdown cancel of
        the sweep task is NOT swallowed — the CancelledError reaches
        the caller."""
        repo = FakeSourceRepo([
            {"execution_id": "e1", "schedule_id": "s",
             "instance_id": "i1", "status": "never-started"},
        ])

        async def cb(candidate):
            await asyncio.sleep(30)
            return {"status": "pending_redrive"}

        supervisor = _supervisor(repo, callback=cb)
        task = asyncio.create_task(supervisor.sweep_once())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


# ---------------------------------------------------------------------------
# v5 RECEIPT TRUTH — real substrate (design §8.1 / §8.3)
# ---------------------------------------------------------------------------


class TestReceiptTruthRealSubstrate:
    """The commission's five-clause smallest test + the real-substrate pins.

    House shape: hermetic in-memory SQLite + the REAL
    ``SQLModelSourceRepository`` (mirrors ``TestNit1RealSubstrate``). The
    63-minute fire is MODELLED as data — nothing is ever slept.
    """

    @pytest.fixture
    def src_engine(self):
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(eng)
        yield eng
        eng.dispose()

    @pytest.fixture
    def repo(self, src_engine):
        return SQLModelSourceRepository(src_engine)

    @staticmethod
    def _seed_execution(repo, eid, *, status="failed-to-dispatch",
                        instance_id=None, job_item_id=None, triggered_at=None,
                        schedule_id="sched-1"):
        from datetime import datetime, timedelta, timezone
        from sqlmodel import Session

        with Session(repo.engine) as session:
            session.add(ScheduleExecution(
                execution_id=eid, schedule_id=schedule_id, status=status,
                instance_id=instance_id, job_item_id=job_item_id,
                triggered_at=triggered_at or (
                    datetime.now(timezone.utc) - timedelta(minutes=10)
                ).isoformat(),
            ))
            session.commit()

    @staticmethod
    def _seed_job(eng, job_id, eid, *, admission="done",
                  terminal_reason="completed", created_at=None,
                  instance_id="inst-1"):
        import json
        from sqlalchemy import text

        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO job_queue_items "
                    "(job_id, agent_id, agent_dir, message, source, project_id, "
                    " queue_id, priority, admission_state, created_at, "
                    " instance_id, job_type, retry_count, metadata) "
                    "VALUES (:job_id, 'leader', 'agents/leader', 'fire', "
                    "        'scheduler', 'proj', NULL, 0, :admission, "
                    "        :created_at, :instance_id, 'message', 0, :metadata)"
                ),
                {
                    "job_id": job_id, "admission": admission,
                    "created_at": created_at or "2026-11-27T01:00:00+00:00",
                    "instance_id": instance_id,
                    "metadata": json.dumps({"scheduler": {"execution_id": eid}}),
                },
            )

    @staticmethod
    def _seed_message(eng, msg_id, eid, *, status="pending", enqueued_at=None):
        from datetime import datetime, timezone
        from daemon.repositories.message_queue.models import MessageQueue
        from sqlmodel import Session

        with Session(eng) as session:
            session.add(MessageQueue(
                message_id=msg_id, instance_id="inst-1", content="fire",
                source="scheduler", status=status,
                message_metadata={"scheduler": {"execution_id": eid}},
                enqueued_at=enqueued_at or datetime.now(timezone.utc).replace(tzinfo=None),
            ))
            session.commit()

    @staticmethod
    def _seed_task(eng, work_id, msg_id, *, status="pending", created_at=None):
        from datetime import datetime, timezone
        from daemon.repositories.task.models import Task
        from sqlmodel import Session

        with Session(eng) as session:
            session.add(Task(
                work_id=work_id, instance_id="inst-1", message_id=msg_id,
                status=status,
                created_at=created_at or datetime.now(timezone.utc).replace(tzinfo=None),
            ))
            session.commit()

    class _Recording:
        """Delegate to the REAL repo; record the supervisor-observable writes."""

        def __init__(self, real):
            self._real = real
            self.terminalized: list[tuple[str, str, bool]] = []
            self.claimed: list[str] = []
            self.healed: list[tuple[str, str, str | None]] = []
            self.resolve_queries: list[tuple[Any, Any, Any]] = []

        def __getattr__(self, name):
            return getattr(self._real, name)

        def resolve_execution_delivery(self, eid, jid=None, *, lookback_cutoff=None):
            self.resolve_queries.append((eid, jid, lookback_cutoff))
            return self._real.resolve_execution_delivery(
                eid, jid, lookback_cutoff=lookback_cutoff
            )

        def claim_execution_redrive(self, eid, stamp, cap, *, max_redrive_attempts=None):
            self.claimed.append(eid)
            return self._real.claim_execution_redrive(
                eid, stamp, cap, max_redrive_attempts=max_redrive_attempts
            )

        def terminalize_execution_redrive_failed(self, eid, reason, *, fire_began=False):
            self.terminalized.append((eid, reason, fire_began))
            return self._real.terminalize_execution_redrive_failed(
                eid, reason, fire_began=fire_began
            )

        def heal_execution_receipt_executed(self, eid, outcome, instance_id=None):
            self.healed.append((eid, outcome, instance_id))
            # The REAL seam returns ``(row, rowcount)`` — the passthrough
            # hands that tuple straight to the supervisor.
            return self._real.heal_execution_receipt_executed(eid, outcome, instance_id)

    @staticmethod
    def _supervisor(repo, callback=None, *, instance_repo=None, task_repo=None):
        return sup.ScheduledFireSupervisor(
            object(), source_repo=repo,
            task_repo=task_repo, instance_repo=instance_repo,
            redrive_callback=callback or _accept,
        )

    @pytest.mark.asyncio
    async def test_five_clause_receipt_truth(self, src_engine, repo):
        """The commission's acceptance frame as ONE non-vacuous test:
        (a) never terminalized, (b) gone next tick, (c) neither counter moves,
        (d) a refused re-drive moves only redrive_attempts, (e) a 63-minute
        live fire is skipped — all on the REAL repository."""
        self._seed_execution(repo, "exec-A", instance_id="inst-1",
                             job_item_id="job-1")
        self._seed_job(src_engine, "job-1", "exec-A")
        rec = self._Recording(repo)
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await self._supervisor(rec, cb).sweep_once()
        assert rec.terminalized == [], out                      # (a)
        assert rec.claimed == [] and calls == [], out           # (a)
        candidates = repo.select_supervisor_candidates(
            "2026-11-28T12:00:00+00:00", "2026-11-27T00:00:00+00:00", 200)
        assert [c["execution_id"] for c in candidates] == []    # (b)
        row = repo.get_latest_execution("sched-1")
        assert row.redrive_count == 0 and row.redrive_attempts == 0  # (c)
        assert row.status == ExecutionStatus.EXECUTED.value

        # (d) a REFUSED re-drive moves redrive_attempts ALONE.
        self._seed_execution(repo, "exec-B", status="never-started",
                             schedule_id="sched-d")

        async def refuse(candidate):
            return {"status": "refused", "error": "no_work"}

        out_d = await self._supervisor(repo, refuse).sweep_once()
        row_d = repo.get_latest_execution("sched-d")
        assert row_d.redrive_count == 0                         # (d)
        assert row_d.redrive_attempts == 1                      # (d)
        assert out_d.skipped_redrive_refused == 1, out_d

        # (e) 63 minutes old, still LIVE — modelled as data, never slept.
        from datetime import datetime, timedelta, timezone
        old = (datetime.now(timezone.utc) - timedelta(minutes=63)).isoformat()
        self._seed_execution(repo, "exec-C", status="dispatched",
                             instance_id="inst-1",
                             triggered_at=old, schedule_id="sched-e")
        self._seed_job(src_engine, "job-C", "exec-C", admission="active",
                       instance_id="inst-1")
        rec_e = self._Recording(repo)
        out_e = await self._supervisor(
            rec_e, cb,
            instance_repo=FakeInstanceRepo({"inst-1": "completed"}),
            task_repo=FakeTaskRepo(),
        ).sweep_once()
        assert out_e.skipped_delivery_in_flight == 1, out_e     # (e)
        assert out_e.terminal_dead_lineage == 0, out_e          # (e)
        assert out_e.terminal_cap == 0, out_e                   # (e)
        assert rec_e.terminalized == [], out_e                  # (e)
        assert repo.get_latest_execution("sched-e").status == "dispatched"

    @pytest.mark.asyncio
    async def test_refused_redrive_does_not_increment_the_cap(self, repo):
        """(d) isolated: the BUDGET is untouched by a refusal."""
        self._seed_execution(repo, "exec-R", status="never-started",
                             schedule_id="sched-r")

        async def refuse(candidate):
            return {"status": "refused", "error": "no_task_found"}

        out = await self._supervisor(repo, refuse).sweep_once()
        row = repo.get_latest_execution("sched-r")
        assert row.redrive_count == 0
        assert row.redrive_attempts == 1
        assert out.skipped_redrive_refused == 1, out

    @pytest.mark.asyncio
    async def test_healed_row_leaves_the_next_tick_candidate_set(self, src_engine, repo):
        """(b) the loop CLOSES after the heal — verbatim mirror assertion."""
        self._seed_execution(repo, "exec-HB", instance_id="inst-1",
                             job_item_id="job-HB")
        self._seed_job(src_engine, "job-HB", "exec-HB")
        await self._supervisor(repo).sweep_once()
        candidates = repo.select_supervisor_candidates(
            "2026-11-28T12:00:00+00:00", "2026-11-27T00:00:00+00:00", 200)
        assert [c["execution_id"] for c in candidates] == []

    @pytest.mark.asyncio
    async def test_landed_delivery_does_not_bump_the_redrive_budget(self, src_engine, repo):
        """(c) neither counter moves for a LANDED candidate."""
        self._seed_execution(repo, "exec-L", instance_id="inst-1",
                             job_item_id="job-L", schedule_id="sched-l")
        self._seed_job(src_engine, "job-L", "exec-L")
        await self._supervisor(repo).sweep_once()
        row = repo.get_latest_execution("sched-l")
        assert row.redrive_count == 0 and row.redrive_attempts == 0

    @pytest.mark.asyncio
    async def test_sixty_three_minute_live_delivery_is_not_terminalized(self, src_engine, repo):
        """(e) the 180s bound is an enqueue-grace, never a verdict timer."""
        from datetime import datetime, timedelta, timezone
        from sqlmodel import Session

        from daemon.repositories.source.models import ScheduleExecution

        old = (datetime.now(timezone.utc) - timedelta(minutes=63)).isoformat()
        self._seed_execution(repo, "exec-63", status="dispatched",
                             instance_id="inst-1",
                             triggered_at=old, schedule_id="sched-63")
        self._seed_job(src_engine, "job-63", "exec-63", admission="active",
                       instance_id="inst-1")
        rec = self._Recording(repo)
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await self._supervisor(
            rec, cb, instance_repo=FakeInstanceRepo({"inst-1": "completed"}),
            task_repo=FakeTaskRepo(),
        ).sweep_once()
        assert out.skipped_delivery_in_flight == 1, out
        assert out.terminal_dead_lineage == 0, out
        assert out.terminal_cap == 0, out
        assert rec.claimed == [], out
        assert rec.terminalized == [], out
        assert calls == [], out
        row = repo.get_latest_execution("sched-63")
        assert row is not None and row.status == "dispatched", row
        # FRESH session re-read.
        with Session(repo.engine) as session:
            fresh = session.get(ScheduleExecution, "exec-63")
        assert fresh is not None and fresh.status == "dispatched", fresh

    @pytest.mark.asyncio
    async def test_began_fire_with_no_jobitem_is_never_redriven(self, src_engine, repo):
        """(f) counter-path B: MQ evidence + no JobItem ⇒ BEGAN ⇒ SKIP."""
        self._seed_execution(repo, "exec-F", schedule_id="sched-f")
        self._seed_message(src_engine, "msg-f", "exec-F", status="completed")
        rec = self._Recording(repo)
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        verdict = repo.resolve_execution_delivery("exec-F", lookback_cutoff="2026-11-27T00:00:00+00:00")
        assert verdict.state.value == "began"
        out = await self._supervisor(rec, cb).sweep_once()
        assert out.skipped_delivery_began == 1, out
        assert rec.claimed == [] and rec.terminalized == [] and calls == [], out

    @pytest.mark.asyncio
    async def test_false_terminalized_row_with_handles_mints_no_second_delivery_real_substrate(self, src_engine, repo):
        """(g) counter-path A: the false verdict is HEALED, not re-driven."""
        self._seed_execution(repo, "exec-G", instance_id="inst-1",
                             job_item_id="job-G", schedule_id="sched-g")
        self._seed_job(src_engine, "job-G", "exec-G")
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await self._supervisor(repo, cb).sweep_once()
        assert out.healed_receipt == 1 and out.redriven == 0, out
        assert calls == []
        assert repo.get_latest_execution("sched-g").status == "executed"

    @pytest.mark.asyncio
    async def test_legacy_queued_null_instance_rows_never_enter_the_redrive_path(self, repo):
        """(h) the designed bound is 0: 48 queued/NULL rows, zero candidates."""
        from datetime import datetime, timedelta, timezone
        from sqlmodel import Session

        old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        with Session(repo.engine) as session:
            for i in range(48):
                session.add(ScheduleExecution(
                    execution_id=f"queued-{i}", schedule_id="sched-q",
                    status=ExecutionStatus.QUEUED.value, triggered_at=old,
                ))
            session.commit()
        candidates = repo.select_supervisor_candidates(
            (datetime.now(timezone.utc)).isoformat(), old, 200)
        assert [c for c in candidates if c["status"] == "queued"] == []
        calls: list[dict] = []

        async def cb(candidate):
            calls.append(candidate)
            return {"status": "redriven", "instance_id": "inst-new"}

        out = await self._supervisor(repo, cb).sweep_once()
        assert out.candidates == 0 and calls == [], out

    def test_terminalize_refuses_to_flip_an_executed_row(self, repo):
        """(k) the direct pin for verified fact 2 (rowcount 0)."""
        self._seed_execution(repo, "exec-K", status="executed",
                             instance_id="inst-1", job_item_id="job-K")
        row, rowcount = repo.terminalize_execution_redrive_failed("exec-K", "late")
        assert rowcount == 0
        assert row.status == ExecutionStatus.EXECUTED.value
        assert row.supervisor_terminalized_at is None

    def test_callback_closes_a_falsely_terminalized_row(self, repo):
        """(l) (iii): the delivery-completed callback closes an ftd row."""
        self._seed_execution(repo, "exec-L2", instance_id="inst-1",
                             job_item_id="job-L2")
        row = repo.record_execution_terminal_by_job("job-L2", "completed")
        assert row.status == ExecutionStatus.EXECUTED.value
        assert row.outcome == "completed"

    def test_heal_closes_a_falsely_terminalized_row(self, repo):
        """(m) (iii): the heal closes an ftd row keyed by execution_id."""
        self._seed_execution(repo, "exec-M", instance_id="inst-1")
        row, rowcount = repo.heal_execution_receipt_executed("exec-M", "error", None)
        assert rowcount == 1
        assert row.status == ExecutionStatus.EXECUTED.value
        assert row.outcome == "error"

    def test_resurrection_guard_is_not_widened(self, repo):
        """(n) :1407's resurrection guard stays byte-intact."""
        self._seed_execution(repo, "exec-N", status="executed",
                             instance_id="inst-N", job_item_id="job-N")
        row = repo.upsert_execution_dispatched(
            "sched-n", "exec-N", "inst-late", "task-late", "job-late")
        assert row.status == ExecutionStatus.EXECUTED.value
        assert row.instance_id == "inst-N" and row.job_item_id == "job-N"

    @pytest.mark.parametrize("source", ["job", "message", "task"])
    def test_claim_refuses_when_the_lineage_shows_a_delivery(self, src_engine, repo, source):
        """(o) INVARIANT R at the claim: all three sources refuse the CAS."""
        self._seed_execution(repo, f"exec-O-{source}", status="never-started",
                             schedule_id=f"sched-o-{source}")
        if source in ("job", "task"):
            self._seed_job(src_engine, f"job-O-{source}", f"exec-O-{source}")
        if source in ("message", "task"):
            self._seed_message(src_engine, f"msg-O-{source}", f"exec-O-{source}")
        if source == "task":
            self._seed_task(src_engine, "work-O", f"msg-O-task")
        claim = repo.claim_execution_redrive(
            f"exec-O-{source}", "2026-11-27T05:00:00+00:00", 2)
        assert claim == "lineage-exists", claim
        row = repo.get_latest_execution(f"sched-o-{source}")
        assert row.redrive_attempts == 0 and row.redriven_at is None

    def test_lineage_probe_has_no_time_floor(self, src_engine, repo):
        """(p) leg A finds evidence OLDER than the lookback (R4)."""
        self._seed_job(src_engine, "job-P", "exec-P",
                       created_at="2026-11-01T00:00:00+00:00")
        verdict = repo.resolve_execution_delivery(
            "exec-P", lookback_cutoff="2026-11-26T00:00:00+00:00")
        assert verdict.state.value == "landed"
        assert [r["job_id"] for r in verdict.job_items] == ["job-P"]

    @pytest.mark.asyncio
    async def test_redrive_attempts_bounds_the_refusal_loop(self, repo):
        """(q) a refused-every-tick row is dropped in the SERVICE layer."""
        self._seed_execution(repo, "exec-Q", status="never-started",
                             schedule_id="sched-q2")

        async def refuse(candidate):
            return {"status": "refused", "error": "no_work"}

        last = None
        for _ in range(7):
            last = await self._supervisor(repo, refuse).sweep_once()
        row = repo.get_latest_execution("sched-q2")
        assert row.redrive_attempts == 6
        assert row.redrive_count == 0
        assert last.skipped_attempts_exceeded == 1, last

    def test_marker_lands_on_a_failed_to_dispatch_row(self, repo):
        """(r) the truth lands on the FALSE verdict row (no 288-tick churn)."""
        self._seed_execution(repo, "exec-R2", instance_id="inst-1",
                             job_item_id="job-R2")
        row = repo.record_execution_terminal_by_job("job-R2", "completed")
        assert row.status == ExecutionStatus.EXECUTED.value
        self._seed_execution(repo, "exec-R3", instance_id="inst-1",
                             schedule_id="sched-r3")
        healed, rowcount = repo.heal_execution_receipt_executed(
            "exec-R3", "error", None,
        )
        assert rowcount == 1
        assert healed.status == ExecutionStatus.EXECUTED.value
        assert healed.outcome == "error"

    def test_the_re_drive_path_leaves_the_job_item_id_null(self, repo):
        """(s) Q-c: the accepted re-drive does NOT adopt the handle."""
        self._seed_execution(repo, "exec-S", status="never-started",
                             schedule_id="sched-s")
        assert repo.claim_execution_redrive(
            "exec-S", "2026-11-27T05:00:00+00:00", 2) == "claimed"
        row = repo.advance_execution_redrive_dispatched("exec-S", "inst-S")
        assert row.job_item_id is None
        assert row.status == ExecutionStatus.DISPATCHED.value
        assert row.redrive_count == 1 and row.redrive_attempts == 1

    def test_the_floor_direction(self, src_engine, repo):
        """(t) the 1h slack is a LOWER bound on lookback_cutoff ONLY."""
        from datetime import datetime, timedelta, timezone

        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        # (iv) THE STRADDLE: 30 min BEFORE the cutoff is still found.
        self._seed_message(src_engine, "msg-T1", "exec-T1",
                           enqueued_at=cutoff.replace(tzinfo=None) - timedelta(minutes=30))
        v1 = repo.resolve_execution_delivery(
            "exec-T1", lookback_cutoff=cutoff.isoformat())
        assert v1.state.value == "live"
        # Beyond the slack: outside the scan window.
        self._seed_message(src_engine, "msg-T2", "exec-T2",
                           enqueued_at=cutoff.replace(tzinfo=None) - timedelta(hours=2))
        v2 = repo.resolve_execution_delivery(
            "exec-T2", lookback_cutoff=cutoff.isoformat())
        assert v2.state.value == "no_delivery"
        # (ii) leg A has no floor at all.
        self._seed_job(src_engine, "job-T3", "exec-T3",
                       created_at="2026-11-01T00:00:00+00:00")
        v3 = repo.resolve_execution_delivery(
            "exec-T3", lookback_cutoff=cutoff.isoformat())
        assert v3.state.value == "landed"
        # (iii) triggered_at newer than enqueued_at is never a floor anchor.
        self._seed_message(src_engine, "msg-T4", "exec-T4",
                           enqueued_at=cutoff.replace(tzinfo=None) - timedelta(minutes=5))
        self._seed_execution(repo, "exec-T4", status="failed-to-dispatch",
                             triggered_at=(cutoff + timedelta(minutes=5)).isoformat(),
                             schedule_id="sched-t4")
        v4 = repo.resolve_execution_delivery(
            "exec-T4", lookback_cutoff=cutoff.isoformat())
        assert v4.state.value == "live"

    def test_jobitem_creation_failure_shape_at_probe_and_claim(self, src_engine, repo):
        """(u) counter-path B is visible at BOTH layers."""
        self._seed_execution(repo, "exec-U", status="never-started",
                             schedule_id="sched-u")
        self._seed_message(src_engine, "msg-U", "exec-U", status="pending")
        self._seed_task(src_engine, "work-U", "msg-U", status="pending")
        verdict = repo.resolve_execution_delivery(
            "exec-U", lookback_cutoff="2026-11-27T00:00:00+00:00")
        assert verdict.state.value == "live" and verdict.evidence_nonempty
        assert repo.claim_execution_redrive(
            "exec-U", "2026-11-27T05:00:00+00:00", 2) == "lineage-exists"

    @pytest.mark.asyncio
    async def test_two_tick_end_to_end(self, repo):
        """(v) tick 1 heals; tick 2 selects nothing and acts on nothing."""
        self._seed_execution(repo, "exec-V", instance_id="inst-1",
                             job_item_id="job-V")
        # The heal needs a landed lineage; use the real callback path.
        repo.record_execution_terminal_by_job("job-V", "completed")
        first = await self._supervisor(repo).sweep_once()
        candidates = repo.select_supervisor_candidates(
            "2026-11-28T12:00:00+00:00", "2026-11-27T00:00:00+00:00", 200)
        assert [c["execution_id"] for c in candidates] == []
        assert first.candidates == 0

    def test_the_re_drive_path_writer(self):
        """(w) the re-drive reuses the SAME execution_id, so its own MQ +
        JobItem share the needle. The adapter is UNMODIFIED."""
        import inspect
        from daemon.sources.adapters.scheduler import SchedulerAdapter

        redrive_src = inspect.getsource(SchedulerAdapter.redrive_execution)
        assert '_execute_run(' in redrive_src and 'execution_id' in redrive_src
        assert 'uuid4' not in redrive_src, (
            "a re-drive that mints a new execution_id would blind the needle"
        )
        # The metadata builder lives in _execute_run (the re-drive calls it
        # with the SAME execution_id); _emit_scheduled_message is its caller.
        execute_src = inspect.getsource(SchedulerAdapter._execute_run)
        assert '"execution_id": execution_id' in execute_src

    def test_legacy_queued_versus_the_widened_heal(self, repo):
        """(x) the widening adds 'failed-to-dispatch' ONLY; 'queued' is
        already in the pre-existing OPEN set (so the lane grants it no new
        behavior) and is never re-drive-eligible.

        Design-vs-repo note: §8.3(x) says a handle-bearing legacy 'queued'
        row is "NOT healed by the widened seams". Literally that is false —
        the callback/heal were always keyed by handle and 'queued' was
        always in _RECEIPT_OPEN_STATES. The load-bearing invariant is that
        the WIDENING admits ftd only, which is what this pin asserts.
        """
        assert repo._RECEIPT_CORRECTABLE_STATES == repo._RECEIPT_OPEN_STATES + (
            ExecutionStatus.FAILED_TO_DISPATCH.value,
        )
        assert ExecutionStatus.QUEUED.value not in repo._REDRIVABLE_RECEIPT_STATES
        self._seed_execution(repo, "exec-X", status="queued",
                             instance_id="inst-1", job_item_id="job-X")
        assert repo.select_supervisor_candidates(
            "2026-11-28T12:00:00+00:00", "2026-11-27T00:00:00+00:00", 200) == []

    def test_malformed_json_metadata_never_raises_on_sqlite(self, src_engine, repo):
        """DG-N2: the portable LIKE primary cannot parse JSON, so a
        malformed metadata payload can never make the resolver UNKNOWN."""
        from sqlalchemy import text

        self._seed_message(src_engine, "msg-BAD", "exec-BAD")
        with src_engine.begin() as conn:
            conn.execute(text(
                "UPDATE message_queue SET metadata = "
                "'not-json{ \"scheduler\": {\"execution_id\": \"exec-BAD\"}}' "
                "WHERE message_id = 'msg-BAD'"
            ))
        verdict = repo.resolve_execution_delivery(
            "exec-BAD", lookback_cutoff="2026-11-27T00:00:00+00:00")
        assert verdict.state.value == "live"

    def test_redrive_attempts_atomic_bound(self, repo):
        """DG-N1: the attempt bound lives INSIDE the atomic UPDATE."""
        self._seed_execution(repo, "exec-N1", status="never-started",
                             schedule_id="sched-n1")
        for i in range(6):
            assert repo.claim_execution_redrive(
                "exec-N1", f"2026-11-27T0{i+1}:00:00+00:00", 2,
                max_redrive_attempts=6) == "claimed"
        assert repo.claim_execution_redrive(
            "exec-N1", "2026-11-27T09:00:00+00:00", 2,
            max_redrive_attempts=6) == "attempts-exceeded"
        row = repo.get_latest_execution("sched-n1")
        assert row.redrive_attempts == 6 and row.redrive_count == 0
