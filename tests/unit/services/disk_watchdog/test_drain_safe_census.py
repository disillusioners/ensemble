"""FIX-1a: the DRAIN-SAFE census + THE ONE eligibility call.

WHAT THESE TESTS PIN
=====================
* the published count is the DRAINABLE count — ONLY the close gate's own
  RETIRE verdict counts (a KEEP/REFUSE member is RECORDED, never
  counted);
* every aged member KEEP/REFUSE => ``work_due`` is FALSE and the timer
  path REFUSES (no dispatch, no mint, no anchor);
* one RETIRE-eligible member => ``work_due`` is TRUE;
* the refusal NOTICE fires ONCE per (path, verdict) and re-notices on a
  verdict CHANGE;
* the eligibility verdict is CACHED — a second call inside the TTL does
  NOT re-run the gate's classify, and a cache MISS never blocks the
  tick (the refresh runs out of band);
* the NAME-COUNT regression pin — a class member whose registration name
  does NOT carry its version IS counted (the class is content-defined);
* THE MUTATION — reverting the eligibility filter (counting every aged
  member regardless of the verdict) turns the all-refused case RED.

HERMETICITY
===========
No DB, no network, and the host at ``/home/nea`` is NEVER touched: the
fixture repo lives in ``tmp_path`` and the close gate's verdict is
INJECTED at the ONE seam (``stage_tree_eligibility.eligibility_cached``).
The real gate is exercised only by the live-host probe the developer
runs by hand (never from a unit test).
"""

from __future__ import annotations

import subprocess
import time

import pytest

from daemon.services.disk_watchdog import stage_tree_eligibility as elig
from daemon.services.disk_watchdog import stage_tree_census as census_mod
from daemon.services.disk_watchdog.stage_tree_census import (
    StageTreeCensus,
    StageTreeRefusal,
    census_stage_trees,
)

from .conftest import FakeJobQueueService
from .test_run_now import STUB_QUIET, _cfg, _service, _stub_statvfs


# ── the fixture (a throwaway repo with detached stage trees) ─────────────


def _git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _make_repo(tmp_path):
    """A throwaway repo with one release tag (the class's anchor)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    (repo / "README").write_text("hi")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "v0.32.139")
    return repo


def _add_stage_tree(repo, name, tag="v0.32.139"):
    """A DETACHED worktree carrying BOTH build-provenance sidecars.

    That is the class predicate (content-defined) — the NAME is a hint,
    never the definition, so the fixture may use any name (including one
    without a version in it).
    """
    path = repo.parent / name
    _git(repo, "worktree", "add", "-q", "--detach", str(path), tag)
    (path / "dist").mkdir(parents=True, exist_ok=True)
    (path / "dist/ensemble-prod.build-provenance.json").write_text("{}")
    (path / "frontend/dist/frontend/browser").mkdir(parents=True, exist_ok=True)
    (
        path / "frontend/dist/frontend/browser/index.html.build-provenance.json"
    ).write_text("{}")
    return path


def _aged_now():
    """A clock 25 h ahead — every fixture member is past the 24 h floor."""
    return int(time.time()) + 25 * 3600


def _inject_gate(monkeypatch, verdicts, reasons=None):
    """INJECT the close gate's verdict at the ONE seam.

    ``verdicts`` maps a member path to its gate verdict (retire | keep |
    refuse). The census reads the verdict through
    ``stage_tree_eligibility.eligibility_cached`` — the same seam
    production uses (the cached, never-blocking read).
    """
    reasons = reasons or {}

    def _member(path, verdict):
        reason = reasons.get(path, f"gate:{verdict}")
        return elig.EligibilityMember(
            path=path,
            verdict=verdict,
            reason=reason,
            reasons=(reason,),
            commit_age_h=99.6,
        )

    members = tuple(
        _member(path, verdict) for path, verdict in verdicts.items()
    )
    report = elig.EligibilityReport(
        members=members,
        seen_paths=frozenset(verdicts),
        error="",
        computed_at=time.time(),
    )
    monkeypatch.setattr(
        elig, "eligibility_cached", lambda *a, **k: report, raising=True
    )
    return report


def _stub_census(svc, res):
    """Pin the census on the service (the same seam the tests use)."""
    svc._stage_tree_census = lambda: res  # type: ignore[assignment]
    svc._last_stage_tree_census = res
    return res


# ── the drain-safe count ────────────────────────────────────────────────


def test_count_is_drainable_only(tmp_path, monkeypatch):
    """2 RETIRE + 1 KEEP + 1 REFUSE => count 2, and the other two are
    RECORDED with their verdict + the gate's reason."""
    repo = _make_repo(tmp_path)
    p139 = _add_stage_tree(repo, "wt-stage-v0.32.139")
    p141 = _add_stage_tree(repo, "wt-stage-v0.32.141")
    p143 = _add_stage_tree(repo, "wt-stage-v032143")
    p144 = _add_stage_tree(repo, "wt-stage-v032144")
    _inject_gate(
        monkeypatch,
        {
            str(p139): "retire",
            str(p141): "retire",
            str(p143): "keep",
            str(p144): "refuse",
        },
        reasons={
            str(p143): "keep-role:in-pipeline",
            str(p144): "dirty=3",
        },
    )

    res = census_stage_trees(repo_root=repo, now=_aged_now())

    assert res.count == 2, "only the gate's RETIRE verdicts count"
    assert res.aged_count == 4
    refused = {r.path: r for r in res.refused}
    assert set(refused) == {str(p143), str(p144)}
    assert refused[str(p143)].verdict == "keep"
    assert refused[str(p143)].reason == "keep-role:in-pipeline"
    assert refused[str(p144)].verdict == "refuse"
    assert refused[str(p144)].reason == "dirty=3"
    assert refused[str(p143)].commit_age_h > 24.0


def test_the_count_never_uses_the_age_alone(tmp_path, monkeypatch):
    """An aged member with NO verdict is not drainable (fail closed)."""
    repo = _make_repo(tmp_path)
    _add_stage_tree(repo, "wt-stage-v0.32.139")
    _inject_gate(monkeypatch, {})

    res = census_stage_trees(repo_root=repo, now=_aged_now())

    assert res.aged_count == 1
    assert res.count == 0
    assert len(res.refused) == 1


def test_name_count_regression_pin(tmp_path, monkeypatch):
    """A class member whose NAME does not carry its version IS counted.

    The live host carries ``wt-ram-guard-rederive-stage`` (v0.32.140) and
    the UNDOTTED ``wt-stage-v032145`` — a name-based count misses them.
    The class is CONTENT-DEFINED (detached + both sidecars), so they are
    members and they are counted.
    """
    repo = _make_repo(tmp_path)
    p_named = _add_stage_tree(repo, "wt-ram-guard-rederive-stage")
    p_undotted = _add_stage_tree(repo, "wt-stage-v032145")
    _inject_gate(
        monkeypatch,
        {str(p_named): "retire", str(p_undotted): "keep"},
        reasons={str(p_undotted): "keep-role:in-pipeline"},
    )

    res = census_stage_trees(repo_root=repo, now=_aged_now())

    member_paths = {m.path for m in res.members}
    assert str(p_named) in member_paths, "the version-less name was missed"
    assert str(p_undotted) in member_paths, "the undotted name was missed"
    # The drainable count follows the GATE's verdict, not the name.
    assert res.count == 1
    assert [r.path for r in res.refused] == [str(p_undotted)]


# ── work_due suppression (the livelock) ─────────────────────────────────


@pytest.mark.asyncio
async def test_all_refused_means_no_work_due_and_the_timer_refuses(
    engine, tmp_path, monkeypatch
):
    """Every aged member KEEP/REFUSE => work_due FALSE => the timer path
    REFUSES: no mint, no anchor, no lane, nothing dispatched."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    repo = _make_repo(tmp_path)
    p143 = _add_stage_tree(repo, "wt-stage-v032143")
    p144 = _add_stage_tree(repo, "wt-stage-v032144")
    _inject_gate(
        monkeypatch,
        {str(p143): "keep", str(p144): "refuse"},
        reasons={
            str(p143): "keep-role:in-pipeline",
            str(p144): "dirty=3",
        },
    )
    census = census_stage_trees(repo_root=repo, now=_aged_now())
    assert census.count == 0
    assert census.aged_count == 2

    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_census(svc, census)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["dispatched"] is False
    assert "no work due" in result["result"]
    assert result["verdict"]["level"] == "none"
    assert svc.evaluator.live_token_count() == 0
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_one_retire_eligible_means_work_due(engine, tmp_path, monkeypatch):
    """ONE drainable member => work_due TRUE => the timer path mints the
    work-due authorisation and the lane goes out."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    repo = _make_repo(tmp_path)
    p139 = _add_stage_tree(repo, "wt-stage-v0.32.139")
    p143 = _add_stage_tree(repo, "wt-stage-v032143")
    _inject_gate(
        monkeypatch,
        {str(p139): "retire", str(p143): "keep"},
        reasons={str(p143): "keep-role:in-pipeline"},
    )
    census = census_stage_trees(repo_root=repo, now=_aged_now())
    assert census.count == 1

    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_census(svc, census)

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["authorised_by"] == "work-due"
    assert result["verdict"]["work_due"] is True
    assert result["dispatched"] is True, result.get("refused")
    assert jobs.calls, "the work-due lane did not reach the queue"


# ── the refusal notice (once per path+verdict) ──────────────────────────


def _refusal(path, verdict, reason="gate:reason"):
    return StageTreeRefusal(
        path=path,
        verdict=verdict,
        reason=reason,
        commit_age_h=42.0,
        tip="deadbeef",
        tag="v0.32.143",
    )


def _notices(svc):
    return [
        emission
        for emission in getattr(svc.alerter, "emissions", [])
        if isinstance(emission.get("payload"), dict)
        and emission["payload"].get("verdict")
    ]


def test_the_refusal_notice_dedupes_per_path_and_verdict(engine, monkeypatch):
    """The notice fires ONCE per (path, verdict) across three ticks — and
    a VERDICT CHANGE re-notices."""
    svc = _service(
        engine,
        cfg=_cfg(stage_tree_repo="/tmp/elig-repo"),
        job_service=FakeJobQueueService(),
        live_rows=[],
    )
    census = StageTreeCensus(
        count=0,
        members=(),
        refused=(_refusal("/tmp/wt-a", "keep"),),
        enabled=True,
        aged_count=1,
    )
    # The census itself is stubbed (the real one would read the repo);
    # the SERVICE's notice path is the code under test.
    monkeypatch.setattr(
        census_mod, "census_stage_trees", lambda *a, **k: census, raising=True
    )

    for _ in range(3):
        svc._stage_tree_census()

    notices = _notices(svc)
    assert len(notices) == 1, "the notice repeated per tick"
    assert notices[0]["payload"]["path"] == "/tmp/wt-a"
    assert notices[0]["payload"]["verdict"] == "keep"

    # A VERDICT CHANGE is news: it re-notices (the same path, a new state).
    census2 = StageTreeCensus(
        count=0,
        members=(),
        refused=(_refusal("/tmp/wt-a", "refuse"),),
        enabled=True,
        aged_count=1,
    )
    monkeypatch.setattr(
        census_mod, "census_stage_trees", lambda *a, **k: census2, raising=True
    )
    svc._stage_tree_census()

    notices = _notices(svc)
    assert len(notices) == 2
    assert notices[-1]["payload"]["verdict"] == "refuse"


def test_the_default_is_inert(engine, monkeypatch):
    """``limits.disk_watchdog_stage_tree_repo`` UNSET => nothing fires:
    the census is DISABLED (count 0), no work is due, and ONE caution
    notice says so — the census is never pointed at an implicit repo."""
    svc = _service(engine, job_service=FakeJobQueueService(), live_rows=[])
    assert not str(getattr(svc.config, "stage_tree_repo", "") or "")
    monkeypatch.delenv("ENSEMBLE_STAGE_TREE_REPO", raising=False)

    def _boom(*_a, **_k):
        raise AssertionError("the census ran with the managed key UNSET")

    monkeypatch.setattr(census_mod, "census_stage_trees", _boom, raising=True)

    res = svc._stage_tree_census()

    assert res.count == 0
    assert res.enabled is False
    assert res.error, "the disabled census was silent"
    assert res.refused == ()
    # The per-tick path does NOT say it again (a config state is said
    # ONCE, at arm).
    assert _notices(svc) == []
    svc._notice_stage_tree_disabled()
    svc._notice_stage_tree_disabled()
    cautions = [
        emission
        for emission in getattr(svc.alerter, "emissions", [])
        if isinstance(emission.get("payload"), dict)
        and emission["payload"].get("error")
    ]
    assert len(cautions) == 1, "the inert notice was not exactly one"


# ── the cache ───────────────────────────────────────────────────────────


def test_the_second_call_inside_the_ttl_does_not_reclassify(monkeypatch):
    """The cached verdict is reused: the gate's classify runs ONCE."""
    elig.clear_cache()
    calls = {"n": 0}

    def _fake_classify(repo, install_root):
        calls["n"] += 1
        return elig.EligibilityReport(
            members=(
                elig.EligibilityMember(path="/tmp/wt-a", verdict="retire"),
            )
        )

    monkeypatch.setattr(elig, "_classify", _fake_classify)

    first = elig.eligibility("/tmp/elig-repo", install_root="/tmp/elig-install")
    second = elig.eligibility("/tmp/elig-repo", install_root="/tmp/elig-install")

    assert calls["n"] == 1, "the gate was re-run inside the TTL"
    assert first.from_cache is False
    assert second.from_cache is True
    assert second.drainable()

    # An EXPIRED cache re-classifies (the slow cadence is the refresh).
    elig.eligibility(
        "/tmp/elig-repo",
        install_root="/tmp/elig-install",
        now=time.time() + elig.TTL_S + 1,
    )
    assert calls["n"] == 2

    # A forced call always re-classifies.
    elig.eligibility(
        "/tmp/elig-repo", install_root="/tmp/elig-install", force=True
    )
    assert calls["n"] == 3
    elig.clear_cache()


def test_a_cache_miss_never_blocks_the_tick(tmp_path, monkeypatch):
    """The per-tick read NEVER waits for the gate: it returns at once and
    the refresh runs OUT OF BAND."""
    elig.clear_cache()
    repo = tmp_path / "repo"
    (repo / "scripts/maintenance").mkdir(parents=True)
    # The gate's file is present (so the out-of-band refresh may start);
    # the classify itself is stubbed, so the file is never executed.
    (repo / "scripts/maintenance/worktree_retire.py").write_text("# stub\n")

    def _slow_classify(repo_root, install_root):
        time.sleep(2.0)
        return elig.EligibilityReport(
            members=(
                elig.EligibilityMember(path="/tmp/wt-a", verdict="retire"),
            )
        )

    monkeypatch.setattr(elig, "_classify", _slow_classify)

    started = time.time()
    report = elig.eligibility_cached(str(repo))
    elapsed = time.time() - started

    assert elapsed < 1.0, "the tick waited for the gate's classify"
    assert report.error, "the cache miss was silent"
    assert report.stale is True
    assert report.drainable() == ()

    # The out-of-band refresh lands on its own.
    time.sleep(2.6)
    warmed = elig.eligibility_cached(str(repo))
    assert warmed.error == ""
    assert warmed.from_cache is True
    assert [m.path for m in warmed.drainable()] == ["/tmp/wt-a"]
    elig.clear_cache()


# ── the mutation ────────────────────────────────────────────────────────


def test_the_mutation_reverting_the_filter_goes_red(tmp_path, monkeypatch):
    """THE MUTATION: count every aged member regardless of the verdict.

    Under the mutant the all-refused case turns RED (the count is 2
    instead of 0, so ``work_due`` would be TRUE and the hourly row would
    wake for trees the gate will never release). The filter is
    load-bearing.
    """
    repo = _make_repo(tmp_path)
    p143 = _add_stage_tree(repo, "wt-stage-v032143")
    p144 = _add_stage_tree(repo, "wt-stage-v032144")
    _inject_gate(
        monkeypatch,
        {str(p143): "keep", str(p144): "refuse"},
        reasons={
            str(p143): "keep-role:in-pipeline",
            str(p144): "dirty=3",
        },
    )

    honest = census_stage_trees(repo_root=repo, now=_aged_now())
    assert honest.count == 0, "an all-refused class must not be work due"

    # THE MUTANT: the eligibility filter reverted (age alone counts).
    monkeypatch.setattr(
        census_mod, "_is_drainable", lambda verdict: True, raising=True
    )
    mutant = census_stage_trees(repo_root=repo, now=_aged_now())
    assert mutant.count == 2, "the mutant did not change the outcome"
    assert mutant.count != honest.count


# ── item-05: ENSEMBLE_STAGE_TREE_REPO env tier honouring ─────────────────


def test_stage_tree_census_disabled_when_managed_and_env_both_unset(engine, monkeypatch):
    """(a) managed key unset AND ENSEMBLE_STAGE_TREE_REPO unset →
    DISABLED, error string unchanged, count 0, enabled False (exactly as
    before)."""
    svc = _service(engine, job_service=FakeJobQueueService(), live_rows=[])
    assert not str(getattr(svc.config, "stage_tree_repo", "") or "")
    monkeypatch.delenv("ENSEMBLE_STAGE_TREE_REPO", raising=False)

    def _boom(*_a, **_k):
        raise AssertionError("the census ran with both tiers UNSET")

    monkeypatch.setattr(census_mod, "census_stage_trees", _boom, raising=True)

    res = svc._stage_tree_census()

    assert res.count == 0
    assert res.enabled is False
    assert res.error == (
        "stage-tree-repo-unset(the census is DISABLED — "
        "limits.disk_watchdog_stage_tree_repo is unset)"
    )


def test_stage_tree_census_runs_when_env_set_and_managed_unset(tmp_path, engine, monkeypatch):
    """(b) managed key unset AND ENSEMBLE_STAGE_TREE_REPO set to a
    throwaway fixture repo → the census RUNS (enabled, the fixture's
    count)."""
    repo = _make_repo(tmp_path)
    svc = _service(engine, job_service=FakeJobQueueService(), live_rows=[])
    assert not str(getattr(svc.config, "stage_tree_repo", "") or "")
    monkeypatch.setenv("ENSEMBLE_STAGE_TREE_REPO", str(repo))

    res = svc._stage_tree_census()

    assert res.enabled is True
    # a plain repo has no detached stage-tree worktrees → count 0, but
    # the census actually ran (enabled=True), unlike the disabled path.
    assert res.count == 0


def test_stage_tree_census_managed_key_set_unchanged(tmp_path, engine, monkeypatch):
    """(c) managed key set → unchanged (the managed repo is used)."""
    repo = _make_repo(tmp_path)
    svc = _service(engine, job_service=FakeJobQueueService(), live_rows=[], cfg=_cfg(stage_tree_repo=str(repo)))
    # env points somewhere bogus; managed key must still win.
    monkeypatch.setenv("ENSEMBLE_STAGE_TREE_REPO", "/definitely/not/a/repo")

    res = svc._stage_tree_census()

    assert res.enabled is True
