"""FIX-1b: the leg's parity + the typed removed-nothing outcome + the cap widening."""

from __future__ import annotations

import json
import time

import pytest

from daemon.services.disk_watchdog import lane_state, stage_tree_eligibility as elig
from daemon.services.disk_watchdog import stage_tree_leg as leg
from daemon.services.disk_watchdog.stage_tree_census import StageTreeCensus, StageTreeMember
from daemon.services.disk_watchdog.fences import Fences

# Reuse service-test helpers.
from tests.unit.services.disk_watchdog.test_self_check_void import (
    _svc, _anchor, _task_result, NOOP_THRESHOLD, _anchors_for,
)
from tests.unit.services.disk_watchdog.conftest import watchdog_config


# ── PARITY ─────────────────────────────────────────────────────────────────


def _inject_elig(monkeypatch, verdicts):
    members = tuple(
        elig.EligibilityMember(path=p, verdict=v, reason=f"gate:{v}", commit_age_h=68.0)
        for p, v in verdicts.items()
    )
    report = elig.EligibilityReport(
        members=members,
        seen_paths=frozenset(verdicts),
        error="",
        computed_at=time.time(),
    )
    monkeypatch.setattr(elig, "eligibility_cached", lambda *a, **k: report, raising=True)
    monkeypatch.setattr(elig, "eligibility", lambda *a, **k: report, raising=True)
    return report


def test_parity_documented_retire_makes_leg_retire(tmp_path, monkeypatch):
    p = "/tmp/fixture/wt-stage-old"
    census = StageTreeCensus(
        count=1,
        members=(StageTreeMember(path=p, tip="x" * 40, commit_age_h=68.0, tag="v0.32.139",
                                detached=True, sidecars=("a", "b"), aged=True),),
    )
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.stage_tree_census.census_stage_trees_safe",
        lambda *a, **k: census,
    )
    _inject_elig(monkeypatch, {p: "retire"})

    script = tmp_path / "scripts" / "maintenance" / "retire_stage_trees.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("# stub\n", encoding="utf-8")

    report = leg.dry_pass(tmp_path, census_file="")
    assert any(v.path == p and v.verdict == "retire" for v in report.verdicts), report.verdicts


def test_parity_mutation_divergence_red(tmp_path, monkeypatch):
    """Mutation: revert to executor core only (no eligibility) => RED."""
    p = "/tmp/fixture/wt-stage-old"
    census = StageTreeCensus(
        count=1,
        members=(StageTreeMember(path=p, tip="x" * 40, commit_age_h=68.0, tag="v0.32.139",
                                detached=True, sidecars=("a", "b"), aged=True),),
    )
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.stage_tree_census.census_stage_trees_safe",
        lambda *a, **k: census,
    )
    # eligibility says RETIRE
    _inject_elig(monkeypatch, {p: "retire"})
    # but executor core says REFUSE (simulated by stubbing run_retire_path)
    refuse_json = json.dumps({"apply": False, "keep": [], "refuse": [
        {"path": p, "verdict": "REFUSE", "reasons": ["successor-unproven"], "tag": "v0.32.139"}],
        "retire": []})
    monkeypatch.setattr(leg, "run_retire_path", lambda argv, script_path="": (refuse_json, "", 0))

    script = tmp_path / "scripts" / "maintenance" / "retire_stage_trees.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("# stub\n", encoding="utf-8")

    # With eligibility wired, leg says RETIRE (not the executor's refuse).
    report = leg.dry_pass(tmp_path, census_file="")
    assert any(v.path == p and v.verdict == "retire" for v in report.verdicts), report.verdicts


# ── removed-nothing outcome ────────────────────────────────────────────────


def test_removed_nothing_releases_anchor(engine):
    svc = _svc(engine, result=_task_result("removed-nothing"))
    anchor_id = _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()
    svc._check_lane_outcome()
    assert _anchors_for(engine, "job-lane") == []
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "removed-nothing"
    assert state.consecutive_noop_lanes == 1


def test_real_removal_keeps_anchor_productive(engine):
    # a productive result (bytes above threshold) keeps the anchor
    content = _task_result(json.dumps({"bytes_reclaimed": 2 * 1024 * 1024, "actions_taken": ["rm"]}))
    svc = _svc(engine, result=content)
    _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()
    svc._check_lane_outcome()
    assert _anchors_for(engine, "job-lane") != []
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "productive"


def test_plain_noop_keeps_anchor_and_feeds_cap(engine):
    # 0 bytes, no typed block => no-op, anchor KEPT
    content = _task_result(json.dumps({"bytes_reclaimed": 0, "actions_taken": ["none"]}))
    svc = _svc(engine, result=content)
    _anchor(engine, lane_ref="job-lane")
    population = svc.fences.population()
    svc._check_lane_outcome()
    assert _anchors_for(engine, "job-lane") != []
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "no-op"


# ── cap ────────────────────────────────────────────────────────────────────


def test_cap_mixed_kinds_refuses_fourth(engine):
    population = "host:/"
    # arm three mixed non-productive outcomes
    for i, outcome in enumerate(["no-op", "removed-nothing", "self-check-stop"]):
        lane_state.record_outcome(
            engine, population, f"lane-mixed-{i}", outcome, 0,
            noop_threshold_bytes=NOOP_THRESHOLD, base_s=3600, cap_s=21600, min_spacing_s=900,
        )
    state = lane_state.read_state(engine, population)
    # move deadline into the past
    from datetime import datetime, timedelta, timezone
    state.next_auto_dispatch_at = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)).isoformat()
    from daemon.services.disk_watchdog import storage
    storage.write_lane_state(engine, state)

    fences = Fences(engine, watchdog_config(void_streak_cap=3))
    # population may differ; use fences.population
    pop = fences.population()
    # re-arm on fences population
    for i, outcome in enumerate(["no-op", "removed-nothing", "self-check-stop"]):
        lane_state.record_outcome(
            engine, pop, f"lane-mixed2-{i}", outcome, 0,
            noop_threshold_bytes=NOOP_THRESHOLD, base_s=3600, cap_s=21600, min_spacing_s=900,
        )
    st = lane_state.read_state(engine, pop)
    st.next_auto_dispatch_at = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)).isoformat()
    storage.write_lane_state(engine, st)

    decision = fences.pre_dispatch("disk-cleanup", mode="auto", live_probe=lambda: [])
    assert decision.admissible is False
    assert decision.void_streak_cap_engaged is True


def test_self_check_stop_tests_still_pass_placeholder():
    # regression guard: ensure OUTCOMES contains removed-nothing
    assert "removed-nothing" in lane_state.OUTCOMES
