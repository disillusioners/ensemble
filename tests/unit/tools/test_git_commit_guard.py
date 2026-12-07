"""Commit-intent guard tests (ephemeral-split Phase 1 T1.4).

Two modules, per design.md §3.4's mandated TWO-PART structure:

* ``daemon/tools/_git_commit_guard.py`` — PURE intent detection (no I/O).
* ``daemon/services/ephemeral_leak_gate.py`` — the I/O + policy layer.

Every test below asserts a CONCRETE outcome (a refusal string with its
named path, or ``None`` for an allow).  A test that cannot fail is worse
than no test — the tautology ``assert r is None or isinstance(r, str)``
is true for BOTH verdicts and is banned here.
"""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from daemon.services import ephemeral_leak_gate as ELG
from daemon.tools import _git_commit_guard as G


# ── fixtures / helpers ──────────────────────────────────────────────────────


def _git(repo, *args, env=None, input=None):
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        env=env,
        input=input,
    )


def _branch(repo) -> str:
    return _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def _make_project_repo(tmp_path, name: str = "repo", adopting: bool = True):
    """A project checkout.

    ``adopting=True`` (the default) makes the checkout ADOPTING under
    BL-1: it carries the root ``.agents/`` anchor AND the root-anchored
    ``/.ephemeral/`` ignore line (the router's activation switch).
    ``adopting=False`` keeps the root ``.agents/`` anchor but drops the
    ignore line — the NON-ADOPTING shape BL-1 leaves fully inert.
    """
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "t")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "x.md").write_text("hi\n")
    ignore = "/.ephemeral/\n" if adopting else "*.pyc\n"
    (repo / ".gitignore").write_text(ignore)
    _git(repo, "add", ".agents/x.md", ".gitignore")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def _force_add(repo, path: str, content: str = "secret\n") -> None:
    """Force-add a path to the INDEX (the ``.ephemeral/`` mirror is gitignored)."""
    blob = _git(repo, "hash-object", "-w", "--stdin", input=content).stdout.strip()
    _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")


def _stage_durable(repo, path: str, content: str = "durable\n") -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    _git(repo, "add", path)


def _write_project_manifest(repo, version: str = "1.0.0") -> None:
    manifest = repo / ".agents" / "shared" / "ephemeral-manifest.yaml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(f'version: "{version}"\nclasses: []\n')


@pytest.fixture
def git_calls(monkeypatch):
    """Record every git argv the leak gate runs (and delegate to the real one)."""
    calls: list[list[str]] = []
    original = ELG._run_git

    def _recording(args, cwd, env=None, timeout=ELG.GIT_TIMEOUT_S):
        calls.append(list(args))
        return original(args, cwd, env, timeout)

    monkeypatch.setattr(ELG, "_run_git", _recording)
    return calls


def _legs(calls, head):
    return [c for c in calls if c[: len(head)] == head]


# ── TestSettledIndexRule ────────────────────────────────────────────────────


class TestSettledIndexRule:
    def test_commit_intent_paired_with_index_mutating_verb_is_refused(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git add -A && git commit -m x", cwd=str(repo))
        assert r is not None
        assert "stage in a separate call" in r
        assert r.startswith("REFUSED")

    def test_add_alone_under_agents_is_flagged(self, tmp_path):
        """L6: the ``add``-under-``.agents/`` trigger FIRES (early feedback).

        The trigger runs the guard's check, so a staged ``.ephemeral`` path
        is reported at the ``git add`` — not silently at the commit.  The
        inert allowlist pays nothing for the very same index.
        """
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        r = ELG.check("git add .agents/foo.md", cwd=str(repo))
        assert r is not None, "the add-under-.agents trigger must fire"
        assert "early feedback" in r, "the trigger must be observable"
        assert ".ephemeral/leak.txt" in r
        # ...and the same index under an inert verb is never checked.
        assert ELG.check("git status", cwd=str(repo)) is None

    def test_update_index_and_checkout_dash_are_index_mutating(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        for cmd in (
            "git update-index --add .agents/x.md && git commit -m y",
            "git checkout -- .agents/x.md && git commit -m y",
            "git restore --staged .agents/x.md && git commit -m y",
        ):
            r = ELG.check(cmd, cwd=str(repo))
            assert r is not None, cmd
            assert "stage in a separate call" in r, cmd

    def test_force_add_of_ephemeral_literal_is_refused(self, tmp_path):
        """Hole 7: ``git add -f .ephemeral/x`` ALONE is refused."""
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git add -f .ephemeral/x", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/x" in r
        assert "force-adding" in r, "the force-add rule must be the one that fires"
        assert r.startswith("REFUSED")

    def test_non_forced_add_of_ephemeral_literal_is_refused(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git add .ephemeral/x", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/x" in r


# ── TestMergeFamilyRangeCheck ───────────────────────────────────────────────


class TestMergeFamilyRangeCheck:
    def test_merge_no_ff_is_commit_intent(self):
        assert G.is_commit_intent("git merge --no-ff origin/latest") is True

    def test_cherry_pick_revert_rebase_pull_am_are_commit_intent(self):
        for verb in ("cherry-pick", "revert", "rebase", "pull", "am"):
            assert G.is_commit_intent(f"git {verb} HEAD") is True, verb

    def test_merge_range_classified_by_name_status(self, tmp_path, git_calls):
        repo = _make_project_repo(tmp_path)
        base = _branch(repo)
        _git(repo, "checkout", "-q", "-b", "leaky")
        _force_add(repo, ".ephemeral/leak.txt")
        _git(repo, "commit", "-q", "-m", "leak")
        _git(repo, "checkout", "-q", base)
        r = ELG.check("git merge --no-ff leaky", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/leak.txt" in r
        legs = _legs(git_calls, ["git", "diff", "--name-status"])
        assert legs, "the merge-range leg must run"
        assert any("HEAD...leaky" in leg for leg in legs)
        for leg in legs:
            assert leg[-3:] == ["--", ".agents/", ".ephemeral/"], leg

    def test_merge_range_with_ephemeral_first_segment_is_refused(self, tmp_path):
        """M6 must-fix: a range path whose FIRST segment is ``.ephemeral``."""
        repo = _make_project_repo(tmp_path)
        base = _branch(repo)
        _git(repo, "checkout", "-q", "-b", "leaky")
        _force_add(repo, ".ephemeral/leak.txt")
        _git(repo, "commit", "-q", "-m", "leak")
        _git(repo, "checkout", "-q", base)
        r = ELG.check("git merge --no-ff leaky", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/leak.txt" in r
        assert "class: ephemeral" in r

    def test_merge_range_allows_deleted_status(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/gone.txt")
        _git(repo, "commit", "-q", "-m", "track the mirror")
        base = _branch(repo)
        _git(repo, "checkout", "-q", "-b", "deleter")
        _git(repo, "rm", "-q", "-f", ".ephemeral/gone.txt")
        _git(repo, "commit", "-q", "-m", "delete it")
        _git(repo, "checkout", "-q", base)
        r = ELG.check("git merge --no-ff deleter", cwd=str(repo))
        assert r is None, "a DELETED path is not a leak"

    def test_durable_only_merge_range_proceeds(self, tmp_path, git_calls):
        repo = _make_project_repo(tmp_path)
        base = _branch(repo)
        _git(repo, "checkout", "-q", "-b", "durable")
        _stage_durable(repo, "docs/note.md")
        _git(repo, "commit", "-q", "-m", "durable work")
        _git(repo, "checkout", "-q", base)
        r = ELG.check("git merge --no-ff durable", cwd=str(repo))
        assert r is None
        # the range leg really ran (a vacuous "empty range" would not prove it)
        assert any("HEAD...durable" in leg for leg in git_calls)

    def test_unresolvable_merge_operand_fails_closed(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git merge --no-ff doesnotexist", cwd=str(repo))
        assert r is not None
        assert "cannot verify index" in r

    def test_index_and_untracked_legs_specify_their_pathspecs_explicitly(
        self, tmp_path, git_calls
    ):
        repo = _make_project_repo(tmp_path)
        ELG.check("git commit -m x", cwd=str(repo))
        index_legs = _legs(git_calls, ["git", "diff", "--cached", "--name-status"])
        untracked_legs = _legs(git_calls, ["git", "ls-files", "-o"])
        assert index_legs, "the index leg must run"
        assert untracked_legs, "the untracked leg must run"
        assert index_legs[0][-3:] == ["--", ".agents/", ".ephemeral/"]
        assert untracked_legs[0][-3:] == ["--", ".agents/", ".ephemeral/"]


# ── TestGitPullAndScope ─────────────────────────────────────────────────────


class TestGitPullAndScope:
    def test_git_pull_is_refused_in_a_project_checkout(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git pull", cwd=str(repo))
        assert r is not None
        assert "git fetch origin latest && git merge --no-ff origin/latest" in r

    def test_git_pull_is_inert_without_a_project_root(self, tmp_path):
        plain = tmp_path / "plain"
        plain.mkdir()
        _git(plain, "init", "-q")
        assert ELG.check("git pull", cwd=str(plain)) is None

    def test_settled_index_check_is_unconditional_within_a_project_checkout(
        self, tmp_path
    ):
        repo = _make_project_repo(tmp_path)
        # not limited to -A / "." / literal pathspecs
        for cmd in (
            "git add -A && git commit -m x",
            "git add .agents/x.md && git commit -m x",
            "git add docs && git commit -m x",
        ):
            r = ELG.check(cmd, cwd=str(repo))
            assert r is not None, cmd
            assert "stage in a separate call" in r, cmd

    def test_guard_is_inert_outside_project_checkouts(self, tmp_path):
        plain = tmp_path / "plain"
        plain.mkdir()
        _git(plain, "init", "-q")
        assert ELG.check("git commit -m x", cwd=str(plain)) is None
        assert ELG.check("git add -A && git commit -m x", cwd=str(plain)) is None


# ── TestEphemeralHardRule ───────────────────────────────────────────────────


class TestEphemeralHardRule:
    def test_any_ephemeral_first_segment_is_refused_regardless_of_classification(
        self, tmp_path
    ):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git commit -m x .ephemeral/foo", cwd=str(repo))
        assert r is not None
        assert "path: .ephemeral/foo" in r
        assert "class: ephemeral" in r

    def test_hard_rule_is_manifest_independent(self, tmp_path):
        """With NO project manifest the ``.ephemeral`` hard rule still fires."""
        repo = _make_project_repo(tmp_path)
        assert not (repo / ".agents" / "shared" / "ephemeral-manifest.yaml").exists()
        r = ELG.check("git commit -m x .ephemeral/foo", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/foo" in r


# ── TestSeams ───────────────────────────────────────────────────────────────


class TestSeams:
    def test_bash_string_form_is_guarded(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git commit -m x .ephemeral/foo", cwd=str(repo))
        assert r is not None

    def test_bash_argv_form_is_guarded(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check(["git", "commit", "-m", "x", ".ephemeral/foo"], cwd=str(repo))
        assert r is not None
        assert ".ephemeral/foo" in r

    async def test_proc_run_seam_is_fail_closed(self, tmp_path, monkeypatch):
        """The proc seam refuses, and it fails CLOSED when the guard breaks."""
        import daemon.services
        from daemon.tools.proc_tools import create_proc_tools

        repo = _make_project_repo(tmp_path)
        tools = create_proc_tools("inst-guard-test")
        proc_run = next(t for t in tools if t.name == "proc_run")

        refused = await proc_run.ainvoke(
            {"command": "git commit -m x .ephemeral/foo", "workdir": str(repo)}
        )
        assert "REFUSED" in refused

        # the guard import breaks -> the seam must REFUSE, never allow.
        monkeypatch.setattr(daemon.services, "ephemeral_leak_gate", None)
        broken = await proc_run.ainvoke({"command": "echo hi"})
        assert "REFUSED" in broken
        assert "fail-closed" in broken

    async def test_service_start_seam_is_guarded_before_spawn(self, monkeypatch):
        """Hole 16: the guard runs BEFORE the detached spawn."""
        from daemon.tools.service_tools import create_service_tools

        started: list[dict] = []

        async def _start(**kwargs):
            started.append(kwargs)
            return {"name": kwargs.get("name"), "pid": 1, "status": "running"}

        manager = SimpleNamespace(
            _service_tool_manager=SimpleNamespace(start=_start)
        )
        tools = create_service_tools(manager=manager, current_instance_id="inst-1")
        service_start = next(t for t in tools if t.name == "service_start")

        result = await service_start.ainvoke(
            {
                "name": "svc-guard",
                "command": ["git", "commit", "-m", "x", ".ephemeral/foo"],
            }
        )
        assert result["status"] == "refused"
        assert "REFUSED" in result["message"]
        assert started == [], "no process may be started after a refusal"

    async def test_service_start_seam_uses_the_services_own_cwd(
        self, tmp_path, monkeypatch
    ):
        """F10: the service's cwd (not the daemon's) decides the project root."""
        from daemon.tools.service_tools import create_service_tools

        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        monkeypatch.chdir(tmp_path)  # the daemon cwd is NOT a project checkout

        manager = SimpleNamespace(_service_tool_manager=SimpleNamespace())
        tools = create_service_tools(manager=manager, current_instance_id="inst-1")
        service_start = next(t for t in tools if t.name == "service_start")

        result = await service_start.ainvoke(
            {
                "name": "svc-cwd",
                "command": ["git", "commit", "-m", "x"],
                "cwd": str(repo),
            }
        )
        assert result["status"] == "refused"
        assert ".ephemeral/leak.txt" in result["message"]

    def test_doc_commit_denylist_includes_ephemeral(self):
        import daemon.services.doc_commit_service as d
        assert ".ephemeral/" in d.DOC_PATH_DENYLIST
        assert ".agents/" in d.DOC_PATH_DENYLIST


# ── TestCommitVariants ──────────────────────────────────────────────────────


class TestCommitVariants:
    def test_commit_a_classifies_worktree_delta(self, tmp_path, git_calls):
        repo = _make_project_repo(tmp_path)
        (repo / ".agents" / "x.md").write_text("changed\n")
        ELG.check("git commit -a -m x", cwd=str(repo))
        # C2: the delta legs run with -z (raw, NUL-separated records)
        worktree_leg = ["git", "diff", "--name-status", "-z", "--", ".agents/", ".ephemeral/"]
        assert worktree_leg in git_calls, "the worktree delta leg must run for -a"

        git_calls.clear()
        ELG.check("git commit -m x", cwd=str(repo))
        assert worktree_leg not in git_calls, "without -a the worktree leg stays off"

    def test_commit_only_pathspec_is_classified(self):
        intent = G.detect_intent("git commit -o .agents/x.md -m x")
        assert ".agents/x.md" in intent.agents_paths

    def test_amend_a_classifies_worktree_delta(self, tmp_path, git_calls):
        repo = _make_project_repo(tmp_path)
        (repo / ".agents" / "x.md").write_text("changed\n")
        ELG.check("git commit --amend -a -m x", cwd=str(repo))
        # C2: the delta legs run with -z (raw, NUL-separated records)
        worktree_leg = ["git", "diff", "--name-status", "-z", "--", ".agents/", ".ephemeral/"]
        assert worktree_leg in git_calls

    def test_fast_import_and_commit_tree_refused_outright(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git fast-import", cwd=str(repo))
        assert r is not None
        assert "fast-import" in r
        r2 = ELG.check("git commit-tree HEAD", cwd=str(repo))
        assert r2 is not None
        assert "commit-tree" in r2

    def test_commit_f_dash_is_message_only(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        with_dash = ELG.check("git commit -F - -m x", cwd=str(repo))
        without = ELG.check("git commit -m x", cwd=str(repo))
        assert with_dash is not None
        assert without is not None
        assert with_dash == without, "the message source does not change the verdict"
        intent = G.detect_intent("git commit -F - -m x")
        assert intent.calls[0].message_from_stdin is True
        assert "-" not in intent.agents_paths
        assert "-" not in intent.ephemeral_paths


# ── TestContextResolution ───────────────────────────────────────────────────


class TestContextResolution:
    def test_git_c_directory_check_runs_in_that_directory(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        other = tmp_path / "other"
        other.mkdir()
        r = ELG.check(f"git -C {repo} commit -m x", cwd=str(other))
        assert r is not None
        assert ".ephemeral/leak.txt" in r
        # a repo outside the project stays inert
        plain = tmp_path / "plain"
        plain.mkdir()
        _git(plain, "init", "-q")
        assert ELG.check(f"git -C {plain} commit -m x", cwd=str(other)) is None

    def test_static_cd_tracking(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        other = tmp_path / "other"
        other.mkdir()
        r = ELG.check(f"cd {repo} && git commit -m x", cwd=str(other))
        assert r is not None
        assert ".ephemeral/leak.txt" in r

    def test_git_dir_work_tree_and_index_file_prefixes(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        other = tmp_path / "other"
        other.mkdir()

        # --git-dir=<repo>/.git from a NON-project cwd
        r = ELG.check(
            f"git --git-dir={repo}/.git commit -m x", cwd=str(other)
        )
        assert r is not None
        assert ".ephemeral/leak.txt" in r

        # GIT_DIR=<repo>/.git as a command-level assignment
        r = ELG.check(
            f"GIT_DIR={repo}/.git git commit -m x", cwd=str(other)
        )
        assert r is not None
        assert ".ephemeral/leak.txt" in r

        # GIT_INDEX_FILE=<other index> — the guard must verify THAT index,
        # never silently check the default one.
        alt = tmp_path / "alt.index"
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = str(alt)
        _git(repo, "read-tree", "HEAD", env=env)
        blob = _git(repo, "hash-object", "-w", "--stdin", input="leak\n").stdout.strip()
        subprocess.run(
            ["git", "update-index", "--add", "--cacheinfo",
             f"100644,{blob},.ephemeral/alt.txt"],
            cwd=str(repo), capture_output=True, text=True, env=env, check=True,
        )
        r = ELG.check(
            f"GIT_INDEX_FILE={alt} git commit -m x", cwd=str(repo)
        )
        assert r is not None
        assert ".ephemeral/alt.txt" in r

        # --work-tree=<other tree> points the command at a DIFFERENT tree
        # than the repository whose index it commits -> fail closed.
        redirected = tmp_path / "elsewhere"
        redirected.mkdir()
        r = ELG.check(
            f"git --work-tree={redirected} commit -m x", cwd=str(repo)
        )
        assert r is not None
        assert "work tree is redirected" in r

    def test_redirection_forms_proceed_for_a_durable_only_delta(self, tmp_path):
        """F2: resolving the effective repo must not over-block a clean commit."""
        repo = _make_project_repo(tmp_path)
        _stage_durable(repo, "docs/note.md")
        other = tmp_path / "other"
        other.mkdir()
        assert ELG.check(f"cd {repo} && git commit -m x", cwd=str(other)) is None
        assert (
            ELG.check(f"git --git-dir={repo}/.git commit -m x", cwd=str(other))
            is None
        )

    def test_bash_env_overlay_cannot_redirect_the_repo(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git commit -m x", cwd=str(repo), env={"GIT_DIR": "/tmp"})
        assert r is not None
        assert "redirects the repository" in r


# ── TestInertSubcommands ────────────────────────────────────────────────────


class TestInertSubcommands:
    def test_status_log_diff_show_ls_files_pass_without_the_check(
        self, tmp_path, git_calls
    ):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        for sub in ("status", "log", "diff", "show", "ls-files"):
            assert ELG.check(f"git {sub}", cwd=str(repo)) is None, sub
        assert git_calls == [], "the inert allowlist must run NO git command"

    def test_any_other_first_word_runs_the_check(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        assert ELG.check("git frobnicate", cwd=str(repo)) is not None
        assert ELG.check("git status", cwd=str(repo)) is None

    def test_c_alias_config_is_parsed(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        assert G.is_commit_intent("git -c alias.x=commit x") is True
        r = ELG.check("git -c alias.x=commit x", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/leak.txt" in r


# ── TestInputForms ──────────────────────────────────────────────────────────


class TestInputForms:
    def test_heredoc_as_shell_stdin_is_scanned(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        # a shell interpreter CONSUMES the body as a script -> it runs
        r = ELG.check(
            "bash <<EOF\ngit commit -m x .ephemeral/foo\nEOF", cwd=str(repo)
        )
        assert r is not None
        assert ".ephemeral/foo" in r
        # a non-shell CONSUMES the body as data -> it never runs
        assert ELG.check(
            "cat <<EOF\ngit commit -m x .ephemeral/foo\nEOF", cwd=str(repo)
        ) is None

    def test_bash_input_stdin_is_scanned(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check(
            "bash", input="git commit -m x .ephemeral/foo", cwd=str(repo)
        )
        assert r is not None
        assert ".ephemeral/foo" in r
        # stdin is DATA for a non-shell
        assert ELG.check(
            "cat", input="git commit -m x .ephemeral/foo", cwd=str(repo)
        ) is None


# ── TestFailClosedSemantics ─────────────────────────────────────────────────


class TestFailClosedSemantics:
    def test_both_manifests_absent_refuses_anchored_commits(self, tmp_path, monkeypatch):
        repo = _make_project_repo(tmp_path)
        _stage_durable(repo, ".agents/new.md")

        def _absent(repo_root):
            return ELG.ManifestResolution(
                ok=False,
                token="manifest=default:unparseable+project:unparseable",
                error="both layers absent",
            )

        monkeypatch.setattr(ELG, "resolve_manifest", _absent)
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert ".agents/new.md" in r

        # a delta that touches NEITHER .agents/ nor .ephemeral/ proceeds
        _git(repo, "reset", "-q")
        (repo / ".agents" / "new.md").unlink()
        _stage_durable(repo, "docs/note.md")
        assert ELG.check("git commit -m x", cwd=str(repo)) is None

    def test_broken_project_manifest_refuses_anchored_commits(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        manifest = repo / ".agents" / "shared" / "ephemeral-manifest.yaml"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("not: [yaml\n")
        _stage_durable(repo, ".agents/new.md")
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert ".agents/new.md" in r

    def test_loader_reads_the_worktree_copy_not_head(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _write_project_manifest(repo, "1.0.0")
        _git(repo, "add", ".agents/shared/ephemeral-manifest.yaml")
        _git(repo, "commit", "-q", "-m", "manifest")
        # the WORKTREE copy now differs from HEAD
        _write_project_manifest(repo, "1.2.3")
        resolution = ELG.resolve_manifest(repo)
        assert resolution.ok
        assert "project:1.2.3" in resolution.token
        assert "project:1.0.0" not in resolution.token

    def test_manifest_token_is_computed_from_the_loader(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _write_project_manifest(repo, "1.2.3")
        _force_add(repo, ".ephemeral/leak.txt")
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert "manifest=default:1.0.0+project:1.2.3" in r

    def test_git_absent_or_not_a_repository_refuses(self, tmp_path):
        """An ADOPTING checkout that is not a git repository ⇒ fail closed."""
        root = tmp_path / "not-a-repo"
        (root / ".agents").mkdir(parents=True)
        (root / ".gitignore").write_text("/.ephemeral/\n")
        r = ELG.check("git commit -m x", cwd=str(root))
        assert r is not None
        assert "cannot verify index" in r

    def test_index_check_timeout_refuses(self, tmp_path, monkeypatch):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        monkeypatch.setattr(
            ELG,
            "_run_git",
            lambda *a, **k: ELG.GitResult(returncode=-1, error="timeout"),
        )
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert "cannot verify index" in r

    def test_classifier_exception_refuses(self, tmp_path, monkeypatch):
        repo = _make_project_repo(tmp_path)

        def _boom(repo_root):
            raise RuntimeError("classifier exploded")

        monkeypatch.setattr(ELG, "resolve_manifest", _boom)
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert r.startswith("REFUSED")

    def test_never_fail_open(self, tmp_path, monkeypatch):
        """Structurally: no path returns "allow" when verification could not run."""
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")

        # (a) the index check times out
        monkeypatch.setattr(
            ELG,
            "_run_git",
            lambda *a, **k: ELG.GitResult(returncode=-1, error="timeout"),
        )
        assert ELG.check("git commit -m x", cwd=str(repo)) is not None
        monkeypatch.undo()

        # (b) git cannot be spawned at all
        monkeypatch.setattr(
            ELG,
            "_run_git",
            lambda *a, **k: ELG.GitResult(returncode=-1, error="spawn-failed"),
        )
        assert ELG.check("git commit -m x", cwd=str(repo)) is not None
        monkeypatch.undo()

        # (c) the manifest resolution explodes
        monkeypatch.setattr(
            ELG,
            "resolve_manifest",
            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        assert ELG.check("git commit -m x", cwd=str(repo)) is not None


# ── TestRefusalText ─────────────────────────────────────────────────────────


class TestRefusalText:
    def test_refusal_names_path_class_version_mirror_and_fix(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert "path: .ephemeral/leak.txt" in r
        assert "class: ephemeral" in r
        assert "manifest=default:" in r and "project:" in r
        assert "mirror: .ephemeral/leak.txt" in r
        assert "fix: " in r
        assert ".ephemeral/<rest>" not in r, "the generic placeholder is not a path"

    def test_refusal_says_relocate_not_discard(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert "do NOT rm" in r
        assert "mv" in r

    def test_refusal_text_exact_string(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _force_add(repo, ".ephemeral/leak.txt")
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r.startswith("REFUSED")
        assert "mv, do NOT rm" in r

    def test_refusal_names_the_class_and_the_mirror(self, tmp_path, monkeypatch):
        repo = _make_project_repo(tmp_path)
        _stage_durable(repo, ".agents/new.md")
        monkeypatch.setattr(
            ELG,
            "resolve_manifest",
            lambda *a, **k: ELG.ManifestResolution(
                ok=False, token="manifest=default:1.0.0+project:unparseable",
                error="broken",
            ),
        )
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert "path: .agents/new.md" in r
        assert "class: " in r
        assert "mirror: .ephemeral/new.md" in r

    def test_fix_line_is_manual_when_redirect_is_off(self, tmp_path, monkeypatch):
        repo = _make_project_repo(tmp_path)
        _stage_durable(repo, ".agents/new.md")
        monkeypatch.setattr(
            ELG,
            "resolve_manifest",
            lambda *a, **k: ELG.ManifestResolution(
                ok=False, token="manifest=default:1.0.0+project:unparseable",
                error="broken",
            ),
        )
        r = ELG.check("git commit -m x", cwd=str(repo))
        assert r is not None
        assert "mkdir -p .ephemeral/new.md" in r
        assert "mv .agents/new.md .ephemeral/new.md" in r


# ── TestGiterCleanTreeCriterion ─────────────────────────────────────────────


class TestGiterCleanTreeCriterion:
    def test_durable_only_staged_set_proceeds(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        _stage_durable(repo, "docs/note.md")
        staged = _git(repo, "diff", "--cached", "--name-status").stdout.strip()
        assert staged, "the fixture must actually stage a durable file"
        assert ELG.check("git commit -m x", cwd=str(repo)) is None

    def test_giter_landing_path_reaches_clean(self, tmp_path):
        """The giter's landing sequence: durable staged set + durable range."""
        repo = _make_project_repo(tmp_path)
        base = _branch(repo)
        _git(repo, "checkout", "-q", "-b", "origin-latest")
        _stage_durable(repo, "docs/note.md")
        _git(repo, "commit", "-q", "-m", "durable work")
        _git(repo, "checkout", "-q", base)
        _stage_durable(repo, "docs/evidence.md")
        assert ELG.check("git merge --no-ff origin-latest", cwd=str(repo)) is None
        assert ELG.check("git commit -m x", cwd=str(repo)) is None


# ── TestNoRawSubstring (the 2026-11-18 triple-outage discipline) ───────────


class TestNoRawSubstring:
    """Detection requires an EXECUTION POSITION — prose never triggers."""

    def test_the_two_part_split_is_honored(self):
        """design §3.4: PURE intent in the tool module, I/O in the service."""
        import sys

        pure_mod = sys.modules[G.__name__]
        for forbidden in ("subprocess", "os", "pathlib", "shutil", "socket"):
            assert forbidden not in vars(pure_mod), (
                f"the pure module must not import {forbidden}"
            )
        gate_mod = sys.modules[ELG.__name__]
        assert "subprocess" in vars(gate_mod), "the I/O belongs to the leak gate"

    def test_quoted_prose_never_triggers(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        assert ELG.check(
            "echo 'git commit -m x .ephemeral/foo'", cwd=str(repo)
        ) is None
        assert ELG.check(
            'echo "git add -f .ephemeral/foo"', cwd=str(repo)
        ) is None

    def test_shell_comment_never_triggers(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        assert ELG.check(
            "cat NOTES.md # git commit -m x .ephemeral/foo", cwd=str(repo)
        ) is None
        assert ELG.check(
            "# git commit -m x .ephemeral/foo", cwd=str(repo)
        ) is None

    def test_non_shell_heredoc_body_never_triggers(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        assert ELG.check(
            "cat <<EOF\ngit commit -m x .ephemeral/foo\nEOF", cwd=str(repo)
        ) is None

    def test_execution_position_does_trigger(self, tmp_path):
        repo = _make_project_repo(tmp_path)
        r = ELG.check("git commit -m x .ephemeral/foo", cwd=str(repo))
        assert r is not None
        assert ".ephemeral/foo" in r


# ── TestBL1Activation (BL-1: ONE activation set) ───────────────────────────


class TestBL1Activation:
    """BL-1: the guard activates ONLY under the router's TWO conditions.

    (i)  the effective repository root R carries the ``.agents/`` anchor;
    (ii) R's root ``.gitignore`` carries the ``/.ephemeral/`` ignore line.

    Missing EITHER => a NON-ADOPTING checkout => the guard is FULLY INERT
    (no check, no refusal, no fix line).
    """

    #: The three commands the closure re-review MEASURED as refused in a
    #: non-adopting checkout (the blast radius BL-1 exists to remove).
    BLAST_RADIUS_COMMANDS = (
        "git pull origin latest",
        "git add .agents/x.md && git commit -m x",
        "git commit-tree HEAD",
    )

    def test_non_adopting_checkout_is_fully_inert(self, tmp_path):
        repo = _make_project_repo(tmp_path, "plain", adopting=False)
        assert (repo / ".agents").is_dir(), "the fixture keeps the root anchor"
        ignore = (repo / ".gitignore").read_text()
        assert "/.ephemeral/" not in ignore, "the fixture drops the ignore line"
        for cmd in self.BLAST_RADIUS_COMMANDS:
            assert ELG.check(cmd, cwd=str(repo)) is None, cmd

    def test_adopting_checkout_still_refuses_the_same_commands(self, tmp_path):
        """NEGATIVE CONTROL — the legs above must not pass vacuously."""
        repo = _make_project_repo(tmp_path, "adopting")
        assert "/.ephemeral/" in (repo / ".gitignore").read_text()
        for cmd in self.BLAST_RADIUS_COMMANDS:
            r = ELG.check(cmd, cwd=str(repo))
            assert r is not None, cmd
            assert r.startswith("REFUSED"), cmd

    def test_checkout_without_any_project_root_stays_inert(self, tmp_path):
        plain = tmp_path / "plain"
        plain.mkdir()
        _git(plain, "init", "-q")
        for cmd in self.BLAST_RADIUS_COMMANDS:
            assert ELG.check(cmd, cwd=str(plain)) is None, cmd

    def test_root_anchor_without_a_gitignore_is_inert(self, tmp_path):
        """Condition (ii) needs the root ``.gitignore`` — without it, inert."""
        repo = _make_project_repo(tmp_path, "noline", adopting=False)
        (repo / ".gitignore").unlink()
        for cmd in self.BLAST_RADIUS_COMMANDS:
            assert ELG.check(cmd, cwd=str(repo)) is None, cmd

    def test_refusal_states_the_adopting_status(self, tmp_path):
        """N1b: an ADOPTING checkout's refusal says so explicitly."""
        repo = _make_project_repo(tmp_path)
        for cmd in self.BLAST_RADIUS_COMMANDS:
            r = ELG.check(cmd, cwd=str(repo))
            assert r is not None, cmd
            assert "ADOPTED" in r, cmd
            assert "/.ephemeral/" in r, cmd

    def test_adoption_state_never_leaks_across_roots(self, tmp_path):
        """Two roots, one process — root A's state must not decide root B."""
        adopting = _make_project_repo(tmp_path, "adopting")
        plain = _make_project_repo(tmp_path, "plain", adopting=False)
        # non-adopting FIRST, then adopting
        assert ELG.check("git pull", cwd=str(plain)) is None
        assert ELG.check("git pull", cwd=str(adopting)) is not None
        # ...and the other way round
        assert ELG.check("git commit-tree HEAD", cwd=str(adopting)) is not None
        assert ELG.check("git commit-tree HEAD", cwd=str(plain)) is None

    def test_ignore_line_cache_is_invalidated_per_root(self, tmp_path):
        """The ignore line is cached per root and re-read when it changes."""
        repo = _make_project_repo(tmp_path, "cached", adopting=False)
        assert ELG._checkout_is_adopting(str(repo)) is False
        # the checkout adopts the split -> the predicate flips
        (repo / ".gitignore").write_text("/.ephemeral/\n")
        assert ELG._checkout_is_adopting(str(repo)) is True
        # ...and it flips back when the line goes away
        (repo / ".gitignore").write_text("*.pyc\n")
        assert ELG._checkout_is_adopting(str(repo)) is False

    # I2 PIN FLIP (DISCLOSED): the pre-I2 pin accepted
    # "/.ephemeral/   # the mirror" — WRONG.  Git treats '#' as a comment
    # only at line START, so a trailing comment makes the line a PATTERN git
    # would try to match, and such a line ignores NOTHING (measured: 0 of 38
    # files ignored).  The invariant "redirect set ≡ ignore-rule set" needs
    # git's own semantics, so the matcher is now EXACT (no comment strip, no
    # leading strip) and the per-root cache consults `git check-ignore -v`
    # as the authority.  decisions.md §2Q.5 is corrected in the SAME commit.
    @pytest.mark.parametrize(
        "line",
        ["/.ephemeral/", "/.ephemeral"],
    )
    def test_root_anchored_ignore_line_is_adoption(self, line):
        assert ELG.root_ignore_line_adopts([line]) is True

    @pytest.mark.parametrize(
        "line",
        [
            "/.ephemeral/   # the mirror",  # I2: a trailing comment = a pattern git ignores nothing with
            "  /.ephemeral/",               # I2: indentation is not a comment
        ],
    )
    def test_decorated_ignore_line_is_not_adoption(self, line):
        assert ELG.root_ignore_line_adopts([line]) is False

    def test_a_later_negation_unadopts(self):
        """I2: git's LAST matching pattern wins — a later '!/.ephemeral/'
        un-ignores the mirror, so the checkout is NOT adopting."""
        assert ELG.root_ignore_line_adopts(["/.ephemeral/", "!/.ephemeral/"]) is False
        # a negation BEFORE the accept is fine (the accept is the last match)
        assert ELG.root_ignore_line_adopts(["!/.ephemeral/", "/.ephemeral/"]) is True

    def test_check_ignore_is_the_authority_on_a_cache_miss(self, tmp_path):
        """I2: the per-root cache consults GIT on a cache miss.  A
        .gitignore whose trailing-comment line the STRICT fallback would
        reject must NOT adopt even when git's rc is the authority."""
        repo = _make_project_repo(tmp_path, "authority", adopting=False)
        (repo / ".gitignore").write_text("/.ephemeral/   # the mirror\n")
        assert ELG._checkout_is_adopting(str(repo)) is False
        # and a HEALTHY root-anchored line adopts through the same path
        (repo / ".gitignore").write_text("/.ephemeral/\n")
        assert ELG._checkout_is_adopting(str(repo)) is True

    @pytest.mark.parametrize(
        "line",
        [
            ".ephemeral/",       # unanchored — broader than the mirror
            "ephemeral/",
            "**/.ephemeral/",   # unanchored glob
            "/.agents/",        # would capture the committed tree
            "/*",               # would capture the committed tree
            "/.ephemeralx/",    # a different directory
        ],
    )
    def test_broader_or_agents_capturing_pattern_is_not_adoption(self, line):
        assert ELG.root_ignore_line_adopts([line]) is False

    def test_anchor_is_required_not_only_the_ignore_line(self, tmp_path):
        """Condition (i): the root ``.agents/`` anchor — the ignore line alone
        does not adopt a checkout."""
        repo = tmp_path / "anchorless"
        repo.mkdir()
        _git(repo, "init", "-q")
        _git(repo, "config", "user.email", "t@t.com")
        _git(repo, "config", "user.name", "t")
        (repo / ".gitignore").write_text("/.ephemeral/\n")
        _git(repo, "add", ".gitignore")
        _git(repo, "commit", "-q", "-m", "ignore")
        assert ELG._checkout_is_adopting(str(repo)) is False
        for cmd in self.BLAST_RADIUS_COMMANDS:
            assert ELG.check(cmd, cwd=str(repo)) is None, cmd


# ── TestBL1LedgerRecord (N1c: the ledger tie-break record) ─────────────────


class TestBL1LedgerRecord:
    """N1c: the ledger carries the tie-break record (end-of-file append)."""

    LEDGER = ".agents/shared/planning/ephemeral-split/decisions.md"
    #: The four reviewer-read lines the ledger names (:266, :844, :960, :1269).
    REVIEWER_READ_LINES = (266, 844, 960, 1269)
    REVIEWER_READ_MD5 = "8357e589a53a9edf496167efdd418cab"

    def test_ledger_carries_the_bl1_tiebreak_record(self):
        text = open(self.LEDGER, encoding="utf-8").read()
        assert "### 2Q.5 BL-1 tie-break" in text
        assert "NON-ADOPTING" in text
        assert "/.ephemeral/" in text
        # END-OF-FILE APPEND ONLY: the record is the LAST section of the ledger
        headings = [ln for ln in text.splitlines() if ln.startswith("### ")]
        assert headings[-1].startswith("### 2Q.5 BL-1 tie-break"), headings[-1]

    def test_the_four_reviewer_read_lines_are_untouched(self):
        import hashlib

        lines = open(self.LEDGER, encoding="utf-8").read().splitlines()
        block = "".join(lines[n - 1] + "\n" for n in self.REVIEWER_READ_LINES)
        digest = hashlib.md5(block.encode("utf-8")).hexdigest()
        assert digest == self.REVIEWER_READ_MD5, (
            "the four reviewer-read lines must stay byte-identical "
            f"(md5 BEFORE = AFTER = {self.REVIEWER_READ_MD5})"
        )


# ── F1: the bash seam fails CLOSED ──────────────────────────────────────────


class TestBashSeamFailClosed:
    async def test_bash_seam_refuses_when_the_guard_raises(self, monkeypatch):
        """F1: a broken guard import must REFUSE, never fail open."""
        import daemon.services
        from daemon.tools.bash import bash

        monkeypatch.setattr(daemon.services, "ephemeral_leak_gate", None)
        result = await bash.ainvoke({"command": "echo hello"})
        assert "REFUSED" in result
        assert "hello" not in result, "the command must not have run"

    async def test_bash_seam_runs_an_ordinary_command(self):
        from daemon.tools.bash import bash

        result = await bash.ainvoke({"command": "echo hello"})
        assert "hello" in result
        assert "EXIT CODE: 0" in result
