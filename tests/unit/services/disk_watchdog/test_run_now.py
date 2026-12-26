"""run_now acceptance: the manual path goes through the SAME fences.

A manual run is a REQUEST into the same fence the scheduled fire takes
(rule 6 binds it; the CLI detector is suppress-only).

HERMETICITY (FIX PASS #2, item 2)
----------------------------------
``run_now`` performs ONE fresh tick (``sampler.tick()`` →
``statvfs_sample(mount)``). That tick MUST NOT read the live host disk
inside a unit test — the verdict must be driven by FIXED samples, never
by ``/`` usage. Two stubs are exercised here:

* ``STUB_BREACH`` (0.99) — a SUSTAINED breach: the three fence tests
  (rule-6 refusal, UNKNOWN census refusal, clear-fences dispatch) need
  a sustained verdict to reach the fence logic.
* ``STUB_QUIET``  (0.50) — a NO-BREACH sample: the
  ``test_run_now_no_breach_dispatches_nothing`` leg needs a quiet tick.

The spy guard (``no_real_disk``, autouse) patches ``os.statvfs`` at the
seam the production code honors and FAILS (``AssertionError``) if the
real disk is ever consulted — that is the mutation proof: removing the
stub re-introduces the real read and the guard goes RED.
"""

from __future__ import annotations

import os

import pytest

from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import DiskWatchdogService
from daemon.services.disk_watchdog.sampler import (
    DiskSampler,
    Sample,
    storage,
    statvfs_sample as _real_statvfs_sample,  # kept for the mutation proof only
)
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeManager, FakeJobQueueService, make_sample


# ── the two stubs the file exercises (NEVER the live host disk) ────────
STUB_BREACH = 0.99  # sustained breach (>= cap_ratio 0.91)
STUB_QUIET = 0.50  # no breach


def _stub_statvfs(used_ratio):
    """The narrowest seam the production code honors: ``sampler.tick``
    calls ``statvfs_sample(mount)`` (a module global resolved at call
    time), so replacing it makes the tick produce a DETERMINISTIC sample
    without ever touching ``os.statvfs``."""

    def _stub(mount, *, clock=None):
        size = 100_000_000_000  # 100 GB (matches make_sample)
        used = int(size * used_ratio)
        return Sample(
            mount=mount,
            ts=storage.now_iso(),
            size_bytes=size,
            used_bytes=used,
            avail_bytes=size - used,
            used_ratio=used_ratio,
        )

    return _stub


@pytest.fixture(autouse=True)
def no_real_disk(monkeypatch):
    """Spy guard — the real host disk must NEVER be consulted.

    The production path goes through ``statvfs_sample`` (stubbed per
    test). If any code path bypasses the stub and calls ``os.statvfs``
    directly, this spy raises and the test goes RED — the mutation
    proof that the hermeticity holds.
    """
    calls = {"n": 0}

    def _spy(*_a, **_k):
        calls["n"] += 1
        raise AssertionError("REAL DISK CONSULTED — hermeticity violated")

    monkeypatch.setattr("daemon.services.disk_watchdog.sampler.os.statvfs", _spy)
    monkeypatch.setattr("os.statvfs", _spy, raising=False)
    yield calls
    assert calls["n"] == 0, "the real host disk was consulted during the test"


def _cfg(**overrides):
    from .conftest import watchdog_config

    return watchdog_config(**overrides)


def _service(
    engine,
    *,
    cfg=None,
    job_service=None,
    live_rows=None,
    sampler=None,
    manager=None,
) -> DiskWatchdogService:
    cfg = cfg or _cfg()
    ev = Evaluator(cfg)
    fnc = Fences(engine, cfg)
    probe_fences = _FencesWithProbe(fnc, live_rows)
    act = __import__(
        "daemon.services.disk_watchdog.actuation", fromlist=["Actuator"]
    ).Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=probe_fences,
        job_queue_service_provider=(
            (lambda: job_service) if job_service is not None else None
        ),
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )
    return DiskWatchdogService(
        manager=manager or FakeManager(job_service=job_service),
        engine=engine,
        config=cfg,
        sampler=sampler or DiskSampler(engine=engine, mount=cfg.mount, interval_s=60.0),
        evaluator=ev,
        fences=probe_fences,
        actuator=act,
        alerter=_QuietAlerter(engine),
        ensure_backstop=False,
        skill_head_guard_required=False,
    )


class _LiveRow:
    """One live dispatch carrier (the census seam's row)."""

    def __init__(self, message: str, instance_id: str = "inst-live"):
        self.message = message
        self.instance_id = instance_id


class _FakeInstanceRow:
    """An instance row carrying a dispatch intent."""

    def __init__(self, metadata: dict):
        self.instance_metadata = metadata


class _FakeInstanceRepository:
    """The manager's instance repository (the scheduler-spawn seam)."""

    def __init__(self, row=None, *, raises: bool = False):
        self._row = row
        self._raises = raises

    def get(self, instance_id: str):
        if self._raises:
            raise RuntimeError("instance row unreadable")
        return self._row


class _SchedulerManager(FakeManager):
    """A manager whose requester instance carries a dispatch intent."""

    def __init__(self, job_service=None, *, metadata=None, raises=False):
        super().__init__(job_service=job_service)
        self._instance_repository = _FakeInstanceRepository(
            _FakeInstanceRow(metadata or {}), raises=raises
        )


class _FencesWithProbe:
    """Fences whose census reads the injected live rows (or is UNKNOWN).

    Only the CENSUS leg is overridden; the rule-6 window leg (and the
    mode gating) delegates to the wrapped real fences (the anchor table
    is real in tests).
    """

    def __init__(self, fences, live_rows):
        self._fences = fences
        self._live_rows = live_rows

    def __getattr__(self, name):
        return getattr(self._fences, name)

    def census_live_by_kind(self, *, live_probe=None):
        if self._live_rows == "UNREADABLE":
            # Simulate a census that cannot be read — UNKNOWN, never none.
            return {}, "census read failed: simulated silence"
        counts = {}
        from daemon.services.disk_watchdog.fences import extract_kind_token

        for row in self._live_rows or []:
            kind = extract_kind_token(getattr(row, "message", ""))
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
        return counts, None

    def check_census(self, kind, *, live_probe=None):
        counts, error = self.census_live_by_kind(live_probe=live_probe)
        if error is not None:
            return False, {"census": "unknown", "error": error}
        same_kind = counts.get(kind, 0)
        view = {"census": counts, "same_kind_live": same_kind}
        return (same_kind == 0), view

    def pre_dispatch(self, kind, *, mode="auto", live_probe=None):
        """The MODE-aware fence read (the real fences + the injected census).

        The REAL ``pre_dispatch`` owns the composition (post-void backoff
        → anti-runaway spacing → rule 6 → rule 3) AND the mode gating
        (manual bypasses rule 6 + spacing + backoff; auto-critical
        bypasses rule 6; the census binds in every mode) — only the
        census leg is swapped for the injected rows.
        """
        from daemon.services.disk_watchdog import storage

        if self._live_rows == "UNREADABLE":

            def _boom():
                raise RuntimeError("simulated census read failure")

            probe = _boom
        else:
            carriers = [
                storage.CensusCarrier(
                    carrier_id=f"job:live-{index}",
                    source_table="job_queue_items",
                    instance_id=(
                        getattr(row, "instance_id", "") or "inst-live"
                    ),
                    message=getattr(row, "message", "") or "",
                )
                for index, row in enumerate(self._live_rows or [])
            ]

            def _probe():
                return carriers

            probe = _probe
        return self._fences.pre_dispatch(kind, mode=mode, live_probe=probe)


class _QuietAlerter:
    """An alerter stand-in that records emissions without side effects."""

    def __init__(self, engine):
        self.emissions: list[dict] = []
        self.engine = engine

    async def emit(self, **kwargs):
        self.emissions.append(kwargs)
        return {"ok": True}


def _make_service_with_samples(engine, samples):
    """A service whose ring is preloaded with the given samples."""
    from daemon.services.disk_watchdog import storage
    from daemon.models.disk_watchdog import DiskWatchdogSample

    for s in samples:
        storage.insert_sample(
            engine,
            DiskWatchdogSample(
                mount=s.mount,
                ts=s.ts,
                size_bytes=s.size_bytes,
                used_bytes=s.used_bytes,
                avail_bytes=s.avail_bytes,
                used_ratio=s.used_ratio,
            ),
        )
    return engine


def _stub_stage_tree_census(svc, *, count=0, error=None):
    """Pin the stage-tree census (M3b) — the timer path's work-due fact.

    The census reads the REAL repository (a ``git worktree list`` walk),
    so a unit test must NEVER depend on the host's worktree state. The
    seam is pinned here: ``count`` aged stage trees (0 = no work due,
    >= 1 = work due). The pinned result is ALSO installed as the
    service's last census, so the status view reads it instead of
    shelling out to git.
    """
    from daemon.services.disk_watchdog.stage_tree_census import StageTreeCensus

    res = StageTreeCensus(
        count=int(count),
        members=(),
        error=error,
        enabled=True,
    )
    svc._stage_tree_census = lambda: res  # type: ignore[assignment]
    svc._last_stage_tree_census = res
    return res


@pytest.mark.asyncio
async def test_run_now_manual_bypasses_rule6_and_dispatches(
    engine, monkeypatch
):
    """A MANUAL run inside the 24 h window DISPATCHES (leader ruling 2).

    The manual trigger bypasses rule 6 (and the spacing/backoff gates);
    the one-lane census still binds. The receipt says which mode ran.
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    # Seed a sustained breach so the run reaches the fences.
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    svc.sampler.preload(
        __import__(
            "daemon.services.disk_watchdog.storage", fromlist=["load_recent_samples"]
        ).load_recent_samples(engine, "/")
    )
    result = await svc.run_now(
        reason="manual check", requester_instance_id="i-1", requester_agent_id="ari"
    )
    assert result["verdict"]["sustained"] is True
    assert result["trigger"] == "manual"
    assert result["effective_mode"] == "manual"
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls, "the manual request dispatched through the queue"


@pytest.mark.asyncio
async def test_run_now_unknown_census_refused(engine, monkeypatch):
    """A census that cannot be read (UNKNOWN) REFUSES a manual run —
    never 'none'."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows="UNREADABLE")
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    from daemon.services.disk_watchdog import storage

    svc.sampler.preload(storage.load_recent_samples(engine, "/"))
    result = await svc.run_now(reason="manual check", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "UNKNOWN" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_no_breach_dispatches_by_operator_override(
    engine, monkeypatch
):
    """A manual run at a NON-breaching level dispatches by OVERRIDE.

    The Emperor's matrix: a manual request dispatches at ANY level.
    The authorisation is the EVALUATOR's operator-override mint (never
    a caller-built verdict) and the receipt says so.
    """
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    result = await svc.run_now(reason="routine", requester_agent_id="ari")
    assert result["dispatched"] is True, result.get("refused")
    assert result["effective_mode"] == "manual"
    assert result["authorised_by"] == "operator-override"
    assert result["verdict"]["level"] == "below-cap"
    assert jobs.calls, "the override dispatched through the queue"


@pytest.mark.asyncio
async def test_run_now_manual_refused_by_a_live_same_kind_lane(
    engine, monkeypatch
):
    """The one-lane census binds even for a manual request."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(
        engine,
        job_service=jobs,
        live_rows=[_LiveRow("lane\nkind=disk-cleanup")],
    )
    result = await svc.run_now(reason="routine", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "rule 3" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_timer_obeys_rule6_inside_the_window(
    engine, monkeypatch
):
    """The TIMER path obeys EVERY gate — rule 6 bars it (leader ruling 2)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    svc.sampler.preload(
        __import__(
            "daemon.services.disk_watchdog.storage", fromlist=["load_recent_samples"]
        ).load_recent_samples(engine, "/")
    )
    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )
    assert result["trigger"] == "timer"
    assert result["effective_mode"] == "timer"
    assert result["dispatched"] is False
    assert "rule 6" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_unknown_trigger_is_refused_fail_closed(
    engine, monkeypatch
):
    """An unknown trigger NEVER reaches a tick — refused (fail-closed)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    result = await svc.run_now(
        reason="bogus", requester_agent_id="ari", trigger="sneaky"
    )
    assert result["armed"] is True
    assert result["dispatched"] is False
    assert result["trigger"] == "sneaky"
    assert result["effective_mode"] == ""
    assert "unknown trigger" in result["result"]
    assert "fail-closed" in result["result"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_scheduler_spawned_requester_is_forced_to_timer(
    engine, monkeypatch
):
    """A scheduler-spawned requester declaring 'manual' is forced to timer.

    Leader ruling 5: the hourly row must never mint a manual bypass.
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
    # M3b: the census is PINNED (the real one walks the host's git
    # worktrees — a unit test must never depend on that).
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
    # M3b: the TIMER path NEVER mints the manual bypass — a declared
    # "manual" from a scheduler-spawned requester is not an operator.
    assert result["authorised_by"] != "operator-override"
    assert result["dispatched"] is False
    assert "no work due" in result["result"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_clear_fences_dispatches(engine, monkeypatch):
    """A manual run over a sustained breach with open fences dispatches
    through the daemon's queue (the authorised path)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    from daemon.services.disk_watchdog import storage

    svc.sampler.preload(storage.load_recent_samples(engine, "/"))
    result = await svc.run_now(
        reason="operator asked", requester_instance_id="i-1", requester_agent_id="ari"
    )
    assert result["dispatched"] is True
    assert result["lane_ref"] == "job-0001"
    assert jobs.calls[0]["agent_id"] == "maintenancer"
    assert jobs.calls[0]["message"].rstrip().endswith("kind=disk-cleanup")


# ── the TOOL layer (W10: the trigger reaches the service) ──────────────────


@pytest.mark.asyncio
async def test_the_tool_forwards_the_timer_trigger(monkeypatch):
    """W10: ``disk_watchdog_run_now(trigger="timer")`` reaches the service.

    The tool is a thin closure: it injects the caller identity and the
    DECLARED trigger, and it never touches the disk itself.
    """
    from daemon.tools.disk_watchdog import create_disk_watchdog_tools

    class _Recorder:
        def __init__(self):
            self.calls: list[dict] = []

        async def run_now(self, **kwargs):
            self.calls.append(kwargs)
            return {
                "armed": True,
                "dispatched": False,
                "trigger": kwargs.get("trigger", "manual"),
                "effective_mode": kwargs.get("trigger", "manual"),
            }

    recorder = _Recorder()
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.get_disk_watchdog", lambda: recorder
    )
    tools = {t.name: t for t in create_disk_watchdog_tools(agent_id="ari")}
    out = await tools["disk_watchdog_run_now"].coroutine(
        reason="hourly backstop", trigger="timer"
    )
    assert recorder.calls, "the tool did not reach the service"
    assert recorder.calls[0]["trigger"] == "timer"
    assert recorder.calls[0]["requester_agent_id"] == "ari"
    assert out["trigger"] == "timer"


def test_the_tool_schema_closes_the_trigger_vocabulary():
    """The tool's schema admits ONLY ``manual`` and ``timer``."""
    import typing

    from daemon.tools.disk_watchdog import DiskWatchdogRunNowInput

    field = DiskWatchdogRunNowInput.model_fields["trigger"]
    assert typing.get_origin(field.annotation) is typing.Literal
    assert set(typing.get_args(field.annotation)) == {"manual", "timer"}
    assert field.default == "manual"
