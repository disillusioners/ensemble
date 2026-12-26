"""Phase I pins — real queue-pause gate, lane-outcome watcher, honesty.

I1: `_queue_paused()` resolves the DEFAULT project through the repo's REAL
accessors (``get_default`` does NOT exist) and NEVER swallows: a missing
repo / unreadable / missing row RAISES, and the actuator treats a raising
probe as PAUSED (fail-closed). Red-on-mutant: the old ``except → False``
(fail-open) makes the paused/raise legs RED.

I2: a lane that DIES at start is no longer silent — the latest anchor's
JobItem is read in-process each tick. J/B1: the predicate is written
against the REAL ``JobItem`` (``admission_state`` ∈ queued|active|done|dead;
a FAILED job is ``done`` + ``terminal_reason='failed'`` / ``failed_at``;
there is NO ``error_message`` on a JobItem — the text lives on
``DeadLetterItem`` by job_id). A terminal row ⇒ anchor VOIDED + CRITICAL
alert with the REAL error text; ACTIVE/DONE ⇒ anchor stands; unreadable or
no repository ⇒ UNKNOWN ⇒ alert. Red-on-mutant: the imagined predicate
(``failed``/``error_message``) ⇒ RED for the real-row shape.

I3: the engine-spec registration is BEHAVIOURALLY pinned (fake registry
sees ``aregister``); the no-registry fallback is never silent; the
fallback alert NAMES the primary; settle alerts carry a distinct key.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService
from .test_b2_review_rounds import _Repo, _service
from .test_c1_async_dispatch import _cfg, _sustained


async def _wait_for(predicate, tries=300):
    for _ in range(tries):
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False


# ── I1: the PRODUCTION gate, never fail-open ───────────────────────────


@pytest.mark.asyncio
async def test_i1_queue_paused_reads_the_real_project(engine):
    svc, _alerter = _service(engine, _Repo(engine))

    seen: list = []
    svc.manager._project_repository = SimpleNamespace(
        get=lambda pid: (seen.append(pid), SimpleNamespace(job_queue_paused=True))[1],
        get_by_name=lambda _n: None,
    )
    assert svc._queue_paused() is True
    # J: the accessor is driven with the REAL default-project id
    import daemon.constants as constants

    assert seen == [constants.SYSTEM_DEFAULT_PROJECT_ID]

    svc.manager._project_repository = SimpleNamespace(
        get=lambda _pid: SimpleNamespace(job_queue_paused=False),
        get_by_name=lambda _n: None,
    )
    assert svc._queue_paused() is False


@pytest.mark.asyncio
async def test_i1_get_by_name_success_path(engine):
    """J: when the id lookup misses, the name lookup resolves the row."""
    svc, _alerter = _service(engine, _Repo(engine))
    import daemon.constants as constants

    names: list = []
    svc.manager._project_repository = SimpleNamespace(
        get=lambda _pid: None,
        get_by_name=lambda n: (
            names.append(n), SimpleNamespace(job_queue_paused=True)
        )[1],
    )
    assert svc._queue_paused() is True
    assert names == [constants.SYSTEM_DEFAULT_PROJECT_NAME]


@pytest.mark.asyncio
async def test_i1_missing_flag_raises(engine):
    """J hardening: a project row WITHOUT the flag is a schema surprise —
    RAISE (never a permissive False = fail-open)."""
    svc, _alerter = _service(engine, _Repo(engine))
    svc.manager._project_repository = SimpleNamespace(
        get=lambda _pid: SimpleNamespace(name="default"),
        get_by_name=lambda _n: None,
    )
    with pytest.raises(AttributeError):
        svc._queue_paused()


@pytest.mark.asyncio
async def test_i1_queue_paused_raises_instead_of_failing_open(engine):
    import daemon.constants as constants

    svc, _alerter = _service(engine, _Repo(engine))
    # make the id path active so repo.get is consulted
    svc.manager._project_repository = SimpleNamespace(
        get=lambda _pid: SimpleNamespace(job_queue_paused=True),
        get_by_name=lambda _n: None,
    )
    # repo MISSING ⇒ RAISE (the old code returned False — fail-open)
    svc.manager._project_repository = None
    with pytest.raises(RuntimeError):
        svc._queue_paused()
    # repo READ raising ⇒ RAISE (never "not paused")
    def _boom(_pid):
        raise RuntimeError("db down")
    svc.manager._project_repository = SimpleNamespace(
        get=_boom, get_by_name=lambda _n: None
    )
    with pytest.raises(RuntimeError):
        svc._queue_paused()


@pytest.mark.asyncio
async def test_i1_actuator_fail_closed_on_unreadable_pause(engine):
    jobs = FakeJobQueueService()
    svc, _alerter = _service(engine, _Repo(engine), jobs=jobs)
    ev = svc.evaluator
    verdict = _sustained(ev)

    def _boom(_pid):
        raise RuntimeError("db down")

    svc.manager._project_repository = SimpleNamespace(
        get=_boom, get_by_name=lambda _n: None
    )
    # the SERVICE's own actuator carries queue_paused_probe=svc._queue_paused
    result = await svc.actuator.dispatch_reclaim_lane(verdict)
    assert result.dispatched is False
    assert "PAUSED" in result.refused_reason, result.refused_reason
    assert jobs.calls == []
    assert storage.latest_anchor(engine, svc.fences.population()) is None


# ── I2: the lane-outcome watcher ───────────────────────────────────────


def _arm_lane(svc, lane_ref="lane-1"):
    anchor_id = svc.fences.record_anchor(KIND_DISK_CLEANUP, "")
    svc.fences.update_anchor(anchor_id, lane_ref)
    return anchor_id


def _real_job(
    job_id, *, admission_state, terminal_reason=None, failed_at=None,
    instance_id=None,
):
    """A REAL ``JobItem`` row — the shape the repository actually stores
    (no ``error_message`` field exists on it)."""
    from daemon.repositories.job_queue.models import JobItem

    now = datetime.now(timezone.utc).isoformat()
    return JobItem(
        job_id=job_id,
        agent_id="maintenancer",
        agent_dir="/tmp/agents/maintenancer",
        message="reclaim",
        source="system",
        project_id="p",
        priority=5,
        terminal_reason=terminal_reason,
        admission_state=admission_state,
        instance_id=instance_id,
        created_at=now,
        failed_at=failed_at,
        job_metadata={},
    )


def _seed_task(engine, instance_id, error, *, work_id=None):
    """K1: the REAL error home — ``Task.error`` (written by ``fail_task``).

    L2: the correlation key is ``Task.work_id == job.job_id`` (the
    documented 1:1) — seed it explicitly where the pin depends on it.
    """
    import uuid

    from sqlmodel import Session

    from daemon.repositories.task.models import Task

    Task.__table__.create(engine, checkfirst=True)
    with Session(engine) as session:
        session.add(
            Task(
                instance_id=instance_id,
                error=error,
                work_id=work_id or f"work-{uuid.uuid4().hex[:12]}",
            )
        )
        session.commit()


def _seed_dead_letter(engine, job_id, error_message="", reason="MAX_RETRIES"):
    """K1: BOTH DLQ producers write ``error_message=""`` — the row still
    carries the ``reason`` (the only usable secondary context)."""
    from sqlmodel import Session

    from daemon.repositories.job_queue.models import DeadLetterItem

    # the conftest engine already carries every metadata table
    now = datetime.now(timezone.utc).isoformat()
    with Session(engine) as session:
        session.add(
            DeadLetterItem(
                dlq_id=f"dlq-{job_id}",
                job_id=job_id,
                agent_id="maintenancer",
                agent_dir="/tmp/agents/maintenancer",
                message="reclaim",
                source="system",
                project_id="p",
                queue_id="q",
                priority=5,
                error_message=error_message,
                retry_count=0,
                failed_at=now,
                moved_to_dlq_at=now,
                reason=reason,
            )
        )
        session.commit()


def _lane_fails(svc, job):
    svc.manager._job_queue_service = SimpleNamespace(
        _repository=SimpleNamespace(get=lambda _ref: job)
    )


@pytest.mark.asyncio
async def test_k1_task_error_is_the_primary_source(engine):
    """K1: a REAL failed row (``done`` + ``terminal_reason='failed'``)
    ⇒ anchor VOIDED + CRITICAL alert carrying ``Task.error`` (the REAL
    error home) with the DLQ ``reason`` as secondary context."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-failed-1")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-failed-1",
            admission_state="done",
            terminal_reason="failed",
            failed_at=now,
            instance_id="inst-failed-1",
        ),
    )
    # the producers' REAL shape: DLQ error_message EMPTY, reason present
    _seed_dead_letter(engine, "lane-failed-1")
    _seed_task(
        engine,
        "inst-failed-1",
        "Agent not found: maintenancer",
        work_id="lane-failed-1",
    )

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]
    assert hits, "a FAILED real row emitted no alert"
    assert hits[0]["severity"] == "critical"
    err = str(hits[0]["payload"]["error"])
    assert "Agent not found: maintenancer" in err
    assert "dlq reason: MAX_RETRIES" in err
    assert hits[0]["payload"]["lane_ref"] == "lane-failed-1"
    assert hits[0]["payload"]["terminal_reason"] == "failed"
    # the rule-6 bar was RELEASED — a retry is admissible (post-backoff)
    assert storage.latest_anchor(engine, svc.fences.population()) is None


@pytest.mark.asyncio
async def test_k1_no_durable_text_names_the_source(engine):
    """K1: no Task row and nothing durable ⇒ the alert NAMES the missing
    source — never a bare 'unknown'."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-notext-1")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-notext-1",
            admission_state="done",
            terminal_reason="failed",
            failed_at=now,
        ),
    )

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]
    assert hits
    assert (
        hits[0]["payload"]["error"] == "no dead-letter text; task row absent"
    )


@pytest.mark.asyncio
async def test_i2_failed_at_lane_real_row_voids_anchor(engine):
    """J/B1: ``done`` + ``failed_at`` (no terminal_reason) is a FAILED
    lane; with no dead-letter row the error is honestly EMPTY (never a
    fabricated 'unknown')."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-failedat-1")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job("lane-failedat-1", admission_state="done", failed_at=now),
    )

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]
    assert hits, "a done+failed_at real row emitted no alert"
    assert (
        hits[0]["payload"]["error"] == "no dead-letter text; task row absent"
    )
    assert storage.latest_anchor(engine, svc.fences.population()) is None


@pytest.mark.asyncio
async def test_i2_dead_lane_real_row_voids_anchor(engine):
    """J/B1: a REAL ``dead`` row (no error fields on a JobItem at all)."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-dead-1")
    _lane_fails(svc, _real_job("lane-dead-1", admission_state="dead"))

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]
    assert hits, "a DEAD real row emitted no alert"
    assert hits[0]["severity"] == "critical"
    assert storage.latest_anchor(engine, svc.fences.population()) is None


@pytest.mark.asyncio
async def test_i2_completed_lane_keeps_the_anchor(engine):
    """J/B1: ``done`` + ``terminal_reason='completed'`` is NOT a failure."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-done-1")
    _lane_fails(
        svc,
        _real_job(
            "lane-done-1", admission_state="done", terminal_reason="completed"
        ),
    )

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None
    assert alerter.calls == []


@pytest.mark.asyncio
async def test_i2_no_job_repository_is_unknown_alert(engine):
    """J/B1: no repository to read the lane ⇒ UNKNOWN alert, never a
    silent pass that bars retries for 24 h."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-norepo-1")
    svc.manager._job_queue_service = None

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    assert any(
        "UNKNOWN" in str(c.get("text", "")) for c in alerter.calls
    ), "a missing job repository was silently assumed healthy"
    assert storage.latest_anchor(engine, svc.fences.population()) is not None


@pytest.mark.asyncio
async def test_i2_live_lane_keeps_the_anchor(engine):
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-live-1")
    _lane_fails(svc, _real_job("lane-live-1", admission_state="active"))

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None
    assert alerter.calls == []


@pytest.mark.asyncio
async def test_i2_unreadable_job_is_unknown_never_assumed(engine):
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-unknown-1")

    def _boom(_ref):
        raise RuntimeError("ledger down")

    svc.manager._job_queue_service = SimpleNamespace(
        _repository=SimpleNamespace(get=_boom)
    )
    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    assert any(
        "UNKNOWN" in str(c.get("text", "")) for c in alerter.calls
    ), "an unreadable lane row was silently assumed healthy"
    assert storage.latest_anchor(engine, svc.fences.population()) is not None


# ── K3/K4: the terminal predicate, decided explicitly ──────────────────


@pytest.mark.asyncio
async def test_k3_completed_with_stale_failed_at_keeps_anchor(engine):
    """K3: ``completed`` WINS over a stale ``failed_at`` (rearm flips
    done->active without clearing failed_at) — no false VOID."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-completed-stale")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-completed-stale",
            admission_state="done",
            terminal_reason="completed",
            failed_at=now,  # the stale stamp
        ),
    )

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None
    assert alerter.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason", ["cancelled", "aborted", "orphan_retired", "watchover_terminated"]
)
async def test_k4_non_completed_terminals_are_failure_class(engine, reason):
    """K4 (ruled): ANY discriminated non-completed terminal means the
    reclaim did NOT run — the disk is still full ⇒ void + alert."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, f"lane-{reason}-1")
    _lane_fails(
        svc,
        _real_job(
            f"lane-{reason}-1", admission_state="done", terminal_reason=reason
        ),
    )

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]
    assert hits, f"a done+{reason} lane emitted no alert"
    assert hits[0]["payload"]["terminal_reason"] == reason
    assert storage.latest_anchor(engine, svc.fences.population()) is None


# ── K2: the post-void backoff (restart-durable) ────────────────────────


@pytest.mark.asyncio
async def test_k2_failed_void_sets_backoff_and_refuses_redispatch(engine):
    """K2: a failed tick voids the anchor AND sets the backoff; the next
    dispatch is REFUSED by it (no ~60 s re-dispatch/alert storm); after
    the window exactly ONE dispatch runs."""
    from .conftest import FakeJobQueueService

    jobs = FakeJobQueueService()
    svc, alerter = _service(engine, _Repo(engine), jobs=jobs)
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-storm-1")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-storm-1",
            admission_state="done",
            terminal_reason="failed",
            failed_at=now,
        ),
    )
    svc._check_lane_outcome()  # the failed tick
    assert await _wait_for(lambda: bool(alerter.calls))
    until = storage.backoff_until(engine, svc.fences.population())
    assert until, "a failed lane voided the anchor but set NO backoff"
    assert len([c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]) == 1

    # the real JobQueueService stand-in for the dispatch path
    svc.manager._job_queue_service = jobs
    # the next tick's dispatch attempt is REFUSED by the backoff
    r1 = await svc.actuator.dispatch_reclaim_lane(_sustained(svc.evaluator))
    assert r1.dispatched is False
    assert "backoff" in r1.refused_reason.lower()
    assert jobs.calls == []

    # after the window: exactly ONE dispatch
    storage.set_backoff(
        engine,
        svc.fences.population(),
        (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(),
    )
    r2 = await svc.actuator.dispatch_reclaim_lane(_sustained(svc.evaluator))
    assert r2.dispatched is True
    assert len(jobs.calls) == 1


@pytest.mark.asyncio
async def test_k2_backoff_survives_restart(engine):
    """K2: the backoff is a TABLE row — a FRESH fences instance (a
    restart proxy) on the same DB still refuses the retry."""
    svc, _alerter = _service(engine, _Repo(engine))
    storage.set_backoff(
        engine,
        svc.fences.population(),
        (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    )
    fresh = Fences(engine, _cfg())
    decision = fresh.pre_dispatch(KIND_DISK_CLEANUP)
    assert decision.admissible is False
    assert any("backoff" in r.lower() for r in decision.reasons), decision.reasons


# ── K5: multi-anchor — a HISTORICAL anchor is never re-examined ────────


@pytest.mark.asyncio
async def test_k5_historical_anchor_is_not_voided(engine):
    """K5: after voiding the newest anchor the watcher must not fall
    through to a HISTORICAL (out-of-window) anchor and void it."""
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    old_id = svc.fences.record_anchor(KIND_DISK_CLEANUP, "")
    svc.fences.update_anchor(old_id, "lane-historical")
    backdated = (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=25)
    ).isoformat()
    with Session(engine) as session:
        row = session.get(DiskWatchdogLaneAnchor, old_id)
        row.dispatched_at = backdated
        session.add(row)
        session.commit()

    _arm_lane(svc, "lane-new")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-new",
            admission_state="done",
            terminal_reason="failed",
            failed_at=now,
        ),
    )
    svc._check_lane_outcome()  # voids lane-new
    assert await _wait_for(lambda: bool(alerter.calls))
    svc._check_lane_outcome()  # must NOT touch the historical anchor
    await asyncio.sleep(0.05)

    remaining = storage.latest_anchor(engine, svc.fences.population())
    assert remaining is not None, "the historical anchor was voided"
    assert remaining.id == old_id
    assert [
        c for c in alerter.calls if "lane-historical" in str(c.get("payload", ""))
    ] == []


# ── L1: the lane age guard is TZ-SAFE (naive-to-naive) ─────────────────


def _backdate_anchor(engine, anchor_id, *, hours):
    """Write a PRODUCTION-format (naive-UTC) dispatched_at stamp."""
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    stamp = (
        datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)
    ).isoformat()
    with Session(engine) as session:
        row = session.get(DiskWatchdogLaneAnchor, anchor_id)
        row.dispatched_at = stamp
        session.add(row)
        session.commit()
    return stamp


@pytest.mark.asyncio
async def test_l1_naive_18h_anchor_is_examined_and_voided(engine):
    """L1: a naive 18 h-old stamp is IN-WINDOW and a failed lane on it IS
    voided + alerted (the ``.timestamp()`` bug judged 17–24 h old lanes
    out-of-window on UTC+7 — a silent I2 hole)."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    anchor_id = _arm_lane(svc, "lane-18h")
    _backdate_anchor(engine, anchor_id, hours=18)
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-18h",
            admission_state="done",
            terminal_reason="failed",
            failed_at=now,
        ),
    )

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls)), (
        "an 18 h-old in-window failed lane was never examined"
    )
    assert storage.latest_anchor(engine, svc.fences.population()) is None


@pytest.mark.asyncio
async def test_l1_naive_25h_anchor_stands(engine):
    """L1: a naive 25 h-old stamp is OUT-of-window — the historical
    anchor stands and is never voided."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    anchor_id = _arm_lane(svc, "lane-25h")
    _backdate_anchor(engine, anchor_id, hours=25)
    _lane_fails(
        svc, _real_job("lane-25h", admission_state="done", terminal_reason="failed")
    )

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None
    assert alerter.calls == []


@pytest.mark.asyncio
async def test_l1_unparseable_dispatched_at_never_voids(engine):
    """L1: an unparseable/mixed stamp ⇒ UNKNOWN age ⇒ never void."""
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    anchor_id = _arm_lane(svc, "lane-badts")
    with Session(engine) as session:
        row = session.get(DiskWatchdogLaneAnchor, anchor_id)
        row.dispatched_at = "not-a-timestamp"
        session.add(row)
        session.commit()
    _lane_fails(
        svc, _real_job("lane-badts", admission_state="done", terminal_reason="failed")
    )

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None
    assert alerter.calls == []


# ── L2: work_id task correlation (a reused instance cannot hide it) ────


@pytest.mark.asyncio
async def test_l2_work_id_beats_instance_newest(engine):
    """L2: the task is correlated by ``work_id == job_id`` — a NEWER
    clean task on the SAME (reused) instance must not hide the error."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-reused")
    now = datetime.now(timezone.utc).isoformat()
    _lane_fails(
        svc,
        _real_job(
            "lane-reused",
            admission_state="done",
            terminal_reason="failed",
            failed_at=now,
            instance_id="inst-reused",
        ),
    )
    _seed_task(
        engine, "inst-reused", "boom: the reclaim agent crashed",
        work_id="lane-reused",
    )
    _seed_task(engine, "inst-reused", None)  # NEWER, clean, other work_id

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "TERMINAL" in str(c.get("text", ""))]
    assert hits
    assert "boom: the reclaim agent crashed" in str(hits[0]["payload"]["error"])


# ── L3: pin strength / cheap fidelity ──────────────────────────────────


@pytest.mark.asyncio
async def test_l3_uppercase_completed_keeps_anchor(engine):
    """L3: terminal_reason is CASE-NORMALIZED — ``Completed`` stands."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-upper")
    _lane_fails(
        svc,
        _real_job("lane-upper", admission_state="done", terminal_reason="Completed"),
    )

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None
    assert alerter.calls == []


@pytest.mark.asyncio
async def test_l3_stalled_lane_alerts_beyond_the_bound(engine):
    """L3: a lane stuck queued/active beyond LANE_STALL_S says so once."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    anchor_id = _arm_lane(svc, "lane-wedged")
    _backdate_anchor(engine, anchor_id, hours=7)
    _lane_fails(svc, _real_job("lane-wedged", admission_state="active"))

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "STUCK" in str(c.get("text", ""))]
    assert hits, "a wedged lane emitted no stalled alert"
    # the anchor is NOT voided (the lane may still terminalize)
    assert storage.latest_anchor(engine, svc.fences.population()) is not None


@pytest.mark.asyncio
async def test_l3_young_live_lane_does_not_alert(engine):
    """L3: a healthy young active lane is silent."""
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-young")
    _lane_fails(svc, _real_job("lane-young", admission_state="active"))

    svc._check_lane_outcome()
    await asyncio.sleep(0.05)
    assert alerter.calls == []


# ── I3: behavioural registration + honest fallback + distinct keys ─────


@pytest.mark.asyncio
async def test_i3_spec_is_actually_registered(engine):
    from daemon.api import _register_disk_watchdog_spec

    registered: list = []

    class _Reg:
        async def aregister(self, spec):
            registered.append(spec)

    spec = SimpleNamespace(name="disk_watchdog")
    await _register_disk_watchdog_spec(_Reg(), spec, 5.0)
    assert registered == [spec], "the JobSpec never reached aregister"


def test_i3_no_registry_fallback_is_flagged(monkeypatch):
    import daemon.registry as reg_mod

    def _boom():
        raise RuntimeError("no registry")

    monkeypatch.setattr(reg_mod, "get_registry", _boom)
    ev = Evaluator(_cfg())
    fences = Fences(None, _cfg()) if False else None
    act = Actuator(
        None,
        _cfg(),
        evaluator=ev,
        fences=fences,
        agent_exists=None,
        skill_head_guard_required=False,
    )
    agent_id, fallback_used = act.resolve_agent_with_fallback("kind-not-in-map")
    assert agent_id == "ari"
    assert fallback_used is True, "the fallback was SILENT"


@pytest.mark.asyncio
async def test_i3_fallback_alert_names_the_primary(engine):
    jobs = FakeJobQueueService()
    alerts: list[dict] = []
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())

    async def emitter(*, severity, text, payload, **_extra):
        alerts.append({"severity": severity, "text": text, "payload": payload})

    act = Actuator(
        engine,
        _cfg(),
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=lambda: jobs,
        agent_exists=lambda a: a == "ari",
        skill_head_guard_required=False,
        alert_emitter=emitter,
    )
    result = await act.dispatch_reclaim_lane(_sustained(ev))
    assert result.dispatched is True and result.agent_id == "ari"
    hits = [a for a in alerts if "FELL BACK" in a["text"]]
    assert hits and hits[0]["payload"]["primary"] == "maintenancer"


@pytest.mark.asyncio
async def test_i3_settle_alert_keys_are_distinct(engine):
    alerts: list[dict] = []
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())

    async def emitter(*, severity, text, payload, **_extra):
        alerts.append({"payload": payload})

    act = Actuator(
        engine, _cfg(), evaluator=ev, fences=fences, alert_emitter=emitter,
        skill_head_guard_required=False,
    )
    # C3 review: the key is (action, error_class, population) —
    # anchor-INDEPENDENT (a fresh anchor per failed attempt must not
    # defeat the dedupe); DIFFERENT failure classes still never share a
    # slot (the I3 intent).
    act._emit_settle_alert(
        severity="caution",
        text="x",
        payload={"action": "compensated", "anchor_id": 7},
    )
    act._emit_settle_alert(
        severity="caution",
        text="y",
        payload={
            "action": "compensated",
            "anchor_id": 8,
            "error_class": "ValueError",
        },
    )
    assert await _wait_for(lambda: len(alerts) >= 2)
    assert alerts[0]["payload"]["alert_key"] == [
        "settle",
        "compensated",
        "na",
        fences.population(),
    ]
    assert alerts[1]["payload"]["alert_key"] == [
        "settle",
        "compensated",
        "ValueError",
        fences.population(),
    ]
    assert (
        alerts[0]["payload"]["alert_key"]
        != alerts[1]["payload"]["alert_key"]
    ), "distinct failure classes must never share a dedupe slot"
