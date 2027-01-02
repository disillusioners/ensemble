"""The TRIGGER MATRIX at the fence layer (disk-cleanup-v2 design §0/§2/§14).

The matrix, implemented exactly as the Emperor stated it:

| Trigger | mode | rule 6 | backoff/spacing | rule 3 |
|---|---|---|---|---|
| Manual run-now | ``manual`` | BYPASS | BYPASS | APPLIES |
| Hourly timer | ``timer`` | APPLIES | APPLIES | APPLIES |
| Metric event >= 95% | ``auto-critical`` | BYPASS | APPLIES | APPLIES |
| Cap-level tick | ``auto`` | APPLIES | APPLIES | APPLIES |

Cases M1–M6 (manual), T1–T6 (timer), C1–C3 (auto-critical), A1–A3
(auto). C4 (a single sample at >= critical does NOT fire) is an
evaluator-level case living in ``test_evaluator.py``
(``test_critical_single_sample_does_not_fire``).

Ground truth per test: a real in-memory SQLite engine (the package
conftest), anchors written via ``storage.insert_anchor``, live carriers
via the ``live_probe`` census seam, and the spacing deadline via
``lane_state.record_outcome``.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session

from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor
from daemon.services.disk_watchdog import lane_state, storage
from daemon.services.disk_watchdog.fences import Fences

from .conftest import (
    FakeJobQueueService,
    FakeManager,
    make_sample,
    watchdog_config,
)

KIND = "disk-cleanup"


def _cfg():
    return watchdog_config()


def _fences(engine):
    return Fences(engine, _cfg())


def _insert_anchor(engine, *, kind=KIND, lane_ref="job-anchor-1", hours_ago=0):
    from datetime import datetime, timedelta, timezone

    stamp = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(hours=hours_ago)
    ).isoformat()
    storage.insert_anchor(
        engine,
        DiskWatchdogLaneAnchor(
            kind=kind,
            population="host:/",
            dispatched_at=stamp,
            lane_ref=lane_ref,
        ),
    )


def _live_probe(*, kind=KIND, message=None):
    """The census seam: one live carrier of ``kind``."""

    def _probe():
        return [
            storage.CensusCarrier(
                carrier_id=f"job:live-{kind}",
                source_table="job_queue_items",
                instance_id="inst-live",
                message=message if message is not None else f"lane\nkind={kind}",
            )
        ]

    return _probe


def _no_live_probe():
    return []


def _set_spacing(engine, fences, *, minutes_ahead=60, lane_ref="lane-prev"):
    """Record a no-op lane → a future anti-runaway deadline."""
    lane_state.record_outcome(
        engine,
        fences.population(),
        lane_ref,
        "no-op",
        0,
        noop_threshold_bytes=1024,
        base_s=minutes_ahead * 60,
        cap_s=6 * 3600,
        min_spacing_s=900,
    )


def _set_backoff(engine, fences, *, minutes=10):
    from datetime import datetime, timedelta, timezone

    until = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(minutes=minutes)
    ).isoformat()
    storage.set_backoff(engine, fences.population(), until)


# ── M1–M6: the manual trigger (mode="manual") ─────────────────────────────


def test_m1_manual_fresh_anchor_and_spacing_do_not_bar(engine):
    """M1: manual dispatches at any level; a fresh anchor AND an active
    spacing deadline do NOT bar it."""
    fences = _fences(engine)
    _insert_anchor(engine)
    _set_spacing(engine, fences)
    decision = fences.pre_dispatch(KIND, mode="manual", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons
    assert decision.mode == "manual"


def test_m2_manual_live_same_kind_lane_refused(engine):
    """M2: the one-lane census binds even for manual."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text
    assert "in-flight" in decision.reason_text


def test_m3_manual_ignores_post_void_backoff(engine):
    """M3: manual bypasses the post-void backoff too (leader ruling 2)."""
    fences = _fences(engine)
    _set_backoff(engine, fences)
    auto = fences.pre_dispatch(KIND, mode="auto", live_probe=_no_live_probe)
    assert auto.admissible is False
    assert "backoff" in auto.reason_text
    manual = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_no_live_probe
    )
    assert manual.admissible is True, manual.reasons


def test_m4_manual_live_lane_with_other_kind_is_not_suppressed(engine):
    """M4: a live DIFFERENT-kind lane never suppresses (the census is
    kind-filtered) — manual dispatches."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_live_probe(kind="worktree-reclaim")
    )
    assert decision.admissible is True, decision.reasons


def test_m5_manual_no_anchor_no_spacing_admissible(engine):
    """M5: the plain manual request over an empty fence state."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="manual", live_probe=_no_live_probe)
    assert decision.admissible is True
    assert decision.anchor_source == ""


def test_m6_manual_live_lane_refused_even_with_fresh_anchor(engine):
    """M6: in-flight always wins in manual mode (one lane in flight)."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(
        KIND, mode="manual", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text
    # rule 6 (the anchor) is NOT among the reasons for manual
    assert "rule 6" not in decision.reason_text


# ── T1–T6: the timer trigger (mode="timer") ────────────────────────────────


def test_t1_timer_clean_state_admissible(engine):
    """T1: timer, below cap, no lane, no anchor → dispatch."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons
    assert decision.mode == "timer"


def test_t2_timer_fresh_anchor_refused(engine):
    """T2: the 24 h rule applies unchanged to the timer."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "rule 6" in decision.reason_text


def test_t3_timer_live_lane_refused(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="timer", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text


def test_t4_timer_spacing_deadline_refused(engine):
    """T4: the anti-runaway spacing deadline bars the timer too."""
    fences = _fences(engine)
    _set_spacing(engine, fences)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "anti-runaway spacing" in decision.reason_text


def test_t5_timer_post_void_backoff_refused(engine):
    """T5: the post-void backoff bars the timer too."""
    fences = _fences(engine)
    _set_backoff(engine, fences)
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "backoff" in decision.reason_text


def test_t6_timer_expired_deadlines_admissible(engine):
    """T6: an EXPIRED spacing deadline and an EXPIRED backoff do not bar."""
    from datetime import datetime, timedelta, timezone

    fences = _fences(engine)
    past = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(minutes=5)
    ).isoformat()
    storage.set_backoff(engine, fences.population(), past)
    lane_state.record_outcome(
        engine,
        fences.population(),
        "lane-old",
        "no-op",
        0,
        noop_threshold_bytes=1024,
        base_s=60,
        cap_s=60,
        min_spacing_s=60,
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(minutes=30),
    )
    decision = fences.pre_dispatch(KIND, mode="timer", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons


# ── C1–C3: the metric event (mode="auto-critical") ────────────────────────


def test_c1_auto_critical_fresh_anchor_admissible(engine):
    """C1: the metric path bypasses rule 6 (a fresh anchor does not bar)."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(
        KIND, mode="auto-critical", live_probe=_no_live_probe
    )
    assert decision.admissible is True, decision.reasons
    # The view is still honest about the anchor it saw.
    assert decision.anchor_source == "anchor-row"


def test_c2_auto_critical_no_anchor_admissible(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="auto-critical", live_probe=_no_live_probe
    )
    assert decision.admissible is True, decision.reasons


def test_c3_auto_critical_live_lane_refused(engine):
    """C3: the census still binds on the metric path."""
    fences = _fences(engine)
    decision = fences.pre_dispatch(
        KIND, mode="auto-critical", live_probe=_live_probe()
    )
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text


# ── A1–A3: the cap-level evaluator trigger (mode="auto") ──────────────────


def test_a1_auto_no_anchor_admissible(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=_no_live_probe)
    assert decision.admissible is True, decision.reasons


def test_a2_auto_fresh_anchor_refused(engine):
    """A2: rule 6 as today on the cap-level path."""
    fences = _fences(engine)
    _insert_anchor(engine)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=_no_live_probe)
    assert decision.admissible is False
    assert "rule 6" in decision.reason_text


def test_a3_auto_live_lane_refused(engine):
    fences = _fences(engine)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=_live_probe())
    assert decision.admissible is False
    assert "rule 3" in decision.reason_text


# ── the SERVICE-level matrix (the follow-through, not the fence) ──────────
#
# The fence-level cases above prove the GATES; the cases below prove the
# SERVICE honours them: the mode the follow-through ran under, the
# operator-override mint, the scheduler-spawn forcing, the settle and
# the status surface.
#
# The harness is shared with ``test_run_now.py`` (the same service
# builder: an in-memory SQLite engine, a fake manager/actuator and the
# census injected through the fence seam).

STUB_CAP = 0.92       # >= cap_ratio 0.91, < relay_ratio 0.95 → the cap leg
STUB_CRITICAL = 0.99  # >= relay_ratio 0.95 → the critical leg


def _svc(engine, *, live_rows=None, job_service=None, manager=None):
    from .test_run_now import _service

    return _service(
        engine,
        job_service=job_service or FakeJobQueueService(),
        live_rows=live_rows if live_rows is not None else [],
        manager=manager,
    )


def _seed_ring(engine, svc, ratio, *, count=2):
    """Preload the ring with ``count`` breaching samples."""
    from .test_run_now import _make_service_with_samples

    _make_service_with_samples(
        engine,
        [make_sample(used_ratio=ratio, offset_s=300.0 * index) for index in range(count)],
    )
    svc.sampler.preload(storage.load_recent_samples(engine, "/"))


def _live_lane_rows(kind="disk-cleanup"):
    from .test_run_now import _LiveRow

    return [_LiveRow(f"lane\nkind={kind}")]


def _modes_of(svc) -> list[str]:
    """The modes the service's alerts recorded (the receipt's mode)."""
    return [
        str(emission.get("payload", {}).get("mode") or "")
        for emission in svc.alerter.emissions
    ]


# ── M1–M6: the MANUAL request (run_now, trigger="manual") ────────────────


@pytest.mark.asyncio
async def test_m1_manual_below_cap_dispatches_by_override(engine, monkeypatch):
    """M1: manual + below cap → the OPERATOR OVERRIDE dispatches."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    result = await svc.run_now(reason="manual", requester_agent_id="ari")
    assert result["dispatched"] is True, result.get("refused")
    assert result["effective_mode"] == "manual"
    assert result["authorised_by"] == "operator-override"
    assert jobs.calls, "the override dispatched through the queue"


@pytest.mark.asyncio
async def test_m2_manual_below_cap_refused_by_a_live_lane(engine, monkeypatch):
    """M2: the one-lane census binds even for a manual request."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs, live_rows=_live_lane_rows())
    result = await svc.run_now(reason="manual", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "rule 3" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_m3_manual_cap_sustained_dispatches(engine, monkeypatch):
    """M3: manual + a sustained CAP breach → dispatches (rule 6 bypassed)."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_CAP),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CAP)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")  # rule 6 bars it
    result = await svc.run_now(reason="manual", requester_agent_id="ari")
    assert result["verdict"]["level"] == "cap"
    assert result["dispatched"] is True, result.get("refused")
    assert result["effective_mode"] == "manual"
    assert jobs.calls


@pytest.mark.asyncio
async def test_m4_manual_cap_sustained_refused_by_a_live_lane(
    engine, monkeypatch
):
    """M4: the census binds at the cap level too."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_CAP),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs, live_rows=_live_lane_rows())
    _seed_ring(engine, svc, STUB_CAP)
    result = await svc.run_now(reason="manual", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "rule 3" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_m5_manual_critical_sustained_dispatches(engine, monkeypatch):
    """M5: manual + a sustained CRITICAL breach → dispatches."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_CRITICAL),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CRITICAL)
    result = await svc.run_now(reason="manual", requester_agent_id="ari")
    assert result["verdict"]["level"] == "critical"
    assert result["verdict"]["critical"] is True
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls


@pytest.mark.asyncio
async def test_m6_manual_critical_sustained_refused_by_a_live_lane(
    engine, monkeypatch
):
    """M6: in-flight always wins — even at the critical level."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_CRITICAL),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs, live_rows=_live_lane_rows())
    _seed_ring(engine, svc, STUB_CRITICAL)
    result = await svc.run_now(reason="manual", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "rule 3" in result["refused"]
    assert jobs.calls == []


# ── T1–T6: the TIMER request (run_now, trigger="timer") ───────────────────


@pytest.mark.asyncio
async def test_t1_service_timer_clean_state_dispatches(engine, monkeypatch):
    """T1: timer + work due + clean state → the WORK-DUE mint dispatches.

    M3b: the timer path authorises by the MEASURED work-due fact (aged
    stage trees >= 1) — never by the manual operator override.
    """
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=1)
    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )
    assert result["effective_mode"] == "timer"
    assert result["authorised_by"] == "work-due"
    assert result["verdict"]["level"] == "work-due"
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls


@pytest.mark.asyncio
async def test_t2_service_timer_fresh_anchor_refused(engine, monkeypatch):
    """T2: the 24 h rule applies unchanged to the timer."""
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=1)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )
    assert result["dispatched"] is False
    assert "rule 6" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_t3_service_timer_live_lane_refused(engine, monkeypatch):
    """T3: the census binds on the timer path.

    M3b: the timer path's lane kind is ``stage-tree`` (the work-due
    leg), so the census binds on a live lane of THAT kind (the census
    is kind-filtered by design — M4).
    """
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(
        engine, job_service=jobs, live_rows=_live_lane_rows("stage-tree")
    )
    _stub_stage_tree_census(svc, count=1)
    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )
    assert result["dispatched"] is False
    assert "rule 3" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_t4_service_timer_spacing_deadline_refused(engine, monkeypatch):
    """T4: the anti-runaway spacing deadline bars the timer."""
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=1)
    _set_spacing(engine, svc.fences)
    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )
    assert result["dispatched"] is False
    assert "anti-runaway spacing" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_t5_service_timer_post_void_backoff_refused(engine, monkeypatch):
    """T5: the post-void backoff bars the timer."""
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=1)
    _set_backoff(engine, svc.fences)
    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )
    assert result["dispatched"] is False
    assert "backoff" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_t6_service_timer_expired_deadlines_dispatch(engine, monkeypatch):
    """T6: EXPIRED deadlines do not bar the timer."""
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=1)
    _set_backoff(engine, svc.fences, minutes=-5)
    _set_spacing(engine, svc.fences, minutes_ahead=-30)
    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls


# ── C1–C4: the CRITICAL metric path (the tick's auto-critical mode) ──────


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_c1_service_auto_critical_bypasses_rule6(engine):
    """C1: the metric path dispatches under a fresh anchor (rule 6 skipped)."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CRITICAL)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    svc._on_sample(make_sample(used_ratio=STUB_CRITICAL, offset_s=0.0))
    assert jobs.calls, "the critical metric path dispatched"
    assert "auto-critical" in _modes_of(svc)


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_c2_service_auto_critical_without_anchor_dispatches(engine):
    """C2: no anchor → the metric path dispatches."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CRITICAL)
    svc._on_sample(make_sample(used_ratio=STUB_CRITICAL, offset_s=0.0))
    assert jobs.calls
    assert "auto-critical" in _modes_of(svc)


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_c3_service_auto_critical_refused_by_a_live_lane(engine):
    """C3: the census still binds on the metric path."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs, live_rows=_live_lane_rows())
    _seed_ring(engine, svc, STUB_CRITICAL)
    svc._on_sample(make_sample(used_ratio=STUB_CRITICAL, offset_s=0.0))
    assert jobs.calls == []


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_c4_service_single_critical_sample_never_fires(engine):
    """C4: ONE sample at >= critical does NOT fire (the two-sample rule)."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CRITICAL, count=1)
    svc._on_sample(make_sample(used_ratio=STUB_CRITICAL, offset_s=0.0))
    verdict = svc.evaluator.last_verdict
    assert verdict is not None
    assert verdict.critical is False
    assert jobs.calls == [], "a single sample never schedules a follow-through"


# ── A1–A3: the CAP-level tick path (mode "auto", rule 6 as today) ────────


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_a1_service_auto_without_anchor_dispatches(engine):
    """A1: the cap-level tick dispatches under ``auto``."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CAP)
    svc._on_sample(make_sample(used_ratio=STUB_CAP, offset_s=0.0))
    assert jobs.calls
    assert "auto" in _modes_of(svc)


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_a2_service_auto_fresh_anchor_refused(engine):
    """A2: rule 6 bars the cap-level path exactly as before."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    _seed_ring(engine, svc, STUB_CAP)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    svc._on_sample(make_sample(used_ratio=STUB_CAP, offset_s=0.0))
    assert jobs.calls == []


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_a3_service_auto_live_lane_refused(engine):
    """A3: the census binds on the cap-level path."""
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs, live_rows=_live_lane_rows())
    _seed_ring(engine, svc, STUB_CAP)
    svc._on_sample(make_sample(used_ratio=STUB_CAP, offset_s=0.0))
    assert jobs.calls == []


# ── the scheduler-spawn forcing + the unknown trigger (service-side) ──────


@pytest.mark.asyncio
async def test_scheduler_spawned_requester_cannot_mint_a_manual_bypass(
    engine, monkeypatch
):
    """A scheduler-spawned requester is FORCED to the timer mode.

    Leader ruling 5: the hourly row must never mint a manual bypass —
    even when it DECLARES ``manual``, the effective mode is ``timer``
    (so rule 6 bars the request the manual mode would have opened).
    """
    from .test_run_now import (
        _SchedulerManager,
        _stub_stage_tree_census,
        _stub_statvfs,
    )

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.50),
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
    svc = _svc(engine, job_service=jobs, manager=manager)
    # M3b: the census is PINNED (work due) so the timer path reaches
    # the fences — the test's subject is the RULE-6 bar, not the census.
    _stub_stage_tree_census(svc, count=1)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    result = await svc.run_now(
        reason="hourly",
        requester_instance_id="inst-sched",
        requester_agent_id="ari",
        trigger="manual",
    )
    assert result["scheduler_spawned"] is True
    assert result["trigger"] == "manual"
    assert result["effective_mode"] == "timer"
    assert result["dispatched"] is False
    assert "rule 6" in result["refused"]


@pytest.mark.asyncio
async def test_unknown_trigger_never_reaches_a_tick(engine, monkeypatch):
    """An unknown trigger is refused BEFORE the tick (fail-closed)."""
    from .test_run_now import _stub_statvfs

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_CRITICAL),
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs)
    result = await svc.run_now(
        reason="bogus", requester_agent_id="ari", trigger="auto"
    )
    assert result["dispatched"] is False
    assert result["effective_mode"] == ""
    assert "unknown trigger" in result["result"]
    assert jobs.calls == []


# ── the settle (the anti-runaway lane state) ──────────────────────────────


class _SettleJob:
    """A terminal JobItem stand-in (the lane the watchdog dispatched)."""

    def __init__(self, *, state="done", terminal_reason="completed", failed_at=None):
        self.admission_state = state
        self.terminal_reason = terminal_reason
        self.failed_at = failed_at
        self.instance_id = "inst-lane"
        self.job_id = "job-lane"


class _JobRepository:
    """The job repository seam (one terminal lane)."""

    def __init__(self, job):
        self._job = job

    def get(self, lane_ref):
        return self._job


class _LaneJobQueueService(FakeJobQueueService):
    """A job queue service whose repository exposes ONE terminal lane."""

    def __init__(self, job):
        super().__init__()
        self._repository = _JobRepository(job)


class _TaskRepository:
    """The manager's task repository (the lane's ``Task.result``)."""

    def __init__(self, result):
        self._result = result

    def get_by_work_id(self, work_id):
        from types import SimpleNamespace

        return SimpleNamespace(result=self._result)


class _SettleManager(FakeManager):
    """A manager whose requester/settle surfaces are wired."""

    def __init__(self, job_service=None, result=None):
        super().__init__(job_service=job_service)
        self._task_repo = _TaskRepository(result)


def _anchor(engine, *, lane_ref="job-lane", kind="disk-cleanup"):
    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    storage.insert_anchor(
        engine,
        DiskWatchdogLaneAnchor(
            kind=kind,
            population="host:/",
            dispatched_at=storage.now_iso(),
            lane_ref=lane_ref,
        ),
    )


def _settle_service(engine, *, result, job=None, manager=None):
    job_service = _LaneJobQueueService(job or _SettleJob())
    return _svc(
        engine,
        job_service=job_service,
        manager=manager or _SettleManager(
            job_service=job_service, result=result
        ),
    )


def _task_result(content: str) -> str:
    import json

    return json.dumps({"success": True, "message_id": "m-1", "content": content})


def test_settle_completed_lane_that_reclaimed_nothing_is_a_noop(engine):
    """A completed lane that reclaimed NOTHING is a NO-OP.

    The reclaimed bytes come from the lane's own ``Task.result`` (the
    PD-4a block): the streak grows and the anti-runaway deadline is
    armed. v0.33.21: the void is "reclaimed NOTHING" — a real but
    sub-1 GiB reclaim with a real action is PRODUCTIVE (see the
    sibling leg below).
    """
    svc = _settle_service(
        engine,
        result=_task_result(
            '{"metrics": {"bytes_reclaimed": 0, "actions_taken": ["none"]}}'
        ),
    )
    _anchor(engine)
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "no-op"
    assert state.consecutive_noop_lanes == 1
    assert state.last_reclaimed_bytes == 0
    assert state.next_auto_dispatch_at, "the anti-runaway deadline is armed"


def test_settle_completed_lane_below_the_old_threshold_is_productive(engine):
    """v0.33.21: a real but sub-1 GiB reclaim with a real action IS
    productive — the byte floor is NOT the productivity gate."""
    svc = _settle_service(
        engine,
        result=_task_result(
            '{"metrics": {"bytes_reclaimed": 1024, "actions_taken": ["rm"]}}'
        ),
    )
    _anchor(engine)
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0
    assert state.last_reclaimed_bytes == 1024
    assert state.next_auto_dispatch_at


def test_settle_completed_lane_above_the_threshold_is_productive(engine):
    """A completed lane that cleared the threshold is PRODUCTIVE."""
    svc = _settle_service(
        engine,
        result=_task_result(
            '{"metrics": {"bytes_reclaimed": 2147483648, '
            '"actions_taken": ["rm"]}}'
        ),
    )
    _anchor(engine)
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0
    assert state.last_reclaimed_bytes == 2147483648
    assert state.next_auto_dispatch_at


def test_settle_is_idempotent_across_two_ticks(engine):
    """Two ticks on the SAME completed lane record the settle ONCE."""
    svc = _settle_service(
        engine,
        result=_task_result(
            '{"metrics": {"bytes_reclaimed": 1024, "actions_taken": ["rm"]}}'
        ),
    )
    _anchor(engine)
    svc._check_lane_outcome()
    first = lane_state.read_state(engine, svc.fences.population())
    svc._check_lane_outcome()
    second = lane_state.read_state(engine, svc.fences.population())
    assert first.last_outcome == second.last_outcome == "productive"
    assert first.consecutive_noop_lanes == second.consecutive_noop_lanes == 0
    assert first.last_lane_ref == second.last_lane_ref
    assert first.next_auto_dispatch_at == second.next_auto_dispatch_at


def test_settle_failed_lane_records_the_failed_outcome(engine):
    """A FAILED lane records ``failed`` (it counts as a no-op)."""
    svc = _settle_service(
        engine,
        result=None,
        job=_SettleJob(state="done", terminal_reason="failed"),
    )
    _anchor(engine)
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "failed"
    assert state.consecutive_noop_lanes == 1
    assert state.next_auto_dispatch_at


# ── the status surface (spacing / owner tap / notices / verdict) ──────────


@pytest.mark.asyncio
async def test_status_carries_the_new_views(engine):
    """status() carries the spacing, owner-tap, notice and verdict views."""
    svc = _svc(engine)
    svc.sampler.preload([make_sample(used_ratio=0.5, offset_s=0.0)])
    svc.evaluator.evaluate(svc.sampler.ring_snapshot())
    view = await svc.status()
    assert view["spacing"]["consecutive_noop_lanes"] == 0
    assert view["spacing"]["last_outcome"] == "unknown"
    assert view["spacing"]["in_backoff"] is False
    assert view["spacing"]["reason"] == ""
    assert view["owner_tap"] == {
        "enabled": True,
        "size_floor_bytes": 314572800,
    }
    assert view["critical_notice"] == {
        "last_notified_at": "",
        "next_eligible_at": "",
    }
    assert "post_void_backoff_until" in view
    assert view["verdict"]["level"] == "none"
    assert view["verdict"]["critical"] is False
    assert view["verdict"]["authorised_by"] == "evaluator"


@pytest.mark.asyncio
async def test_status_shows_the_spacing_deadline_and_the_backoff(engine):
    """A no-op lane's deadline and the post-void backoff are VISIBLE."""
    svc = _svc(engine)
    _set_spacing(engine, svc.fences)
    _set_backoff(engine, svc.fences, minutes=10)
    view = await svc.status()
    assert view["spacing"]["in_backoff"] is True
    assert view["spacing"]["backoff_remaining_s"] > 0
    assert view["spacing"]["reason"]
    assert view["post_void_backoff_until"]

# ── ITEM 5: full timer level x state grid (nine cells) ───────────────────


@pytest.mark.parametrize(
    "level,state",
    [
        ("below_cap", "anchor_none"),
        ("below_cap", "anchor_fresh"),
        ("below_cap", "lane_in_flight"),
        ("cap", "anchor_none"),
        ("cap", "anchor_fresh"),
        ("cap", "lane_in_flight"),
        ("critical", "anchor_none"),
        ("critical", "anchor_fresh"),
        ("critical", "lane_in_flight"),
    ],
    ids=[
        "below_cap_anchor_none_dispatches",
        "below_cap_anchor_fresh_refused_rule6",
        "below_cap_lane_in_flight_refused_census",
        "cap_anchor_none_dispatches",
        "cap_anchor_fresh_refused_rule6",
        "cap_lane_in_flight_refused_census",
        "critical_anchor_none_dispatches",
        "critical_anchor_fresh_refused_rule6",
        "critical_lane_in_flight_refused_census",
    ],
)
@pytest.mark.asyncio
async def test_timer_level_state_grid(engine, monkeypatch, level, state):
    from .test_run_now import _stub_stage_tree_census, _stub_statvfs

    if level == "below_cap":
        ratio = 0.50
        seed = False
    elif level == "cap":
        ratio = STUB_CAP
        seed = True
    else:
        ratio = STUB_CRITICAL
        seed = True

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(ratio),
    )
    # M3b: the below-cap (level none) timer path authorises by the
    # MEASURED work-due fact, so ITS lane kind is "stage-tree" — the
    # one-lane census is kind-filtered by design, so the in-flight lane
    # that suppresses it is a lane of THAT kind.
    lane_kind = "stage-tree" if level == "below_cap" else "disk-cleanup"
    live_rows = (
        _live_lane_rows(lane_kind) if state == "lane_in_flight" else []
    )
    jobs = FakeJobQueueService()
    svc = _svc(engine, job_service=jobs, live_rows=live_rows)
    # M3b: the census is PINNED (work due) — the real one walks the
    # host's git worktrees and must never decide a unit test.
    _stub_stage_tree_census(svc, count=1)
    if seed:
        _seed_ring(engine, svc, ratio)
    if state == "anchor_fresh":
        svc.fences.record_anchor("disk-cleanup", "job-earlier")

    result = await svc.run_now(
        reason="hourly", requester_agent_id="ari", trigger="timer"
    )

    if state == "anchor_none":
        assert result["dispatched"] is True, result.get("refused")
        assert result["effective_mode"] == "timer"
        assert jobs.calls
    elif state == "anchor_fresh":
        assert result["dispatched"] is False
        assert "rule 6" in result["refused"]
        assert jobs.calls == []
    else:
        assert result["dispatched"] is False
        assert "rule 3" in result["refused"]
        assert "rule 6" not in result["refused"]
        assert jobs.calls == []
