"""Mutation pin for satellites roll silent-exit (M1-M4, M20-M22).

Self-contained: builds a minimal SatelliteEnsureDeps fake bundle inline so it
runs under PYTHONPATH=/tmp/mut (overlay copy of daemon/) without the worktree's
test helpers. Each test asserts the FIXED behavior; a mutation that restores
the old silent shape makes the corresponding test RED.

NOTE (2026-12-22): the M28-M30 legs of the iteration-002 pass do NOT live
here — they run the IN-TREE unit pins (tests/unit/satellites/test_ensure.py
and test_refusals.py) against the overlay, because the behaviours they pin
(the roll path's loudness, the shared alarm set, the refusal-vocabulary
closure) are asserted in the unit suite, not in this self-contained file.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

import pytest

from daemon.repositories.satellites.models import (
    OUTCOME_ENSURE_EXCEPTION,
    OUTCOME_START_FAILED_UNIT_BUSY,
    OUTCOME_STARTED_LOST_RACE,
)
from daemon.satellites import ensure as EN
from daemon.satellites import start_unit as SU
from daemon.satellites import backoff as BK


def _probe(living=True):
    from daemon.satellites import probe as PR
    return PR.ProbeResult(living=living, status_code=200 if living else None, body={"status": "ok"} if living else None, attempts=1, detail="living" if living else "refused")


def _snapshot(pid=4242):
    from daemon.satellites import port_ops as PO
    return PO.OccupantSnapshot(pid=pid, starttime=1234, exe="/r/releases/v-old/ensemble-prod", cwd="/r", inode="999", attribution_raw="/r", attribution_root_normalised="/r", cgroup_leaf="x", cmdline_sha256="0"*64, argv0="ensemble-prod")


def _occupancy(holder=None):
    from daemon.satellites import port_ops as PO
    h = holder or _snapshot()
    return PO.OccupancyResult(tables_state="ok", inodes=frozenset({h.inode}), holders=(h,), holders_unresolvable=False, detail="fake")


class _Rec:
    def __init__(self):
        self.events = []

    def add(self, name, payload=None):
        self.events.append((name, payload))

    def names(self):
        return [n for n, _ in self.events]


def _make_deps(rec, *, start_fn, query_state_fn, alarm_sink):
    from daemon.satellites import ensure as EN
    from daemon.satellites import identity as ID
    from daemon.satellites import manifest as M
    from daemon.satellites import port_ops as PO
    from daemon.satellites import refusals as RF
    from daemon.satellites import start_unit as SU
    from daemon.satellites import version as V

    SELF = "/r"
    TOKEN = "dev-fenced-rig"
    FENCED = M.fenced_rig_manifest() if hasattr(M, "fenced_rig_manifest") else None

    def probe_fn(bind_host, bind_port, **kw):
        rec.add("probe", None)
        return _probe(True)

    def occupants_fn(proc_root="/proc", port=0, exclude_pid=None):
        rec.add("occupants", port)
        return _occupancy()

    def version_fn(pid, **kw):
        return V.VersionVerdict(state="different", release="v-old", satellite_exe="x", corroboration="consistent", detail="fake")

    def kingdom_info_fn():
        return "v-new", "/r/releases/v-new", 1000.0

    async def terminate_fn(occupancy, **kw):
        rec.add("terminate", kw.get("port"))
        from daemon.satellites import port_ops as PO
        return PO.TerminationResult("killed", "fake", [{"step": "SIGTERM"}])

    async def reset_fn(unit_name):
        rec.add("reset", unit_name)
        return True

    async def alarm_fn(outcome, detail):
        rec.add("alarm", (outcome, detail))
        alarm_sink.append(outcome)

    def linger_fn():
        rec.add("linger", None)
        return "yes"

    def arm_supported_fn(platform_name):
        return str(platform_name).startswith("linux")

    def legacy_check_fn(*, self_env=None, **kw):
        from daemon.satellites.refusals import Refusal
        rec.add("legacy-check", self_env)
        return Refusal(refused=False, code=None, detail="fake legacy absent")

    def execstart_builder(**kw):
        return SU.ArgvPlan(argv=["systemd-run", "--user", "--", "ensemble-prod"], disclosure={"unit_name": "u"})

    async def inline_to_thread(fn, *a, **k):
        return fn(*a, **k)

    from daemon.satellites import ensure as EN
    import dataclasses

    deps = EN.SatelliteEnsureDeps(
        arm_supported_fn=arm_supported_fn,
        gate_fn=lambda: ID.GateResult(armed=True, reasons=(), env_name=TOKEN, env_source="explicit", install_root=SELF, release_dir="/r/releases/v-new", release_version="v-new", detail="fake gate"),
        probe_fn=probe_fn,
        occupants_fn=occupants_fn,
        version_fn=version_fn,
        kingdom_info_fn=kingdom_info_fn,
        start_fn=start_fn,
        query_state_fn=query_state_fn,
        reset_fn=reset_fn,
        terminate_fn=terminate_fn,
        classify_fn=PO.classify_occupant,
        refusal_fn=lambda **kw: RF.Refusal(refused=False, code=None, detail="fake ok"),
        legacy_check_fn=legacy_check_fn,
        execstart_builder=execstart_builder,
        linger_fn=linger_fn,
        uid_fn=lambda: 1000,
        alarm_fn=alarm_fn,
        to_thread=inline_to_thread,
    )
    return deps


import daemon.satellites.identity as ID
import daemon.satellites.manifest as M


# M1: peer-verified lost-race must emit an outcome log line (emitter present).
def test_m1_emitter_present(caplog):
    import asyncio
    rec = _Rec()
    alarms = []

    async def start_fn(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="collision")

    async def q(unit_name):
        return SU.UnitState(found=True, active_state="active", main_pid=7777, fragment_path=None, transient=None)

    deps = _make_deps(rec, start_fn=start_fn, query_state_fn=q, alarm_sink=alarms)
    # make occupants return holder with pid 7777
    holder = _snapshot(7777)
    deps.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: _occupancy(holder)
    deps.probe_fn = lambda bind_host, bind_port, **kw: _probe(True)
    # force version different
    deps.version_fn = lambda pid, **kw: __import__("daemon.satellites.version", fromlist=["x"]).VersionVerdict(state="different", release="v-old", satellite_exe="x", corroboration="consistent", detail="fake")

    async def main():
        repo = None
        # use a recording repo
        return None

    # Use EN's RecordingRepo equivalent: a minimal list-based repo
    class RRepo:
        def __init__(self):
            self.rows = []

        def commit(self, row):
            self.rows.append(row)
            return 1

        def commit_kill_pending(self, row):
            assert row.outcome == "kill-pending"
            return self.commit(row)

        def outcomes(self):
            return [r.outcome for r in self.rows]

    repo = RRepo()
    from daemon.repositories.satellites.models import SatelliteAuditEvent
    # monkeypatch EN._Auditor? It uses repo.commit. Fine.

    lg = logging.getLogger("daemon.satellites.ensure")
    with caplog.at_level(logging.WARNING, logger="daemon.satellites.ensure"):
        res = asyncio.run(
            EN.satellite_ensure(
                repo=repo, manifest=__import__("daemon.satellites.manifest", fromlist=["x"]).fenced_rig_manifest()
                if hasattr(__import__("daemon.satellites.manifest", fromlist=["x"]), "fenced_rig_manifest")
                else None,
                env_name="dev-fenced-rig", main_port=18080, install_dir="/r",
                execstart=("/r/ensemble-prod", "satellite-exec"), env_token="dev-fenced-rig",
                platform="linux", deps=deps,
            )
        )
    assert any(getattr(r, "outcome", None) == OUTCOME_STARTED_LOST_RACE for r in repo.rows), "emitter row missing (M1)"
    assert any("satellite ensure outcome=started:lost-race" in r.getMessage() for r in caplog.records), "emitter log missing (M1)"


# M2: raising query_state_fn must NOT be a silent END.
def test_m2_raising_query_loud():
    import asyncio
    rec = _Rec()
    alarms = []

    async def start_fn(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="collision")

    async def q(unit_name):
        raise RuntimeError("systemctl exploded")

    deps = _make_deps(rec, start_fn=start_fn, query_state_fn=q, alarm_sink=alarms)
    deps.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: _occupancy()

    class RRepo:
        def __init__(self):
            self.rows = []

        def commit(self, row):
            self.rows.append(row)
            return 1

        def commit_kill_pending(self, row):
            return self.commit(row)

    repo = RRepo()
    import daemon.satellites.manifest as M
    manifest = M.fenced_rig_manifest() if hasattr(M, "fenced_rig_manifest") else None

    # A tight in-roll retry budget: the collision NEVER clears, so the verdict
    # is the same — but the DEFAULT budget would sleep ~20s per run and this
    # pin file is executed ~15 times by the mutation pack.
    params = BK.RollRetryParams(
        base_delay_s=0.01, per_wait_cap_s=0.02, total_cap_s=0.05, max_attempts=3
    )

    res = asyncio.run(
        EN.satellite_ensure(
            repo=repo, manifest=manifest, env_name="dev-fenced-rig", main_port=18080,
            install_dir="/r", execstart=("/r/ensemble-prod", "satellite-exec"),
            env_token="dev-fenced-rig", platform="linux", deps=deps,
            roll_retry=params,
        )
    )
    assert res.outcome == OUTCOME_START_FAILED_UNIT_BUSY, f"expected unit-busy, got {res.outcome}"
    assert alarms, "no alarm fired (M2)"


# M3: done-callback registration must be present in api.py source.
def test_m3_done_callback_registered():
    import importlib.util
    import os
    # The pin runs with cwd=overlay and PYTHONPATH=overlay. Read the overlay's
    # api.py SOURCE without importing daemon.api (its module level builds the app).
    spec = importlib.util.find_spec("daemon")
    pkg_dir = os.path.dirname(os.path.abspath(spec.origin))
    src = open(os.path.join(pkg_dir, "api.py")).read()
    # The registration must be a REAL statement, not commented/guarded away:
    # a line that starts (after indentation) with the call itself.
    real_calls = [
        ln for ln in src.splitlines()
        if ln.strip().startswith("_sat_task.add_done_callback(")
    ]
    assert real_calls, "done-callback registration removed (M3)"
    assert "ensure_task_done_callback" in src, "done-callback helper reference removed (M3)"


# M4: retry cap must be honored (no unbounded loop).
def test_m4_retry_cap_honored():
    import asyncio
    rec = _Rec()
    alarms = []
    starts = {"n": 0}

    class _CapBreach(RuntimeError):
        pass

    async def start_fn(plan):
        starts["n"] += 1
        rec.add("start", plan.argv)
        if starts["n"] > 50:
            # The pin's OWN hard stop: an uncapped retry loop would otherwise
            # grow the ensure's attempt ledger without bound (OOM).
            raise _CapBreach(f"start called {starts['n']} times - retry loop is unbounded")
        return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="collision")

    async def q(unit_name):
        # never unloads
        return SU.UnitState(found=True, active_state="active", main_pid=None)

    deps = _make_deps(rec, start_fn=start_fn, query_state_fn=q, alarm_sink=alarms)
    deps.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: _occupancy()

    class RRepo:
        def __init__(self):
            self.rows = []

        def commit(self, row):
            self.rows.append(row)
            return 1

        def commit_kill_pending(self, row):
            return self.commit(row)

    repo = RRepo()
    import daemon.satellites.manifest as M
    manifest = M.fenced_rig_manifest() if hasattr(M, "fenced_rig_manifest") else None
    params = BK.RollRetryParams(
        base_delay_s=0.01, per_wait_cap_s=0.02, total_cap_s=0.05, max_attempts=3
    )

    res = asyncio.run(
        EN.satellite_ensure(
            repo=repo, manifest=manifest, env_name="dev-fenced-rig", main_port=18080,
            install_dir="/r", execstart=("/r/ensemble-prod", "satellite-exec"),
            env_token="dev-fenced-rig", platform="linux", deps=deps,
            roll_retry=params,
        )
    )
    assert res.outcome == OUTCOME_START_FAILED_UNIT_BUSY, f"expected unit-busy, got {getattr(res,'outcome',None)}"
    assert starts["n"] <= params.max_attempts, (
        f"start attempts {starts['n']} exceeded max_attempts={params.max_attempts} (M4)"
    )


# ───────────────────────────────────────────────────────────────────────────
# G1 LOG-HALF (M20) + DD6 (M21/M22) — the pins this amendment adds.
#
# G1's contract is "every exit emits an outcome LOG LINE **and** an audit
# row". The audit half was pinned by M1-M4; the LOG half was NOT — a mutant
# that dropped the emitter's log call still passed every audit pin. M20
# drops that log call; M21 drops the DD6 unit half of the `started:ok` gate
# on the ROLL path; M22 restores the "an absent `replacement_verified` key
# IS a proof" default.
# ───────────────────────────────────────────────────────────────────────────
class _RRepo:
    """A recording repo (rows only) — the same shape the M1-M4 pins use."""

    def __init__(self):
        self.rows = []

    def commit(self, row):
        self.rows.append(row)
        return 1

    def commit_kill_pending(self, row):
        return self.commit(row)

    def commit_start_pending(self, row):
        return self.commit(row)

    def outcomes(self):
        return [r.outcome for r in self.rows]


def _manifest():
    import daemon.satellites.manifest as M

    return M.fenced_rig_manifest() if hasattr(M, "fenced_rig_manifest") else None


def _outcome_log_lines(caplog):
    return [
        r.getMessage()
        for r in caplog.records
        if "satellite ensure outcome=" in r.getMessage()
    ]


def _assert_outcome_log_line(caplog, outcome):
    prefix = f"satellite ensure outcome={outcome}"
    hits = [m for m in _outcome_log_lines(caplog) if m.startswith(prefix)]
    assert hits, (
        f"no outcome LOG LINE for {outcome!r}; emitted: {_outcome_log_lines(caplog)!r}"
    )
    return hits[0]


def _run_ensure(deps, repo, roll_retry=None):
    import daemon.satellites.manifest as M

    manifest = _manifest()
    return asyncio.run(
        EN.satellite_ensure(
            repo=repo,
            manifest=manifest,
            env_name="dev-fenced-rig",
            main_port=18080,
            install_dir="/r",
            execstart=("/r/ensemble-prod", "satellite-exec"),
            env_token="dev-fenced-rig",
            platform="linux",
            deps=deps,
            roll_retry=roll_retry,
        )
    )


def _fast_roll_retry():
    """A tight in-roll retry budget — the mutation pack runs this pin many
    times; the DEFAULT budget would sleep ~20s per collision leg."""
    from daemon.satellites import backoff as BK

    return BK.RollRetryParams(
        base_delay_s=0.01, per_wait_cap_s=0.02, total_cap_s=0.05, max_attempts=3
    )


def test_m20_outcome_log_line_emitted_for_terminal_outcomes(caplog):
    """G1 LOG-HALF: a terminal SUCCESS, a terminal FAILURE and a REFUSAL each
    emit the OUTCOME LOG LINE (not only the audit row)."""
    from daemon.satellites import start_unit as SU

    # --- terminal success: `started:ok` (cold path, no port holder) ---
    rec = _Rec()
    alarms = []

    async def start_ok(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=True, returncode=0)

    async def q_active(unit_name):
        return SU.UnitState(found=True, active_state="active", main_pid=7777)

    deps = _make_deps(rec, start_fn=start_ok, query_state_fn=q_active, alarm_sink=alarms)
    deps.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: _occupancy(())
    # the FIRST probe says "not living" (⇒ the cold start branch), the wait
    # loop's probe says "living" (⇒ the terminal).
    probes = [False, True]

    def probe_seq(bind_host, bind_port, **kw):
        living = probes.pop(0) if len(probes) > 1 else probes[0]
        return _probe(living)

    deps.probe_fn = probe_seq
    repo = _RRepo()
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        res = _run_ensure(deps, repo)
    assert res.outcome == "started:ok", f"expected started:ok, got {res.outcome}"
    _assert_outcome_log_line(caplog, "started:ok")

    # --- terminal failure: `start-failed:unit-busy` (the ghost collision) ---
    rec2 = _Rec()
    alarms2 = []

    async def start_busy(plan):
        rec2.add("start", plan.argv)
        return SU.StartCall(ok=False, refused_reason="already-exists", returncode=1, stderr="collision")

    async def q_never_unloads(unit_name):
        return SU.UnitState(found=True, active_state="active", main_pid=None)

    deps2 = _make_deps(rec2, start_fn=start_busy, query_state_fn=q_never_unloads, alarm_sink=alarms2)
    deps2.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: _occupancy(())
    probes2 = [False, True]

    def probe_seq2(bind_host, bind_port, **kw):
        living = probes2.pop(0) if len(probes2) > 1 else probes2[0]
        return _probe(living)

    deps2.probe_fn = probe_seq2
    repo2 = _RRepo()
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        res2 = _run_ensure(deps2, repo2, roll_retry=_fast_roll_retry())
    assert res2.outcome == "start-failed:unit-busy", f"expected unit-busy, got {res2.outcome}"
    _assert_outcome_log_line(caplog, "start-failed:unit-busy")

    # --- refusal: `refused-version-unestablished` (unresolvable occupancy) ---
    rec3 = _Rec()
    alarms3 = []

    async def start_ok3(plan):
        rec3.add("start", plan.argv)
        return SU.StartCall(ok=True, returncode=0)

    deps3 = _make_deps(rec3, start_fn=start_ok3, query_state_fn=q_active, alarm_sink=alarms3)
    from daemon.satellites import port_ops as PO

    deps3.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: PO.OccupancyResult(
        tables_state="ok", inodes=frozenset(), holders=(), holders_unresolvable=True, detail="fake unreadable"
    )
    repo3 = _RRepo()
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        res3 = _run_ensure(deps3, repo3)
    assert res3.outcome == "refused-version-unestablished", f"expected refusal, got {res3.outcome}"
    _assert_outcome_log_line(caplog, "refused-version-unestablished")


def test_m21_dd6_roll_started_ok_requires_the_unit_half():
    """DD6: the ROLL path may only land `started:ok` when the unit half of
    the tuple holds (unit ACTIVE + live MainPID) AND the E13 re-verify PROVED
    the replacement. A roll whose unit has no live MainPID lands
    `started:unhealthy-after-bound` — never `started:ok`."""
    from daemon.satellites import start_unit as SU
    from daemon.satellites import version as V

    rec = _Rec()
    alarms = []

    async def start_ok(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=True, returncode=0)

    async def q_no_mainpid(unit_name):
        return SU.UnitState(found=True, active_state="active", main_pid=0)

    deps = _make_deps(rec, start_fn=start_ok, query_state_fn=q_no_mainpid, alarm_sink=alarms)
    old = _snapshot(8888)
    fresh = _snapshot(9998)
    occs = [_occupancy(old), _occupancy(fresh)]
    deps.occupants_fn = lambda proc_root="/proc", port=0, exclude_pid=None: (
        occs.pop(0) if len(occs) > 1 else occs[0]
    )

    def version_fn(pid, **kw):
        old_side = int(pid) == 8888
        return V.VersionVerdict(
            state="different" if old_side else "same",
            release="v-old" if old_side else "v-new",
            satellite_exe="x",
            corroboration="consistent",
            detail="fake",
        )

    deps.version_fn = version_fn
    repo = _RRepo()
    res = _run_ensure(deps, repo)
    assert res.outcome != "started:ok", (
        "the roll landed started:ok with an UNVERIFIED unit half (DD6)"
    )
    assert res.outcome == "started:unhealthy-after-bound", f"got {res.outcome}"
    detail = json.loads(repo.rows[-1].detail)
    assert detail["dd6"]["unit_active"] is False
    assert detail["replacement_verified"] is True


def test_m22_absent_replacement_verified_key_is_not_a_proof():
    """DD6: an `ok_extra` hook that returns NO `replacement_verified` key has
    proven NOTHING — the row may never claim a verification that did not
    happen."""
    from daemon.satellites import manifest as M
    from daemon.satellites import start_unit as SU

    rec = _Rec()
    alarms = []
    repo = _RRepo()

    async def start_ok(plan):
        rec.add("start", plan.argv)
        return SU.StartCall(ok=True, returncode=0)

    async def q_active(unit_name):
        return SU.UnitState(found=True, active_state="active", main_pid=7777)

    deps = _make_deps(rec, start_fn=start_ok, query_state_fn=q_active, alarm_sink=alarms)
    manifest = _manifest()
    auditor = EN._Auditor(
        repo,
        manifest=manifest,
        env_name="dev-fenced-rig",
        env_source="explicit",
        install_root="/r",
    )
    alarm_calls = []

    async def alarm(outcome, **detail):
        alarm_calls.append((outcome, detail))

    async def ok_extra():
        return {"new_listener_release": "v-new"}  # NO replacement_verified key

    outcome, detail = asyncio.run(
        EN._start_and_wait(
            auditor=auditor,
            deps=deps,
            deployment=M.FENCED_DEPLOYMENT,
            env_token="dev-fenced-rig",
            unit_name="ensemble-satellite-views@dev-fenced-rig.service",
            execstart=("/r/ensemble-prod", "satellite-exec"),
            install_dir="/r",
            manifest=manifest,
            health=manifest.health,
            wait_s=3.0,
            interval_s=1.0,
            clock=time.monotonic,
            sleep=asyncio.sleep,
            probe_detail="living",
            alarm=alarm,
            ok_extra=ok_extra,
            proc_root="/proc",
            exclude_pid=0,
            roll_generation=None,
            roll_retry=None,
        )
    )
    assert outcome != "started:ok", (
        "an absent `replacement_verified` key was read as a PROOF (DD6)"
    )
    assert outcome == "started:unhealthy-after-bound", f"got {outcome}"
    assert detail["replacement_verified"] is False
