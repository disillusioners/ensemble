"""Mutation pin for satellites roll silent-exit (M1-M4).

Self-contained: builds a minimal SatelliteEnsureDeps fake bundle inline so it
runs under PYTHONPATH=/tmp/mut (overlay copy of daemon/) without the worktree's
test helpers. Each test asserts the FIXED behavior; a mutation that restores
the old silent shape makes the corresponding test RED.
"""

from __future__ import annotations

import asyncio
import json
import logging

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
        res = asyncio.get_event_loop().run_until_complete(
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

    res = asyncio.get_event_loop().run_until_complete(
        EN.satellite_ensure(
            repo=repo, manifest=manifest, env_name="dev-fenced-rig", main_port=18080,
            install_dir="/r", execstart=("/r/ensemble-prod", "satellite-exec"),
            env_token="dev-fenced-rig", platform="linux", deps=deps,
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

    res = asyncio.get_event_loop().run_until_complete(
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
