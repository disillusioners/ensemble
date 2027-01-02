"""M2-the-window — VOID-ON-SELF-CHECK-STOP + the consecutive-void cap.

THE MEASURED DEFECT (lane ``50b7ba35-…``, 2026-12-25T15:31:25Z): the
anchor WAS WRITTEN and NOT VOIDED — the job terminalized
``done``/``completed``, the Task.result was UNREADABLE, the outcome
settled ``unknown``, and ONLY the FAILED/DEAD branch voided. The 24 h
rule-6 window was spent on a lane that reclaimed 0 B. This file pins the
cure: a lane that hard-stops at its own STEP-0 self-check (0 B, before
the census — ``stale_delivery`` / ``no_rm_batch``) RELEASES its anchor,
carries the exponential post-void backoff, and after
``void_streak_cap`` consecutive stops the dispatch is STOPPED with a
typed refusal + ONE critical notice.

MUTATION PROOFS — the directions (each leg goes RED under its own
mutation, green at HEAD):

* DIRECTION 1 (a true no-op lane RELEASES the anchor): a completed lane
  whose result carries the stale_delivery PD-4a block (status failed,
  summary ``stale_delivery: missing …; loaded version=… sha256=…``,
  bytes_reclaimed 0, actions_taken ["none"]) → the anchor row IS
  DELETED, the K2 backoff row IS written with the SAME exponential
  deadline the lane state armed (byte-identical), the outcome recorded
  is ``self-check-stop``, the streak is 1, and the alert fired ONCE.
  MUTATION M1 (``classify_self_check_stop`` → ``return None``) ⇒ the
  anchor survives ⇒ this leg RED. MUTATION M2
  (``void_anchor_by_lane_ref`` deletes nothing) ⇒ the anchor survives ⇒
  RED. MUTATION M3 (drop ``"self-check-stop"`` from ``OUTCOMES``) ⇒ the
  settle records ``unknown`` ⇒ RED. MUTATION M4 (skip the ``set_backoff``
  write) ⇒ the dual-backoff byte-equality ⇒ RED.
* DIRECTION 2 (a lane that DELETED bytes KEEPS the anchor): bytes
  ≥ the no-op threshold + a real actions list → the anchor SURVIVES,
  the outcome is ``productive``, the streak resets to 0, and NO void
  alert fires. MUTATION M5 (drop the ``credit > 0`` guard in
  ``_build_stop``) ⇒ the classifier fires on a productive lane ⇒ RED.
* NEGATIVE (a plain no-op lane does NOT void): 0 B + ``["none"]`` with
  NO self-check block → the anchor SURVIVES, the outcome is ``no-op``
  (existing behaviour).
* CAP: three consecutive ``self-check-stop`` lanes → the next dispatch
  is refused by THE CAP (not by the backoff, not by the spacing, not by
  rule 6 — the other deadlines are past) with the typed reason; the
  critical notice fired ONCE across repeated ticks; a productive lane
  lifts the cap. MUTATION M6 (``_void_streak_cap_reason`` → ``None``)
  ⇒ the cap legs RED. MUTATION M7 (``streak < cap`` → ``streak <= cap``)
  ⇒ the below-cap leg RED.
* EXPONENTIAL: the deadlines go 3600 → 7200 → 14400 → 21600 → 21600
  (pinned to the exact second). MUTATION M8 (exponent ``streak - 1`` →
  ``streak``) ⇒ RED.
* IDEMPOTENCE: observing the same lane twice voids once and alerts
  once; a void FAILURE on the first pass still alerts exactly once
  across the retry.

Hermetic: the in-memory SQLite engine of the conftest stands in for the
daemon's own pool (K4(a)); no live DB, no network, no host-disk read.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor
from daemon.services.disk_watchdog import lane_state, storage
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.service import (
    ROOM_KEY_CRITICAL_NOTICE,
)

from .conftest import FakeManager, FakeRoomService, watchdog_config
from .test_c1_async_dispatch import _sustained
from .test_run_now import _QuietAlerter, _service

KIND = "disk-cleanup"
NOOP_THRESHOLD = 1024


# ── fixtures / builders ────────────────────────────────────────────────────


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


class _LaneJobQueueService:
    """A job queue service whose repository exposes ONE terminal lane."""

    def __init__(self, job):
        self._repository = _JobRepository(job)


class _TaskRepository:
    """The manager's task repository (the lane's ``Task.result``)."""

    def __init__(self, result):
        self._result = result

    def get_by_work_id(self, work_id):
        return SimpleNamespace(result=self._result)


class _SettleManager(FakeManager):
    """A manager whose task-repo seam carries ONE lane result."""

    def __init__(self, job_service=None, result=None):
        super().__init__(job_service=job_service, room_service=FakeRoomService())
        self._task_repo = _TaskRepository(result)


def _cfg(**overrides):
    base = dict(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        noop_threshold_bytes=NOOP_THRESHOLD,
        valid=True,
    )
    base.update(overrides)
    return watchdog_config(**base)


def _svc(engine, *, result=None, job=None):
    """The service wiring with a QUIET alerter (emissions recorded)."""
    job_service = _LaneJobQueueService(job or _SettleJob())
    manager = _SettleManager(job_service=job_service, result=result)
    svc = _service(engine, cfg=_cfg(), job_service=job_service, manager=manager)
    assert isinstance(svc.alerter, _QuietAlerter)
    return svc


def _anchor(engine, *, lane_ref="job-lane", kind=KIND, population="host:/"):
    row = DiskWatchdogLaneAnchor(
        kind=kind,
        population=population,
        dispatched_at=storage.now_iso(),
        lane_ref=lane_ref,
    )
    return storage.insert_anchor(engine, row)


def _anchors_for(engine, lane_ref) -> list:
    with Session(engine) as session:
        return list(
            session.exec(
                select(DiskWatchdogLaneAnchor).where(
                    DiskWatchdogLaneAnchor.lane_ref == lane_ref
                )
            )
        )


def _fenced_block(*, status="failed", summary, bytes_reclaimed=0, actions=None):
    """The canonical PD-4a block inside an agent turn (fenced)."""
    block = {
        "lane": "disk-sweep",
        "status": status,
        "measured_at": "2026-12-25T15:32:00",
        "summary": summary,
        "metrics": {"bytes_reclaimed": bytes_reclaimed, "inodes_reclaimed": 0},
        "actions_taken": actions if actions is not None else ["none"],
        "recommendations": [],
        "evidence_paths": [],
    }
    return "STEP-0 self-check:\n```json\n" + json.dumps(block) + "\n```\n"


def _task_result(content: str) -> str:
    """The stored Task.result envelope (the service unwraps ``content``)."""
    return json.dumps({"success": True, "message_id": "m-1", "content": content})


STALE_SUMMARY = (
    "stale_delivery: missing "
    "<!-- BEGIN ADDED 2026-12-05 (DELIVERY-DRIFT) -->, "
    "<!-- BEGIN ADDED 2026-12-16 (RECLAIM-RUN-DEFECTS) -->; "
    "loaded version=1.9.0 sha256=abc123def4567890"
)


def _settle_warnings(emissions) -> list[dict]:
    return [
        e for e in emissions
        if (e.get("payload") or {}).get("outcome") == "self-check-stop"
    ]


def _past_naive_iso(*, hours: float = 48.0) -> str:
    """A naive-UTC stamp safely in the past under ANY local-tz reading."""
    return (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(hours=hours)
    ).isoformat()


def _arm_cap(engine, population, *, streak=3):
    """Drive the streak to ``streak`` consecutive self-check-stop lanes
    and move BOTH deadlines (spacing + K2 row) deep into the past, so
    ONLY the cap can refuse the next dispatch."""
    now = datetime(2026, 12, 26, 12, 0, 0)
    for n in range(streak):
        lane_state.record_outcome(
            engine,
            population,
            f"lane-void-{n}",
            "self-check-stop",
            0,
            noop_threshold_bytes=NOOP_THRESHOLD,
            base_s=3600,
            cap_s=21600,
            min_spacing_s=900,
            now=now,
        )
    past = _past_naive_iso()
    state = lane_state.read_state(engine, population)
    state.next_auto_dispatch_at = past
    storage.write_lane_state(engine, state)
    storage.set_backoff(engine, population, past)


def _record_self_check_stop(engine, population, lane_ref, *, now=None):
    """ONE self-check-stop settle through the real lane-state machine."""
    return lane_state.record_outcome(
        engine,
        population,
        lane_ref,
        "self-check-stop",
        0,
        noop_threshold_bytes=NOOP_THRESHOLD,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
        now=now,
    )


# ── the detector (the tolerant classifier) ─────────────────────────────────


def test_detector_fires_on_the_fenced_stale_delivery_block():
    """The canonical fenced block: kind, markers, version and sha parsed."""
    stop = lane_state.classify_self_check_stop(_fenced_block(summary=STALE_SUMMARY))
    assert stop is not None
    assert stop.kind == "stale_delivery"
    assert stop.missing_markers == (
        "<!-- BEGIN ADDED 2026-12-05 (DELIVERY-DRIFT) -->",
        "<!-- BEGIN ADDED 2026-12-16 (RECLAIM-RUN-DEFECTS) -->",
    )
    assert stop.loaded_version == "1.9.0"
    assert stop.loaded_sha256 == "abc123def4567890"


def test_detector_fires_on_prose_no_rm_batch():
    """The prose shape (no fence): status + summary + 0 B + [none]."""
    text = (
        "The lane stopped before the census.\n"
        "status: failed\n"
        "summary: no_rm_batch: the rm batch never ran\n"
        "bytes_reclaimed = 0\n"
        "actions_taken: [none]\n"
    )
    stop = lane_state.classify_self_check_stop(text)
    assert stop is not None
    assert stop.kind == "no_rm_batch"
    assert stop.missing_markers == ()


def test_detector_fires_when_metrics_are_absent():
    """``bytes_reclaimed``/``actions_taken`` ABSENT — still a stop (the
    STEP-0 hard-stop ran before any measurement)."""
    block = {
        "status": "failed",
        "summary": "stale_delivery: missing marker-7",
    }
    stop = lane_state.classify_self_check_stop(json.dumps(block))
    assert stop is not None and stop.kind == "stale_delivery"


def test_detector_never_fires_on_a_plain_noop_block():
    """NEGATIVE shape: 0 B + [none] + NO self-check block → None."""
    text = (
        '{"status": "ok", "summary": "swept, nothing to reclaim", '
        '"metrics": {"bytes_reclaimed": 0}, "actions_taken": ["none"]}'
    )
    assert lane_state.classify_self_check_stop(text) is None


def test_detector_never_fires_when_bytes_were_deleted():
    """A lane that DELETED bytes can never match — even with a failed
    status and a stale_delivery-shaped summary (fail-safe direction)."""
    text = _fenced_block(
        summary=STALE_SUMMARY,
        bytes_reclaimed=5_000_000_000,
        actions=["rm /tmp/x"],
    )
    assert lane_state.classify_self_check_stop(text) is None


def test_detector_never_fires_on_a_real_action_list():
    """``actions_taken`` with a real action is not a hard-stop."""
    text = _fenced_block(summary=STALE_SUMMARY, actions=["rm_batch_1"])
    assert lane_state.classify_self_check_stop(text) is None


def test_detector_never_raises_on_garbage():
    """TOLERANT: junk, empty, non-str, malformed JSON — always None."""
    assert lane_state.classify_self_check_stop("~~~ \x00 junk {") is None
    assert lane_state.classify_self_check_stop("") is None
    assert lane_state.classify_self_check_stop("   ") is None
    assert lane_state.classify_self_check_stop(None) is None
    assert lane_state.classify_self_check_stop({"status": "failed"}) is None
    assert lane_state.classify_self_check_stop('{"status": "failed", "summary":') is None


def test_self_check_stop_is_in_the_outcome_vocabulary():
    """The NEW token rides the closed vocabulary (a non-productive one)."""
    assert "self-check-stop" in lane_state.OUTCOMES
    assert lane_state.OUTCOMES.count("self-check-stop") == 1


# ── the exponential deadlines (the lane-state arithmetic) ──────────────────


def test_exponential_deadlines_3600_to_21600_pinned(engine):
    """1 h → 2 h → 4 h → 6 h → 6 h (the cap holds the doubling)."""
    now = datetime(2026, 12, 26, 12, 0, 0)
    expected = {1: 3600, 2: 7200, 3: 14400, 4: 21600, 5: 21600}
    for n, seconds in expected.items():
        state = _record_self_check_stop(engine, "host:/", f"lane-exp-{n}", now=now)
        assert state.last_outcome == "self-check-stop"
        assert state.consecutive_noop_lanes == n
        assert state.next_auto_dispatch_at == (
            now + timedelta(seconds=seconds)
        ).isoformat(), f"streak {n} armed the wrong deadline"


def test_exponential_deadline_uses_the_configured_base_cap_and_knob(engine):
    """The knob pair rides the config defaults (3600 / 21600); the cap
    knob defaults to 3."""
    cfg = _cfg()
    assert cfg.backoff_base_s == 3600
    assert cfg.backoff_cap_s == 21600
    assert cfg.void_streak_cap == 3


# ── DIRECTION 1: a true no-op lane RELEASES the anchor ─────────────────────


def test_self_check_stop_lane_releases_the_anchor(engine):
    """The measured-defect shape, cured: the anchor is VOIDED, the K2
    row names the SAME instant, the outcome is the new token, streak 1,
    and the alert fired ONCE naming everything."""
    svc = _svc(
        engine,
        result=_task_result(_fenced_block(summary=STALE_SUMMARY)),
    )
    anchor_id = _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()

    svc._check_lane_outcome()

    # THE VOID: the anchor row for that lane_ref IS DELETED.
    assert _anchors_for(engine, "job-lane") == [], (
        "the self-check-stop lane kept its rule-6 anchor"
    )
    assert storage.latest_anchor(engine, population) is None

    # THE SETTLE: the new outcome token, 0 B, streak 1.
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "self-check-stop"
    assert state.consecutive_noop_lanes == 1
    assert state.last_reclaimed_bytes == 0
    assert state.last_lane_ref == "job-lane"
    assert state.next_auto_dispatch_at, "the exponential deadline is armed"

    # THE DUAL BACKOFF: the K2 row names the SAME instant (byte-equal).
    assert storage.backoff_until(engine, population) == (
        state.next_auto_dispatch_at
    ), "the spacing gate and the backoff gate must name one deadline"

    # THE DEADLINE IS THE EXPONENTIAL FIRST STEP (1 h from the settle).
    armed = datetime.fromisoformat(state.next_auto_dispatch_at)
    since = armed - datetime.fromisoformat(storage.now_iso())
    assert timedelta(seconds=3600 - 5) < since <= timedelta(seconds=3600 + 5)

    # THE ALERT: fired ONCE, naming lane / kind / markers / identity /
    # anchor id / deadline.
    warnings = _settle_warnings(svc.alerter.emissions)
    assert len(warnings) == 1, svc.alerter.emissions
    alert = warnings[0]
    assert alert["severity"] == "caution"
    assert "job-lane" in alert["text"]
    assert "SELF-CHECK-STOP" in alert["text"]
    assert "stale_delivery" in alert["text"]
    assert "DELIVERY-DRIFT" in alert["text"]
    assert "1.9.0" in alert["text"]
    assert "abc123def4567890" in alert["text"]
    assert str(anchor_id) in alert["text"]
    assert state.next_auto_dispatch_at in alert["text"]
    payload = alert["payload"]
    assert payload["voided_anchor_id"] == anchor_id
    assert payload["anchors_voided"] == 1
    assert payload["kind"] == "stale_delivery"
    assert payload["loaded_version"] == "1.9.0"
    assert payload["loaded_sha256"] == "abc123def4567890"
    assert payload["backoff_until"] == state.next_auto_dispatch_at


def test_detector_parses_the_summary_without_the_identity_tail():
    """A summary without ``loaded version=…`` alerts without it (the
    fields stay empty, the markers still parse)."""
    stop = lane_state.classify_self_check_stop(
        _fenced_block(summary="stale_delivery: missing marker-7")
    )
    assert stop is not None
    assert stop.loaded_version == ""
    assert stop.loaded_sha256 == ""
    assert stop.missing_markers == ("marker-7",)


# ── DIRECTION 2: a lane that DELETED bytes KEEPS the anchor ────────────────


def test_productive_lane_keeps_the_anchor(engine):
    """bytes ≥ threshold + a real action → the anchor SURVIVES, the
    outcome is productive, the streak resets, NO void alert."""
    svc = _svc(
        engine,
        result=_task_result(
            _fenced_block(
                status="ok",
                summary="swept 3 classes",
                bytes_reclaimed=2 * 1073741824,
                actions=["rm_batch_1"],
            )
        ),
    )
    anchor_id = _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()

    svc._check_lane_outcome()

    # THE ANCHOR SURVIVES (a productive lane spends the window).
    rows = _anchors_for(engine, "job-lane")
    assert [r.id for r in rows] == [anchor_id], "the anchor was voided!"
    assert storage.latest_anchor(engine, population) is not None

    # THE SETTLE is the existing productive path, unchanged.
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0
    assert state.last_reclaimed_bytes == 2 * 1073741824

    # NO void alert (and no K2 row — the min-spacing gate governs).
    assert _settle_warnings(svc.alerter.emissions) == []
    assert storage.backoff_until(engine, population) is None


# ── NEGATIVE: a plain no-op lane does NOT void ──────────────────────────────


def test_plain_noop_lane_keeps_the_anchor(engine):
    """0 B + [none] + NO self-check block → the anchor SURVIVES and the
    outcome is the existing ``no-op`` (the pre-M2 behaviour)."""
    svc = _svc(
        engine,
        result=_task_result(
            _fenced_block(
                status="ok",
                summary="ran the census, nothing to reclaim",
                bytes_reclaimed=0,
                actions=["none"],
            )
        ),
    )
    anchor_id = _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()

    svc._check_lane_outcome()

    rows = _anchors_for(engine, "job-lane")
    assert [r.id for r in rows] == [anchor_id], "a plain no-op voided!"
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "no-op"
    assert state.consecutive_noop_lanes == 1
    assert _settle_warnings(svc.alerter.emissions) == []


def test_unknown_result_lane_still_settles_unknown(engine):
    """An UNREADABLE result stays ``unknown`` (the pre-M2 fail-closed
    shape) — the anchor stands (only the FAILED/DEAD branch voids there)."""
    svc = _svc(engine, result=None)
    anchor_id = _anchor(engine, lane_ref="job-lane")
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "unknown"
    assert state.consecutive_noop_lanes == 1
    assert [r.id for r in _anchors_for(engine, "job-lane")] == [anchor_id]


# ── IDEMPOTENCE ─────────────────────────────────────────────────────────────


def test_observing_the_same_lane_twice_voids_once_and_alerts_once(engine):
    """Two observes of the SAME lane: the second finds NO anchor (the
    void released it) and never re-alerts nor double-voids."""
    svc = _svc(
        engine,
        result=_task_result(_fenced_block(summary=STALE_SUMMARY)),
    )
    _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()

    svc._check_lane_outcome()
    assert len(_settle_warnings(svc.alerter.emissions)) == 1
    first = lane_state.read_state(engine, population)

    svc._check_lane_outcome()  # the anchor row is gone — the read returns
    assert len(_settle_warnings(svc.alerter.emissions)) == 1  # no re-alert
    second = lane_state.read_state(engine, population)
    assert first == second
    assert _anchors_for(engine, "job-lane") == []


def test_void_failure_on_the_first_pass_still_alerts_once(engine, monkeypatch):
    """The resilience leg: the VOID fails on pass 1 (the anchor stands,
    the settle + alert land); pass 2 retries the void and does NOT
    re-alert nor re-grow the streak (the settle is idempotent)."""
    svc = _svc(
        engine,
        result=_task_result(_fenced_block(summary=STALE_SUMMARY)),
    )
    _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()

    real_void = storage.void_anchor_by_lane_ref
    calls = {"n": 0}

    def flaky_void(engine_, lane_ref_):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("simulated void failure (test)")
        return real_void(engine_, lane_ref_)

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.service.storage.void_anchor_by_lane_ref",
        flaky_void,
    )

    svc._check_lane_outcome()  # void FAILED, settle fresh, alert ONCE
    assert calls["n"] == 1
    assert len(_settle_warnings(svc.alerter.emissions)) == 1
    state = lane_state.read_state(engine, population)
    assert state.consecutive_noop_lanes == 1
    assert len(_anchors_for(engine, "job-lane")) == 1  # the void failed

    svc._check_lane_outcome()  # the void RETRIES; no re-alert
    assert calls["n"] == 2
    assert len(_settle_warnings(svc.alerter.emissions)) == 1
    assert lane_state.read_state(engine, population) == state  # no regrow
    assert _anchors_for(engine, "job-lane") == []  # released on the retry


# ── THE CONSECUTIVE-VOID CAP ────────────────────────────────────────────────


def test_cap_refuses_the_fourth_dispatch_by_the_cap_alone(engine):
    """Three consecutive self-check-stop lanes → the next dispatch is
    refused by THE CAP (the backoff/spacing deadlines are past, rule 6
    has no anchor, rule 3 sees no live lane) with the typed reason."""
    fences = Fences(engine, _cfg())
    population = fences.population()
    _arm_cap(engine, population, streak=3)

    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert decision.admissible is False
    assert decision.void_streak_cap_engaged is True
    assert len(decision.reasons) == 1, decision.reasons
    (reason,) = decision.reasons
    assert reason == (
        "consecutive-void cap: 3 consecutive self-check-stop lanes for "
        f"{population} — dispatch STOPPED (operator attention required; "
        "a productive lane lifts the cap)"
    )


def test_cap_does_not_engage_below_the_streak(engine):
    """Two consecutive stops: below the cap → admissible (the deadline
    was moved into the past, so ONLY the cap could refuse)."""
    fences = Fences(engine, _cfg())
    _arm_cap(engine, fences.population(), streak=2)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert decision.admissible is True, decision.reasons
    assert decision.void_streak_cap_engaged is False


def test_cap_is_not_time_based_and_lifts_on_a_productive_lane(engine):
    """The cap lifts ONLY when a productive lane resets the streak — a
    past deadline never lifts it (the cap is NOT time-based)."""
    fences = Fences(engine, _cfg())
    population = fences.population()
    _arm_cap(engine, population, streak=3)
    # Time passing does NOT lift it: the deadlines are ALREADY past.
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert decision.admissible is False
    assert decision.void_streak_cap_engaged is True

    # A productive lane resets the streak → the cap lifts. The settle
    # also re-arms the MIN-SPACING deadline (a productive lane's own
    # gate), which is moved into the past so the fence is judged CLEAN.
    lane_state.record_outcome(
        engine,
        population,
        "lane-productive-1",
        "productive",
        2 * 1073741824,
        noop_threshold_bytes=NOOP_THRESHOLD,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
    )
    state = lane_state.read_state(engine, population)
    state.next_auto_dispatch_at = _past_naive_iso()
    storage.write_lane_state(engine, state)
    lifted = fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert lifted.admissible is True, lifted.reasons
    assert lifted.void_streak_cap_engaged is False
    assert all("consecutive-void cap" not in r for r in lifted.reasons)


def test_cap_is_skipped_for_manual(engine):
    """MANUAL bypasses the cap — the operator's explicit escape is the
    path that can run the productive lane that lifts an engaged cap
    (capping manual would make the cap unrecoverable)."""
    fences = Fences(engine, _cfg())
    _arm_cap(engine, fences.population(), streak=3)
    decision = fences.pre_dispatch(KIND, mode="manual", live_probe=lambda: [])
    assert decision.admissible is True, decision.reasons
    assert decision.void_streak_cap_engaged is False


def test_cap_read_failure_never_bars(engine, monkeypatch):
    """A lane-state read failure NEVER bars (log + None — the posture)."""
    fences = Fences(engine, _cfg())
    _arm_cap(engine, fences.population(), streak=3)

    def boom(_engine, _population):
        raise RuntimeError("lane-state read failed (test)")

    monkeypatch.setattr(lane_state, "read_state", boom)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert decision.admissible is True, decision.reasons


def test_cap_zero_disables_the_gate(engine):
    """``void_streak_cap <= 0`` disables the gate (the knob's off switch)."""
    fences = Fences(engine, _cfg(void_streak_cap=0))
    _arm_cap(engine, fences.population(), streak=5)
    decision = fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert decision.admissible is True, decision.reasons


@pytest.mark.asyncio
async def test_cap_notice_fires_once_through_the_service(engine):
    """The service-level notice: the cap refusal raises ONE critical
    notice (room ``critical_notice``) — repeated ticks NEVER spam."""
    svc = _svc(engine)
    population = svc.fences.population()
    _arm_cap(engine, population, streak=3)
    ev = svc.evaluator

    first = await svc.follow_through(_sustained(ev), reason="tick 1", mode="auto")
    assert first["dispatched"] is False
    assert "consecutive-void cap" in first["refused"]

    second = await svc.follow_through(_sustained(ev), reason="tick 2", mode="auto")
    assert second["dispatched"] is False

    notices = [
        e for e in svc.alerter.emissions
        if e.get("room_key") == ROOM_KEY_CRITICAL_NOTICE
    ]
    assert len(notices) == 1, svc.alerter.emissions
    assert notices[0]["severity"] == "critical"
    assert "operator attention required" in notices[0]["text"]
    assert notices[0]["payload"]["cap"] == 3
    assert notices[0]["payload"]["population"] == population
    # The plain refusal alert dedupes to ONE emission across both ticks.
    refusals = [
        e for e in svc.alerter.emissions
        if e.get("room_key") == "refusal"
    ]
    assert len(refusals) == 1


@pytest.mark.asyncio
async def test_cap_notice_not_raised_when_the_cap_is_not_engaged(engine):
    """A refusal from ANOTHER gate never raises the cap notice."""
    svc = _svc(engine)
    population = svc.fences.population()
    # An active spacing deadline (a no-op lane settled NOW, base 1 h).
    lane_state.record_outcome(
        engine,
        population,
        "lane-noop-1",
        "no-op",
        0,
        noop_threshold_bytes=NOOP_THRESHOLD,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
        now=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    first = await svc.follow_through(
        _sustained(svc.evaluator), reason="tick", mode="auto"
    )
    assert first["dispatched"] is False
    assert "consecutive-void cap" not in first["refused"]
    assert [
        e for e in svc.alerter.emissions
        if e.get("room_key") == ROOM_KEY_CRITICAL_NOTICE
    ] == []


# ── the rule-6 window is actually RELEASED (the window re-opens) ───────────


def test_released_window_reopens_rule6(engine):
    """After the void, a fresh lane is ADMISSIBLE again by rule 6 — the
    24 h window is NOT spent by the self-check-stop lane."""
    svc = _svc(
        engine,
        result=_task_result(_fenced_block(summary=STALE_SUMMARY)),
    )
    _anchor(engine, lane_ref="job-lane")
    fences = Fences(engine, _cfg())
    admissible_before, _next, _view = fences.check_lane_window(KIND)
    assert admissible_before is False  # the standing anchor bars

    svc._check_lane_outcome()  # the settle releases it

    admissible_after, _next2, _view2 = fences.check_lane_window(KIND)
    assert admissible_after is True, "the released window did not re-open"
    # (The exponential deadline + the K2 row still gate the AUTOMATIC
    # retry — rule 6 alone is what the void re-opens.)


def test_no_regression_failed_lane_keeps_the_15min_backoff(engine):
    """A FAILED lane keeps the EXISTING settle: the K2 row is the 15-min
    post-void backoff, NOT the exponential deadline (the K2 contract).

    SYNC on purpose: the failed-lane branch alerts through ``_hand_off``
    (``asyncio.run`` on this thread) — inside an async test that fallback
    cannot run.
    """
    from daemon.services.disk_watchdog.fences import POST_VOID_BACKOFF_S

    svc = _svc(
        engine,
        result=None,
        job=_SettleJob(state="done", terminal_reason="failed"),
    )
    _anchor(engine, lane_ref="job-lane")
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "failed"
    until = storage.backoff_until(engine, svc.fences.population())
    assert until is not None
    # The failed-lane branch writes a TZ-AWARE stamp (existing shape) —
    # normalize to naive-UTC before the compare (the package posture).
    parsed = datetime.fromisoformat(until)
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    left = (parsed - datetime.fromisoformat(storage.now_iso())).total_seconds()
    assert 0 < left <= POST_VOID_BACKOFF_S + 5
    assert len(_settle_warnings(svc.alerter.emissions)) == 0


# ── settle-fix-v03317: stage-tree caller-side settle ────────────────────────


def test_stage_tree_lane_settles_productive_and_lifts_cap(engine):
    """A successful stage-tree close (wt-stage-close … bytes_freed=…)
    settles productive, resets the streak, and lifts the cap."""
    content = (
        "wt-stage-close: path=/home/nea/ensemble-src-wt-stage-v0.33.15 "
        "bytes_freed=1662836736\nregistry: before=61 after=60\n"
    )
    svc = _svc(engine, result=_task_result(content))
    population = svc.fences.population()
    _arm_cap(engine, population, streak=3)
    anchor_id = _anchor(engine, lane_ref="job-lane", kind="stage-tree")

    svc._check_lane_outcome()

    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0
    assert state.last_reclaimed_bytes == 1662836736

    # cap lifts (move the anchor out of the 24h window so rule 6
    # does not shadow the cap assertion)
    from sqlmodel import Session, select
    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor
    with Session(engine) as session:
        for a in session.exec(
            select(DiskWatchdogLaneAnchor).where(
                DiskWatchdogLaneAnchor.lane_ref == "job-lane"
            )
        ):
            a.dispatched_at = _past_naive_iso(hours=48.0)
            session.add(a)
        session.commit()
    state.next_auto_dispatch_at = _past_naive_iso()
    storage.write_lane_state(engine, state)
    decision = svc.fences.pre_dispatch(KIND, mode="auto", live_probe=lambda: [])
    assert decision.admissible is True, decision.reasons
    assert decision.void_streak_cap_engaged is False


def test_stage_tree_unknown_result_lane_still_settles_unknown(engine):
    """UNREADABLE result stays unknown even for a stage-tree-kind anchor."""
    svc = _svc(engine, result=None)
    anchor_id = _anchor(engine, lane_ref="job-lane", kind="stage-tree")
    svc._check_lane_outcome()
    state = lane_state.read_state(engine, svc.fences.population())
    assert state.last_outcome == "unknown"
    assert [r.id for r in _anchors_for(engine, "job-lane")] == [anchor_id]


def test_spacing_view_carries_void_streak_cap_fields(engine):
    svc = _svc(engine, result=None)
    population = svc.fences.population()
    view = svc._spacing_view(population)
    assert "void_streak_cap" in view
    assert "void_streak_cap_engaged" in view
    assert view["void_streak_cap"] == 3
    assert view["void_streak_cap_engaged"] is False

    _arm_cap(engine, population, streak=3)
    view2 = svc._spacing_view(population)
    assert view2["void_streak_cap"] == 3
    assert view2["void_streak_cap_engaged"] is True
