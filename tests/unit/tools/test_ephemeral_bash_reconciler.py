"""Phase 2 T2.5 — the post-call RECONCILER (design.md §2.8(b)).

Two arms: untracked ephemeral-shaped ⇒ RELOCATE + report; tracked-modified
⇒ REPORT-ONLY with the exact manual instruction.  Idempotent; never
touches a durable path; bound to BL-1's ONE activation predicate (the
gate's ``checkout_is_adopting`` — flipping THE predicate flips the
reconciler, proving there is no second check); OFF at kill-switch "0".

Mutations: M-RECON-1 — skip the relocation arm ⇒
``test_new_untracked_file_is_relocated`` RED; M-RECON-2 — relocate a
DURABLE path ⇒ ``test_relocation_never_touches_a_durable_path`` RED.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from daemon import config as cfg
from daemon.services import ephemeral_bash as EB
from daemon.services import ephemeral_leak_gate as LG
from daemon.services import ephemeral_manifest as M
from daemon.services import ephemeral_router as R


def _flush_caches() -> None:
    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    LG._IGNORE_LINE_CACHE.clear()


def _make_repo(tmp_path: Path, *, adopting: bool = True, commit: bool = True) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True)
    (repo / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
    (repo / ".agents" / "shared" / "planning").mkdir(parents=True)
    (repo / ".gitignore").write_text("/.ephemeral/\n" if adopting else "*.pyc\n")
    if commit:
        subprocess.run(
            ["git", "-C", str(repo), "add", ".gitignore",
             ".agents/tester", ".agents/shared"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True
        )
    _flush_caches()
    return repo


class TestRelocateArm:
    def test_new_untracked_file_is_relocated(self, tmp_path):
        """M-RECON-1: an untracked ephemeral-shaped file RELOCATES into
        the mirror and the report names both paths."""
        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("leaked\n")
        note = EB.reconcile(workdir=str(repo))
        assert note is not None, (
            "M-RECON-1 RED signature: the relocation arm did not fire"
        )
        assert "[ephemeral-reconciled]" in note
        assert ".agents/tester/RESULTS/raw/o.txt" in note
        assert ".ephemeral/tester/RESULTS/raw/o.txt" in note
        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "o.txt"
        assert mirror.is_file() and mirror.read_text() == "leaked\n"
        assert not leak.exists()

    def test_relocation_never_touches_a_durable_path(self, tmp_path):
        """M-RECON-2: an untracked DURABLE file stays exactly where it is."""
        repo = _make_repo(tmp_path)
        durable = repo / ".agents" / "shared" / "context.md"
        durable.write_text("durable-of-record\n")
        note = EB.reconcile(workdir=str(repo))
        assert durable.is_file(), (
            "M-RECON-2 RED signature: a DURABLE path was relocated"
        )
        assert durable.read_text() == "durable-of-record\n"
        assert note is None or "context.md" not in note

    def test_nested_agents_path_never_touched(self, tmp_path):
        repo = _make_repo(tmp_path)
        nested = repo / "legacy" / ".agents" / "tester" / "RESULTS" / "raw"
        nested.mkdir(parents=True)
        (nested / "x.txt").write_text("nested\n")
        note = EB.reconcile(workdir=str(repo))
        assert (nested / "x.txt").is_file(), (
            "a non-root-anchored .agents path must never be touched"
        )
        assert note is None or "legacy/.ephemeral" not in note
        assert not (repo / "legacy" / ".ephemeral").exists()

    def test_idempotent_second_run_noop(self, tmp_path):
        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.write_text("leaked\n")
        first = EB.reconcile(workdir=str(repo))
        assert first is not None and "reconciled" in first
        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "o.txt"
        assert mirror.read_text() == "leaked\n"
        second = EB.reconcile(workdir=str(repo))
        assert second is None, (
            "the second run must be a NO-OP (the relocated file is gone "
            "from .agents — nothing left to reconcile)"
        )


class TestReportOnlyArm:
    def test_modified_tracked_is_report_only(self, tmp_path):
        repo = _make_repo(tmp_path)
        tracked = repo / ".agents" / "tester" / "RESULTS" / "raw" / "t.txt"
        tracked.write_text("v1\n")
        subprocess.run(["git", "-C", str(repo), "add", str(tracked)], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-q", "-m", "track it"], check=True
        )
        tracked.write_text("v2-modified\n")
        note = EB.reconcile(workdir=str(repo))
        assert note is not None
        assert "[ephemeral-leak]" in note
        # the EXACT manual instruction, verbatim:
        assert (
            f"cp .agents/tester/RESULTS/raw/t.txt "
            f".ephemeral/tester/RESULTS/raw/t.txt && "
            f"git checkout -- .agents/tester/RESULTS/raw/t.txt"
        ) in note, note
        # NO auto-action: the tracked file stays where the writer left it.
        assert tracked.read_text() == "v2-modified\n", (
            "RED signature: the reconciler auto-restored/auto-moved a "
            "TRACKED file — report-only is the ruled arm"
        )
        assert not (repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "t.txt").exists()

    def test_deleted_tracked_not_reported(self, tmp_path):
        repo = _make_repo(tmp_path)
        tracked = repo / ".agents" / "tester" / "RESULTS" / "raw" / "d.txt"
        tracked.write_text("v1\n")
        subprocess.run(["git", "-C", str(repo), "add", str(tracked)], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-q", "-m", "track"], check=True
        )
        tracked.unlink()
        assert EB.reconcile(workdir=str(repo)) is None


class TestActivation:
    def test_reconciler_inert_in_non_adopting_checkout(self, tmp_path):
        repo = _make_repo(tmp_path, adopting=False)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.write_text("leaked\n")
        assert EB.reconcile(workdir=str(repo)) is None
        assert leak.is_file(), (
            "a NON-ADOPTING checkout must be fully inert (BL-1)"
        )
        assert not (repo / ".ephemeral").exists()

    def test_reconciler_bound_to_the_one_predicate(self, tmp_path, monkeypatch):
        """Flipping THE gate-owned predicate flips the reconciler — proof
        there is NO second activation check (the leader's binding)."""
        repo = _make_repo(tmp_path, adopting=True)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.write_text("leaked\n")
        monkeypatch.setattr(LG, "checkout_is_adopting", lambda root: False)
        assert EB.reconcile(workdir=str(repo)) is None
        assert leak.is_file()

    def test_reconciler_off_at_kill_switch_zero(self, tmp_path, monkeypatch):
        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.write_text("leaked\n")
        monkeypatch.setattr(
            cfg, "_EPHEMERAL_REDIRECT_BOOT_STATE",
            cfg.classify_ephemeral_redirect_value("0"),
        )
        assert EB.reconcile(workdir=str(repo)) is None
        assert leak.is_file(), (
            "the reconciler must be OFF at redirect=off (router/reconciler "
            "off; the gate stays enforcing)"
        )


class TestCostMeasurement:
    def test_enumeration_cost_measured(self, tmp_path):
        """MEASUREMENT (not pass/fail): the scoped enumeration's wall
        clock, warm — recorded for the lane report (the design's estimate
        was 60–70 ms for two enumerations; ours is ONE scoped call)."""
        import time

        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.write_text("leaked\n")
        EB.reconcile(workdir=str(repo))  # warm the caches + git
        leak.write_text("leaked2\n")
        t0 = time.perf_counter()
        EB.reconcile(workdir=str(repo))
        warm = (time.perf_counter() - t0) * 1000.0
        print(f"\n[MEASUREMENT] reconciler warm: {warm:.1f} ms")
        # A generous sanity bound ONLY so a pathological regression (not a
        # budget miss) surfaces: the design's estimate × 20.
        assert warm < 1500.0, f"reconciler warm cost pathological: {warm:.1f} ms"
