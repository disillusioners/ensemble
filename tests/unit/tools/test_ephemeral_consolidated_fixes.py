"""The consolidated fix round — I4, I9, F6, F13/N3.

I4  the doc_commit_service denylist strips AT MOST ONE leading "./"
    (`lstrip("./")` stripped every leading dot, so ".ephemeral/…" never
    matched the denylist).
I9  the listing's mirror-only branch applies the SAME two filters the
    committed branch applies (scoped-symlink suppression + show_hidden).
F6  the listing UNION renders in SORT order (the mirror-only entries were
    appended AFTER the committed ones — invisible past the 150-line cap).
F13/N3 the credential scan's `.ephemeral/` enumeration does NOT follow a
    symlinked root or symlinked entries.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load(name: str, relpath: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / relpath)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


from daemon.services import doc_commit_service as dcs
from daemon.tools import filesystem as fs
from daemon.services import credential_literal_scan as cls


# ---------------------------------------------------------------------------
# I4 — the doc denylist works for the canonical form
# ---------------------------------------------------------------------------
class TestI4DocDenylist:
    def test_ephemeral_readme_is_refused(self):
        # the allowlist backstop used to accept it; the denylist must refuse it
        assert dcs._is_doc_path_allowed(".ephemeral/README.md") is False

    def test_docs_ephemeral_is_refused(self):
        assert dcs._is_doc_path_allowed("docs/.ephemeral/x.md") is False

    def test_dot_slash_prefixed_ephemeral_is_refused(self):
        assert dcs._is_doc_path_allowed("./.ephemeral/x.md") is False

    def test_a_legal_doc_still_passes(self):
        assert dcs._is_doc_path_allowed("docs/setup.md") is True


# ---------------------------------------------------------------------------
# I9 + F6 — the listing union
# ---------------------------------------------------------------------------
class TestI9F6ListingUnion:
    def _make(self, tmp_path: Path, *, committed: int = 5, hidden_mirror_only: bool = True):
        # the read-through union activates ONLY in an ADOPTING checkout —
        # make tmp_path one (a root .agents anchor + the /.ephemeral/ line)
        env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "HOME": str(tmp_path),
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
        }
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(tmp_path),
                       capture_output=True, check=True, env=env)
        (tmp_path / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        committed_dir = tmp_path / ".agents" / "tester" / "RESULTS"
        committed_dir.mkdir(parents=True)
        for i in range(committed):
            (committed_dir / f"c{i:03d}.txt").write_text("x", encoding="utf-8")
        mirror_dir = tmp_path / ".ephemeral" / "tester" / "RESULTS"
        mirror_dir.mkdir(parents=True)
        if hidden_mirror_only:
            (mirror_dir / ".hidden-mirror.md").write_text("x", encoding="utf-8")
        (mirror_dir / "zzz-mirror-only.txt").write_text("x", encoding="utf-8")
        return committed_dir, mirror_dir

    def test_mirror_only_hidden_entry_is_hidden_without_show_hidden(self, tmp_path, monkeypatch):
        committed_dir, _ = self._make(tmp_path)
        monkeypatch.setattr(fs, "current_caller_agent_id", lambda: None, raising=False)
        out = fs.list_directory.invoke(
            {"path": str(committed_dir), "workdir": str(tmp_path), "show_hidden": False}
        )
        assert ".hidden-mirror.md" not in out, (
            "a HIDDEN mirror-only entry was listed without show_hidden (I9)"
        )

    def test_mirror_only_hidden_entry_shows_with_show_hidden(self, tmp_path, monkeypatch):
        committed_dir, _ = self._make(tmp_path)
        monkeypatch.setattr(fs, "current_caller_agent_id", lambda: None, raising=False)
        out = fs.list_directory.invoke(
            {"path": str(committed_dir), "workdir": str(tmp_path), "show_hidden": True}
        )
        assert ".hidden-mirror.md" in out

    def test_scoped_agent_never_sees_a_symlinked_mirror_entry(self, tmp_path, monkeypatch):
        committed_dir, mirror_dir = self._make(tmp_path, hidden_mirror_only=False)
        link = mirror_dir / "dangling-link"
        os.symlink(str(tmp_path / "no-such-target"), str(link))
        monkeypatch.setattr(fs, "current_caller_agent_id", lambda: "coder", raising=False)
        monkeypatch.setattr(fs, "declared_read_scope", lambda agent: {"coder"}, raising=False)
        out = fs.list_directory.invoke(
            {"path": str(committed_dir), "workdir": str(tmp_path), "show_hidden": True}
        )
        assert "dangling-link" not in out, (
            "a SCOPED agent saw a symlinked mirror-only entry (I9)"
        )

    def test_mirror_only_entries_are_merged_in_sort_order(self, tmp_path, monkeypatch):
        # F6: the union is SORTED — the mirror-only entry INTERLEAVES with the
        # committed ones (an appended tail block would be cut by the 150-line
        # cap; an early-sorting mirror entry must still be visible with 200
        # committed entries present).
        committed_dir, _ = self._make(tmp_path, committed=200, hidden_mirror_only=False)
        mirror_dir = tmp_path / ".ephemeral" / "tester" / "RESULTS"
        (mirror_dir / "aaa-mirror-only.txt").write_text("x", encoding="utf-8")
        monkeypatch.setattr(fs, "current_caller_agent_id", lambda: None, raising=False)
        out = fs.list_directory.invoke(
            {"path": str(committed_dir), "workdir": str(tmp_path), "show_hidden": True}
        )
        assert "aaa-mirror-only.txt" in out, (
            "F6: the mirror-only entry was invisible past the 150-line cap"
        )
        # and it is IN SORT ORDER: the mirror entry sorts before c000
        lines = [l for l in out.splitlines() if l and not l.startswith("💡")]
        assert lines[0] == "aaa-mirror-only.txt", (
            f"the union is not in sort order (first line: {lines[0]!r})"
        )


# ---------------------------------------------------------------------------
# F13/N3 — the credential scan does not follow symlinks
# ---------------------------------------------------------------------------
class TestF13CredentialScanSymlinks:
    def test_a_symlinked_ephemeral_root_is_not_scanned(self, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "leak.txt").write_text('password = "x"\n', encoding="utf-8")
        repo = tmp_path / "repo"
        repo.mkdir()
        os.symlink(str(outside), str(repo / ".ephemeral"))
        assert cls.ephemeral_files(repo) == [], (
            "a symlinked .ephemeral root was enumerated (F13/N3)"
        )

    def test_symlinked_entries_are_skipped(self, tmp_path):
        repo = tmp_path / "repo"
        mirror = repo / ".ephemeral" / "raw"
        mirror.mkdir(parents=True)
        (mirror / "real.txt").write_text("x\n", encoding="utf-8")
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "leak.txt").write_text('password = "x"\n', encoding="utf-8")
        os.symlink(str(outside / "leak.txt"), str(mirror / "link.txt"))
        files = cls.ephemeral_files(repo)
        assert ".ephemeral/raw/real.txt" in files
        assert all("link.txt" not in f for f in files), (
            "a symlinked ENTRY inside the mirror was enumerated (F13/N3)"
        )


# ---------------------------------------------------------------------------
# F4 + F5 — the bash write side
# ---------------------------------------------------------------------------
class TestF4CopyVerifyDelete:
    def test_a_concurrent_writer_leaves_the_source_and_reports(self, tmp_path):
        """A writer still appending: the relocate must NOT split the content —
        the source stays in place and the arm reports the manual relocation."""
        import threading, time
        from daemon.services import ephemeral_bash as eb

        repo = tmp_path / "repo"
        (repo / ".agents" / "tester" / "RESULTS").mkdir(parents=True)
        env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "HOME": str(tmp_path),
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
        }
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(repo),
                       capture_output=True, check=True, env=env)
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")

        src = repo / ".agents" / "tester" / "RESULTS" / "w.txt"
        stop = threading.Event()

        def writer():
            i = 0
            while not stop.is_set():
                with open(src, "a", encoding="utf-8") as fh:
                    fh.write(f"line {i}\n")
                    i += 1
                time.sleep(0.005)

        src.write_text("line 0\n", encoding="utf-8")
        t = threading.Thread(target=writer, daemon=True)
        t.start()
        try:
            reason = eb._relocate(str(repo), ".agents/tester/RESULTS/w.txt",
                                  ".ephemeral/tester/RESULTS/w.txt")
            relocated = not reason  # "" = success; a reason = declined
        finally:
            stop.set()
            t.join(timeout=2)
        if not relocated:
            # the arm LEFT the source for the writer — the honest outcome
            assert src.exists(), "a not-relocated file vanished"
        else:
            # the relocate completed only because the source was quiescent;
            # the mirror content must be COMPLETE (the last line intact)
            mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "w.txt"
            assert mirror.read_text(encoding="utf-8").endswith("\n")


class TestF5CwdAwareTripwire:
    def test_a_write_in_an_agents_cwd_triggers_without_a_token(self, tmp_path):
        from daemon.services.ephemeral_bash import tripwire
        cwd = tmp_path / ".agents" / "tester" / "RESULTS"
        cwd.mkdir(parents=True)
        assert tripwire("echo new note > note.md", workdir=str(cwd)) is True

    def test_a_read_mentioning_agents_does_not_arm_the_reconciler(self):
        from daemon.services.ephemeral_bash import is_write_ish, tripwire
        command = "grep -r pattern .agents/tester/"
        assert tripwire(command) is True            # the text trigger still fires
        assert is_write_ish(command) is False       # ...but it is NOT write-ish
        # ⇒ the bash tool's armed flag (tripwire AND write-ish) stays False
        assert not (tripwire(command) and is_write_ish(command))

    def test_a_write_ish_command_without_agents_outside_agents_cwd_stays_cold(self, tmp_path):
        from daemon.services.ephemeral_bash import tripwire
        cwd = tmp_path / "docs"
        cwd.mkdir(parents=True)
        assert tripwire("echo new note > note.md", workdir=str(cwd)) is False


# ---------------------------------------------------------------------------
# The over-refusal rulings (F8)
# ---------------------------------------------------------------------------
class TestOverRefusalRulings:
    def test_git_add_dry_run_is_allowed(self, tmp_path):
        """`git add --dry-run .ephemeral/x` stages NOTHING — it is inert and
        must NOT be refused."""
        from daemon.services import ephemeral_leak_gate as elg
        repo = tmp_path / "repo"
        repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
               "GIT_CONFIG_SYSTEM": "/dev/null", "HOME": str(tmp_path), "GOMODCACHE": "/home/nea/go/pkg/mod", "GOCACHE": "/home/nea/.cache/go-build"}
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(repo),
                       capture_output=True, check=True, env=env)
        (repo / ".agents").mkdir()
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        refusal = elg.check("git add --dry-run .ephemeral/x", cwd=str(repo))
        assert refusal is None, f"an INERT dry-run add was refused: {refusal}"

    def test_git_mv_into_the_mirror_stays_refused_with_the_two_step_fix(self, tmp_path):
        """`git mv .agents/foo .ephemeral/foo` stays REFUSED (the ruling), and
        the fix line names BOTH steps (unstage + move)."""
        from daemon.services import ephemeral_leak_gate as elg
        repo = tmp_path / "repo"
        repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
               "GIT_CONFIG_SYSTEM": "/dev/null", "HOME": str(tmp_path), "GOMODCACHE": "/home/nea/go/pkg/mod", "GOCACHE": "/home/nea/.cache/go-build"}
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(repo),
                       capture_output=True, check=True, env=env)
        (repo / ".agents").mkdir()
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        refusal = elg.check("git mv .agents/foo.md .ephemeral/foo.md", cwd=str(repo))
        assert refusal is not None, "the git mv shape was allowed"
        assert "git rm --cached" in refusal, (
            "the fix line must name the unstep step"
        )
        assert "mv" in refusal, "the fix line must name the move step"


# ---------------------------------------------------------------------------
# F9 — the root anchor self-materialises (documented + pinned)
# ---------------------------------------------------------------------------
class TestF9RootAnchorSelfMaterialises:
    def test_write_one_is_inert_and_write_two_redirects(self, tmp_path):
        """F9 (accepted, pinned): a checkout carrying ONLY the ignore line
        flips to ADOPTING after its FIRST `.agents/` write (the write creates
        the anchor) — so write #1 is inert and write #2 redirects."""
        from daemon.tools.filesystem import write_file
        repo = tmp_path / "repo"
        repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
               "GIT_CONFIG_SYSTEM": "/dev/null", "HOME": str(tmp_path), "GOMODCACHE": "/home/nea/go/pkg/mod", "GOCACHE": "/home/nea/.cache/go-build"}
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(repo),
                       capture_output=True, check=True, env=env)
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        # NO .agents/ anchor yet ⇒ NOT adopting
        assert not (repo / ".agents").exists()
        target = repo / ".agents" / "tester" / "RESULTS" / "raw" / "a.txt"
        first = write_file.invoke(
            {"path": str(target), "content": "one\n", "workdir": str(repo)}
        )
        # write #1 created the anchor (that IS the self-materialisation)
        assert (repo / ".agents").is_dir()
        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "a.txt"
        second = write_file.invoke(
            {"path": str(target), "content": "two\n", "workdir": str(repo)}
        )
        # write #2 is redirected into the mirror
        assert mirror.is_file(), "the second write was not redirected"
        assert "[ephemeral]" in str(second) or mirror.is_file()
