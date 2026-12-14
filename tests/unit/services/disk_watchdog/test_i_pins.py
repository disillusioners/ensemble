"""Phase I pins — real queue-pause gate, lane-outcome watcher, honesty.

I1: `_queue_paused()` resolves the DEFAULT project through the repo's REAL
accessors (``get_default`` does NOT exist) and NEVER swallows: a missing
repo / unreadable / missing row RAISES, and the actuator treats a raising
probe as PAUSED (fail-closed). Red-on-mutant: the old ``except → False``
(fail-open) makes the paused/raise legs RED.

I2: a lane that DIES at start is no longer silent — the latest anchor's
JobItem is read in-process each tick; terminal FAILED/DEAD ⇒ anchor
VOIDED + CRITICAL alert with the error; ACTIVE/DONE ⇒ anchor stands;
unreadable ⇒ UNKNOWN ⇒ alert. Red-on-mutant: no void ⇒ RED.

I3: the engine-spec registration is BEHAVIOURALLY pinned (fake registry
sees ``aregister``); the no-registry fallback is never silent; the
fallback alert NAMES the primary; settle alerts carry a distinct key.
"""

from __future__ import annotations

import asyncio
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

    svc.manager._project_repository = SimpleNamespace(
        get=lambda _pid: SimpleNamespace(job_queue_paused=True),
        get_by_name=lambda _n: None,
    )
    assert svc._queue_paused() is True

    svc.manager._project_repository = SimpleNamespace(
        get=lambda _pid: SimpleNamespace(job_queue_paused=False),
        get_by_name=lambda _n: None,
    )
    assert svc._queue_paused() is False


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


@pytest.mark.asyncio
async def test_i2_dead_lane_voids_anchor_and_alerts(engine):
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-dead-1")
    svc.manager._job_queue_service = SimpleNamespace(
        _repository=SimpleNamespace(
            get=lambda _ref: SimpleNamespace(
                admission_state="dead",
                error_message="Agent not found: maintenancer",
            )
        )
    )

    svc._check_lane_outcome()
    assert await _wait_for(lambda: bool(alerter.calls))
    hits = [c for c in alerter.calls if "DIED at start" in str(c.get("text", ""))]
    assert hits, "a DEAD lane emitted no alert"
    assert hits[0]["severity"] == "critical"
    assert "Agent not found" in str(hits[0]["payload"]["error"])
    # the rule-6 bar was RELEASED — a retry is admissible
    assert storage.latest_anchor(engine, svc.fences.population()) is None


@pytest.mark.asyncio
async def test_i2_live_lane_keeps_the_anchor(engine):
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    _arm_lane(svc, "lane-live-1")
    svc.manager._job_queue_service = SimpleNamespace(
        _repository=SimpleNamespace(
            get=lambda _ref: SimpleNamespace(
                admission_state="active", error_message=None
            )
        )
    )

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
