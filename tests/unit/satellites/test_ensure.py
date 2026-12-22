"""Unit tests for the ensure orchestrator (``daemon.satellites.ensure``).

Every collaborator is INJECTED (``SatelliteEnsureDeps``): no real ``/proc``
read, no signal, no socket, no systemd, no DB. The audit repository is a
recording fake so the two contracts that matter are directly assertable:

* the ``kill-pending`` row is committed BEFORE any signal (and a failing
  write-ahead commit ⇒ NO signal), and
* every branch lands on exactly the documented outcome.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os

import pytest

from daemon.repositories.satellites.models import (
    OUTCOME_ENSURE_EXCEPTION,
    OUTCOME_ENSURE_INTERRUPTED,
    OUTCOME_KILLED,
    OUTCOME_KILL_PENDING,
    OUTCOME_KILL_PENDING_WRITE_FAILED,
    OUTCOME_LEFT_ALONE,
    OUTCOME_NO_OCCUPANT,
    OUTCOME_PORT_STILL_OCCUPIED,
    OUTCOME_REFUSED_FOREIGN,
    OUTCOME_REFUSED_LEGACY_VIEWS_UNIT,
    OUTCOME_REFUSED_VERSION_UNESTABLISHED,
    OUTCOME_SKIPPED_GATE,
    OUTCOME_STARTED_LOST_RACE,
    OUTCOME_STARTED_OK,
    OUTCOME_STARTED_UNHEALTHY,
    OUTCOME_START_FAILED_UNIT_BUSY,
    OUTCOME_START_PENDING,
    OUTCOME_START_REFUSED_UNIT_FRAGMENT,
    OUTCOME_UNATTRIBUTABLE,
    SatelliteAuditEvent,
)
from daemon.satellites import ensure as EN
from daemon.satellites import identity as ID
from daemon.satellites import manifest as M
from daemon.satellites import port_ops as PO
from daemon.satellites import probe as PR
from daemon.satellites import start_unit as SU
from daemon.satellites import version as V

FENCED = M.fenced_rig_manifest()
TOKEN = M.FENCED_DEPLOYMENT_NAME  # "dev-fenced-rig"
PORT = M.FENCED_BIND_PORT  # 19872
SELF_ROOT = "/fake/root"
RELEASE_DIR = f"{SELF_ROOT}/releases/v-new"
UNIT = f"ensemble-satellite-views@{TOKEN}.service"


# ── fakes ────────────────────────────────────────────────────────────────
class RecordingRepo:
    """Records (kind, row) in commit order; never touches a DB."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, SatelliteAuditEvent]] = []

    def commit(self, row: SatelliteAuditEvent) -> int:
        self.rows.append(("commit", row))
        return 1

    def commit_kill_pending(self, row: SatelliteAuditEvent) -> int:
        assert row.outcome == OUTCOME_KILL_PENDING
        self.rows.append(("kill-pending", row))
        return 1

    def commit_start_pending(self, row: SatelliteAuditEvent) -> int:
        assert row.outcome == OUTCOME_START_PENDING
        self.rows.append(("start-pending", row))
        return 1

    # helpers
    def outcomes(self) -> list[str]:
        return [row.outcome for _, row in self.rows]

    def only(self, outcome: str) -> SatelliteAuditEvent:
        matches = [row for _, row in self.rows if row.outcome == outcome]
        assert len(matches) == 1, f"expected exactly one {outcome!r}, got {self.outcomes()}"
        return matches[0]


class FailingPendingRepo(RecordingRepo):
    def commit_kill_pending(self, row: SatelliteAuditEvent) -> int:
        raise RuntimeError("audit db down")


class ZeroPendingRepo(RecordingRepo):
    """M24: the primitive RETURNS (no raise) but reports nothing written."""

    def commit_kill_pending(self, row: SatelliteAuditEvent) -> int:
        return 0


class Ticker:
    """Deterministic clock + sleep (the bounded-wait timing is injectable)."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        self.now += delay


def _probe(living: bool) -> PR.ProbeResult:
    return PR.ProbeResult(
        living=living,
        status_code=200 if living else None,
        body={"status": "ok"} if living else None,
        attempts=3 if not living else 1,
        detail="living" if living else "connection refused",
    )


def _snapshot(pid: int = 4242, attribution: str | None = SELF_ROOT, exe: str | None = None, inode: str = "999") -> PO.OccupantSnapshot:
    return PO.OccupantSnapshot(
        pid=pid,
        starttime=1234,
        exe=exe or f"{SELF_ROOT}/releases/v-old/ensemble-prod",
        cwd=SELF_ROOT,
        inode=inode,
        attribution_raw=attribution,
        attribution_root_normalised=attribution,
        cgroup_leaf=f"user.slice/user-1000.slice/user@1000.service/app.slice/{UNIT}",
        cmdline_sha256="0" * 64,
        argv0="ensemble-prod",
    )


def _occupancy(
    holders: tuple[PO.OccupantSnapshot, ...] = (),
    *,
    inodes: tuple[str, ...] | None = None,
    tables_state: str = "ok",
    unresolvable: bool = False,
) -> PO.OccupancyResult:
    if inodes is None:
        inodes = tuple(h.inode for h in holders if h.inode)
    return PO.OccupancyResult(
        tables_state=tables_state,
        inodes=frozenset(inodes),
        holders=holders,
        holders_unresolvable=unresolvable,
        detail="fake occupancy",
    )


def _gate(armed: bool = True, env_name: str | None = TOKEN) -> ID.GateResult:
    return ID.GateResult(
        armed=armed,
        reasons=() if armed else ("pytest-default-off",),
        env_name=env_name,
        env_source="explicit",
        install_root=SELF_ROOT,
        release_dir=RELEASE_DIR,
        release_version="v-new",
        detail="fake gate",
    )


class Recorder:
    """Collects side-effect events (probe / terminate / start / alarm)."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []

    def add(self, name: str, payload: object = None) -> None:
        self.events.append((name, payload))

    def names(self) -> list[str]:
        return [name for name, _ in self.events]


def make_deps(
    rec: Recorder,
    *,
    gate=None,
    living_flags=(False,),
    occupancy: PO.OccupancyResult | None = None,
    termination_outcome: str = "killed",
    start_call: SU.StartCall | None = None,
    unit_states=(SU.UnitState(found=True, active_state="active", main_pid=9999),),
    version_state: str = "same",
    kingdom_release: str | None = "v-new",
    version_release: str | None = "v-new",
    version_by_pid: dict | None = None,
    raise_cancel_in_terminate: bool = False,
    classify=None,
    linger: str | None = "yes",
    uid: int | None = None,
) -> EN.SatelliteEnsureDeps:
    """A fully-injected dependency bundle for one scenario.

    ``uid`` pins the G3 transient-root rule's uid (``/run/user/<uid>/…``);
    ``None`` leaves the production default (``os.getuid``).
    """
    probe_results = list(living_flags)
    occs = (
        list(occupancy)
        if isinstance(occupancy, (list, tuple))
        else [occupancy if occupancy is not None else _occupancy()]
    )
    states = list(unit_states)

    def probe_fn(bind_host, bind_port, **kwargs):
        rec.add("probe", (bind_host, bind_port, kwargs.get("attempts")))
        living = probe_results.pop(0) if len(probe_results) > 1 else probe_results[0]
        return _probe(living)

    def occupants_fn(proc_root="/proc", port=0, exclude_pid=None):
        rec.add("occupants", port)
        return occs.pop(0) if len(occs) > 1 else occs[0]

    def version_fn(pid, *, kingdom_release=None, release_mtime=None, proc_root="/proc", install_root=None):
        rec.add("version", pid)
        state, release = version_state, version_release
        if version_by_pid and int(pid) in version_by_pid:
            state, release = version_by_pid[int(pid)]
        return V.VersionVerdict(
            state=state,
            release=release,
            satellite_exe=f"/fake/x/releases/{release}/ensemble-prod",
            corroboration="consistent",
            detail="fake verdict",
        )

    def kingdom_info_fn():
        return kingdom_release, (f"{SELF_ROOT}/releases/{kingdom_release}" if kingdom_release else None), 1000.0

    async def terminate_fn(occupancy, **kwargs):
        rec.add("terminate", kwargs.get("port"))
        if raise_cancel_in_terminate:
            raise asyncio.CancelledError()
        return PO.TerminationResult(termination_outcome, "fake ladder", [{"step": "SIGTERM"}])

    async def start_fn(plan):
        rec.add("start", plan.argv)
        return start_call if start_call is not None else SU.StartCall(ok=True, returncode=0)

    async def query_state_fn(unit_name):
        rec.add("query", unit_name)
        return states.pop(0) if len(states) > 1 else states[0]

    async def reset_fn(unit_name):
        rec.add("reset", unit_name)
        return True

    async def alarm_fn(outcome, detail):
        rec.add("alarm", (outcome, detail))

    def linger_fn():
        # N8: the real default shells out to loginctl — tests inject this and
        # never execute it.
        rec.add("linger", None)
        return linger

    def arm_supported_fn(platform_name):
        return str(platform_name).startswith("linux")

    def legacy_check_fn(*, self_env=None, **kwargs):
        # PRE-CUTOVER guard seam: the DEFAULT unit-test answer is "absent /
        # not refused" (the fenced rig keeps producing started:ok); tests that
        # exercise the guard override this with a refusing fake. Recorded so a
        # test can prove the predicate was consulted (and with which env).
        from daemon.satellites.refusals import Refusal

        rec.add("legacy-check", self_env)
        return Refusal(refused=False, code=None, detail="fake legacy absent")

    def execstart_builder(**kwargs):
        return SU.ArgvPlan(argv=["systemd-run", "--user", "--", "ensemble-prod"], disclosure={"unit_name": UNIT})

    async def inline_to_thread(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    gate_fn = gate if gate is not None else (lambda: _gate())

    return EN.SatelliteEnsureDeps(
        arm_supported_fn=arm_supported_fn,
        gate_fn=gate_fn,
        probe_fn=probe_fn,
        occupants_fn=occupants_fn,
        version_fn=version_fn,
        kingdom_info_fn=kingdom_info_fn,
        start_fn=start_fn,
        query_state_fn=query_state_fn,
        reset_fn=reset_fn,
        terminate_fn=terminate_fn,
        classify_fn=classify if classify is not None else PO.classify_occupant,
        refusal_fn=lambda **kwargs: __import__(
            "daemon.satellites.refusals", fromlist=["x"]
        ).Refusal(refused=False, code=None, detail="fake ok"),
        legacy_check_fn=legacy_check_fn,
        execstart_builder=execstart_builder,
        linger_fn=linger_fn,
        uid_fn=(lambda pinned=uid: pinned) if uid is not None else os.getuid,
        alarm_fn=alarm_fn,
        to_thread=inline_to_thread,
    )


async def run_ensure(repo, rec, *, deps=None, manifest=FENCED, **kwargs):
    ticker = kwargs.pop("ticker", None) or Ticker()
    params = dict(
        repo=repo,
        manifest=manifest,
        env_name=TOKEN,
        main_port=18080,
        install_dir=SELF_ROOT,
        execstart=(f"{RELEASE_DIR}/ensemble-prod", "satellite-exec"),
        env_token=TOKEN,
        platform="linux",
        clock=ticker.clock,
        sleep=ticker.sleep,
        post_start_wait_s=kwargs.pop("post_start_wait_s", 3.0),
        poll_interval_s=kwargs.pop("poll_interval_s", 1.0),
        deps=deps if deps is not None else make_deps(rec),
    )
    params.update(kwargs)
    return await EN.satellite_ensure(**params)


# ── gate / platform branches ─────────────────────────────────────────────
async def test_platform_unsupported_skips_everything():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec)
    result = await run_ensure(repo, rec, deps=deps, platform="darwin")
    assert result.outcome == OUTCOME_SKIPPED_GATE
    assert result.armed is False
    assert repo.outcomes() == [OUTCOME_SKIPPED_GATE]
    row = repo.only(OUTCOME_SKIPPED_GATE)
    assert json.loads(row.detail)["platform"] == "darwin"
    assert rec.names() == []  # NC10: no probe, no signal, no unit


async def test_gate_unarmed_skips_with_reasons():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, gate=lambda: _gate(armed=False, env_name=None))
    result = await run_ensure(repo, rec, deps=deps, env_name=None)
    assert result.outcome == OUTCOME_SKIPPED_GATE
    assert repo.outcomes() == [OUTCOME_SKIPPED_GATE]
    detail = json.loads(repo.only(OUTCOME_SKIPPED_GATE).detail)
    assert detail["reasons"] == ["pytest-default-off"]
    assert rec.names() == []


async def test_gate_raises_fails_closed():
    def boom():
        raise RuntimeError("gate exploded")

    repo, rec = RecordingRepo(), Recorder()
    result = await run_ensure(repo, rec, deps=make_deps(rec, gate=boom), env_name=None)
    assert result.outcome == OUTCOME_SKIPPED_GATE
    detail = json.loads(repo.only(OUTCOME_SKIPPED_GATE).detail)
    assert "gate raised" in detail["error"]
    assert detail["reason"] == "gate-error"
    # X22 (2026-12-21): a gate that ERRORED is not an operator choice ⇒ the
    # row ALARMS (the loud signal). The fail-closed contract is unchanged:
    # no probe, no signal, no unit.
    assert "probe" not in rec.names()
    assert "start" not in rec.names()
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert OUTCOME_SKIPPED_GATE in alarm_outcomes


async def test_manifest_row_not_armed_skips():
    repo, rec = RecordingRepo(), Recorder()
    result = await run_ensure(repo, rec, deps=make_deps(rec), env_name="demo")
    assert result.outcome == OUTCOME_SKIPPED_GATE
    assert "manifest-row-missing" in json.loads(repo.only(OUTCOME_SKIPPED_GATE).detail)["reason"]


# ── refusal predicates ───────────────────────────────────────────────────
async def test_preprobe_refusal_passes_through():
    from daemon.satellites.refusals import Refusal

    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec)
    deps.refusal_fn = lambda **kwargs: Refusal(
        refused=True, code="refused-predicate:port-below-floor", detail="port 80"
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == "refused-predicate:port-below-floor"
    assert repo.outcomes() == ["refused-predicate:port-below-floor"]
    assert "probe" not in rec.names()


async def test_occupant_tables_unreadable_refuses():
    repo, rec = RecordingRepo(), Recorder()
    occ = _occupancy(tables_state="unreadable", inodes=("1",))
    result = await run_ensure(repo, rec, deps=make_deps(rec, occupancy=occ))
    assert result.outcome == "refused-predicate:occupant-tables-unreadable"
    assert rec.names().count("terminate") == 0


async def test_occupant_unresolvable_refuses():
    repo, rec = RecordingRepo(), Recorder()
    occ = _occupancy(inodes=("7",), unresolvable=True)
    result = await run_ensure(repo, rec, deps=make_deps(rec, occupancy=occ))
    assert result.outcome == "refused-predicate:occupant-unresolvable"
    assert rec.names().count("terminate") == 0


async def test_occupant_mixed_inode_unresolved_refuses():
    # W1: one LISTEN inode resolved + one UNRESOLVED ⇒ REFUSE (never start into
    # a half-occupied port). `unresolved_inodes` (the field B appends) is honored
    # even when the pre-B `holders_unresolvable` boolean is still False — the
    # code reads BOTH via `_get` defaults so it is correct before AND after B.
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT, inode="999")
    mixed = {
        "tables_state": "ok",
        "inodes": frozenset({"999", "777"}),
        "holders": (holder,),
        "holders_unresolvable": False,
        "unresolved_inodes": frozenset({"777"}),
        "detail": "mixed occupancy (one resolved, one not)",
    }
    result = await run_ensure(repo, rec, deps=make_deps(rec, occupancy=mixed))
    assert result.outcome == "refused-predicate:occupant-unresolvable"
    assert rec.names().count("terminate") == 0
    assert "start" not in rec.names()
    row = repo.only("refused-predicate:occupant-unresolvable")
    assert json.loads(row.detail)["unresolved_inodes"] == ["777"]


# ── NOT living: start paths ──────────────────────────────────────────────
async def test_not_living_free_port_starts_and_reports_ok():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_STARTED_OK]
    row = repo.only(OUTCOME_STARTED_OK)
    assert row.declared_port == PORT
    assert row.deployment_name == "views"
    assert row.env_name == TOKEN
    assert "terminate" not in rec.names()  # empty port ⇒ skip the kill (E8b)
    assert rec.names().count("start") == 1
    assert "reset" in rec.names()


async def test_start_argv_carries_exactly_one_self_env_setenv():
    """B3/D11: with the REAL argv builder, the start argv carries exactly one
    ``--setenv=ENSEMBLE_SELF_ENV=<resolved env>`` — the TOCTOU closure — and
    nothing else."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))
    deps.execstart_builder = SU.build_systemd_run_argv
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    started_argv = [payload for name, payload in rec.events if name == "start"][0]
    setenv_tokens = [token for token in started_argv if str(token).startswith("--setenv")]
    assert setenv_tokens == [f"--setenv=ENSEMBLE_SELF_ENV={TOKEN}"]
    # The execution detail records the non-secret marker too.
    assert json.loads(repo.only(OUTCOME_STARTED_OK).detail)["disclosure"]["self_env"] == TOKEN


async def test_linger_non_yes_warns_on_the_start_outcome():
    """N8: linger != "yes" is a WARN (never a refusal) — the outcome is still
    started:ok, with linger + linger_warning on the row."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True), linger="no")
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    detail = json.loads(repo.only(OUTCOME_STARTED_OK).detail)
    assert detail["linger"] == "no"
    assert detail["linger_warning"] is True
    assert "linger" in rec.names()


async def test_linger_unknown_none_also_warns():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True), linger=None)
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    detail = json.loads(repo.only(OUTCOME_STARTED_OK).detail)
    assert detail["linger"] is None
    assert detail["linger_warning"] is True


async def test_linger_yes_has_no_warning():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True), linger="yes")
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    detail = json.loads(repo.only(OUTCOME_STARTED_OK).detail)
    assert detail["linger"] == "yes"
    assert "linger_warning" not in detail


async def test_main_env_markers_warn_and_ride_only_the_first_row(monkeypatch, caplog):
    """N11 (NC8 clause b): ENSEMBLE_LIVE_VIEWS_* in the kingdom env is a WARN
    (never a refusal); the NAMES ride the FIRST audit row only."""
    monkeypatch.setenv("ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT", "19999")
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    deps = make_deps(rec, living_flags=(False, True), occupancy=_occupancy((holder,)))
    with caplog.at_level("WARNING", logger="daemon.satellites.ensure"):
        result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    first_detail = json.loads(repo.rows[0][1].detail)
    assert first_detail["main_env_markers"] == ["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"]
    # Later rows do NOT repeat the marker list.
    for _, row in repo.rows[1:]:
        assert "main_env_markers" not in json.loads(row.detail)
    assert "main-lane env markers" in caplog.text


async def test_no_main_env_markers_means_no_detail_key(monkeypatch):
    monkeypatch.delenv("ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT", raising=False)
    for name in list(__import__("os").environ):
        if name.startswith("ENSEMBLE_LIVE_VIEWS_"):
            monkeypatch.delenv(name, raising=False)
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    for _, row in repo.rows:
        assert "main_env_markers" not in json.loads(row.detail)


async def test_started_exited_row_carries_disclosure_and_linger():
    """N2: the started:exited and started:unhealthy rows carry the start call's
    disclosure (and the N8 linger fact)."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, unit_states=(SU.UnitState(found=False, exec_main_status=78),))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == "started:exited:78"
    detail = json.loads(repo.only("started:exited:78").detail)
    assert detail["disclosure"]["unit_name"] == UNIT
    assert detail["linger"] == "yes"


async def test_started_unhealthy_row_carries_disclosure():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec, unit_states=(SU.UnitState(found=True, active_state="active", main_pid=9999),)
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    detail = json.loads(repo.only(OUTCOME_STARTED_UNHEALTHY).detail)
    assert detail["disclosure"]["unit_name"] == UNIT
    assert detail["linger"] == "yes"


def test_frozen_execstart_shape_matches_the_manifest_and_builder():
    """N14: the frozen release command is ``<release>/ensemble-prod
    satellite-exec`` — and the builder yields exactly that argv (argv[0]
    materialised, argv[1] == "satellite-exec"). The run_app.py dispatch safety in
    both modes is already pinned by
    tests/test_main_entry.py::test_run_app_satellite_exec_dispatches_before_dotenv_and_preflight."""
    assert M.load_manifest().command == ("{release}/ensemble-prod", "satellite-exec")
    release_dir = "/opt/ens/releases/v9.9.9"
    argv = EN._execstart_from_manifest(M.load_manifest(), release_dir)
    assert argv[0] == f"{release_dir}/ensemble-prod"
    assert argv[1] == "satellite-exec"
    assert len(argv) == 2


async def test_ours_occupant_kill_pending_committed_before_signal_then_start():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    occ = _occupancy((holder,))
    deps = make_deps(rec, living_flags=(False, True), occupancy=occ)
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert repo.outcomes() == [OUTCOME_KILL_PENDING, OUTCOME_KILLED, OUTCOME_START_PENDING, OUTCOME_STARTED_OK]
    # ORDER: the write-ahead row is index 0; the signal follows it.
    assert repo.rows[0][0] == "kill-pending"
    pending = repo.rows[0][1]
    assert pending.occupant_pid == 4242
    assert pending.occupant_argv0 == "ensemble-prod"
    assert pending.occupant_cmdline_sha256 == "0" * 64
    assert "ensemble-prod satellite-exec" not in (pending.detail or "")
    events = rec.names()
    assert events.index("start") > events.index("terminate")


async def test_unattributable_occupant_named_then_killed():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=5151, attribution=None)
    result = await run_ensure(
        repo, rec, deps=make_deps(rec, living_flags=(False, True), occupancy=_occupancy((holder,)))
    )
    assert result.outcome == OUTCOME_STARTED_OK
    assert repo.outcomes()[0] == OUTCOME_UNATTRIBUTABLE
    assert repo.only(OUTCOME_UNATTRIBUTABLE).occupant_pid == 5151
    assert OUTCOME_KILL_PENDING in repo.outcomes()


async def test_foreign_occupant_refused_no_signal():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=6161, attribution="/other/install")
    result = await run_ensure(
        repo, rec, deps=make_deps(rec, occupancy=_occupancy((holder,)))
    )
    assert result.outcome == OUTCOME_REFUSED_FOREIGN
    assert repo.outcomes() == [OUTCOME_REFUSED_FOREIGN]
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()


async def test_kill_pending_write_failure_means_no_signal():
    repo, rec = FailingPendingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    result = await run_ensure(
        repo, rec, deps=make_deps(rec, occupancy=_occupancy((holder,)))
    )
    assert result.outcome == "kill-pending-write-failed"
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == ["kill-pending-write-failed"]


async def test_kill_pending_zero_return_means_no_signal():
    # M24: a commit that RETURNS non-1 (no raise) wrote nothing — the
    # audit-before-signal primitive must treat that exactly like a raised
    # commit: terminal kill-pending-write-failed row, NO terminate, NO start.
    repo, rec = ZeroPendingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    result = await run_ensure(
        repo, rec, deps=make_deps(rec, occupancy=_occupancy((holder,)))
    )
    assert result.outcome == "kill-pending-write-failed"
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()
    # N3: the terminal row outcome names the failure (never a generic
    # ensure:interrupted).
    assert repo.outcomes() == [OUTCOME_KILL_PENDING_WRITE_FAILED]
    detail = json.loads(repo.only(OUTCOME_KILL_PENDING_WRITE_FAILED).detail)
    assert "returned 0" in detail["error"]
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == ["kill-pending-write-failed"]


@pytest.mark.parametrize(
    "term_outcome", ["port-still-occupied", "reverify-failed", "refused-occupant", "signal-failed"]
)
async def test_non_killed_termination_audits_and_does_not_start(term_outcome):
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    result = await run_ensure(
        repo,
        rec,
        deps=make_deps(
            rec,
            occupancy=_occupancy((holder,)),
            termination_outcome=term_outcome,
        ),
    )
    assert result.outcome == term_outcome
    assert repo.outcomes()[-1] == term_outcome
    assert OUTCOME_KILL_PENDING in repo.outcomes()
    assert "start" not in rec.names()
    if term_outcome == OUTCOME_PORT_STILL_OCCUPIED:
        assert "alarm" in rec.names()


async def test_start_already_exists_is_lost_race():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, start_call=SU.StartCall(ok=False, refused_reason="already-exists"))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_START_FAILED_UNIT_BUSY]
    assert "alarm" in rec.names()


GATE_TRANSIENT_FRAGMENT = (
    "/run/user/1000/systemd/transient/ensemble-satellite-views@dev-fenced-rig.service"
)


@pytest.mark.parametrize(
    "fragment_path",
    [
        None,
        pytest.param(GATE_TRANSIENT_FRAGMENT, id="transient-root-fragment-uid1000"),
    ],
)
async def test_start_real_collision_without_static_fragment_is_lost_race_no_alarm(fragment_path):
    """B1 + G3 (fix round 5): the REAL systemd 255 collision string (G3 gate
    evidence) classifies as already-exists; NO FragmentPath — or a FragmentPath
    under OUR transient root (uid injected 1000: systemd 255 stamps the
    winner's TRANSIENT snapshot there, which the frozen-tree gate hit) — is the
    benign lost race, END, no alarm. This pin now injects the transient
    fragment shape the fix-round-4 rule misclassified."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(
            ok=False, returncode=1, stderr='Failed to start transient service unit: Unit ensemble-satellite-views@x.service was already loaded or has a fragment file.', refused_reason="already-exists"
        ),
        unit_states=(SU.UnitState(found=False, fragment_path=fragment_path),),
        uid=1000,
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_START_FAILED_UNIT_BUSY]
    assert "alarm" in rec.names()
    assert all(not str(o).startswith("start-refused:") for o in repo.outcomes())
    detail = json.loads(repo.only(OUTCOME_START_FAILED_UNIT_BUSY).detail)
    assert detail["attempts"] and len(detail["attempts"]) >= 1


async def test_start_real_collision_with_fragment_is_loud_refusal():
    """B1: the SAME collision string with a real FragmentPath is a STATIC unit
    misconfiguration — start-refused:unit-fragment-exists + alarm."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(
            ok=False, returncode=1, stderr='Failed to start transient service unit: Unit ensemble-satellite-views@x.service was already loaded or has a fragment file.', refused_reason="already-exists"
        ),
        unit_states=(
            SU.UnitState(
                found=True,
                active_state="inactive",
                fragment_path="/etc/systemd/user/ensemble-satellite-views@x.service",
            ),
        ),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_REFUSED_UNIT_FRAGMENT
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_START_REFUSED_UNIT_FRAGMENT]
    assert "alarm" in rec.names()
    detail = json.loads(repo.only(OUTCOME_START_REFUSED_UNIT_FRAGMENT).detail)
    assert detail["fragment_path"].endswith("ensemble-satellite-views@x.service")


async def test_start_transient_property_yes_on_gate_shape_is_lost_race_no_alarm():
    """G3 (fix round 5) pin 1a: systemd 255 gives the WINNER's transient unit a
    FragmentPath — the EXACT frozen-tree gate shape — and Transient=yes is read
    in the SAME show call. Transient wins REGARDLESS of path ⇒ benign lost
    race, END, no alarm, no start-refused row."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(
            ok=False, returncode=1, stderr='Failed to start transient service unit: Unit ensemble-satellite-views@dev-fenced-rig.service was already loaded or has a fragment file.', refused_reason="already-exists"
        ),
        unit_states=(
            SU.UnitState(
                found=True,
                active_state="active",
                fragment_path=GATE_TRANSIENT_FRAGMENT,
                transient=True,
            ),
        ),
        uid=1000,
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_START_FAILED_UNIT_BUSY]
    assert "alarm" in rec.names()
    detail = json.loads(repo.only(OUTCOME_START_FAILED_UNIT_BUSY).detail)
    assert detail["attempts"] and len(detail["attempts"]) >= 1


async def test_start_foreign_transient_root_with_transient_yes_is_lost_race():
    """G3 (fix round 5) pin 3a: a FragmentPath under a DIFFERENT user's
    transient root (/run/user/1001/...) with Transient=yes is STILL transient —
    the property decides, not the path ⇒ benign lost race, no alarm."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(
            ok=False, returncode=1, stderr='Failed to start transient service unit: Unit ensemble-satellite-views@x.service was already loaded or has a fragment file.', refused_reason="already-exists"
        ),
        unit_states=(
            SU.UnitState(
                found=True,
                active_state="active",
                fragment_path="/run/user/1001/systemd/transient/ensemble-satellite-views@x.service",
                transient=True,
            ),
        ),
        uid=1000,
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_START_FAILED_UNIT_BUSY]
    assert "alarm" in rec.names()


async def test_start_foreign_transient_root_unknown_transient_is_loud():
    """G3 (fix round 5) pin 3b — THE RULE: Transient UNKNOWN + a fragment under
    a DIFFERENT user's transient root is outside OUR transient root and cannot
    be proven transient ⇒ fail-closed STATIC classification
    (start-refused:unit-fragment-exists + alarm)."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(
            ok=False, returncode=1, stderr='Failed to start transient service unit: Unit ensemble-satellite-views@x.service was already loaded or has a fragment file.', refused_reason="already-exists"
        ),
        unit_states=(
            SU.UnitState(
                found=True,
                active_state="inactive",
                fragment_path="/run/user/1001/systemd/transient/ensemble-satellite-views@x.service",
                transient=None,
            ),
        ),
        uid=1000,
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_REFUSED_UNIT_FRAGMENT
    assert repo.outcomes() == [OUTCOME_START_PENDING, OUTCOME_START_REFUSED_UNIT_FRAGMENT]
    assert "alarm" in rec.names()
    detail = json.loads(repo.only(OUTCOME_START_REFUSED_UNIT_FRAGMENT).detail)
    assert detail["fragment_path"] == "/run/user/1001/systemd/transient/ensemble-satellite-views@x.service"
    assert detail["transient"] is None
    assert detail["transient_root"] == "/run/user/1000/systemd/transient/"


async def test_start_collision_fragment_query_failure_ends_unit_busy_with_alarm():
    """B1: a state-read failure proves no fragment ⇒ the benign race, with the
    query error recorded on the row (honest, never a false alarm)."""
    repo, rec = RecordingRepo(), Recorder()

    async def raising_query(unit_name):
        raise RuntimeError("systemctl exploded")

    deps = make_deps(
        rec,
        start_call=SU.StartCall(
            ok=False, returncode=1, stderr='Failed to start transient service unit: Unit ensemble-satellite-views@x.service was already loaded or has a fragment file.', refused_reason="already-exists"
        ),
    )
    deps.query_state_fn = raising_query
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    detail = json.loads(repo.only(OUTCOME_START_FAILED_UNIT_BUSY).detail)
    assert any("query_error" in e for e in detail["collider_state_pre"])
    assert "alarm" in rec.names()


async def test_start_refused_audits_and_alarms():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        start_call=SU.StartCall(ok=False, returncode=1, stderr="Access denied", refused_reason="polkit-denied"),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == "start-refused:polkit-denied"
    assert repo.outcomes() == [OUTCOME_START_PENDING, "start-refused:polkit-denied"]
    assert "alarm" in rec.names()


async def test_unit_exits_inside_window_audits_exit_code_and_alarms():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        unit_states=(SU.UnitState(found=False, exec_main_status=78),),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == f"started:exited:78"
    row = repo.only("started:exited:78")
    assert json.loads(row.detail)["exit_code"] == 78
    assert "alarm" in rec.names()


async def test_unhealthy_after_bound_with_active_unit_alarms_and_still_left_running():
    # W5 (reviewer ruling): active-but-not-living after the bound is a FAILED
    # START — the alarm fires in BOTH shapes; `unit_active` stays in the row as
    # the distinguishing evidence, and the unit is still left running (the
    # ensure never stops a start it cannot judge).
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec,
        unit_states=(SU.UnitState(found=True, active_state="active", main_pid=9999),),
    )
    ticker = Ticker()
    result = await run_ensure(repo, rec, deps=deps, ticker=ticker)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    assert "alarm" in rec.names()
    row = repo.only(OUTCOME_STARTED_UNHEALTHY)
    assert json.loads(row.detail)["unit_active"] is True
    assert "terminate" not in rec.names()  # left running, not killed
    assert "stop" not in rec.names()
    assert sum(ticker.sleeps) >= 3.0


async def test_unhealthy_after_bound_inactive_unit_alarms():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, unit_states=(SU.UnitState(found=False),))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    assert "alarm" in rec.names()


# ── LIVING: the E13 version branch ───────────────────────────────────────
async def test_living_same_release_left_alone():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=7777, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod")
    deps = make_deps(rec, living_flags=(True,), occupancy=_occupancy((holder,)), version_state="same")
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_LEFT_ALONE
    row = repo.only(OUTCOME_LEFT_ALONE)
    assert row.occupant_pid == 7777
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()


async def test_living_different_release_replaced_and_verified():
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod")
    fresh = _snapshot(pid=9998, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod")
    deps = make_deps(
        rec,
        living_flags=(True, True),  # living before the replace, living after the start
        occupancy=[_occupancy((old,)), _occupancy((fresh,))],
        kingdom_release="v-new",
        version_by_pid={8888: ("different", "v-old"), 9998: ("same", "v-new")},
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert repo.outcomes() == [OUTCOME_KILL_PENDING, OUTCOME_KILLED, OUTCOME_START_PENDING, OUTCOME_STARTED_OK]
    row = repo.only(OUTCOME_STARTED_OK)
    detail = json.loads(row.detail)
    assert detail["replaced"] == "v-old -> v-new"
    assert detail["replacement_verified"] is True
    assert "start" in rec.names()


async def test_living_newer_release_rollback_shape_still_replaced():
    repo, rec = RecordingRepo(), Recorder()
    newer = _snapshot(pid=9999, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-newer/ensemble-prod")
    fresh = _snapshot(pid=7778, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod")
    deps = make_deps(
        rec,
        living_flags=(True, True),
        occupancy=[_occupancy((newer,)), _occupancy((fresh,))],
        kingdom_release="v-new",
        version_by_pid={9999: ("different", "v-newer"), 7778: ("same", "v-new")},
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert json.loads(repo.only(OUTCOME_STARTED_OK).detail)["replaced"] == "v-newer -> v-new"


async def test_living_replacement_unverified_alarms():
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=1111, attribution=SELF_ROOT)
    deps = make_deps(
        rec,
        living_flags=(True, True),
        occupancy=_occupancy((old,)),
        version_state="different",
        version_release="v-old",
        kingdom_release="v-new",
    )
    # Every version call now says "different" (the fresh listener never matches).
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    assert json.loads(repo.only(OUTCOME_STARTED_UNHEALTHY).detail)["replacement_verified"] is False
    assert "alarm" in rec.names()


async def test_living_reverify_raises_alarms_and_keeps_started_ok_row():
    # M2: an ERRORED E13 re-verification (ok_extra raising) must ALARM like the
    # non-raising verified=False sibling, and keep the started:ok row + its
    # ok_extra_error detail — never a silent started:ok.
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=1111, attribution=SELF_ROOT)
    fresh = _snapshot(pid=2222, attribution=SELF_ROOT)
    deps = make_deps(
        rec,
        living_flags=(True, True),
        occupancy=[_occupancy((old,)), _occupancy((fresh,))],
        kingdom_release="v-new",
        version_by_pid={1111: ("different", "v-old")},
    )
    real_version_fn = deps.version_fn
    calls = {"n": 0}

    def version_fn(pid, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:  # the re-verify call (fresh listener) RAISES
            raise RuntimeError("version probe exploded")
        return real_version_fn(pid, **kwargs)

    deps.version_fn = version_fn
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    detail = json.loads(repo.only(OUTCOME_STARTED_UNHEALTHY).detail)
    assert detail["replacement_verified"] is False
    assert "ok_extra_error" in detail
    # M27: the raised shape mirrors the non-raising detail shape — nothing was
    # learned about the new listener, so the key is PRESENT and None.
    assert "new_listener_release" in detail
    assert detail["new_listener_release"] is None
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert "started:replacement-unverified" in alarm_outcomes


async def test_living_kill_pending_write_failure_means_no_signal():
    # M18: the LIVING version-mismatch tail shares the not-living write-ahead
    # primitive — a failed kill-pending commit means NO terminate, NO start, the
    # terminal kill-pending-write-failed outcome, and the alarm.
    repo, rec = FailingPendingRepo(), Recorder()
    old = _snapshot(pid=1111, attribution=SELF_ROOT)
    deps = make_deps(
        rec,
        living_flags=(True,),
        occupancy=_occupancy((old,)),
        version_state="different",
        version_release="v-old",
        kingdom_release="v-new",
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == "kill-pending-write-failed"
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == ["kill-pending-write-failed"]


async def test_living_unestablishable_refuses_no_kill_and_alarms():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=2222, attribution=SELF_ROOT)
    deps = make_deps(
        rec,
        living_flags=(True,),
        occupancy=_occupancy((holder,)),
        version_state="unestablishable",
        version_release=None,
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_REFUSED_VERSION_UNESTABLISHED
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()
    assert "alarm" in rec.names()


async def test_living_foreign_listener_refused_no_signal():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=3333, attribution="/other/install")
    deps = make_deps(rec, living_flags=(True,), occupancy=_occupancy((holder,)))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_REFUSED_FOREIGN
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()


async def test_living_multiple_holders_any_foreign_refused_no_signal():
    # S6: classify EVERY holder — a foreign listener among several refuses
    # (no signal) even when the lowest-pid (first) holder is OURS. Before the
    # fix only the first snapshot was classified, so a foreign second holder
    # was silently overlooked.
    repo, rec = RecordingRepo(), Recorder()
    ours = _snapshot(
        pid=7001, attribution=SELF_ROOT, inode="999",
        exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod",
    )
    foreign = _snapshot(
        pid=7002, attribution="/other/install", inode="888",
        exe="/other/install/releases/v-x/ensemble-prod",
    )
    deps = make_deps(rec, living_flags=(True,), occupancy=_occupancy((ours, foreign)))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_REFUSED_FOREIGN
    assert rec.names().count("terminate") == 0
    assert "start" not in rec.names()


async def test_living_multiple_holders_unattributable_named_by_pid():
    # S6: an unattributable holder among several is audited by NAME (its pid),
    # then version resolution runs on the FIRST holder (here: same ⇒ left alone).
    repo, rec = RecordingRepo(), Recorder()
    first = _snapshot(
        pid=7101, attribution=SELF_ROOT, inode="999",
        exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod",
    )
    unatt = _snapshot(pid=7102, attribution=None, inode="888")
    deps = make_deps(
        rec, living_flags=(True,), occupancy=_occupancy((first, unatt)), version_state="same"
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_LEFT_ALONE
    assert OUTCOME_UNATTRIBUTABLE in repo.outcomes()
    assert repo.only(OUTCOME_UNATTRIBUTABLE).occupant_pid == 7102


async def test_living_unresolvable_listener_refuses_version_unestablished():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(True,), occupancy=_occupancy(inodes=("5",), unresolvable=True))
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_REFUSED_VERSION_UNESTABLISHED
    assert "terminate" not in rec.names()


async def test_living_branch_exception_reports_phase_living():
    # M26: an exception raised INSIDE `_handle_living` must be recorded under
    # phase="living" — before the fix the outer handler inherited "probe".
    # M27: the generic BODY catch-all commits the RESERVED `ensure:exception`
    # code (`ensure:interrupted` stays reserved for the CANCELLATION path).
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(True,))

    def occupants_boom(*args, **kwargs):
        raise RuntimeError("proc read exploded")

    deps.occupants_fn = occupants_boom
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_ENSURE_EXCEPTION
    detail = json.loads(repo.only(OUTCOME_ENSURE_EXCEPTION).detail)
    assert detail["phase"] == "living"
    assert "proc read exploded" in detail["error"]


# ── M27: the body catch-all commits the RESERVED `ensure:exception` ───────
async def test_body_exception_commits_exactly_one_ensure_exception_row():
    """A generic body failure ⇒ EXACTLY ONE ``ensure:exception`` row + alarm.

    Not two rows, and NOT ``ensure:interrupted`` (that code is reserved for
    the CANCELLATION path — triage must be able to read the outcome name).
    """
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(True,))

    def occupants_boom(*args, **kwargs):
        raise RuntimeError("proc read exploded")

    deps.occupants_fn = occupants_boom
    result = await run_ensure(repo, rec, deps=deps)

    assert result.outcome == OUTCOME_ENSURE_EXCEPTION
    # EXACTLY ONE row, and it is the reserved exception code
    assert repo.outcomes() == [OUTCOME_ENSURE_EXCEPTION]
    assert OUTCOME_ENSURE_INTERRUPTED not in repo.outcomes()
    # EXACTLY ONE alarm (the body's)
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == [OUTCOME_ENSURE_EXCEPTION]


def test_done_callback_does_not_double_write_a_body_committed_exception_row():
    """M27 (the DEDUPE): the body committed the row ⇒ NO second row.

    The ensure body swallows its own errors and RETURNS the
    ``ensure:exception`` result; the done-callback then sees a task that
    completed normally and must NOT write an ``ensure:exception`` row of its
    own (one run ⇒ exactly ONE row + ONE alarm).
    """
    repo = RecordingRepo()
    rec = Recorder()
    deps = make_deps(rec, living_flags=(True,))

    def occupants_boom(*args, **kwargs):
        raise RuntimeError("proc read exploded")

    deps.occupants_fn = occupants_boom

    async def main():
        result = await run_ensure(repo, rec, deps=deps)

        async def _returned():
            return result

        task = asyncio.ensure_future(_returned())
        await task
        EN.ensure_task_done_callback(
            task,
            repo=repo,
            alarm_fn=None,
            logger=logging.getLogger("daemon.satellites.ensure"),
            deployment_name="views",
        )
        # let any scheduled row-write task run
        await asyncio.sleep(0.05)
        return result

    result = asyncio.run(main())

    assert result.outcome == OUTCOME_ENSURE_EXCEPTION
    # EXACTLY ONE row — the done-callback did not add a second one
    assert repo.outcomes() == [OUTCOME_ENSURE_EXCEPTION]
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == [OUTCOME_ENSURE_EXCEPTION]


# ── sync to_thread seam (M9) ─────────────────────────────────────────────
async def test_sync_to_thread_seam_does_not_interrupt_not_living():
    # M9: a SYNCHRONOUS to_thread double must NOT turn the run into an audited
    # ensure:interrupted — the direct `await deps.to_thread(...)` seams are now
    # _maybe_await-wrapped, so a sync return is handled like an awaited one.
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))
    deps.to_thread = lambda fn, *a, **k: fn(*a, **k)  # a SYNC seam double
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert OUTCOME_ENSURE_INTERRUPTED not in repo.outcomes()
    assert "terminate" not in rec.names()


async def test_sync_to_thread_seam_does_not_interrupt_living():
    # M9 also covers the LIVING path's occupants / kingdom_info / version seams.
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=7777, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod")
    deps = make_deps(rec, living_flags=(True,), occupancy=_occupancy((old,)), version_state="same")
    deps.to_thread = lambda fn, *a, **k: fn(*a, **k)  # a SYNC seam double
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_LEFT_ALONE
    assert OUTCOME_ENSURE_INTERRUPTED not in repo.outcomes()


# ── B2: informational + kill-pending commits ride the bounded to_thread ──
async def test_informational_commits_ride_the_to_thread_seam():
    """B2/W5: NO synchronous DB write on the event loop — every audit row is
    committed through the injected to_thread seam."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))
    seam_commits: list[str] = []
    base = deps.to_thread

    async def spy(fn, *args, **kwargs):
        if getattr(fn, "__name__", "") in ("commit", "commit_kill_pending"):
            seam_commits.append(fn.__name__)
        return await base(fn, *args, **kwargs)

    deps.to_thread = spy
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert seam_commits.count("commit") >= 1


async def test_kill_pending_commit_is_awaited_before_any_signal():
    """B2: the ladder must not start until the write-ahead commit resolves — a
    to_thread double that completes LATE proves terminate waits for it."""
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    deps = make_deps(rec, living_flags=(False, True), occupancy=_occupancy((holder,)))
    ordering: list[str] = []
    base = deps.to_thread

    async def slow_commit_seam(fn, *args, **kwargs):
        if getattr(fn, "__name__", "") == "commit_kill_pending":
            ordering.append("commit-start")
            await asyncio.sleep(0.01)  # completes LATE
            result = await base(fn, *args, **kwargs)
            ordering.append("commit-done")
            return result
        return await base(fn, *args, **kwargs)

    deps.to_thread = slow_commit_seam

    real_terminate = deps.terminate_fn

    async def terminate_spy(occupancy, **kwargs):
        ordering.append("terminate")
        return await real_terminate(occupancy, **kwargs)

    deps.terminate_fn = terminate_spy
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert ordering.index("commit-done") < ordering.index("terminate")


async def test_kill_pending_commit_timeout_means_no_signal(monkeypatch):
    """B2: a WEDGED kill-pending commit (bounded by wait_for) ⇒ no signal, the
    terminal kill-pending-write-failed outcome, and the alarm."""
    monkeypatch.setattr(EN, "_TERMINAL_COMMIT_TIMEOUT_S", 0.02)
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    deps = make_deps(rec, living_flags=(False, True), occupancy=_occupancy((holder,)))

    async def wedged_seam(fn, *args, **kwargs):
        if getattr(fn, "__name__", "") == "commit_kill_pending":
            await asyncio.sleep(30)  # a wedged DB write
        return fn(*args, **kwargs)

    deps.to_thread = wedged_seam
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_KILL_PENDING_WRITE_FAILED
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == [OUTCOME_KILL_PENDING_WRITE_FAILED]


# ── cancellation ─────────────────────────────────────────────────────────
async def test_cancellation_mid_kill_writes_interrupted_row():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    deps = make_deps(
        rec,
        occupancy=_occupancy((holder,)),
        raise_cancel_in_terminate=True,
    )
    with pytest.raises(asyncio.CancelledError):
        await run_ensure(repo, rec, deps=deps)
    assert repo.outcomes() == [OUTCOME_KILL_PENDING, OUTCOME_ENSURE_INTERRUPTED]
    assert json.loads(repo.only(OUTCOME_ENSURE_INTERRUPTED).detail)["reason"] == "cancelled"


async def test_cancellation_writes_interrupted_row_via_to_thread():
    # S8: the terminal interrupt row is committed through the injected to_thread
    # seam (bounded by wait_for), not a bare synchronous commit.
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    deps = make_deps(
        rec, occupancy=_occupancy((holder,)), raise_cancel_in_terminate=True
    )
    commit_calls = []
    base = deps.to_thread

    async def spy(fn, *args, **kwargs):
        if getattr(fn, "__name__", "") == "commit":
            commit_calls.append(kwargs.get("detail"))
        return await base(fn, *args, **kwargs)

    deps.to_thread = spy
    with pytest.raises(asyncio.CancelledError):
        await run_ensure(repo, rec, deps=deps)
    assert repo.outcomes() == [OUTCOME_KILL_PENDING, OUTCOME_ENSURE_INTERRUPTED]
    assert json.loads(repo.only(OUTCOME_ENSURE_INTERRUPTED).detail)["reason"] == "cancelled"
    assert commit_calls, "the interrupt row must ride the to_thread seam"


async def test_hung_terminal_commit_is_bounded_by_wait_for(monkeypatch):
    # S8: a wedged terminal-row commit must NOT hang shutdown — the wait_for
    # bound expires, the timeout is swallowed, and the cancellation propagates.
    monkeypatch.setattr(EN, "_TERMINAL_COMMIT_TIMEOUT_S", 0.05)
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    deps = make_deps(
        rec, occupancy=_occupancy((holder,)), raise_cancel_in_terminate=True
    )

    async def hung_to_thread(fn, *args, **kwargs):
        if getattr(fn, "__name__", "") == "commit":
            await asyncio.sleep(30)  # a wedged DB write
        return fn(*args, **kwargs)

    deps.to_thread = hung_to_thread
    # If the bound were missing, this would hang and the outer wait_for (3 s)
    # would raise TimeoutError instead of the expected CancelledError.
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(run_ensure(repo, rec, deps=deps), timeout=3.0)
    # The hung commit never wrote; kill-pending is the last landed row.
    assert repo.outcomes() == [OUTCOME_KILL_PENDING]


# ── bounded wait timings ─────────────────────────────────────────────────
async def test_bounded_wait_uses_injected_clock_and_sleep():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False,), unit_states=(SU.UnitState(found=True, active_state="activating"),))
    ticker = Ticker()
    result = await run_ensure(
        repo, rec, deps=deps, ticker=ticker, post_start_wait_s=2.0, poll_interval_s=1.0
    )
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    assert ticker.sleeps == [1.0, 1.0]
    assert ticker.now >= 2.0


async def test_living_after_one_poll_stops_waiting():
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, False, True))
    ticker = Ticker()
    result = await run_ensure(repo, rec, deps=deps, ticker=ticker)
    assert result.outcome == OUTCOME_STARTED_OK
    assert ticker.sleeps == [1.0]  # exactly one poll interval
    detail = json.loads(repo.only(OUTCOME_STARTED_OK).detail)
    assert detail["disclosure"]["unit_name"] == UNIT


# ── audit row shape ──────────────────────────────────────────────────────
async def test_audit_rows_carry_deployment_identity_and_no_raw_cmdline():
    repo, rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    await run_ensure(
        repo, rec, deps=make_deps(rec, living_flags=(False, True), occupancy=_occupancy((holder,)))
    )
    for _, row in repo.rows:
        assert row.declared_port == PORT
        assert row.deployment_name == "views"
        assert row.env_name == TOKEN
        assert row.install_root == SELF_ROOT
        json.loads(row.detail)  # always JSON-safe
        assert "argv" not in (row.detail or "")


# ── CLI fences (W3 + S9) ─────────────────────────────────────────────────
# The fenced CLI refuses BEFORE any probe / unit / DB engine is created.
def _fenced_cli(*extra: str) -> list[str]:
    base = [
        "--once",
        "--fenced-rig",
        "--fake-install-root",
        "/tmp/rig/fake-root",
        "--env-install-dir",
        "/tmp/rig/env",
        "--db",
        "/tmp/rig/audit.db",
        "--main-port",
        "18080",
        "--port",
        str(PORT),
    ]
    return base + list(extra)


def test_cli_fenced_rig_requires_db():
    argv = _fenced_cli()
    # Drop the --db argument (and its value) to prove it is REQUIRED (exit 2).
    i = argv.index("--db")
    del argv[i : i + 2]
    assert EN.main(argv) == 2


def test_cli_fenced_rig_requires_main_port():
    argv = _fenced_cli()
    i = argv.index("--main-port")
    del argv[i : i + 2]
    assert EN.main(argv) == 2


def test_cli_fenced_rig_refuses_live_install_root():
    argv = _fenced_cli()
    i = argv.index("--fake-install-root")
    argv[i + 1] = "/home/nea/agents-ensemble/fake-root"
    assert EN.main(argv) == 2


def test_cli_fenced_rig_refuses_releases_path_db():
    argv = _fenced_cli()
    i = argv.index("--db")
    argv[i + 1] = "/tmp/rig/releases/audit.db"
    assert EN.main(argv) == 2


# ── PRE-CUTOVER GUARD: legacy ensemble-views.service ────────────────────
LEGACY_CODE = OUTCOME_REFUSED_LEGACY_VIEWS_UNIT
LEGACY_MARKER = (
    "/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service"
)


def _legacy_refusal():
    from daemon.satellites.refusals import Refusal

    return Refusal(
        refused=True,
        code=LEGACY_CODE,
        detail=f"legacy ensemble-views.service present at: {LEGACY_MARKER}",
    )


async def test_legacy_views_unit_present_live_refuses_before_probe():
    """(i) live-shaped guarded boot: armed gate + env ``live`` + legacy unit
    PRESENT ⇒ refused-predicate:legacy-views-unit-present — NO probe, NO
    signal, NO start, exactly ONE audit row, ONE loud alarm."""
    repo, rec = RecordingRepo(), Recorder()

    def refusing(*, self_env=None, **_):
        rec.add("legacy-check", self_env)
        return _legacy_refusal()

    deps = make_deps(rec, gate=lambda: _gate(armed=True, env_name="live"))
    deps.legacy_check_fn = refusing
    result = await run_ensure(
        repo, rec, deps=deps, env_name="live", manifest=M.load_manifest()
    )
    assert result.outcome == LEGACY_CODE
    assert repo.outcomes() == [LEGACY_CODE]  # exactly ONE audit row
    row = repo.only(LEGACY_CODE)
    assert LEGACY_MARKER in json.loads(row.detail)["refusal_detail"]
    # The predicate was consulted with the GATE-RESOLVED env.
    assert ("legacy-check", "live") in rec.events
    # NO probe, NO signal, NO start; exactly ONE alarm.
    assert "probe" not in rec.names()
    assert "terminate" not in rec.names()
    assert "start" not in rec.names()
    assert rec.names().count("alarm") == 1
    alarm_outcome, alarm_detail = [p for n, p in rec.events if n == "alarm"][0]
    assert alarm_outcome == LEGACY_CODE
    assert alarm_detail["summary"].startswith("legacy ensemble-views.service")


async def test_kill_switch_skips_gate_with_single_row():
    """(ii) The operator kill switch (real gate code, env-shaped input) ⇒
    ONE ``skipped-gate`` row with reason ``disabled-by-operator`` — no probe,
    no signal, no start, no alarm (the existing not-armed path)."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, gate=lambda: ID.evaluate_arming_gate(ensure_switch="0"))
    result = await run_ensure(repo, rec, deps=deps, env_name=None)
    assert result.outcome == OUTCOME_SKIPPED_GATE
    assert repo.outcomes() == [OUTCOME_SKIPPED_GATE]  # no second row
    detail = json.loads(repo.only(OUTCOME_SKIPPED_GATE).detail)
    assert detail["reasons"] == ["disabled-by-operator"]
    assert rec.names() == []  # no probe / signal / start / alarm
    assert "legacy-check" not in rec.names()


async def test_legacy_present_fenced_rig_still_starts_ok():
    """(iii) The fenced rig is NEVER refused by the legacy guard, even on the
    live host: the predicate is consulted with ``dev-fenced-rig`` and answers
    not-refused ⇒ the run proceeds to ``started:ok``."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))  # default benign fake
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    assert ("legacy-check", TOKEN) in rec.events  # consulted, not refused
    assert not any(o.startswith("refused") for o in repo.outcomes())


async def test_legacy_absent_live_arms_normally_to_started_ok():
    """(iv) legacy ABSENT + env ``live`` ⇒ arms normally (reaches the probe
    and the start) with NO refusal row."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec, gate=lambda: _gate(armed=True, env_name="live"), living_flags=(False, True)
    )
    result = await run_ensure(
        repo, rec, deps=deps, env_name="live", manifest=M.load_manifest()
    )
    assert result.outcome == OUTCOME_STARTED_OK
    assert ("legacy-check", "live") in rec.events
    assert not any(o.startswith("refused") for o in repo.outcomes())
    assert len(repo.rows) == 2 and repo.rows[-1][1].outcome == OUTCOME_STARTED_OK


# ── G1 LOG-HALF: the OUTCOME LOG LINE, not only the audit row ─────────────
# DD1's contract is "every exit emits an outcome LOG LINE **and** an audit
# row". The audit half was pinned (M1-M4); the LOG half was NOT — a mutant
# that dropped the emitter's log call still passed every audit pin. These
# pins close that half: the LOG LINE is asserted for a terminal success, a
# terminal failure and a refusal.
def _outcome_log_lines(caplog) -> list[str]:
    """The emitter's outcome lines (``satellite ensure outcome=<outcome>``)."""
    return [
        r.getMessage()
        for r in caplog.records
        if "satellite ensure outcome=" in r.getMessage()
    ]


def _assert_outcome_log_line(caplog, outcome: str) -> str:
    prefix = f"satellite ensure outcome={outcome}"
    hits = [m for m in _outcome_log_lines(caplog) if m.startswith(prefix)]
    assert hits, (
        f"no outcome LOG LINE for {outcome!r}; emitted: {_outcome_log_lines(caplog)!r}"
    )
    return hits[0]


async def test_g1_log_half_terminal_success_emits_outcome_log_line(caplog):
    """G1 LOG-HALF: a terminal SUCCESS emits the outcome LOG LINE (INFO)."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, living_flags=(False, True))
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_OK
    _assert_outcome_log_line(caplog, OUTCOME_STARTED_OK)


async def test_g1_log_half_terminal_failure_emits_outcome_log_line(caplog):
    """G1 LOG-HALF: a terminal FAILURE emits the outcome LOG LINE (ERROR)."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec, start_call=SU.StartCall(ok=False, refused_reason="already-exists")
    )
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_START_FAILED_UNIT_BUSY
    _assert_outcome_log_line(caplog, OUTCOME_START_FAILED_UNIT_BUSY)
    levels = [
        r.levelno
        for r in caplog.records
        if f"satellite ensure outcome={OUTCOME_START_FAILED_UNIT_BUSY}" in r.getMessage()
    ]
    assert logging.ERROR in levels


async def test_g1_log_half_refusal_emits_outcome_log_line(caplog):
    """G1 LOG-HALF: a REFUSAL emits the outcome LOG LINE (WARNING)."""
    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(
        rec, living_flags=(True,), occupancy=_occupancy(unresolvable=True)
    )
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_REFUSED_VERSION_UNESTABLISHED
    _assert_outcome_log_line(caplog, OUTCOME_REFUSED_VERSION_UNESTABLISHED)


# ── DD6 (W6): the FULL tuple gates ``started:ok`` on the ROLL path ───────
async def test_dd6_roll_started_ok_requires_the_unit_half():
    """DD6 (W6): the ROLL path may only land ``started:ok`` when the DD6
    tuple holds — unit ACTIVE + live MainPID (the unit half) AND the E13
    re-verify PROVED the replacement (the release half). A roll whose unit
    has no live MainPID lands ``started:unhealthy-after-bound`` + alarm —
    NEVER ``started:ok``."""
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(
        pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod"
    )
    fresh = _snapshot(
        pid=9998, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-new/ensemble-prod"
    )
    deps = make_deps(
        rec,
        living_flags=(True, True),
        occupancy=[_occupancy((old,)), _occupancy((fresh,))],
        kingdom_release="v-new",
        version_by_pid={8888: ("different", "v-old"), 9998: ("same", "v-new")},
        unit_states=(SU.UnitState(found=True, active_state="active", main_pid=0),),
    )
    result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_STARTED_UNHEALTHY
    assert OUTCOME_STARTED_OK not in repo.outcomes()
    assert "alarm" in rec.names()
    detail = json.loads(repo.only(OUTCOME_STARTED_UNHEALTHY).detail)
    # the RELEASE half WAS proven ...
    assert detail["replacement_verified"] is True
    # ... but the UNIT half was not ⇒ the tuple did not hold ⇒ never started:ok.
    assert detail["dd6"]["unit_active"] is False
    assert detail["dd6"]["verified"] is False


async def _start_and_wait_with_ok_extra(rec, repo, *, ok_extra, unit_states=None):
    """Drive the shared start + bounded wait with a CUSTOM ``ok_extra`` hook.

    White-box on purpose: the E13 roll path's hook is a closure inside
    ``_handle_living``, so the only way to exercise "a hook that proves
    NOTHING" is to hand the shared start path a hook of our own.
    """
    deps = make_deps(
        rec,
        living_flags=(True,),
        unit_states=unit_states
        or (SU.UnitState(found=True, active_state="active", main_pid=9999),),
    )
    auditor = EN._Auditor(
        repo,
        manifest=FENCED,
        env_name=TOKEN,
        env_source="explicit",
        install_root=SELF_ROOT,
    )
    ticker = Ticker()
    alarms: list[tuple[str, dict]] = []

    async def alarm(outcome, **detail):
        alarms.append((outcome, detail))

    outcome, detail = await EN._start_and_wait(
        auditor=auditor,
        deps=deps,
        deployment=M.FENCED_DEPLOYMENT,
        env_token=TOKEN,
        unit_name=UNIT,
        execstart=(f"{RELEASE_DIR}/ensemble-prod", "satellite-exec"),
        install_dir=SELF_ROOT,
        manifest=FENCED,
        health=FENCED.health,
        wait_s=3.0,
        interval_s=1.0,
        clock=ticker.clock,
        sleep=ticker.sleep,
        probe_detail="living",
        alarm=alarm,
        ok_extra=ok_extra,
        proc_root="/proc",
        exclude_pid=0,
        roll_generation=None,
        roll_retry=None,
    )
    return outcome, detail, alarms


async def test_dd6_absent_replacement_verified_key_is_not_a_proof():
    """DD6 (W6): an ``ok_extra`` hook that returns NO ``replacement_verified``
    key has proven NOTHING — the row may never claim a verification that did
    not happen (the old ``get(..., True)`` default claimed exactly that). The
    verdict is ``started:unhealthy-after-bound`` + alarm, never
    ``started:ok``."""
    repo, rec = RecordingRepo(), Recorder()

    async def ok_extra():
        return {"new_listener_release": "v-new"}  # NO replacement_verified key

    outcome, detail, alarms = await _start_and_wait_with_ok_extra(
        rec, repo, ok_extra=ok_extra
    )
    assert outcome == OUTCOME_STARTED_UNHEALTHY
    assert OUTCOME_STARTED_OK not in repo.outcomes()
    assert alarms, "an unverifiable replacement must ALARM"
    assert detail["replacement_verified"] is False
    assert detail["dd6"]["replacement_verified"] is False


# ── ROLL-path ladder failures: the same outcome ⇒ the same loudness ────────
# (approver iteration 002 — blockers 1 & 2). On the ROLL path (a LIVING
# satellite with a DIFFERENT release being replaced) a ladder failure is a
# terminal refusal that leaves the satellite DOWN and UNREPLACED. The COLD
# path's `no-occupant` is a benign pass-through to start (INFO, no alarm); the
# ROLL path's `no-occupant` is a LOUD down-leaving refusal (ERROR + an alarm +
# a summary). For every OTHER ladder outcome the two paths share the SAME alarm
# set — the same outcome can never be loud on one path and quiet on the other.

async def test_roll_path_no_occupant_is_a_loud_down_leaving_refusal(caplog):
    """P1 (iteration 002): the ROLL-path `no-occupant` logs at ERROR-or-worse,
    fires an alarm and carries a summary."""
    repo, rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod")
    deps = make_deps(
        rec,
        living_flags=(True,),
        occupancy=_occupancy((old,)),
        version_state="different",
        version_release="v-old",
        kingdom_release="v-new",
        termination_outcome="no-occupant",
    )
    with caplog.at_level(logging.DEBUG, logger="daemon.satellites"):
        result = await run_ensure(repo, rec, deps=deps)
    assert result.outcome == OUTCOME_NO_OCCUPANT
    # the row IS present (a terminal refusal is audited, not swallowed)
    assert OUTCOME_NO_OCCUPANT in repo.outcomes()
    # ERROR-or-worse on the roll path (the global INFO class is the cold path's)
    lines = [
        r for r in caplog.records
        if f"satellite ensure outcome={OUTCOME_NO_OCCUPANT}" in r.getMessage()
    ]
    assert lines, "no outcome log line for the roll-path no-occupant"
    assert all(r.levelno >= logging.ERROR for r in lines), [r.levelno for r in lines]
    # the alarm fired with the down-leaving summary
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert alarm_outcomes == [OUTCOME_NO_OCCUPANT]
    detail = json.loads(repo.only(OUTCOME_NO_OCCUPANT).detail)
    assert "replacement NOT started" in detail["summary"]
    # the run ENDED without starting a replacement
    assert "start" not in rec.names()


async def test_roll_path_port_still_occupied_alarms_like_the_cold_path():
    """P2 (iteration 002): the roll-path `port-still-occupied` fires an alarm
    whose alarm set EQUALS the cold path's (the same outcome ⇒ the same alarm
    set, where the satellite was already SIGKILLed and NOT replaced)."""
    # cold path: a not-living satellite, port still occupied after SIGKILL
    cold_repo, cold_rec = RecordingRepo(), Recorder()
    holder = _snapshot(pid=4242, attribution=SELF_ROOT)
    cold = await run_ensure(
        cold_repo,
        cold_rec,
        deps=make_deps(
            cold_rec,
            occupancy=_occupancy((holder,)),
            termination_outcome=OUTCOME_PORT_STILL_OCCUPIED,
        ),
    )
    cold_alarms = [payload[0] for name, payload in cold_rec.events if name == "alarm"]

    # roll path: a living satellite being replaced, port still occupied
    roll_repo, roll_rec = RecordingRepo(), Recorder()
    old = _snapshot(pid=8888, attribution=SELF_ROOT, exe=f"{SELF_ROOT}/releases/v-old/ensemble-prod")
    roll = await run_ensure(
        roll_repo,
        roll_rec,
        deps=make_deps(
            roll_rec,
            living_flags=(True,),
            occupancy=_occupancy((old,)),
            version_state="different",
            version_release="v-old",
            kingdom_release="v-new",
            termination_outcome=OUTCOME_PORT_STILL_OCCUPIED,
        ),
    )
    roll_alarms = [payload[0] for name, payload in roll_rec.events if name == "alarm"]

    assert cold_alarms == roll_alarms == [OUTCOME_PORT_STILL_OCCUPIED], (cold_alarms, roll_alarms)
    assert cold.outcome == roll.outcome == OUTCOME_PORT_STILL_OCCUPIED
