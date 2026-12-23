"""Unit tests for ``daemon.satellites.version`` — E13 local version resolution.

All ``/proc`` reads are against an INJECTED ``proc_root`` fake tree; no real
``/proc`` dependence and no socket. Covers the exe-leg parse (standard,
``(deleted)``, venv/system interpreter), the start-time corroboration, EACCES
and missing-pid fail-safe, older-than-release, and kingdom release info.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

from daemon.satellites import version as V

_VER = "v0.32.90"


def _write_proc(
    proc_root: Path,
    pid: int,
    exe_target: str | None = "MISSING",
    starttime_ticks: int = 100,
    btime: int | None = 1000,
    write_stat: bool = True,
) -> None:
    """A fake ``/proc`` tree: the pid dir, the ``exe`` symlink, the stat.

    ``btime=None`` omits the btime line (the start epoch is then UNAVAILABLE —
    the "the btime read failed" shape).
    """
    proc_root.mkdir(parents=True, exist_ok=True)
    pdir = proc_root / str(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    if exe_target is not None and exe_target != "MISSING":
        os.symlink(exe_target, pdir / "exe")
    if write_stat:
        rest = ["0"] * 20
        rest[0] = "S"
        rest[19] = str(starttime_ticks)
        (pdir / "stat").write_text(f"{pid} (satellite) " + " ".join(rest) + "\n")
    if btime is None:
        (proc_root / "stat").write_text("cpu  0 0 0\n")
    else:
        (proc_root / "stat").write_text(f"cpu  0 0 0\nbtime {btime}\n")


# ── read_exe_release ────────────────────────────────────────────────────
def test_read_exe_release_standard():
    assert V.read_exe_release("/home/nea/agents-ensemble/releases/v0.32.90/ensemble-prod") == "v0.32.90"


def test_read_exe_release_deleted_suffix():
    assert (
        V.read_exe_release("/home/nea/agents-ensemble/releases/v0.32.90/ensemble-prod (deleted)")
        == "v0.32.90"
    )


@pytest.mark.parametrize(
    "path",
    [
        "/home/nea/.local/share/uv/python/cpython-3.13.15/bin/python3.13",
        "/usr/bin/python3",
        "/home/nea/agents-ensemble/current/ensemble-prod",
        "/home/nea/agents-ensemble/releases/v0.32.90/other-binary",
        "",
        None,
    ],
)
def test_read_exe_release_non_standard(path):
    assert V.read_exe_release(path) is None


# ── kingdom_release_info ────────────────────────────────────────────────
def test_kingdom_release_info_ok(tmp_path):
    rel = tmp_path / "releases" / _VER
    rel.mkdir(parents=True)
    exe = rel / "ensemble-prod"
    exe.write_text("")
    release, release_dir, mtime = V.kingdom_release_info(str(exe))
    assert release == _VER
    assert release_dir == str(rel.resolve())
    assert isinstance(mtime, float)


def test_kingdom_release_info_non_standard():
    release, release_dir, mtime = V.kingdom_release_info("/usr/bin/python3")
    assert (release, release_dir, mtime) == (None, None, None)


# ── resolve_satellite_version ───────────────────────────────────────────
def test_same_release_consistent(tmp_path):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe, starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=1000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "same"
    assert v.release == _VER
    assert v.corroboration == "consistent"


def test_different_release(tmp_path):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/v0.31.0/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=1000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "different"
    assert v.release == "v0.31.0"


def test_older_satellite_claim_corroborated_against_own_release(tmp_path):
    """V1-shaped: an older satellite started BEFORE the kingdom's release dir
    was staged must corroborate against ITS OWN release dir, not the kingdom's.

    Kingdom is ``v0.32.97`` (release_mtime 5000); the satellite claims
    ``v0.32.90`` whose dir mtime is 900. Start epoch = 1000 + 100/100 = 1001:
    AFTER its own release dir mtime (900), BEFORE the kingdom's (5000).
    """
    proc = tmp_path / "proc"
    old_release_dir = tmp_path / "releases" / "v0.32.90"
    old_release_dir.mkdir(parents=True)
    os.utime(old_release_dir, (900, 900))  # its own dir mtime, long before now
    exe = str(old_release_dir / "ensemble-prod")
    _write_proc(proc, 4242, exe_target=exe, starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242,
        kingdom_release="v0.32.97",
        release_mtime=5000.0,
        proc_root=str(proc),
        clk_tck=100,
    )
    assert v.state == "different"
    assert v.release == "v0.32.90"
    assert v.corroboration == "consistent"


def test_older_satellite_claim_install_root_fallback(tmp_path):
    """The claimed dir is stat'ed via ``<install_root>/releases/<claim>`` when
    the exe target itself cannot be stat'ed."""
    proc = tmp_path / "proc"
    install = tmp_path / "install"
    own_dir = install / "releases" / "v0.32.90"
    own_dir.mkdir(parents=True)
    os.utime(own_dir, (900, 900))
    # The exe link points at a (now-gone) deleted release dir.
    exe = str(tmp_path / "gone" / "releases" / "v0.32.90" / "ensemble-prod")
    _write_proc(proc, 4242, exe_target=exe, starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242,
        kingdom_release="v0.32.97",
        release_mtime=5000.0,
        proc_root=str(proc),
        clk_tck=100,
        install_root=str(install),
    )
    assert v.state == "different"
    assert v.corroboration == "consistent"


def test_deleted_suffix_parses_release(tmp_path):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod (deleted)"
    _write_proc(proc, 4242, exe_target=exe)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=1000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "same"
    assert v.release == _VER


def test_venv_interpreter_unestablishable(tmp_path):
    proc = tmp_path / "proc"
    exe = "/home/nea/.local/share/uv/python/cpython-3.13.15/bin/python3.13"
    _write_proc(proc, 4242, exe_target=exe, starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=1000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "unestablishable"
    assert v.release is None
    # No claimed release ⇒ no release dir to corroborate against.
    assert v.corroboration == "unavailable"


def test_missing_pid_unestablishable(tmp_path):
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "stat").write_text("btime 1000\n")
    v = V.resolve_satellite_version(
        9999, kingdom_release=_VER, release_mtime=None, proc_root=str(proc)
    )
    assert v.state == "unestablishable"
    assert v.satellite_exe is None
    assert v.corroboration == "unavailable"


def test_eacces_unestablishable(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)

    def _denied(path, *a, **k):
        raise PermissionError("EACCES")

    monkeypatch.setattr(os, "readlink", _denied)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=1000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "unestablishable"
    assert v.satellite_exe is None


def test_older_than_release_inconsistent(tmp_path):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod"
    # Realistic: the CLAIMED release dir already exists (mtime 5000) and the
    # process started (= 1001) BEFORE it ⇒ field-impossible, cannot be running it.
    (tmp_path / "releases" / _VER).mkdir(parents=True)
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe, starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=5000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "unestablishable"
    assert v.corroboration == "inconsistent"


def test_kingdom_release_none_unestablishable(tmp_path):
    proc = tmp_path / "proc"
    claimed_dir = tmp_path / "releases" / _VER
    claimed_dir.mkdir(parents=True)
    os.utime(claimed_dir, (900, 900))
    exe = str(claimed_dir / "ensemble-prod")
    _write_proc(proc, 4242, exe_target=exe)
    v = V.resolve_satellite_version(
        4242, kingdom_release=None, release_mtime=1000.0, proc_root=str(proc), clk_tck=100
    )
    assert v.state == "unestablishable"
    assert v.release == _VER
    # kingdom_release is None ⇒ the kingdom mtime can never judge the claim;
    # the claimed dir (mtime 900) precedes the start (1001) ⇒ consistent.
    assert v.corroboration == "consistent"


def test_release_mtime_none_primary_decides(tmp_path):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod"
    _write_proc(proc, 4242, exe_target=exe)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=None, proc_root=str(proc)
    )
    assert v.state == "same"
    assert v.corroboration == "unavailable"


def test_start_unavailable_release_mtime_set(tmp_path):
    proc = tmp_path / "proc"
    exe = f"{tmp_path}/releases/{_VER}/ensemble-prod"
    # no stat file for the pid → start unavailable
    _write_proc(proc, 4242, exe_target=exe, write_stat=False)
    v = V.resolve_satellite_version(
        4242, kingdom_release=_VER, release_mtime=1000.0, proc_root=str(proc)
    )
    assert v.state == "same"
    assert v.corroboration == "unavailable"


# ── exe-FILE mtime corroboration (dir mtime must not falsify a claim) ───
def test_dir_mtime_bump_does_not_falsify_claim(tmp_path):
    """A runtime write into the payload bumps the release DIR mtime; the
    claimed EXE FILE mtime is the truth. Claim v0.32.114, kingdom v0.32.131 ⇒
    different/consistent.

    The timeline is the LIVE INCIDENT's own, and it DISCRIMINATES (M1): the
    payload file is OLDER than the process start, and the release DIR is
    NEWER than it (``file < start < dir``). A mutant that reads the release
    DIR mtime instead of the claimed FILE mtime therefore sees a post-start
    "release" and goes inconsistent — this pin goes RED against it.
    """
    start = int(time.time()) + 1
    proc = tmp_path / "proc"
    claimed_dir = tmp_path / "releases" / "v0.32.114"
    claimed_dir.mkdir(parents=True)
    exe = claimed_dir / "ensemble-prod"
    exe.write_text("")
    os.utime(exe, (start - 3600, start - 3600))  # the FILE: an hour before the start
    os.utime(claimed_dir, (start + 1000, start + 1000))  # the DIR: written after
    _write_proc(proc, 4242, exe_target=str(exe), starttime_ticks=0, btime=start)
    v = V.resolve_satellite_version(
        4242,
        kingdom_release="v0.32.131",
        release_mtime=float(start + 1000),
        proc_root=str(proc),
        clk_tck=100,
    )
    assert v.state == "different"
    assert v.release == "v0.32.114"
    assert v.corroboration == "consistent"


def test_exe_mtime_newer_than_start_is_inconsistent(tmp_path):
    """kingdom == claim with release_mtime None forces the real stat: the exe
    FILE mtime 5000 (dir 900) postdates start 1001 ⇒ unestablishable."""
    proc = tmp_path / "proc"
    claimed_dir = tmp_path / "releases" / _VER
    claimed_dir.mkdir(parents=True)
    exe = claimed_dir / "ensemble-prod"
    exe.write_text("")
    os.utime(exe, (5000, 5000))
    os.utime(claimed_dir, (900, 900))
    _write_proc(proc, 4242, exe_target=str(exe), starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER,
        release_mtime=None,
        proc_root=str(proc),
        clk_tck=100,
    )
    assert v.state == "unestablishable"
    assert v.corroboration == "inconsistent"


def test_kingdom_release_mtime_fast_path_preserved(tmp_path):
    """The kingdom fast path still judges by release_mtime when supplied."""
    proc = tmp_path / "proc"
    claimed_dir = tmp_path / "releases" / _VER
    claimed_dir.mkdir(parents=True)
    exe = claimed_dir / "ensemble-prod"
    exe.write_text("")
    os.utime(exe, (900, 900))
    os.utime(claimed_dir, (900, 900))
    _write_proc(proc, 4242, exe_target=str(exe), starttime_ticks=100, btime=1000)
    v = V.resolve_satellite_version(
        4242,
        kingdom_release=_VER,
        release_mtime=5000.0,
        proc_root=str(proc),
        clk_tck=100,
    )
    assert v.state == "unestablishable"
    assert v.corroboration == "inconsistent"


def test_kingdom_release_info_stats_exe_file(tmp_path):
    """kingdom_release_info's mtime is the exe FILE's, not the dir's."""
    rel = tmp_path / "releases" / _VER
    rel.mkdir(parents=True)
    exe = rel / "ensemble-prod"
    exe.write_text("")
    os.utime(exe, (900, 900))
    os.utime(rel, (5000, 5000))
    release, release_dir, mtime = V.kingdom_release_info(str(exe))
    assert release == _VER
    assert release_dir == str(rel.resolve())
    assert mtime == 900


# ═══════════════════════════════════════════════════════════════════════════
# The PAYLOAD-IDENTITY corroboration + the ctime veto (the roll-repair lane).
# Receipt: .agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle2.md
# ═══════════════════════════════════════════════════════════════════════════

_VER_NEW = "v0.32.131"
_VER_OLD = "v0.32.114"


class _FakeStat:
    """A stat result stub (identity + mtime + ctime) for the injected ``stat_fn``."""

    def __init__(self, st_mtime, st_dev=1, st_ino=1, st_size=10, st_ctime=0.0):
        self.st_mtime = st_mtime
        self.st_dev = st_dev
        self.st_ino = st_ino
        self.st_size = st_size
        self.st_ctime = st_ctime


def _load_mutant(tmp_path, rel_source, old, new, module_name):
    """Copy a shipped module, mutate it, and load the mutant standalone."""
    src = Path(__file__).resolve().parents[3] / rel_source
    text = src.read_text()
    assert old in text, f"the mutation anchor is gone from {rel_source}: {old!r}"
    mutated = text.replace(old, new, 1)
    target = tmp_path / f"{module_name}.py"
    target.write_text(mutated)
    spec = importlib.util.spec_from_file_location(module_name, target)
    module = importlib.util.module_from_spec(spec)
    # The module MUST be in sys.modules BEFORE it is executed: a dataclass
    # decorator resolves its own annotations through sys.modules[cls.__module__].
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


# ── MUTATION legs: the corroboration must be load-bearing ────────────────────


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
    # the FIXED behaviour: unestablishable + "payload mismatch"
    assert v.state != "unestablishable"
    assert "payload mismatch" not in v.detail


def test_mutation_a_a_proven_identity_never_rescues_the_mtime_veto(tmp_path):
    """(a) MF-4 MUTATION LEG: a mutant whose "proven" identity OVERRIDES the
    mtime verdict loses the safety property — the behavioural pin above
    (MF-4(i)) must go RED against it."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/version.py",
        '        elif payload_identity == "proven" and corroboration == "unavailable":\n'
        '            corroboration = "consistent"',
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
