"""Hygiene tests for the real-boot notify E2E harness (``live_view_notify_delivery_e2e``).

WHAT THIS PINS
--------------
The wave-scratch teardown contract of the harness (the mkdtemp-without-
teardown class): a wave root MUST be gone after a run, on the PASS path and
on a FORCED-FAILURE path alike.  The sandbox COUNT under a base dir is the
measure (``/tmp/notify-e2e-<8 chars>`` in production; ``tmp_path`` here):

    baseline = count of wave dirs under BASE before
    ...drive the harness...
    count after == baseline

Cheap by construction: NO daemon boot, no DB, no LLM.  The harness's own
fence lifecycle is driven in-process (``Harness`` -> ``make_fence`` ->
``cleanup_fence``) and the failure path raises inside the same
``try/finally`` the runner uses.  Dual-layer timeout: the pytest mark (60 s)
AND the pack command's ``timeout 300``.

Run::

    timeout 300 env <fence> .venv/bin/python -m pytest \\
        tests/e2e/test_live_view_notify_harness_hygiene.py -p no:cacheprovider -q
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
WT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import live_view_notify_delivery_e2e as harness_mod  # noqa: E402

pytestmark = [pytest.mark.timeout(60)]

WAVE_GLOB = harness_mod.WAVE_DIR_GLOB


def wave_dirs(base: Path) -> list[Path]:
    """The wave roots under ``base`` (the sandbox-count measure)."""
    return sorted(p for p in base.glob(WAVE_GLOB) if p.is_dir())


def make_harness(base: Path) -> harness_mod.Harness:
    """A Harness with its fence under ``base`` (no ports, no env, no boot)."""
    args = argparse.Namespace(
        scenario="smoke", main_port=0, sidecar_port=0, keep=False,
        code_sha=None, code_root=str(WT), scale_n=None, creator_style=None,
    )
    harness = harness_mod.Harness(args)
    harness.make_fence(base=base)
    return harness


# ─────────────────────────────────────────────────────────────────────
# The two required paths
# ─────────────────────────────────────────────────────────────────────


def test_sandbox_count_returns_to_baseline_pass_path(tmp_path: Path) -> None:
    """PASS path: the wave root is created, then removed by cleanup_fence."""
    baseline = len(wave_dirs(tmp_path))
    harness = make_harness(tmp_path)
    assert harness.root is not None
    assert len(wave_dirs(tmp_path)) == baseline + 1, "the fence must be a wave root"
    result = harness.cleanup_fence()
    assert result["removed"] is True
    assert result["reclaimed_bytes"] > 0
    assert len(wave_dirs(tmp_path)) == baseline


def test_sandbox_count_returns_to_baseline_forced_failure_path(
    tmp_path: Path,
) -> None:
    """FAILURE path: an exception mid-run still leaves no wave root behind.

    Mirrors the runner's shape exactly: ``try: ... raise`` / ``finally:
    cleanup_fence()``.
    """
    baseline = len(wave_dirs(tmp_path))
    harness = make_harness(tmp_path)
    with pytest.raises(RuntimeError):
        try:
            raise RuntimeError("forced scenario failure (the mkdtemp-without-teardown class)")
        finally:
            harness.cleanup_fence()
    assert len(wave_dirs(tmp_path)) == baseline


# ─────────────────────────────────────────────────────────────────────
# Guards around the same contract
# ─────────────────────────────────────────────────────────────────────


def test_atexit_net_removes_a_leaked_wave_root(tmp_path: Path) -> None:
    """The atexit hook is the last-resort net when no finally runs."""
    baseline = len(wave_dirs(tmp_path))
    harness = make_harness(tmp_path)
    harness._atexit_cleanup()  # what the interpreter calls at exit
    assert len(wave_dirs(tmp_path)) == baseline


def test_keep_flag_disarms_the_atexit_net(tmp_path: Path) -> None:
    """``--keep`` retains the root deliberately (mark_kept disarms the net)."""
    harness = make_harness(tmp_path)
    harness.mark_kept()
    harness._atexit_cleanup()
    assert harness.root is not None and harness.root.exists()
    harness._wave_finished = False  # restore for the real cleanup
    harness.cleanup_fence()


def test_escape_guard_refuses_a_foreign_root(tmp_path: Path) -> None:
    """The escape guard: a root outside the fence base is never removed."""
    harness = make_harness(tmp_path)
    foreign = tmp_path / "not-a-wave"
    foreign.mkdir()
    harness.root = foreign
    with pytest.raises(harness_mod.HarnessError):
        harness.cleanup_fence()
    assert foreign.exists()


def test_sweep_removes_stale_keeps_fresh_and_live(tmp_path: Path) -> None:
    """The retention sweep: stale+dead removed; fresh and live kept."""
    stale = tmp_path / "notify-e2e-stale001"
    fresh = tmp_path / "notify-e2e-fresh001"
    live = tmp_path / "notify-e2e-live0001"
    for d in (stale, fresh, live):
        d.mkdir()
        (d / "payload.bin").write_bytes(b"x" * 1024)
    old = time.time() - (harness_mod.STALE_AFTER_MINUTES + 5) * 60
    for d in (stale, live):
        os.utime(d, (old, old))
    # A live process sits in `live` (this test's own cwd trick: a child
    # shell whose cwd IS the dir) so the sweep must keep it.
    child = subprocess.Popen(
        ["/bin/sh", "-c", f"cd {live} && sleep 30"],
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            live_now, _ = harness_mod.path_referenced_by_live_process(live)
            if live_now:
                break
            time.sleep(0.1)
        result = harness_mod.sweep_stale_wave_dirs(
            log=lambda _m: None, base=tmp_path
        )
    finally:
        child.terminate()
        child.wait(timeout=10)
    removed_names = {entry["name"] for entry in result["removed"]}
    kept_names = {entry["name"] for entry in result["kept"]}
    assert stale.name in removed_names
    assert not stale.exists()
    assert fresh.name in kept_names and fresh.exists()
    assert live.name in kept_names and live.exists()
    assert result["reclaimed_bytes"] >= 1024
    # Cleanup the kept dirs so tmp_path stays tidy.
    for d in (fresh, live):
        harness_mod._guarded_rmtree(d, base=tmp_path)


def test_wave_lock_refuses_a_second_wave(tmp_path: Path) -> None:
    """One live wave max: the second acquire is refused with exit-code 2."""
    lock_path = tmp_path / "wave.lock"
    first = harness_mod.WaveLock(str(lock_path))
    second = harness_mod.WaveLock(str(lock_path))
    ok, _ = first.acquire()
    assert ok is True
    try:
        refused, why = second.acquire()
        assert refused is False
        assert str(os.getpid()) in why
    finally:
        second.release()
        first.release()
    # After the holder releases, the next wave proceeds.
    third = harness_mod.WaveLock(str(lock_path))
    ok, _ = third.acquire()
    assert ok is True
    third.release()
