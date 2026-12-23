"""Unit tests for ``daemon.satellites.version`` — E13 local version resolution.

All ``/proc`` reads are against an INJECTED ``proc_root`` fake tree; no real
``/proc`` dependence and no socket. Covers the exe-leg parse (standard,
``(deleted)``, venv/system interpreter), the start-time corroboration, EACCES
and missing-pid fail-safe, older-than-release, and kingdom release info.
"""

from __future__ import annotations

import os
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
    btime: int = 1000,
    write_stat: bool = True,
) -> None:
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
    claimed EXE FILE mtime is the truth. Claim v0.32.114 (file mtime 900,
    dir mtime 5000), kingdom v0.32.131 ⇒ different/consistent.

    The timeline is REAL (2026-12-22 roll-repair): the payload is created
    FIRST, then the fake process starts AFTER it — so the payload's ctime
    (which is not user-settable) precedes the start and the ctime veto does
    not fire. A synthetic 1970-era start epoch would make the veto fire on a
    physically impossible timeline (a file created "now" that a 1970 process
    allegedly runs).
    """
    proc = tmp_path / "proc"
    claimed_dir = tmp_path / "releases" / "v0.32.114"
    claimed_dir.mkdir(parents=True)
    exe = claimed_dir / "ensemble-prod"
    exe.write_text("")
    os.utime(exe, (900, 900))
    os.utime(claimed_dir, (5000, 5000))
    _write_proc(
        proc,
        4242,
        exe_target=str(exe),
        starttime_ticks=0,
        # The start epoch is ONE SECOND after the payload's last metadata
        # change (the ctime is a float; the fake btime is an integer — a
        # same-second start would land BEFORE the ctime and trip the veto on
        # a physically fine timeline).
        btime=int(time.time()) + 1,
    )
    v = V.resolve_satellite_version(
        4242,
        kingdom_release="v0.32.131",
        release_mtime=5000.0,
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
