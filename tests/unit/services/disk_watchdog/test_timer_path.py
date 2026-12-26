"""The TIMER path (URGENT#6, M3b) — the WORK-DUE authorisation.

The hourly backstop row's seat has EXACTLY ONE permitted action beyond
reporting: ``disk_watchdog_run_now(trigger="timer")``. That request is
a REQUEST — the evaluator may AUTHORISE it or REFUSE it:

* WORK IS DUE (aged stage trees >= 1 — a MEASURED fact, never a
  caller's mood) -> the evaluator mints a work-due verdict for
  ``kind=stage-tree`` and the fences BIND (rule 6 + the spacing gate +
  the post-void backoff + the one-lane census);
* NO WORK IS DUE -> the timer path REFUSES and dispatches NOTHING (no
  mint, no anchor, no token, no lane) — report only.

NEVER ``trigger="manual"``: the operator override is the MANUAL bypass
and the timer path must never mint it (a scheduler-spawned requester
that DECLARES ``manual`` is still forced to ``timer``).

HERMETICITY: the stage-tree census reads the REAL repository (a
``git worktree list`` walk), so EVERY leg here PINS it
(``_stub_stage_tree_census``) — a unit test never depends on the
host's worktree state. The disk tick is stubbed the same way the
house harness stubs it (never the real host disk).
"""

from __future__ import annotations

import pytest

from daemon.services.disk_watchdog.evaluator import (
    KIND_STAGE_TREE,
    Evaluator,
)

from .test_run_now import (
    FakeJobQueueService,
    _LiveRow,
    _SchedulerManager,
    _service,
    _stub_stage_tree_census,
    _stub_statvfs,
)

STUB_QUIET = 0.50  # no breach (the timer path's level is "none")


def _anchor_rows(engine):
    """Every rule-6 anchor row (the refusal leg must leave NONE)."""
    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor
    from sqlmodel import Session, select

    with Session(engine) as session:
        return list(session.exec(select(DiskWatchdogLaneAnchor)))


def _dispatch_alerts(svc):
    """The dispatched-lane alerts (the receipt's mode/kind/agent)."""
    return [
        emission
        for emission in getattr(svc.alerter, "emissions", [])
        if isinstance(emission.get("payload"), dict)
        and emission["payload"].get("lane_ref")
    ]


# ── the evaluator's work-due mint ─────────────────────────────────────────


def test_mint_work_due_refuses_below_one_aged_tree():
    """``aged_trees < 1`` REFUSES — work-due is a MEASURED fact.

    A caller can never talk the evaluator into a dispatch: the mint
    itself says no (and returns ``None``).
    """
    from .conftest import watchdog_config

    ev = Evaluator(watchdog_config())
    assert ev.mint_work_due(kind=KIND_STAGE_TREE, aged_trees=0) is None
    assert ev.mint_work_due(kind=KIND_STAGE_TREE, aged_trees=-3) is None
    assert ev.live_token_count() == 0, "a refused mint left a token behind"


def test_mint_work_due_authorises_and_binds_to_its_own_kind():
    """``aged_trees >= 1`` mints a BOUND one-shot work-due token."""
    from .conftest import watchdog_config

    ev = Evaluator(watchdog_config())
    verdict = ev.mint_work_due(kind=KIND_STAGE_TREE, aged_trees=3)
    assert verdict is not None
    assert verdict.authorised_by == "work-due"
    assert verdict.level == "work-due"
    assert verdict.work_due is True
    assert verdict.sustained is False
    assert verdict.critical is False
    assert verdict.token != ""
    assert verdict.authorised is True
    assert "3 aged stage tree" in verdict.reason
    # The binding: the token authorises ONLY its own (kind, population).
    assert ev.verify_token(
        verdict.token,
        kind=KIND_STAGE_TREE,
        population=verdict.population,
    ) is True
    assert ev.verify_token(
        verdict.token,
        kind="disk-cleanup",
        population=verdict.population,
    ) is False


# ── the timer path (the service) ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_timer_path_work_due_authorises_the_stage_tree_lane(
    engine, monkeypatch
):
    """Aged >= 1 + level none + trigger=timer -> AUTHORISED + dispatched.

    The authorisation is the evaluator's work-due mint for
    ``kind=stage-tree``; the follow-through ran in the TIMER mode (so
    rule 6 + spacing + backoff + the census all bind), and the lane went
    to ``giter`` (the worktree-surgery agent).
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=2)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["effective_mode"] == "timer"
    assert result["authorised_by"] == "work-due"
    assert result["verdict"]["level"] == "work-due"
    assert result["verdict"]["work_due"] is True
    assert result["verdict"]["authorised"] is True
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls, "the work-due lane did not reach the queue"
    # The lane's kind is the stage-tree leg (the typed token).
    assert jobs.calls[0]["message"].rstrip().endswith("kind=stage-tree")
    assert jobs.calls[0]["agent_id"] == "giter"
    # The follow-through ran in the TIMER mode (the fences bound).
    alerts = _dispatch_alerts(svc)
    assert alerts, "the dispatch was never announced"
    payload = alerts[-1]["payload"]
    assert payload["mode"] == "timer"
    assert payload["kind"] == KIND_STAGE_TREE
    assert payload["authorised_by"] == "work-due"
    assert payload["agent"] == "giter"


@pytest.mark.asyncio
async def test_timer_path_no_work_due_refuses_and_dispatches_nothing(
    engine, monkeypatch
):
    """Aged == 0 + no breach + trigger=timer -> REFUSED (report only).

    NOTHING is dispatched: no mint (no live token), no anchor row, no
    lane. The refusal says exactly why.
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=0)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["dispatched"] is False
    assert result["result"] == (
        "refused: timer path — no work due (no sustained breach, no aged "
        "stage trees); report only"
    )
    # NO mint, NO token, NO anchor, NOTHING dispatched.
    assert svc.evaluator.live_token_count() == 0
    assert _anchor_rows(engine) == []
    assert jobs.calls == []
    # The timer path NEVER mints the manual operator override.
    assert result["authorised_by"] != "operator-override"
    assert result["verdict"]["level"] == "none"


@pytest.mark.asyncio
async def test_timer_path_in_flight_same_kind_lane_is_suppressed(
    engine, monkeypatch
):
    """An in-flight stage-tree lane -> the CENSUS suppresses (rule 3)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(
        engine,
        job_service=jobs,
        live_rows=[_LiveRow("lane\nkind=stage-tree")],
    )
    _stub_stage_tree_census(svc, count=1)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["dispatched"] is False
    assert "rule 3" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_timer_path_blocking_anchor_is_refused_by_rule_6(
    engine, monkeypatch
):
    """A blocking anchor -> refused by rule 6 (the timer obeys it)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=1)
    svc.fences.record_anchor("stage-tree", "job-earlier")

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["dispatched"] is False
    assert "rule 6" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_timer_path_live_backoff_is_refused(engine, monkeypatch):
    """A live post-void backoff -> refused by the backoff."""
    from datetime import datetime, timedelta, timezone

    from daemon.services.disk_watchdog import storage

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=1)
    until = (
        datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=10)
    ).isoformat()
    storage.set_backoff(engine, svc.fences.population(), until)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["dispatched"] is False
    assert "backoff" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_timer_path_without_a_sample_refuses_fail_closed(
    engine, monkeypatch
):
    """No tick sample -> no honest telemetry -> no authorisation.

    The house's fail-closed rule (the operator override obeys it too):
    a tick that produced NO sample has none, and the lane's commission
    would then carry a fabricated zero.
    """

    def _boom(*_a, **_k):
        raise OSError("statvfs failed (simulated)")

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample", _boom
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=1)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["dispatched"] is False
    assert "no sample" in result["result"]
    assert svc.evaluator.live_token_count() == 0
    assert _anchor_rows(engine) == []
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_the_work_due_commission_never_claims_a_disk_breach(
    engine, monkeypatch
):
    """The lane's commission says WHAT authorised it.

    The work-due leg was authorised by a MEASURED work-due fact (aged
    stage trees), NOT by a two-sample disk breach — the commission must
    not claim one.
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=1)

    await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert jobs.calls, "the work-due lane did not reach the queue"
    message = jobs.calls[0]["message"]
    assert "(work due — aged stage tree(s); no disk breach)" in message
    assert "(two-sample rule satisfied)" not in message


# ── the manual path is UNCHANGED ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_manual_path_still_mints_the_operator_override(
    engine, monkeypatch
):
    """trigger="manual" at a non-breaching level -> the OVERRIDE mints.

    The Emperor's trigger matrix: a manual request dispatches at ANY
    level. M3b does NOT touch this leg.
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=0)

    result = await svc.run_now(reason="operator asked", requester_agent_id="ari")

    assert result["trigger"] == "manual"
    assert result["effective_mode"] == "manual"
    assert result["authorised_by"] == "operator-override"
    assert result["verdict"]["level"] == "below-cap"
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls


@pytest.mark.asyncio
async def test_scheduler_spawned_manual_declaration_is_forced_to_timer(
    engine, monkeypatch
):
    """A scheduler-spawned requester declaring "manual" -> "timer".

    The unchanged pin (leader ruling 5) — and M3b's addition: the
    timer path NEVER mints the manual bypass.
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    manager = _SchedulerManager(
        job_service=jobs,
        metadata={
            "dispatch_intent": {
                "kind": "schedule-fire",
                "reason": "scheduler-new-instance",
                "key": "scheduler:src-1:slot:exec-1",
            }
        },
    )
    svc = _service(engine, job_service=jobs, live_rows=[], manager=manager)
    _stub_stage_tree_census(svc, count=0)

    result = await svc.run_now(
        reason="hourly backstop",
        requester_instance_id="inst-sched",
        requester_agent_id="ari",
        trigger="manual",
    )

    assert result["scheduler_spawned"] is True
    assert result["trigger"] == "manual"
    assert result["effective_mode"] == "timer"
    assert result["authorised_by"] != "operator-override"
    assert result["dispatched"] is False
    assert jobs.calls == []


# ── the seat's conduct text (the registry payload) ───────────────────────


def _conduct_text() -> str:
    from daemon.services.system_schedules.registry import (
        DISK_WATCHDOG_BACKSTOP,
    )

    return str(DISK_WATCHDOG_BACKSTOP.payload["message"])


def test_conduct_text_names_the_timer_trigger_and_forbids_manual():
    """The seat's ONE permitted action is named — and manual is FORBIDDEN."""
    text = _conduct_text()
    assert 'disk_watchdog_run_now with trigger="timer"' in text
    assert 'NEVER request trigger="manual"' in text
    # The manual bypass is never requested from this row.
    assert text.count('trigger="manual"') == 1


def test_conduct_text_names_the_status_read_and_the_work_due_gate():
    """The seat reads the status and asks ONLY when work is due."""
    text = _conduct_text()
    assert "disk_watchdog_status" in text
    assert "status.work_due" in text
    assert "aged_stage_trees.count >= 1" in text
    assert "REPORT ONLY" in text
    assert "never force a run" in text


def test_conduct_text_says_the_seat_never_deletes_and_names_the_gate():
    """The seat NEVER deletes; the LANE runs the S1-S6 close gate."""
    text = _conduct_text()
    assert "NEVER delete" in text
    assert "stage-tree leg" in text
    assert "S1-S6" in text
    assert "docs/runbooks/stage-tree-lifecycle.md" in text


def test_conduct_text_keeps_the_critical_bypass_and_the_honesty_lines():
    """The critical-level bypass + the honesty lines survive."""
    text = _conduct_text()
    assert "At the critical level" in text
    assert "the metric path owns that bypass" in text
    assert "Never message the human's chat from this row" in text
    assert (
        "The watchdog service owns the two-sample decision — this schedule "
        "is a backstop, not the mechanism." in text
    )


# ── the target/fallback mapping (the stage-tree lane) ────────────────────


def test_stage_tree_kind_maps_to_giter_with_the_ari_fallback():
    """The stage-tree leg targets ``giter``; the fallback is ``ari``."""
    from daemon.services.disk_watchdog.actuation import (
        KIND_FALLBACK_AGENT,
        KIND_TARGET_AGENT,
    )

    assert KIND_TARGET_AGENT[KIND_STAGE_TREE] == "giter"
    assert KIND_FALLBACK_AGENT[KIND_STAGE_TREE] == "ari"
    assert KIND_STAGE_TREE == "stage-tree"
