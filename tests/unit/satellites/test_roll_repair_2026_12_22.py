"""Pins for the 2026-12-22 satellites roll-repair lane — (a), (b1), (b2), (c), (e), (f).

THE INCIDENT THESE PINS CLOSE (live, 2026-12-22): the v0.32.131 promote rolled
NOTHING. The ensure refused at the E13 version-corroboration leg (nothing was
killed), the hand-back check wrote a release-blind ``satellite rolled: ok``
against the pre-existing ``.114`` pid, the re-ensure monitor stood down 15
times in SILENCE (the readiness composite was flapping degraded), and the
promote's journal rows were refused by the C4 fence because the check ran
AFTER ``lock_release``.

Fakes only: no systemd, no DB, no live host, no ``/proc``. The (a)/(c)/(e)
legs carry MUTATION legs: a mutant of the shipped source must LOSE the fixed
behaviour (the behavioural pin goes RED against the mutant).

NOTE: written under a fleet RAM-budget refusal — the bash lane was refused
with ``ram_limit_exceeded``/``budget-exhausted`` while this file was authored,
so these pins have NOT been executed yet. They must be run before the cut.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import sys
from pathlib import Path

from daemon.satellites import manifest as M
from daemon.satellites import monitor as MO
from daemon.satellites import probe as PR
from daemon.satellites import version as V

ROOT = Path(__file__).resolve().parents[3]

_VER_NEW = "v0.32.131"
_VER_OLD = "v0.32.114"


# ── fakes ────────────────────────────────────────────────────────────────────


def _write_proc(proc_root, pid, exe_target, starttime_ticks=100, btime=1000):
    """A fake ``/proc`` tree: the pid dir, the ``exe`` symlink, the stat."""
    proc_root.mkdir(parents=True, exist_ok=True)
    pdir = proc_root / str(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    if exe_target:
        os.symlink(exe_target, pdir / "exe")
    rest = ["0"] * 20
    rest[0] = "S"
    rest[19] = str(starttime_ticks)
    (pdir / "stat").write_text(f"{pid} (satellite) " + " ".join(rest) + "\n")
    (proc_root / "stat").write_text(f"cpu  0 0 0\nbtime {btime}\n")


class _FakeStat:
    """A stat result stub (identity + mtime) for the injected ``stat_fn``."""

    def __init__(self, st_mtime, st_dev=1, st_ino=1, st_size=10):
        self.st_mtime = st_mtime
        self.st_dev = st_dev
        self.st_ino = st_ino
        self.st_size = st_size


class _FakeRepo:
    """Records the monitor's audit rows; reads them back newest-first."""

    def __init__(self) -> None:
        self.rows = []

    def commit(self, row):
        self.rows.append(row)
        return 1

    def list_recent(self, limit=50):
        return list(reversed(self.rows))[:limit]


class _FakeDeps:
    """A permissive deps stub: every attribute read is ``None``."""

    def __getattr__(self, name):
        return None


def _async_alarm(sink):
    async def _alarm(outcome, detail):
        sink.append((outcome, detail))

    return _alarm


def _build_monitor(repo, alarms, main_up, max_attempts=5, cooldown_s=600.0):
    return MO.SatelliteReEnsureMonitor(
        manifest=M.fenced_rig_manifest(),
        ensure_fn=lambda: None,
        repo=repo,
        alarm=_async_alarm(alarms),
        logger_=logging.getLogger("pin.satellites.roll_repair"),
        main_up_fn=main_up,
        ensure_in_flight_fn=lambda: False,
        deps=_FakeDeps(),
        enabled=True,
        initial_delay_s=0.0,
        interval_s=0.0,
        base_backoff_s=0.0,
        max_backoff_s=0.0,
        max_attempts=max_attempts,
        cooldown_s=cooldown_s,
    )


def _load_mutant(tmp_path, rel_source, old, new, module_name):
    """Copy a shipped module, mutate it, and load the mutant standalone."""
    src = ROOT / rel_source
    text = src.read_text()
    assert old in text, f"the mutation anchor is gone from {rel_source}: {old!r}"
    mutated = text.replace(old, new, 1)
    target = tmp_path / f"{module_name}.py"
    target.write_text(mutated)
    spec = importlib.util.spec_from_file_location(module_name, target)
    module = importlib.util.module_from_spec(spec)
    # The module MUST be in sys.modules BEFORE it is executed: a dataclass
    # decorator resolves its own annotations through
    # ``sys.modules[cls.__module__]`` and raises on a missing entry.
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ── (a) the payload-identity corroboration ──────────────────────────────────


def test_live_old_satellite_is_establishable_after_a_release_dir_write(tmp_path):
    """THE LIVE CASE (a): the satellite's process started 2026-12-21 10:09:33;
    a maintenancer cleanup wrote under ``releases/v0.32.114/.agents/…`` at
    02:26:13Z, which bumped the RELEASE DIR's mtime past the process start →
    "process start time predates release dir mtime" → the ensure refused and
    killed nothing.

    The claim is corroborated against the PAYLOAD (the running image IS the
    file at the claimed path), so a runtime write into the release tree can
    no longer falsify it: the verdict is "different" — establishable, so the
    ensure would REPLACE the stale satellite.
    """
    proc = tmp_path / "proc"
    rel = tmp_path / "releases" / _VER_OLD
    rel.mkdir(parents=True)
    payload = rel / "ensemble-prod"
    payload.write_bytes(b"the-payload")
    os.utime(payload, (1000.0, 1000.0))  # the exe FILE: older than the start
    os.utime(rel, (9000.0, 9000.0))  # the release DIR: bumped by the write
    _write_proc(proc, 4242, exe_target=str(payload))
    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=1000.0,
        proc_root=str(proc),
        clk_tck=100,
    )
    assert v.state == "different", v.detail
    assert v.release == _VER_OLD
    assert v.corroboration == "consistent"


def test_payload_replaced_under_the_running_process_is_inconsistent(tmp_path):
    """(a) A payload REPLACED under the running process (a new inode) is
    "inconsistent" — even when the replacement preserved the mtime. The
    time proxy alone let this through."""
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)

    def stat_fn(path):
        if path.endswith("/exe"):
            return _FakeStat(100.0, st_dev=1, st_ino=111)  # the MAPPED image
        return _FakeStat(100.0, st_dev=1, st_ino=222)  # the ON-DISK payload

    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=1000.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    assert v.state == "unestablishable"
    assert v.corroboration == "inconsistent"
    assert "payload mismatch" in v.detail


def test_payload_identity_proven_keeps_the_release_verdict(tmp_path):
    """(a) When the payload identity IS proven, the verdict follows the
    release comparison (same / different) — the corroboration adds a proof,
    it never invents one."""
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)

    def stat_fn(path):
        if path.endswith("/exe"):
            return _FakeStat(100.0, st_dev=1, st_ino=111)
        return _FakeStat(100.0, st_dev=1, st_ino=111)  # the SAME object

    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=100.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    assert v.state == "different"
    assert v.corroboration == "consistent"


# ── (c) the "main is SERVING" probe ─────────────────────────────────────────


def test_main_listener_live_detects_a_bound_listener():
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    # a deep backlog: each probe completes a handshake and the connection is
    # never accepted, so a shallow backlog would drop the later probes
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert PR.main_listener_live("127.0.0.1", port) is True
        # a wildcard bind is not connectable — the loopback is probed instead
        assert PR.main_listener_live("0.0.0.0", port) is True
        assert PR.main_listener_live("::", port) is True
    finally:
        srv.close()
    assert PR.main_listener_live("127.0.0.1", port) is False


def test_main_listener_live_rejects_unusable_inputs():
    assert PR.main_listener_live(None, 8080) is False
    assert PR.main_listener_live("127.0.0.1", None) is False
    assert PR.main_listener_live("127.0.0.1", 0) is False
    assert PR.main_listener_live("127.0.0.1", "not-a-port") is False
    assert PR.main_listener_live("127.0.0.1", 70000) is False


# ── (e) the stand-down streak — loud, never silent ──────────────────────────


def test_stand_down_streak_ends_loudly_not_in_silence():
    """(e) A lane that stands down N ticks in a row must end LOUD (one
    ``reensure:exhausted`` + an alarm), never in silence. The live incident:
    15 stand-downs, 3 attempts, 0 alarms — the lane was invisible."""
    repo = _FakeRepo()
    alarms: list = []
    mon = _build_monitor(repo, alarms, main_up=lambda: False)

    async def _drive():
        return [await mon.run_once() for _ in range(6)]

    results = asyncio.run(_drive())
    assert MO.TICK_STAND_DOWN in results
    assert MO.TICK_EXHAUSTED in results
    assert any(outcome == MO.OUTCOME_REENSURE_EXHAUSTED for outcome, _ in alarms), alarms


def test_stand_down_exhaustion_cools_the_lane_down():
    """(e) After the exhaustion the lane COOLS DOWN (the bounded cooldown) and
    does not re-alarm on every tick."""
    repo = _FakeRepo()
    alarms: list = []
    mon = _build_monitor(repo, alarms, main_up=lambda: False)

    async def _drive():
        first = [await mon.run_once() for _ in range(5)]
        sixth = await mon.run_once()
        return first, sixth

    first, sixth = asyncio.run(_drive())
    assert MO.TICK_EXHAUSTED in first
    assert sixth == MO.TICK_STAND_DOWN
    assert sum(1 for outcome, _ in alarms if outcome == MO.OUTCOME_REENSURE_EXHAUSTED) == 1


# ── (b1)/(b2) the release-aware hand-back + its placement ───────────────────


def test_handback_verdict_is_release_aware():
    """(b1) The hand-back check must NEVER write a release-blind "ok": the
    running satellite's release is read and compared with the promoted one;
    a mismatch is the NAMED verdict ``stale-release``."""
    text = (ROOT / "scripts/upgrade/lib.sh").read_text()
    assert "_satellite_handback_release_of_pid" in text
    assert "stale-release" in text
    assert "release=$running_release" in text


def test_handback_check_runs_before_the_lock_release():
    """(b2) The C4 fence waives the live-journal refusal ONLY while the
    pipeline lock is HELD — with the check AFTER ``lock_release`` every
    ``satellite_rolled`` / ``satellite_handback`` row was refused (exit 78)
    and the promote journal carried NO satellites verdict (the live .131
    incident). The check must precede the release."""
    text = (ROOT / "scripts/upgrade/promote.sh").read_text()
    i_check = text.index("satellite_handback_check || true")
    tail = text[i_check:]
    assert "\n    lock_release\n" in tail, "the hand-back check must precede lock_release"


# ── (f) the ceremony-scoped C4 waiver ───────────────────────────────────────


def test_c4_waiver_accepts_this_ceremonys_run_id(tmp_path, monkeypatch):
    """(f) The waiver is ceremony-scoped: a lock dir that names THIS ceremony
    is HELD even when the owning pid has already exited — the live
    contradiction ("lock owned by pid 4191394" vs the splice's "not held")
    disappears. A DIFFERENT ceremony's run id is still refused."""
    spec = importlib.util.spec_from_file_location(
        "journal_splice_pin", ROOT / "scripts/upgrade/journal_splice.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    releases = tmp_path / "releases"
    releases.mkdir()
    lock = releases / "rollback.lock.d"
    lock.mkdir()
    (lock / "owner").write_text("999999999")  # a DEAD owner pid
    (lock / "run_id").write_text("run-123")
    journal = releases / "state.json"
    journal.write_text("{}")
    monkeypatch.setenv("ENSEMBLE_PIPELINE_RUN_ID", "run-123")
    assert mod._pipeline_lock_held(journal) is True
    monkeypatch.setenv("ENSEMBLE_PIPELINE_RUN_ID", "run-other")
    assert mod._pipeline_lock_held(journal) is False


# ── MUTATION legs (a)/(c)/(e): the fix must be load-bearing ─────────────────


def test_mutation_a_payload_mismatch_detection_is_load_bearing(tmp_path):
    """(a) MUTATION LEG: a mutant that never detects a payload mismatch LOSES
    the fixed behaviour (the behavioural pin above goes RED against it)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/version.py",
        'payload_identity = "proven" if running_id == claimed_id else "mismatch"',
        'payload_identity = "proven"',
        "mutant_version",
    )
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)

    def stat_fn(path):
        if path.endswith("/exe"):
            return _FakeStat(100.0, st_dev=1, st_ino=111)
        return _FakeStat(100.0, st_dev=1, st_ino=222)

    v = mutant.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=100.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    assert v.state != "unestablishable"
    assert "payload mismatch" not in v.detail


def test_mutation_c_the_listener_probe_is_load_bearing(tmp_path):
    """(c) MUTATION LEG: a mutant whose listener probe is dead LOSES the fixed
    behaviour (the behavioural pin above goes RED against it)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/probe.py",
        "    try:\n"
        "        with socket.create_connection((target, port_int), timeout=timeout_s):\n"
        "            return True\n"
        "    except OSError:\n"
        "        return False",
        "    return False",
        "mutant_probe",
    )
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    # a deep backlog: each probe completes a handshake and the connection is
    # never accepted, so a shallow backlog would drop the later probes
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert mutant.main_listener_live("127.0.0.1", port) is False
    finally:
        srv.close()


def test_mutation_e_the_stand_down_streak_is_load_bearing(tmp_path):
    """(e) MUTATION LEG: a mutant that never exhausts a stand-down streak
    LOSES the fixed behaviour (the behavioural pin above goes RED against it)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/monitor.py",
        "        if self._stand_down_streak < self.stand_down_exhaust_after:\n"
        "            return outcome",
        "        if True:\n"
        "            return outcome",
        "mutant_monitor",
    )
    repo = _FakeRepo()
    alarms: list = []
    mon = mutant.SatelliteReEnsureMonitor(
        manifest=M.fenced_rig_manifest(),
        ensure_fn=lambda: None,
        repo=repo,
        alarm=_async_alarm(alarms),
        logger_=logging.getLogger("pin.satellites.roll_repair.mutant"),
        main_up_fn=lambda: False,
        ensure_in_flight_fn=lambda: False,
        deps=_FakeDeps(),
        enabled=True,
        initial_delay_s=0.0,
        interval_s=0.0,
        base_backoff_s=0.0,
        max_backoff_s=0.0,
        max_attempts=5,
        cooldown_s=600.0,
    )

    async def _drive():
        return [await mon.run_once() for _ in range(6)]

    results = asyncio.run(_drive())
    assert mutant.TICK_EXHAUSTED not in results
    assert not alarms
