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
import json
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


# ─────────────────────────────────────────────────────────────────────
# MA-7: no token shape may reach the evidence or the printed summary
# ─────────────────────────────────────────────────────────────────────


def test_no_token_shape_reaches_the_evidence_or_the_summary(tmp_path: Path) -> None:
    """The redaction net: the evidence + the printed summary carry NO token.

    The review's MA-7: the raw response headers (incl. ``Set-Cookie:
    view_grant=…``) were STORED, and the human summary printed the
    UNREDACTED dict — a live-shaped token on stdout.

    This drives the REAL path (the same ``write_evidence`` the runner
    calls) with a payload shaped like the smoke's, then greps both the
    written evidence AND the returned (printed) dict for the token
    shapes.  The allow-listed headers must SURVIVE (the evidence keeps
    its status-relevant parts).
    """
    harness = make_harness(tmp_path)
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    harness.evidence_dir = evidence_dir

    live_grant = "live-grant-value-0123456789abcdef"
    live_token = "live-view-write-token-abcdef0123456789"
    payload = {
        "scenario": "smoke",
        "passcode_post": {
            "status_code": 302,
            "set_cookie_present": True,
            "location": "/views/public/reports/qa/page.html?view_grant="
                        + live_grant,
            "body_head": "redirecting: view_grant=" + live_grant,
            "headers": {
                "Content-Type": "text/html; charset=utf-8",
                "Retry-After": "12",
                "Location": "/views/public/reports/qa/page.html?view_grant="
                            + live_grant,
                "Set-Cookie": "view_grant=" + live_grant + "; Path=/; HttpOnly",
                "Authorization": "Bearer " + live_token,
                "Cookie": "view_grant=" + live_grant,
            },
        },
        "shell_page": {
            "status_code": 200,
            "token_fingerprint": "deadbeef",
            "headers": {"Set-Cookie": "view_grant=" + live_grant},
        },
        "notify": {"status_code": 200, "body": {"answer_set_hash": "abc"}},
    }

    redacted = harness.write_evidence(payload)
    written = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(evidence_dir.iterdir())
    )
    printed = json.dumps(redacted, indent=2, default=str)

    for label, blob in (("evidence", written), ("summary", printed)):
        assert "view_grant=" not in blob or "<redacted:" in blob, (
            f"{label} carries a raw view_grant value"
        )
        assert live_grant not in blob, f"{label} carries the live grant value"
        assert live_token not in blob, f"{label} carries the live token value"
        assert "Set-Cookie" not in blob, f"{label} carries a raw Set-Cookie header"
        assert "Authorization" not in blob, f"{label} carries an Authorization header"

    # The raw header dict never survives the allow-list.
    headers = payload["passcode_post"]["headers"]
    kept = harness_mod.allowlisted_headers(headers)
    assert set(kept) == {"content-type", "retry-after", "location"}, kept
    assert live_grant not in json.dumps(kept), kept

    # …and the status-relevant headers DO survive.
    assert kept["content-type"] == "text/html; charset=utf-8"
    assert kept["retry-after"] == "12"
    assert "<redacted:" in kept["location"]

    # The value-shape net redacts a token even under an innocent key.
    netted = harness_mod._redact_text(
        "grant view_grant=" + live_grant + " end", secrets=[]
    )
    assert live_grant not in netted, netted
    assert "<redacted:" in netted, netted


def test_the_printed_summary_is_the_redacted_dict(tmp_path: Path) -> None:
    """``write_evidence`` RETURNS the redacted dict (the runner prints it)."""
    harness = make_harness(tmp_path)
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    harness.evidence_dir = evidence_dir
    secret = "super-secret-value"
    harness.env_values["OPENAI_API_KEY"] = secret
    payload = {"nested": {"api_key": secret, "note": f"key={secret}"}}
    redacted = harness.write_evidence(payload)
    assert secret not in json.dumps(redacted, default=str), redacted
    assert "<redacted:" in json.dumps(redacted, default=str), redacted


# ─────────────────────────────────────────────────────────────────────
# G7: the evidence sweep (a MOVE into the gitignored scratch)
# ─────────────────────────────────────────────────────────────────────


def test_the_evidence_sweep_moves_only_the_old_dirs(tmp_path: Path) -> None:
    """G7: the old evidence dirs MOVE into the scratch; the fresh stay.

    The sweep runs against ITS OWN sandbox (``source``/``dest`` are
    injectable) so a hygiene test can never move another lane's live
    evidence.  It is a MOVE, never a delete: the evidence survives.
    """
    source = tmp_path / "src"
    dest = tmp_path / "dest"
    source.mkdir()
    old_dir = source / "notify-e2e-evidence-20260101T000000Z-111"
    old_dir.mkdir()
    (old_dir / "evidence.json").write_text("{}", encoding="utf-8")
    fresh_dir = source / "notify-e2e-evidence-20990101T000000Z-222"
    fresh_dir.mkdir()
    (fresh_dir / "evidence.json").write_text("{}", encoding="utf-8")
    stale = time.time() - (48 * 3600)
    os.utime(old_dir, (stale, stale))

    result = harness_mod.sweep_old_evidence(
        hours=24, dest=dest, source=source,
    )
    assert result["errors"] == [], result
    moved_names = [m["name"] for m in result["moved"]]
    assert moved_names == [old_dir.name], result
    assert not old_dir.exists(), "the old dir must be MOVED, not copied"
    assert (dest / old_dir.name / "evidence.json").exists(), result
    assert fresh_dir.exists(), "a fresh evidence dir must be left alone"
    assert [s["name"] for s in result["skipped"]] == [fresh_dir.name], result


def test_the_evidence_scratch_is_gitignored() -> None:
    """The sweep's destination must be inside the worktree's GITIGNORE."""
    scratch = harness_mod.WT / harness_mod.EVIDENCE_SCRATCH_REL
    assert scratch.is_relative_to(harness_mod.WT), scratch
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", str(scratch)],
        cwd=str(harness_mod.WT), capture_output=True, text=True,
    )
    assert ignored.returncode == 0, (
        f"{scratch} is NOT gitignored — the evidence scratch must never "
        f"reach git (git check-ignore said: {ignored.stdout}{ignored.stderr})"
    )


# ─────────────────────────────────────────────────────────────────────
# The scenario-aware pack cap (gate-owner authorization 2026-12-18)
# ─────────────────────────────────────────────────────────────────────


def test_the_pack_cap_is_scenario_aware(monkeypatch: pytest.MonkeyPatch) -> None:
    """scale-* => 600 s; every other scenario => 300 s (the wrapper rule)."""
    monkeypatch.delenv(harness_mod.PACK_CAP_ENV, raising=False)
    for scenario in ("scale-midturn", "scale-idle"):
        cap, source = harness_mod._pack_cap_s(scenario)
        assert (cap, source) == (600.0, "scale-override"), scenario
    for scenario in ("smoke", "delivery-midturn", "delivery-idle",
                     "custom-agent", "negatives-cap-dedup",
                     "negatives-creator", None):
        cap, source = harness_mod._pack_cap_s(scenario)
        assert (cap, source) == (300.0, "default"), scenario


def test_the_pack_cap_env_from_the_wrapper_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The wrapper exports the APPLIED cap; the harness reads that number."""
    monkeypatch.setenv(harness_mod.PACK_CAP_ENV, "600")
    cap, source = harness_mod._pack_cap_s("smoke")
    assert cap == 600.0
    assert source == f"env:{harness_mod.PACK_CAP_ENV}"
    # A junk value falls back to the scenario rule (never a zero cap).
    monkeypatch.setenv(harness_mod.PACK_CAP_ENV, "not-a-number")
    assert harness_mod._pack_cap_s("smoke") == (300.0, "default")
    assert harness_mod._pack_cap_s("scale-midturn") == (600.0, "scale-override")


def test_the_internal_budget_follows_the_applied_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unset override: budget = cap - 40 s reserve for scale, 280 otherwise."""
    monkeypatch.delenv(harness_mod.PACK_BUDGET_ENV, raising=False)
    assert harness_mod.POLL_RESERVE_S >= 40.0
    assert harness_mod._pack_budget_s(600.0, "scale-midturn") == 560.0
    assert harness_mod._pack_budget_s(600.0, "scale-idle") == 560.0
    assert harness_mod._pack_budget_s(300.0, "smoke") == 280.0
    assert harness_mod._pack_budget_s(300.0, "delivery-idle") == 280.0
    # An EXPLICIT budget still wins for every scenario.
    monkeypatch.setenv(harness_mod.PACK_BUDGET_ENV, "123")
    assert harness_mod._pack_budget_s(600.0, "scale-midturn") == 123.0
    assert harness_mod._pack_budget_s(300.0, "smoke") == 123.0


def test_the_harness_carries_the_cap_into_its_budget_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The report cites the applied cap (the gate report's citation)."""
    monkeypatch.delenv(harness_mod.PACK_BUDGET_ENV, raising=False)
    monkeypatch.delenv(harness_mod.PACK_CAP_ENV, raising=False)
    args = argparse.Namespace(
        scenario="scale-midturn", main_port=0, sidecar_port=0, keep=False,
        code_sha=None, code_root=str(WT), scale_n=None, creator_style=None,
    )
    harness = harness_mod.Harness(args)
    harness.make_fence(base=tmp_path)
    try:
        assert harness.pack_cap_s == 600.0
        assert harness.budget_s == 560.0
        report = harness.budget_report()
        assert report["cap_s"] == 600.0
        assert report["cap_source"] == "scale-override"
        assert report["budget_s"] == 560.0
        assert report["reserve_s"] >= 40.0
    finally:
        harness.cleanup_fence()
