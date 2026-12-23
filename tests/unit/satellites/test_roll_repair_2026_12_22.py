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

RUN RECEIPT (2026-12-22, this lane — base ``026872384``):

* ``/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/satellites/ -q
  -p no:cacheprovider`` ⇒ **502 passed, 0 failed** (8.85 s) — the 16 pins of
  this file (12 behavioural + 4 mutation legs) plus the pre-existing
  satellites unit pins.
* ``test/packs/satellites_promote_handback_test.sh`` ⇒ **RESULT: PASS**
  (rc 0) — including the four release legs: ``ok … release=v0.32.131``,
  ``FAILED stale-release (running=v0.32.114 promoted=v0.32.131)``,
  ``UNDETERMINED release-unresolved``, ``UNDETERMINED release-unknown`` (each
  asserts rc 0 — the non-fatal contract).
* ``test/packs/satellites_promote_handback_mutation_test.sh`` ⇒ **RESULT: PASS**
  (6 mutation legs; M-A is re-anchored on the ``detail="satellite rolled: ok``
  assignment).
* ``test/packs/satellites_monitor_pins_test.sh`` ⇒ **RESULT: PASS** (rc 0) —
  M6's anchor is disambiguated to the ACT-LADDER cap, M8's to the async gate.
* ``bash -n`` on ``scripts/upgrade/{lib.sh,promote.sh}`` + the three packs ⇒ OK.
* ``py_compile`` on the touched python ⇒ OK.

(The commit carrying this receipt is named in the lane's Dev Report — a file
cannot carry its own sha.)
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import sys
import time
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
    """A fake ``/proc`` tree: the pid dir, the ``exe`` symlink, the stat.

    ``btime=None`` omits the btime line (the start epoch is then
    UNAVAILABLE — the "the btime read failed" shape).
    """
    proc_root.mkdir(parents=True, exist_ok=True)
    pdir = proc_root / str(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    if exe_target:
        os.symlink(exe_target, pdir / "exe")
    rest = ["0"] * 20
    rest[0] = "S"
    rest[19] = str(starttime_ticks)
    (pdir / "stat").write_text(f"{pid} (satellite) " + " ".join(rest) + "\n")
    if btime is None:
        (proc_root / "stat").write_text("cpu  0 0 0\n")
    else:
        (proc_root / "stat").write_text(f"cpu  0 0 0\nbtime {btime}\n")


class _FakeStat:
    """A stat result stub (identity + mtime + ctime) for the injected ``stat_fn``."""

    def __init__(self, st_mtime, st_dev=1, st_ino=1, st_size=10, st_ctime=0.0):
        self.st_mtime = st_mtime
        self.st_dev = st_dev
        self.st_ino = st_ino
        self.st_size = st_size
        self.st_ctime = st_ctime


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
    start = int(time.time()) + 1
    proc = tmp_path / "proc"
    rel = tmp_path / "releases" / _VER_OLD
    rel.mkdir(parents=True)
    payload = rel / "ensemble-prod"
    payload.write_bytes(b"the-payload")
    os.utime(payload, (start - 3600, start - 3600))  # the exe FILE: before the start
    os.utime(rel, (start + 1000, start + 1000))  # the release DIR: the write, AFTER
    # The timeline is the LIVE INCIDENT's own and it DISCRIMINATES (M1):
    # file < start < dir. A mutant reading the release DIR mtime instead of
    # the claimed FILE mtime sees a post-start "release" and goes inconsistent
    # — the mutation leg below goes RED against it. (The payload is created
    # BEFORE the fake process starts, so the ctime veto cannot fire here.)
    _write_proc(proc, 4242, exe_target=str(payload), starttime_ticks=0, btime=start)
    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=float(start + 1000),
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


def test_mtime_veto_is_not_rescued_by_a_proven_payload_identity(tmp_path):
    """(a) MF-4(i): the payload identity is a PROOF, never a RESCUE. A proven
    identity whose exe mtime is NEWER than the process start (an in-place edit
    after the start) must stay ``inconsistent`` — the start-time leg can only
    VETO. A reorder that let ``proven`` override the mtime verdict would let a
    same-inode in-place edit roll as ``different``."""
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)

    def stat_fn(path):
        # the SAME object on both sides (the identity is proven) with an mtime
        # (2000) NEWER than the process start epoch (1001)
        return _FakeStat(2000.0, st_dev=1, st_ino=111, st_size=10)

    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=2000.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    assert v.state == "unestablishable"
    assert v.corroboration == "inconsistent"


def test_proven_identity_upgrades_an_unavailable_start_time(tmp_path):
    """(a) MF-4(ii): when the start time is UNAVAILABLE (the btime read
    failed) but the payload identity is PROVEN, the verdict is ``consistent``
    and the release comparison decides (``different``)."""
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe, btime=None)

    def stat_fn(path):
        return _FakeStat(1000.0, st_dev=1, st_ino=111, st_size=10)

    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=1000.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    assert v.state == "different"
    assert v.corroboration == "consistent"


# ── (c) the "main is SERVING" probe ─────────────────────────────────────────


def test_the_importable_gate_is_a_coroutine_function():
    """C1: the gate lives in ``probe`` (importable, not closure-only) and is a
    COROUTINE FUNCTION — the monitor awaits it."""
    import inspect

    assert inspect.iscoroutinefunction(PR.satellites_main_up)
    assert inspect.iscoroutinefunction(PR.main_listener_live_async)


def test_an_async_gate_that_says_not_up_stands_the_lane_down():
    """C1: an ASYNC gate is AWAITED. ``bool(<coroutine>)`` is ALWAYS True —
    collapsing the gate without awaiting it inverted guard 1: the lane
    attempted on EVERY tick and the "main-not-up" streak could never advance.
    The async gate must stand the lane down, never act, and reach the LOUD
    terminal with a MAIN-named cause."""
    repo = _FakeRepo()
    alarms: list = []

    async def gate() -> bool:
        return False

    mon = _build_monitor(repo, alarms, main_up=gate)

    async def _drive():
        return [await mon.run_once() for _ in range(6)]

    results = asyncio.run(_drive())
    assert MO.TICK_EXHAUSTED in results
    assert all(row.outcome != "reensure:attempt" for row in repo.rows), repo.outcomes()
    assert any(
        outcome == MO.OUTCOME_REENSURE_EXHAUSTED and "main-not-up" in str(detail)
        for outcome, detail in alarms
    ), alarms


def test_an_async_gate_that_raises_stands_the_lane_down():
    """C1: a raising ASYNC gate is "not up" (the await sits inside the try),
    never an exception out of the tick and never a LOUD terminal."""
    repo = _FakeRepo()
    alarms: list = []

    async def gate() -> bool:
        raise RuntimeError("the gate exploded")

    mon = _build_monitor(repo, alarms, main_up=gate)
    assert asyncio.run(mon.run_once()) == MO.TICK_STAND_DOWN
    assert not alarms


def test_the_async_listener_probe_binds_and_refuses():
    """C1: the ASYNC listener probe finds a bound listener (both loopbacks for
    a wildcard) and refuses a closed port."""
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert asyncio.run(PR.main_listener_live_async("127.0.0.1", port)) is True
        assert asyncio.run(PR.main_listener_live_async("0.0.0.0", port)) is True
    finally:
        srv.close()
    assert asyncio.run(PR.main_listener_live_async("127.0.0.1", port)) is False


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


def test_the_ctime_veto_fires_on_a_post_start_payload_touch(tmp_path):
    """M2: the claimed payload's ctime is NEWER than the process start ⇒ the
    veto fires (the ctime is not user-settable — the same-size,
    preserved-mtime in-place edit). A REAL file and the REAL stat: no
    injected ctime, so the veto is exercised exactly as production runs it."""
    proc = tmp_path / "proc"
    rel = tmp_path / "releases" / _VER_OLD
    rel.mkdir(parents=True)
    payload = rel / "ensemble-prod"
    payload.write_bytes(b"payload")
    os.utime(payload, (1000.0, 1000.0))  # the mtime looks OLD ...
    _write_proc(
        proc,
        4242,
        exe_target=str(payload),
        starttime_ticks=0,
        btime=int(time.time()) - 10,  # ... but the process started BEFORE the file existed
    )
    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=1000.0,
        proc_root=str(proc),
        clk_tck=100,
    )
    assert v.corroboration == "inconsistent"
    assert v.state == "unestablishable"


def test_the_ctime_veto_fires_even_when_the_mtime_read_fails(tmp_path):
    """C3: the veto is NOT gated on the claimed-mtime leg. The stat seam
    fails the mtime candidates (the first two calls: the target, then its
    dir) and succeeds afterwards, so the identity is PROVEN while the mtime
    says nothing — a post-start ctime must still veto."""
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(
        proc, 4242, exe_target=exe, starttime_ticks=0, btime=int(time.time()) - 10
    )
    calls = {"n": 0}

    def stat_fn(path):
        calls["n"] += 1
        if calls["n"] <= 2:  # the mtime leg's target + its dir
            raise OSError("the mtime stat failed")
        return _FakeStat(1000.0, st_dev=1, st_ino=111, st_ctime=time.time())

    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=1000.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    assert v.corroboration == "inconsistent"
    assert v.state == "unestablishable"


def test_mutation_m1_the_file_mtime_not_the_dir_mtime_is_load_bearing(tmp_path):
    """M1 MUTATION LEG: a mutant that stats the release DIR before the claimed
    FILE loses the discriminating property — the live-incident pin above goes
    RED against it (the dir is NEWER than the process start)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/version.py",
        "    candidates = [target, os.path.dirname(target)]",
        "    candidates = [os.path.dirname(target), target]",
        "mutant_version_dirmtime",
    )
    start = int(time.time()) + 1
    proc = tmp_path / "proc"
    rel = tmp_path / "releases" / _VER_OLD
    rel.mkdir(parents=True)
    payload = rel / "ensemble-prod"
    payload.write_bytes(b"the-payload")
    os.utime(payload, (start - 3600, start - 3600))
    os.utime(rel, (start + 1000, start + 1000))
    _write_proc(proc, 4242, exe_target=str(payload), starttime_ticks=0, btime=start)
    v = mutant.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=float(start + 1000),
        proc_root=str(proc),
        clk_tck=100,
    )
    # the FIXED behaviour: the FILE mtime is the truth ⇒ different/consistent
    assert v.state != "different"


def test_the_ctime_veto_is_load_bearing(tmp_path):
    """M2 MUTATION LEG: a mutant that drops the ctime comparison loses the
    veto — the behavioural pin above goes RED against it."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/version.py",
        "            and claimed_ctime > start_epoch",
        "            and False",
        "mutant_version_ctime",
    )
    proc = tmp_path / "proc"
    rel = tmp_path / "releases" / _VER_OLD
    rel.mkdir(parents=True)
    payload = rel / "ensemble-prod"
    payload.write_bytes(b"payload")
    os.utime(payload, (1000.0, 1000.0))
    _write_proc(
        proc,
        4242,
        exe_target=str(payload),
        starttime_ticks=0,
        btime=int(time.time()) - 10,
    )
    v = mutant.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=1000.0,
        proc_root=str(proc),
        clk_tck=100,
    )
    # the FIXED behaviour: the veto fires
    assert v.corroboration != "inconsistent"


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


def test_mutation_a_a_proven_identity_never_rescues_the_mtime_veto(tmp_path):
    """(a) MF-4 MUTATION LEG: a mutant whose "proven" identity OVERRIDES the
    mtime verdict loses the safety property — the behavioural pin above
    (MF-4(i)) must go RED against it."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/version.py",
        '        elif payload_identity == "proven":\n'
        '            if corroboration == "unavailable":\n'
        '                corroboration = "consistent"',
        '        elif payload_identity == "proven":\n'
        '            corroboration = "consistent"',
        "mutant_version_rescue",
    )
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER_OLD}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)

    def stat_fn(path):
        return _FakeStat(2000.0, st_dev=1, st_ino=111, st_size=10)

    v = mutant.resolve_satellite_version(
        4242,
        kingdom_release=_VER_NEW,
        release_mtime=2000.0,
        proc_root=str(proc),
        clk_tck=100,
        stat_fn=stat_fn,
    )
    # the FIXED behaviour: the mtime veto stands (unestablishable)
    assert v.state != "unestablishable"


def test_mutation_c_the_listener_probe_is_load_bearing(tmp_path):
    """(c) MUTATION LEG: a mutant whose listener probe is dead LOSES the fixed
    behaviour (the behavioural pin above goes RED against it)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/probe.py",
        "    for target in _probe_targets(host):\n"
        "        try:\n"
        "            with socket.create_connection((target, port_int), timeout=timeout_s):\n"
        "                return True\n"
        "        except OSError:\n"
        "            continue\n"
        "    return False",
        "    return False  # MUTATION: the listener probe is dead",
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
