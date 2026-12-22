"""The ephemeral post-call RECONCILER — off-loop seat, lexical-first
anchor, per-reconcile memo (the loop-starve fix).

13/22 wedge captures had the daemon's event loop starved 15–25 s at a
time by the SYNCH post-call reconciler running INLINE on the loop
(``daemon/tools/bash.py`` → ``daemon/services/ephemeral_bash.reconcile``
→ ``daemon/services/ephemeral_manifest.classify_path_detailed``).  Three
legs, each pinned here:

  1. the SEAT — the reconcile runs OFF the loop by default; the seat
     switch (``ENSEMBLE_EPHEMERAL_RECONCILE_OFFLOOP``) puts it back
     INLINE, byte-identically; the tool-result CONTENT is byte-identical
     with the seat ON vs OFF;
  2. the ANCHOR — lexical-first (NO ``os.path.realpath`` per delta
     path), with the symlink-INTO-``.agents`` fallback preserved;
  3. the MEMO — ONE dict per reconcile, keyed by the FULL anchored rest.

Mutations: M-OFF-1 — run the reconcile inline again ⇒ the seat pins RED;
M-OFF-2 — let the worker's exception escape ⇒ the never-raises pin RED;
M-ANCHOR-1 — realpath first ⇒ the realpath-count pin RED; M-MEMO-1 — key
the memo by a directory prefix ⇒ the sibling pin RED.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import subprocess
import threading
from pathlib import Path

import pytest

from daemon import config as cfg
from daemon.services import ephemeral_bash as EB
from daemon.services import ephemeral_leak_gate as ELG
from daemon.services import ephemeral_manifest as M
from daemon.services import ephemeral_router as R

#: ``daemon.tools.bash`` — the MODULE (the module's ``bash`` name is the
#: tool object, so the module must be reached through importlib).
BASH_MODULE = importlib.import_module("daemon.tools.bash")


# ── helpers ─────────────────────────────────────────────────────────────────


def _flush_caches() -> None:
    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    ELG._IGNORE_LINE_CACHE.clear()


def _make_adopting_repo(tmp_path: Path) -> Path:
    """A fenced ADOPTING repo — BL-1's ONE predicate: the ``.agents``
    anchor exists AND the root ``.gitignore`` carries ``/.ephemeral/``."""
    repo = tmp_path / "repo"
    (repo / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
    (repo / ".agents" / "shared" / "planning").mkdir(parents=True)
    (repo / ".gitignore").write_text("/.ephemeral/\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "add", ".gitignore", ".agents"], check=True
    )
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
    _flush_caches()
    return repo


def _data(classes):
    return {"version": "1.0.0", "classes": classes}


def _spy_reconcile_thread(monkeypatch):
    """Record the THREAD the reconcile runs on; return the record list."""
    seen: list[int] = []

    def _spy(*, workdir=None):
        seen.append(threading.get_ident())
        return None

    monkeypatch.setattr(EB, "reconcile", _spy)
    return seen


# ── the seat switch ────────────────────────────────────────────────────────


class TestOffloadKillSwitch:
    def test_absent_is_offloop(self, monkeypatch):
        monkeypatch.delenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False)
        assert EB.reconcile_offload_enabled() is True

    @pytest.mark.parametrize(
        "raw", ["0", "false", "no", "off", "OFF", " Off ", "FALSE", "No", "\t0\n"]
    )
    def test_the_off_words_disable_the_offload(self, monkeypatch, raw):
        monkeypatch.setenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raw)
        assert EB.reconcile_offload_enabled() is False, (
            f"{raw!r} must put the reconcile back ON the loop"
        )

    @pytest.mark.parametrize("raw", ["1", "on", "yes", "true", "banana", "", "  "])
    def test_everything_else_keeps_the_offload(self, monkeypatch, raw):
        monkeypatch.setenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raw)
        assert EB.reconcile_offload_enabled() is True, (
            f"{raw!r} must NOT move the work back onto the loop "
            "(a garbage value is not an instruction)"
        )

    def test_the_switch_is_read_at_call_time(self, monkeypatch):
        """No restart: the next call sees the new value."""
        monkeypatch.delenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False)
        assert EB.reconcile_offload_enabled() is True
        monkeypatch.setenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, "off")
        assert EB.reconcile_offload_enabled() is False
        monkeypatch.setenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, "on")
        assert EB.reconcile_offload_enabled() is True


# ── the seat ───────────────────────────────────────────────────────────────


class TestOffloadSeat:
    async def test_the_reconcile_runs_OFF_the_main_thread_when_on(self, monkeypatch):
        monkeypatch.delenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False)
        seen = _spy_reconcile_thread(monkeypatch)
        note = await BASH_MODULE._ephemeral_post_call_reconcile_offloop("/tmp")
        assert note is None
        assert seen, "the reconcile must have run"
        assert seen[0] != threading.get_ident(), (
            "the reconcile must NOT run on the event loop's thread "
            "(M-OFF-1 RED signature: the seat is back inline)"
        )

    async def test_the_reconcile_runs_ON_the_main_thread_when_off(self, monkeypatch):
        monkeypatch.setenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, "0")
        seen = _spy_reconcile_thread(monkeypatch)
        await BASH_MODULE._ephemeral_post_call_reconcile_offloop("/tmp")
        assert seen, "the reconcile must have run"
        assert seen[0] == threading.get_ident(), (
            "with the seat switch OFF the reconcile runs INLINE — today's "
            "behavior (M-OFF-1 RED signature)"
        )

    async def test_a_worker_failure_returns_none(self, monkeypatch):
        """The never-raises contract survives the await."""
        monkeypatch.delenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False)

        def _boom(workdir=None):
            raise RuntimeError("worker exploded")

        monkeypatch.setattr(BASH_MODULE, "_ephemeral_post_call_reconcile", _boom)
        assert await BASH_MODULE._ephemeral_post_call_reconcile_offloop("/tmp") is None, (
            "a failing worker must degrade to NO note, never to a raised "
            "exception (M-OFF-2 RED signature)"
        )

    async def test_cancelled_error_propagates(self, monkeypatch):
        """CancelledError is a BaseException — it must NOT be swallowed."""
        monkeypatch.delenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False)

        def _cancel(workdir=None):
            raise asyncio.CancelledError()

        monkeypatch.setattr(BASH_MODULE, "_ephemeral_post_call_reconcile", _cancel)
        with pytest.raises(asyncio.CancelledError):
            await BASH_MODULE._ephemeral_post_call_reconcile_offloop("/tmp")

    async def test_the_seat_is_independent_of_the_reconciler_switch(self, monkeypatch):
        """``ENSEMBLE_EPHEMERAL_REDIRECT=0`` (the reconciler's own switch)
        does NOT move the seat: the reconcile still runs OFF the loop."""
        state = cfg.classify_ephemeral_redirect_value("0")
        monkeypatch.setattr(cfg, "_EPHEMERAL_REDIRECT_BOOT_STATE", state)
        monkeypatch.delenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False)
        real = EB.reconcile
        seen: list[int] = []

        def _spy(*, workdir=None):
            seen.append(threading.get_ident())
            return real(workdir=workdir)

        monkeypatch.setattr(EB, "reconcile", _spy)
        note = await BASH_MODULE._ephemeral_post_call_reconcile_offloop("/tmp")
        assert note is None, "the reconciler is OFF — it reports nothing"
        assert seen and seen[0] != threading.get_ident(), (
            "the reconciler's own switch must not put the work back on the loop"
        )


# ── the golden pin: the tool-result CONTENT is byte-identical ──────────────


class TestGoldenPin:
    async def _run_both_seats(self, monkeypatch, tmp_path, command):
        """Run the SAME command on a fresh adopting repo with the seat ON
        and OFF; return ``(result_on, result_off)``."""
        from daemon.tools.bash import bash

        results = {}
        for label, offload in (("on", True), ("off", False)):
            repo = _make_adopting_repo(tmp_path / label)
            if offload:
                monkeypatch.delenv(
                    EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, raising=False
                )
            else:
                monkeypatch.setenv(EB.EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR, "0")
            results[label] = await bash.ainvoke(
                {"command": command, "workdir": str(repo)}
            )
        return results["on"], results["off"]

    async def test_the_leak_note_is_byte_identical_on_and_off(self, monkeypatch, tmp_path):
        on, off = await self._run_both_seats(
            monkeypatch,
            tmp_path,
            "echo leaked > .agents/tester/RESULTS/raw/o.txt",
        )
        assert "[ephemeral-reconciled]" in on, (
            "the leak arm must still report its note"
        )
        assert "[ephemeral-reconciled]" in off
        assert on == off, (
            "the tool-result CONTENT must be byte-identical with the seat "
            "ON vs OFF"
        )

    async def test_a_durable_write_has_no_note_on_either_seat(self, monkeypatch, tmp_path):
        on, off = await self._run_both_seats(
            monkeypatch,
            tmp_path,
            "echo durable > .agents/shared/context.md",
        )
        assert "[ephemeral" not in on, "a DURABLE path must never be reported"
        assert "[ephemeral" not in off
        assert on == off

    async def test_an_unarmed_command_has_no_note_on_either_seat(self, monkeypatch, tmp_path):
        on, off = await self._run_both_seats(monkeypatch, tmp_path, "echo plain")
        assert "[ephemeral" not in on
        assert "[ephemeral" not in off
        assert on == off


# ── the lexical-first anchor ───────────────────────────────────────────────


class TestLexicalAnchor:
    def test_the_absolute_anchor_needs_no_realpath(self, monkeypatch):
        """M-ANCHOR-1 RED signature: a realpath per delta path."""
        calls: list[str] = []
        real = os.path.realpath

        def _spy(path, *a, **kw):
            calls.append(str(path))
            return real(path, *a, **kw)

        monkeypatch.setattr(os.path, "realpath", _spy)
        assert M._anchored_rest("/repo/.agents/shared/context.md") == "shared/context.md"
        assert calls == [], (
            "the lexical-first anchor must not realpath (M-ANCHOR-1 RED "
            "signature: the per-delta realpath is back)"
        )

    def test_a_symlink_INSIDE_agents_classifies_by_its_lexical_path(self, tmp_path):
        """The DISCLOSED delta: the pre-fix code classified a symlink
        INSIDE ``.agents`` by its realpath TARGET; the fix classifies it
        by the LEXICAL path."""
        repo = tmp_path / "repo"
        (repo / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "target.txt").write_text("x\n")
        link = repo / ".agents" / "tester" / "RESULTS" / "raw" / "link.txt"
        link.symlink_to(outside / "target.txt")
        assert os.path.realpath(str(link)) == str(outside / "target.txt"), (
            "the fixture must really be a symlink out of .agents"
        )
        assert M._anchored_rest(str(link)) == "tester/RESULTS/raw/link.txt"

    def test_a_symlink_INTO_agents_still_classifies(self, tmp_path):
        """The realpath fallback: a path OUTSIDE ``.agents`` whose symlink
        resolves INTO ``.agents`` must still classify."""
        repo = tmp_path / "repo"
        (repo / ".agents" / "shared").mkdir(parents=True)
        target = repo / ".agents" / "shared" / "context.md"
        target.write_text("x\n")
        outside = tmp_path / "outside"
        outside.mkdir()
        link = outside / "link.md"
        link.symlink_to(target)
        assert M._anchored_rest(str(link)) == "shared/context.md", (
            "the symlink-INTO-.agents fallback must still classify"
        )
        assert M.classify_path(str(link)) == "durable"

    def test_the_anchor_shapes_are_preserved(self):
        assert M._anchored_rest("/repo/daemon/tools/filesystem.py") is None
        assert M._anchored_rest("/repo/.agents") == ""
        assert M._anchored_rest("/repo/.agents/") == ""

    def test_a_non_normalized_interior_segment_classifies_by_its_real_shape(self):
        """The lexical normalization keeps the pre-fix shape (normpath
        collapses the interior ``..`` exactly like realpath did)."""
        assert M.classify_path(
            "/repo/.agents/tester/../tester/RESULTS/raw/x.txt"
        ) == "ephemeral"

    def test_the_self_exclusion_is_unchanged(self):
        assert M.classify_path("/repo/.agents/shared/ephemeral-manifest.yaml") == (
            "durable"
        )


# ── the per-reconcile memo ─────────────────────────────────────────────────


class TestMemo:
    def _count_matches(self, monkeypatch):
        calls: list[str] = []
        original = M.PreparedClass.matches

        def _spy(self, rest):
            calls.append(rest)
            return original(self, rest)

        monkeypatch.setattr(M.PreparedClass, "matches", _spy)
        return calls

    def test_the_second_call_with_the_same_rest_is_a_memo_hit(self, monkeypatch):
        calls = self._count_matches(monkeypatch)
        memo: dict = {}
        first = M.classify_path_detailed("/repo/.agents/shared/context.md", memo=memo)
        after_first = len(calls)
        second = M.classify_path_detailed("/repo/.agents/shared/context.md", memo=memo)
        assert first == second
        assert len(calls) == after_first, (
            "the second call with the SAME rest must be served from the "
            "memo (M-MEMO-1 RED signature: the matcher ran again)"
        )
        assert "shared/context.md" in memo, "the memo key is the anchored rest"

    def test_siblings_under_one_directory_get_their_own_keys(self):
        """A directory-prefix-only key is INVALID: siblings under one
        directory can match different patterns."""
        memo: dict = {}
        durable = M.classify_path_detailed("/repo/.agents/shared/context.md", memo=memo)
        ephemeral = M.classify_path_detailed("/repo/.agents/shared/working/x.md", memo=memo)
        assert durable[0] == "durable"
        assert ephemeral[0] == "ephemeral", (
            "the sibling must not inherit the first path's verdict "
            "(M-MEMO-1 RED signature: a directory-prefix key)"
        )
        assert len(memo) == 2

    def test_no_memo_keeps_the_legacy_behavior(self):
        a = M.classify_path_detailed("/repo/.agents/shared/context.md")
        b = M.classify_path_detailed("/repo/.agents/shared/context.md")
        assert a == b

    def test_an_ambiguous_tie_is_not_memoized(self):
        """Fail-loud stays loud: the second call must raise AGAIN."""
        data = _data([
            {
                "id": "q1",
                "path_pattern": "tester/RESULTS/[abc]*.md",
                "class": "ephemeral",
                "regenerability_test": "cmd: regenerate",
            },
            {"id": "q2", "path_pattern": "tester/RESULTS/[abd]*.md", "class": "durable"},
        ])
        memo: dict = {}
        with pytest.raises(M.ManifestError):
            M.classify_path_detailed(
                "/repo/.agents/tester/RESULTS/a-report.md", data, memo=memo
            )
        with pytest.raises(M.ManifestError):
            M.classify_path_detailed(
                "/repo/.agents/tester/RESULTS/a-report.md", data, memo=memo
            ), "the ambiguous tie must raise on every call, never be cached"

    def test_reconcile_uses_ONE_memo_per_invocation(self, tmp_path, monkeypatch):
        """One dict per reconcile — never a module-level cache."""
        repo = _make_adopting_repo(tmp_path)
        # DURABLE paths: they survive the reconcile, so the delta (and the
        # classify calls) repeat on the second invocation.
        for name in ("a.txt", "b.txt"):
            (repo / ".agents" / "shared" / "planning" / name).write_text("x\n")
        seen: list = []
        original = EB.classify_path_detailed

        def _spy(path, manifest=None, **kw):
            seen.append(kw.get("memo"))
            return original(path, manifest, **kw)

        monkeypatch.setattr(EB, "classify_path_detailed", _spy)
        EB.reconcile(workdir=str(repo))
        first = list(seen)
        assert first, "the reconcile must classify its delta"
        assert all(m is not None for m in first), "the reconcile must pass a memo"
        assert len({id(m) for m in first}) == 1, (
            "one reconcile ⇒ ONE memo dict (never a module-level cache)"
        )
        seen.clear()
        EB.reconcile(workdir=str(repo))
        second = list(seen)
        assert second, "the second reconcile must classify its delta too"
        assert len({id(m) for m in second}) == 1
        assert id(second[0]) != id(first[0]), (
            "a second reconcile must NOT reuse the first one's memo"
        )
