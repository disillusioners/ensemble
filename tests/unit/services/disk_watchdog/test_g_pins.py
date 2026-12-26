"""Phase G pins — engine-spec concat, dispatch fallback, pause/dry-run.

G1: the boot-spec concat is type-correct (``_all_specs`` is a TUPLE; the
pre-fix ``tuple + list`` raised TypeError inside the fail-soft except, so
``aregister(disk_watchdog_spec)`` never ran and the engine JobSpec was
silently absent).

G3: the dispatch target is REGISTRY-VERIFIED; a missing primary FALLS
BACK to ``ari`` with an ALERT (never silent); both missing ⇒ a loud
refusal with NOTHING burned and NO anchor (rule 6 untouched).

G4: a PAUSED job queue ⇒ no dispatch (before any burn/reservation); the
operator dry-run env suppresses the enqueue while keeping alerts; the
arming default is ON unless explicitly disabled.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.actuation import (
    DRY_RUN_ENV,
    Actuator,
)
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService
from .test_c1_async_dispatch import _cfg, _sustained


def _mk(engine, jobs, *, agent_exists, alerts=None, paused_probe=None):
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())

    async def emitter(*, severity, text, payload, **_extra):
        if alerts is not None:
            alerts.append({"severity": severity, "text": text, "payload": payload})

    act = Actuator(
        engine,
        _cfg(),
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=lambda: jobs,
        agent_exists=agent_exists,
        alert_emitter=emitter,
        queue_paused_probe=paused_probe,
        skill_head_guard_required=False,
    )
    return ev, fences, act


# ── G1: the boot-concat seam ───────────────────────────────────────────


def test_g1_engine_specs_concat_is_type_correct_for_tuple_input():
    from daemon.api import _engine_specs_with_disk_watchdog

    spec = object()
    out = _engine_specs_with_disk_watchdog(("a", "b"), spec)  # tuple input
    assert isinstance(out, list)
    assert out == ["a", "b", spec]
    assert out[-1] is spec

    # RED-ON-MUTANT companion: the bad expression must NOT be back.
    api_src = Path("daemon/api.py").read_text()
    assert "_engine_specs_with_disk_watchdog(" in api_src
    assert "_all_specs + [_disk_watchdog_spec]" not in api_src


# ── G3: verified target + fallback + alert; both-missing refusal ───────


@pytest.mark.asyncio
async def test_g3_missing_primary_falls_back_to_ari_with_alert(engine):
    jobs = FakeJobQueueService()
    alerts: list[dict] = []
    ev, fences, act = _mk(
        engine, jobs, agent_exists=lambda a: a == "ari", alerts=alerts
    )
    verdict = _sustained(ev)

    result = await act.dispatch_reclaim_lane(verdict)
    assert result.dispatched is True
    assert result.agent_id == "ari", "the fallback was not used"
    assert len(jobs.calls) == 1
    hits = [a for a in alerts if "FELL BACK" in a["text"]]
    assert hits, "the fallback substitution was SILENT"
    assert hits[0]["payload"]["fallback_agent"] == "ari"
    anchor = storage.latest_anchor(engine, fences.population())
    assert anchor is not None and anchor.lane_ref == result.lane_ref


@pytest.mark.asyncio
async def test_g3_both_missing_refuses_loudly_without_burning(engine):
    jobs = FakeJobQueueService()
    alerts: list[dict] = []
    ev, fences, act = _mk(
        engine, jobs, agent_exists=lambda _a: False, alerts=alerts
    )
    verdict = _sustained(ev)

    result = await act.dispatch_reclaim_lane(verdict)
    assert result.dispatched is False
    assert "no target agent resolvable" in result.refused_reason
    assert jobs.calls == [], "a lane was enqueued with no resolvable target"
    # NOTHING burned, NO anchor — rule 6 is not consumed by a non-dispatch.
    assert storage.latest_anchor(engine, fences.population()) is None
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )


# ── G4: paused queue / dry-run / arming default ────────────────────────


@pytest.mark.asyncio
async def test_g4_paused_queue_skips_the_dispatch(engine):
    jobs = FakeJobQueueService()
    ev, fences, act = _mk(
        engine, jobs, agent_exists=lambda _a: True, paused_probe=lambda: True
    )
    verdict = _sustained(ev)

    result = await act.dispatch_reclaim_lane(verdict)
    assert result.dispatched is False
    assert "PAUSED" in result.refused_reason
    assert jobs.calls == []
    assert storage.latest_anchor(engine, fences.population()) is None
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )


@pytest.mark.asyncio
async def test_g4_dry_run_suppresses_the_enqueue(engine, monkeypatch):
    monkeypatch.setenv(DRY_RUN_ENV, "1")
    jobs = FakeJobQueueService()
    ev, fences, act = _mk(engine, jobs, agent_exists=lambda _a: True)
    verdict = _sustained(ev)

    result = await act.dispatch_reclaim_lane(verdict)
    assert result.dispatched is False
    assert "DRY-RUN" in result.refused_reason
    assert jobs.calls == []


def test_g4_arming_default_is_on_unless_explicitly_disabled(monkeypatch):
    from daemon.services.disk_watchdog.service import (
        ARM_ENV,
        arm_enabled,
    )

    monkeypatch.delenv(ARM_ENV, raising=False)
    assert arm_enabled() is True  # the default posture
    monkeypatch.setenv(ARM_ENV, "0")
    assert arm_enabled() is False  # only an explicit disable
