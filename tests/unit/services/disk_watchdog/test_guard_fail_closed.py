"""FIX-2 guard fail-closed pins (URGENT#6 disk).

Hermetic: no DB skill tables, no network. Each named path of
``Actuator._run_skill_head_guard`` is exercised and, for the refusing
paths, the dispatch is asserted REFUSED with the typed
``SKILL_HEAD_UNKNOWN`` reason with NO token burned and NO anchor row
written.
"""

from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from daemon.services.disk_watchdog.actuation import Actuator, DispatchResult
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    KIND_STAGE_TREE,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.skill_head_guard import (
    OK,
    SKILL_HEAD_UNKNOWN,
    SkillHeadVerdict,
)

from .conftest import FakeJobQueueService, make_sample
from .test_run_now import _cfg


def _sustained(ev):
    from .conftest import make_sample

    return ev.evaluate(
        [make_sample(used_ratio=0.99, offset_s=0.0), make_sample(used_ratio=0.99, offset_s=300.0)]
    )


def _engine():
    from sqlmodel import SQLModel, create_engine
    from sqlalchemy.pool import StaticPool
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import MessageQueue  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _actuator(engine, jobs=None, **kw):
    cfg = _cfg()
    ev = Evaluator(cfg)
    fences = Fences(engine, cfg)
    return Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=(lambda: jobs) if jobs is not None else None,
        agent_exists=lambda _a: True,
        **kw,
    ), ev, fences


def _verdict(ev):
    return _sustained(ev)


def _track(engine, fences, ev):
    burns = {"n": 0}
    anchors = {"n": 0}
    orig_consume = getattr(ev, "consume_token", None)

    def spy_consume(*a, **k):
        burns["n"] += 1
        return orig_consume(*a, **k) if orig_consume else True

    ev.consume_token = spy_consume
    orig_record = fences.record_anchor

    def spy_record(*a, **k):
        anchors["n"] += 1
        return orig_record(*a, **k)

    fences.record_anchor = spy_record
    return burns, anchors


@pytest.mark.asyncio
async def test_checker_raised_refuses():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    def boom(kind):
        raise RuntimeError("boom")

    act.skill_head_checker = boom

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_checker_returned_none_refuses():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    act.skill_head_checker = lambda kind: None

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_guard_module_unavailable_refuses():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    with patch.dict(sys.modules, {"daemon.services.disk_watchdog.skill_head_guard": None}):
        res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_no_checker_function_refuses():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    # Remove all candidate checker functions from the guard module.
    import daemon.services.disk_watchdog.skill_head_guard as shg

    saved = {}
    for name in (
        "check_skill_head",
        "guard_skill_head",
        "evaluate_skill_head",
        "evaluate",
        "guard",
        "check",
        "run",
        "run_guard",
        "skill_head_guard",
    ):
        saved[name] = getattr(shg, name, None)
        setattr(shg, name, None)
    try:
        # kind must be in KIND_LANE_SKILL; ensure it is.
        res = await act.dispatch_reclaim_lane(verdict)
    finally:
        for name, val in saved.items():
            setattr(shg, name, val)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_repo_build_failure_refuses_when_required():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(
        engine,
        jobs,
        skill_repo_provider=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_project_scope_failure_refuses_when_required():
    engine = _engine()
    jobs = FakeJobQueueService()
    # Repo build succeeds but project scope unresolvable.
    act, ev, fences = _actuator(
        engine,
        jobs,
        project_repo_provider=lambda: SimpleNamespace(
            get=lambda _pid: None, get_by_name=lambda _n: None
        ),
    )
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_explicit_opt_out_skips():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(
        engine,
        jobs,
        skill_head_guard_required=False,
        skill_repo_provider=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    verdict = _verdict(ev)

    res = await act.dispatch_reclaim_lane(verdict)
    # Guard does not refuse; dispatch may proceed (job service present).
    assert "SKILL_HEAD_UNKNOWN" not in (res.refused_reason or "")


def test_unmapped_kind_is_ok():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    v = act._run_skill_head_guard("worktree-reclaim")
    assert getattr(v, "verdict", None) == OK


def test_none_guard_refuses_at_dispatch():
    # Pin: a None guard verdict refuses at the dispatch layer.
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    orig = act._run_skill_head_guard
    act._run_skill_head_guard = lambda kind: None

    async def run():
        return await act.dispatch_reclaim_lane(verdict)

    res = asyncio.run(run())
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_verdict_object_without_verdict_attr_refuses_at_dispatch():
    # Pin: a verdict OBJECT that lacks a `.verdict` attribute is never an
    # OK — it must REFUSE (typed SKILL_HEAD_UNKNOWN), never proceed.
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    act._run_skill_head_guard = lambda kind: SimpleNamespace(
        skill_name="lane-disk-sweep"
    )

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert res.detail["skill_head_guard"]["verdict"] == "SKILL_HEAD_UNKNOWN"
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_verdict_object_with_none_verdict_refuses_at_dispatch():
    # Pin: a verdict object whose `.verdict` is explicitly None is never an
    # OK — it must REFUSE (typed SKILL_HEAD_UNKNOWN), never proceed.
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    act._run_skill_head_guard = lambda kind: SimpleNamespace(
        verdict=None, skill_name="lane-disk-sweep"
    )

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert res.detail["skill_head_guard"]["verdict"] == "SKILL_HEAD_UNKNOWN"
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_checker_returning_a_bare_object_refuses_at_dispatch():
    # Pin: the REAL `_run_skill_head_guard` path — a checker that returns a
    # bare object (no `.verdict` attribute) must surface as the NAMED
    # refusal, never as a silent proceed.
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    act.skill_head_checker = lambda kind: object()

    res = await act.dispatch_reclaim_lane(verdict)
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert res.detail["skill_head_guard"]["verdict"] == "SKILL_HEAD_UNKNOWN"
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_dispatch_path_zero_census():
    # Spy: the dispatch path performs ZERO census calls.
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)
    # cached census with a member
    from daemon.services.disk_watchdog.stage_tree_census import StageTreeCensus

    act._last_stage_tree_census = StageTreeCensus(count=1, members=(), error=None)

    import daemon.services.disk_watchdog.stage_tree_census as cmod

    calls = {"n": 0}

    def spy(*a, **k):
        calls["n"] += 1
        return cmod.census_stage_trees_safe(*a, **k) if False else None

    with patch.object(cmod, "census_stage_trees_safe", spy), patch.object(
        cmod, "census_stage_trees", spy
    ):
        verdict = _verdict(ev)
        # Use stage-tree kind to trigger commission build.
        # mint a work-due verdict? Use disk-cleanup verdict but kind override not allowed;
        # build_commission directly instead.
        msg = act.build_commission(verdict, KIND_STAGE_TREE, reason="aged")
        assert calls["n"] == 0
        assert msg is not None


# ── production-path + opt-out + env-brake pins ────────────────────────────


@pytest.mark.asyncio
async def test_production_path_repo_build_failure_refuses():
    # Constructs the Actuator the way DiskWatchdogService does: no providers,
    # default flag. A repo-build failure MUST refuse (fail-closed).
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(engine, jobs)  # default required=True, no providers
    verdict = _verdict(ev)
    burns, anchors = _track(engine, fences, ev)

    import daemon.repositories.skill.repository as repo_mod

    orig = getattr(repo_mod, "SkillRepository", None)

    def boom(*a, **k):
        raise RuntimeError("boom")

    repo_mod.SkillRepository = boom
    try:
        res = await act.dispatch_reclaim_lane(verdict)
    finally:
        repo_mod.SkillRepository = orig
    assert res.dispatched is False
    assert "SKILL_HEAD_UNKNOWN" in res.refused_reason
    assert burns["n"] == 0
    assert anchors["n"] == 0


@pytest.mark.asyncio
async def test_opt_out_skips_repo_build_failure():
    engine = _engine()
    jobs = FakeJobQueueService()
    act, ev, fences = _actuator(
        engine, jobs, skill_head_guard_required=False
    )
    verdict = _verdict(ev)

    import daemon.repositories.skill.repository as repo_mod

    orig = getattr(repo_mod, "SkillRepository", None)
    repo_mod.SkillRepository = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        v = act._run_skill_head_guard(KIND_DISK_CLEANUP)
    finally:
        repo_mod.SkillRepository = orig
    assert getattr(v, "verdict", None) == OK


def test_env_brake_zero_skips(monkeypatch):
    monkeypatch.setenv("ENSEMBLE_SKILL_HEAD_GUARD_REQUIRED", "0")
    engine = _engine()
    act, ev, fences = _actuator(engine, None)
    # required should be False
    assert act._skill_head_guard_required is False


def test_env_brake_invalid_fail_closed(monkeypatch):
    monkeypatch.setenv("ENSEMBLE_SKILL_HEAD_GUARD_REQUIRED", "maybe")
    engine = _engine()
    act, ev, fences = _actuator(engine, None)
    assert act._skill_head_guard_required is True
