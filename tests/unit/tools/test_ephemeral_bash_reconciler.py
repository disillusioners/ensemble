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

import errno
import os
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


# ---------------------------------------------------------------------------
# I8 — the porcelain is NUL-parsed, and a STAGED-NEW path is unstaged+relocated
# ---------------------------------------------------------------------------
class TestI8PorcelainAndStagedNew:
    def _adopting_repo(self, tmp_path):
        repo = tmp_path / "repo"
        repo.mkdir()
        env = {
            "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "HOME": str(tmp_path),
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
        }
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(repo),
                       capture_output=True, check=True, env=env)
        (repo / ".agents" / "shared").mkdir(parents=True)
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        (repo / ".agents" / "shared" / "ephemeral-manifest.yaml").write_text(
            'version: "1.0.0"\nclasses:\n'
            '  - id: tester_results_raw\n    class: ephemeral\n    description: raw\n'
            '    path_pattern: "tester/RESULTS/raw/**"\n    regenerability_test: "re-run"\n',
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "-A"], cwd=str(repo), capture_output=True, check=True, env=env)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "c0"],
                       cwd=str(repo), capture_output=True, check=True, env=env)
        return repo, env

    def test_a_path_with_a_space_is_relocated(self, tmp_path):
        """I8: the v1 parser split on whitespace — a path with a SPACE lost
        its prefix and the relocation hit a non-existent source."""
        from daemon.services import ephemeral_bash as eb
        repo, env = self._adopting_repo(tmp_path)
        raw = repo / ".agents" / "tester" / "RESULTS" / "raw"
        raw.mkdir(parents=True)
        (raw / "my file.txt").write_text("x", encoding="utf-8")
        note = eb.reconcile(workdir=str(repo))
        assert note and "my file.txt" in note, (
            f"I8 RED signature: the spaced path was not relocated (note: {note!r})"
        )
        assert (repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "my file.txt").is_file()
        assert not (raw / "my file.txt").exists()

    def test_a_created_then_added_path_is_unstaged_and_relocated(self, tmp_path):
        """I8: a file created AND `git add`ed in the same call is STAGED-NEW
        (`A `) — the old arm handed out `git checkout -- <path>`, which
        cannot succeed for a path absent from HEAD."""
        from daemon.services import ephemeral_bash as eb
        repo, env = self._adopting_repo(tmp_path)
        raw = repo / ".agents" / "tester" / "RESULTS" / "raw"
        raw.mkdir(parents=True)
        target = raw / "added.txt"
        target.write_text("x", encoding="utf-8")
        subprocess.run(["git", "add", "-f", ".agents/tester/RESULTS/raw/added.txt"],
                       cwd=str(repo), capture_output=True, check=True, env=env)
        note = eb.reconcile(workdir=str(repo))
        assert note and "added.txt" in note, (
            f"I8 RED signature: the staged-new path was not handled (note: {note!r})"
        )
        # the index entry is GONE and the file moved to the mirror
        ls = subprocess.run(["git", "ls-files", "--", ".agents/tester/RESULTS/raw/added.txt"],
                            cwd=str(repo), capture_output=True, text=True, env=env)
        assert ls.stdout.strip() == "", "the staged-new path is STILL in the index"
        assert (repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "added.txt").is_file()


class TestNew2Legs:
    """NEW-2 — the round-3 reconciler fixes (B3/B4) ship with pins."""

    def test_the_decline_is_reported(self, tmp_path):
        """B4: a DECLINED relocation (the mirror file already exists) is
        REPORTED — the decline is never silent."""
        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "fresh.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("fresh\n")
        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "fresh.txt"
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("already there\n")
        note = EB.reconcile(workdir=str(repo))
        assert note is not None, (
            "NEW-2 RED signature: the declined relocation was SILENT — the "
            "agent never learns the residue stays put"
        )
        assert "[ephemeral-declined]" in note, note
        assert ".agents/tester/RESULTS/raw/fresh.txt" in note
        assert leak.is_file(), (
            "a declined relocation must leave the SOURCE in place"
        )

    def test_a_cross_device_rename_leaves_no_orphan(self, tmp_path, monkeypatch):
        """B3/B4: a cross-device rename (EXDEV) must NOT leave an ORPHAN
        mirror copy behind — the next reconcile must be able to retry."""
        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "xdev.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("xdev\n")

        real_replace = os.replace

        def _exdev(src, dst):
            raise OSError(errno.EXDEV, "Invalid cross-device link")

        monkeypatch.setattr(EB.os, "replace", _exdev)
        reason = EB._relocate(
            str(repo),
            ".agents/tester/RESULTS/raw/xdev.txt",
            ".ephemeral/tester/RESULTS/raw/xdev.txt",
        )
        assert reason == "cross-device", (
            f"the decline reason must name the cause, got {reason!r}"
        )
        monkeypatch.setattr(EB.os, "replace", real_replace)
        orphan = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "xdev.txt"
        assert not orphan.exists(), (
            "NEW-2 RED signature: the cross-device failure left an ORPHAN "
            "mirror copy — every later reconcile declines forever"
        )
        assert leak.is_file(), "the source must stay in place"


class TestF4WriterSplit:
    """F4 — a writer appending DURING the relocate must not leave a
    partial mirror copy, must leave the source intact, and the note must
    say DECLINED (writer active) — never 'reconciled'."""

    def test_the_writer_split_is_declined_and_reported(self, tmp_path, monkeypatch):
        import shutil

        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "split.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("first\n", encoding="utf-8")

        real_copy = shutil.copyfileobj

        def _copy_then_append(fsrc, fdst, length=None):
            name = getattr(fsrc, "name", fsrc)
            real_copy(fsrc, fdst, length)
            # the writer appends AFTER the copy — the source and the copy
            # now differ, which is the writer-active signal.
            with open(name, "a", encoding="utf-8") as handle:
                handle.write("appended-by-the-writer\n")

        monkeypatch.setattr(shutil, "copyfileobj", _copy_then_append)
        note = EB.reconcile(workdir=str(repo))
        monkeypatch.undo()

        assert note is not None, "the split must be reported"
        assert "[ephemeral-declined]" in note, (
            f"RED signature: the writer split was not DECLINED in the note: {note}"
        )
        assert "reconciled" not in note, (
            f"RED signature: the note OVERCLAIMS a relocation that did not "
            f"happen: {note}"
        )
        assert "writer-active" in note, note
        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "split.txt"
        assert not mirror.exists(), (
            "RED signature: a PARTIAL mirror copy was left behind"
        )
        assert leak.is_file(), "the source must stay intact"
        assert "appended-by-the-writer" in leak.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# F4-real-appender — a REAL background writer (subprocess), not a shim.
# ---------------------------------------------------------------------------
class TestF4RealAppender:
    """F4 — a REAL background appender (a separate process) appending to
    the source during the relocate must not leave a partial mirror copy,
    must leave the source intact, and the note must say DECLINED (writer
    active) — never 'reconciled'.  Branch taken: (a) copy-verify-delete
    made correct under the real race via a mirror-hash check on top of the
    existing before/after check.  RED against pre-F4 code (os.replace with
    no verify): a real appender splits the move, the mirror is partial and
    the source is deleted, and the note overclaims 'reconciled'.
    """

    def test_real_background_appender_is_declined(self, tmp_path):
        import subprocess, sys, time

        repo = _make_repo(tmp_path)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "real.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        # a moderately sized source so the copy window is non-trivial
        leak.write_text("base-line\n" * 2000, encoding="utf-8")

        marker = "APPENDED-BY-REAL-WRITER\n"
        # the appender process: tight loop appending the marker for ~2s
        appender_code = (
            "import sys, time\n"
            "p = sys.argv[1]\n"
            "deadline = time.monotonic() + 2.0\n"
            "while time.monotonic() < deadline:\n"
            "    with open(p, 'a', encoding='utf-8') as f:\n"
            "        f.write(" + repr(marker) + ")\n"
            "        f.flush()\n"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", appender_code, str(leak)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            # give the appender a head start so it is active during copy
            time.sleep(0.1)
            note = EB.reconcile(workdir=str(repo))
        finally:
            proc.wait(timeout=5)

        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "real.txt"
        assert note is not None, "the split must be reported"
        assert "reconciled" not in (note or ""), (
            f"RED signature: the note OVERCLAIMS a relocation: {note}"
        )
        assert "[ephemeral-declined]" in (note or ""), note
        assert "writer-active" in (note or ""), note
        assert not mirror.exists(), (
            "RED signature: a PARTIAL mirror copy was left behind"
        )
        assert leak.is_file(), "the source must stay intact"
        assert marker in leak.read_text(encoding="utf-8"), (
            "the real appender must have landed content in the source"
        )
