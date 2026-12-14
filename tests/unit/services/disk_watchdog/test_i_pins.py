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
from datetime import datetime, timezone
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


def _real_job(job_id, *, admission_state, terminal_reason=None, failed_at=None):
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
        status=terminal_reason or admission_state,
        terminal_reason=terminal_reason,
        admission_state=admission_state,
        instance_id=None,
        created_at=now,
        failed_at=failed_at,
        job_metadata={},
    )


def _seed_dead_letter(engine, job_id, error_message):
    """The REAL error home: ``DeadLetterItem.error_message`` by job_id."""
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
                reason="MAX_RETRIES",
            )
        )
        session.commit()


def _lane_fails(svc, job):
    svc.manager._job_queue_service = SimpleNamespace(
        _repository=SimpleNamespace(get=lambda _ref: job)
    )


@pytest.mark.asyncio
async def test_i2_failed_lane_real_row_voids_anchor_with_real_error(engine):
    """J/B1: a REAL failed row (``done`` + ``terminal_reason='failed'``)
    ⇒ anchor VOIDED + CRITICAL alert carrying the REAL error text from
    the dead-letter row."""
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
        ),
    )
    _seed_dead_letter(engine, "lane-failed-1", "Agent not found: maintenancer")

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "DIED at start" in str(c.get("text", ""))]
    assert hits, "a FAILED real row emitted no alert"
    assert hits[0]["severity"] == "critical"
    assert hits[0]["payload"]["error"] == "Agent not found: maintenancer"
    assert hits[0]["payload"]["lane_ref"] == "lane-failed-1"
    # the rule-6 bar was RELEASED — a retry is admissible
    assert storage.latest_anchor(engine, svc.fences.population()) is None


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
    hits = [c for c in alerter.calls if "DIED at start" in str(c.get("text", ""))]
    assert hits, "a done+failed_at real row emitted no alert"
    assert hits[0]["payload"]["error"] == ""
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
    hits = [c for c in alerter.calls if "DIED at start" in str(c.get("text", ""))]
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
        engine, _cfg(), evaluator=ev, fences=fences, alert_emitter=emitter
    )
    act._emit_settle_alert(
        severity="caution",
        text="x",
        payload={"action": "compensated", "anchor_id": 7},
    )
    assert await _wait_for(lambda: bool(alerts))
    assert alerts[0]["payload"]["alert_key"] == ["settle", "compensated", "7"]
