"""Phase 2 T2.3 — the read side (design.md §2.6.1/§2.6.2/§2.6.3).

Shadow by NEWER ``st_mtime_ns``; the three header variants; the listing
union with the ``+`` marker appended LAST; glob/grep v1 = allowlist only
(NO walk-root union — Q-D ruled out).

Mutations (test-strategy §4): M-SHADOW-1 — flip the shadow comparison
(older-wins / committed-always) ⇒ ``test_both_present_*`` RED; drop the
tie-break log ⇒ ``test_both_present_tie_*`` RED.
"""
from __future__ import annotations

import os
import subprocess

import pytest
from pathlib import Path

from daemon.tools import filesystem as fs


def _flush_caches() -> None:
    from daemon.services import ephemeral_leak_gate as LG
    from daemon.services import ephemeral_manifest as M
    from daemon.services import ephemeral_router as R

    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    LG._IGNORE_LINE_CACHE.clear()


def _make_adopting_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
    (root / ".gitignore").write_text("/.ephemeral/\n")
    _flush_caches()
    return root


OLD_NS = 1_000_000_000
NEW_NS = 2_000_000_000


def _touch(p: Path, ns: int) -> None:
    os.utime(p, ns=(ns, ns))


class TestReadThrough:
    def test_mirror_absent_reads_committed(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        committed = root / ".agents" / "tester" / "RESULTS" / "raw" / "a.txt"
        committed.write_text("committed bytes\n")
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "committed bytes" in out
        # No mirror ⇒ the header is UNCHANGED (no bracket variant).
        assert "[ephemeral shadow" not in out
        assert "shadow_tie" not in out
        assert "mirror ignored" not in out

    def test_mirror_present_committed_absent_reads_mirror(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        committed = root / ".agents" / "tester" / "RESULTS" / "raw" / "b.txt"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "b.txt"
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("mirror-only bytes\n")
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "mirror-only bytes" in out, (
            "mirror present + committed absent ⇒ read the mirror"
        )

    def test_both_present_mirror_newer_shadows(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        committed = root / ".agents" / "tester" / "RESULTS" / "raw" / "c.txt"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "c.txt"
        committed.write_text("committed v1\n")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("mirror v2\n")
        _touch(committed, OLD_NS)
        _touch(mirror, NEW_NS)
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "mirror v2" in out, (
            "M-SHADOW-1 RED signature: the committed bytes came back "
            "although the mirror is newer"
        )
        assert f"[ephemeral shadow of {committed}]" in out

    def test_both_present_committed_newer_wins(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        committed = root / ".agents" / "tester" / "RESULTS" / "raw" / "d.txt"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "d.txt"
        committed.write_text("committed v2\n")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("mirror v1\n")
        _touch(mirror, OLD_NS)
        _touch(committed, NEW_NS)
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "committed v2" in out, (
            "M-SHADOW-1 RED signature: the stale mirror shadowed a newer "
            "committed copy (the git pull/checkout bump hazard)"
        )
        assert f"[committed copy is newer than {mirror}; mirror ignored]" in out

    def test_both_present_tie_prefers_mirror_and_logs_shadow_tie(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        committed = root / ".agents" / "tester" / "RESULTS" / "raw" / "e.txt"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "e.txt"
        committed.write_text("committed same-mtime\n")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("mirror same-mtime\n")
        _touch(committed, OLD_NS)
        _touch(mirror, OLD_NS)
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "mirror same-mtime" in out, (
            "the TIE must prefer the MIRROR (leader ruling)"
        )
        assert (
            f"[mirror and committed copy share an mtime; mirror used — shadow_tie]"
            in out
        )

    def test_non_adopting_checkout_never_shadows(self, tmp_path):
        root = tmp_path / "repo"
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
        (root / ".gitignore").write_text("*.pyc\n")
        _flush_caches()
        committed = root / ".agents" / "tester" / "RESULTS" / "raw" / "f.txt"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "f.txt"
        committed.write_text("committed\n")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("MIRROR MUST NOT SHADOW\n")
        _touch(committed, OLD_NS)
        _touch(mirror, NEW_NS)
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "committed" in out and "MIRROR MUST NOT SHADOW" not in out, (
            "M-ACTSET-1 read leg RED signature: a non-adopting checkout "
            "consulted a mirror"
        )
        assert "[ephemeral shadow" not in out

    def test_non_agents_path_unaffected(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        p = root / "daemon" / "plain.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("plain\n")
        out = fs.read_file.invoke({"path": str(p), "workdir": str(root)})
        assert "plain" in out
        assert "[" not in out.split("\n", 1)[0]


class TestListingUnion:
    def test_union_and_plus_marker_appended_last(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        base = root / ".agents" / "tester" / "RESULTS" / "raw"
        mirror_base = root / ".ephemeral" / "tester" / "RESULTS" / "raw"
        mirror_base.mkdir(parents=True, exist_ok=True)
        # committed-only
        (base / "committed_only.txt").write_text("c\n")
        # both — mirror newer ⇒ `+`
        (base / "shadowed.txt").write_text("c\n")
        (mirror_base / "shadowed.txt").write_text("m\n")
        _touch(base / "shadowed.txt", OLD_NS)
        _touch(mirror_base / "shadowed.txt", NEW_NS)
        # both — committed newer ⇒ NO `+`
        (base / "stale_mirror.txt").write_text("c\n")
        (mirror_base / "stale_mirror.txt").write_text("m\n")
        _touch(mirror_base / "stale_mirror.txt", OLD_NS)
        _touch(base / "stale_mirror.txt", NEW_NS)
        # mirror-only
        (mirror_base / "mirror_only.txt").write_text("m\n")

        out = fs.list_directory.invoke({"path": str(base), "workdir": str(root)})
        assert "committed_only.txt" in out
        assert "shadowed.txt+" in out, (
            "the mirror-newer entry must carry the `+` marker"
        )
        assert "stale_mirror.txt+" not in out, (
            "a committed-newer entry must NOT carry the `+` marker"
        )
        assert "mirror_only.txt" in out

    def test_plus_marker_ordered_after_dir_and_exec_markers(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        base = root / ".agents" / "tester" / "RESULTS" / "raw"
        mirror_base = root / ".ephemeral" / "tester" / "RESULTS" / "raw"
        # A DIRECTORY shadowed by a mirror directory ⇒ `dir/` + `+`.
        (base / "subdir").mkdir()
        (mirror_base / "subdir").mkdir(parents=True, exist_ok=True)
        (mirror_base / "subdir" / "inner.txt").write_text("m\n")
        out = fs.list_directory.invoke({"path": str(base), "workdir": str(root)})
        assert "subdir/+" in out, (
            "the `+` marker must be appended LAST after the `/` directory "
            "marker"
        )

    def test_full_doc_states_the_plus_marker(self):
        doc = fs.list_directory._full_doc_
        assert "+" in doc and "mirror" in doc.lower(), (
            "list_directory._full_doc_ must state the `+` shadow marker"
        )


class TestNoWalkRootUnion:
    def test_no_walk_root_union_in_v1(self, tmp_path):
        """Q-D ruled out: a grep rooted at ``.agents/`` must NOT return
        matches from the sibling ``.ephemeral/`` mirror — v1 ships the
        allowlist traversal, never a second walk root."""
        root = _make_adopting_repo(tmp_path)
        (root / ".agents" / "tester" / "RESULTS" / "raw" / "needle.txt").write_text(
            "findme_token\n"
        )
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw"
        mirror.mkdir(parents=True, exist_ok=True)
        (mirror / "needle.txt").write_text("findme_token\n")
        out = fs.grep_files.invoke({
            "pattern": "findme_token", "path": ".agents",
            "workdir": str(root),
        })
        assert ".agents/tester/RESULTS/raw/needle.txt" in out or "needle.txt" in out
        assert ".ephemeral/" not in out, (
            "RED signature: the walk unioned the mirror root into an "
            ".agents-rooted search (Q-D ruled OUT for v1)"
        )


class TestTruncationHeadTail:
    """B5 + NEW-1 — the listing union's truncation keeps the LATE entries
    AND the house pagination hint keeps its semantics."""

    def test_a_late_line_survives_the_cap(self):
        """A late line must survive the line cap (head+tail, never a front
        slice) — the lane's B5 requirement."""
        from daemon.tools._truncate import truncate_output

        lines = [f"line{i}" for i in range(400)]
        content = "\n".join(lines)
        result = truncate_output(content, max_chars=100000, max_lines=50)
        assert result.truncated is True
        assert "line0" in result.content, "the head survives"
        assert "line399" in result.content, (
            "RED signature: the late line was cut — the truncation is a "
            "front slice, not head+tail"
        )

    def test_the_char_budget_is_respected(self):
        """§7: the char budget is the house contract — the pre-fix
        head+tail branch returned a content 10x the budget for a single
        long line (10,000 chars for a 1,000-char budget)."""
        from daemon.tools._truncate import truncate_output

        result = truncate_output("x" * 10000, max_chars=1000, max_lines=10000)
        assert result.truncated is True
        assert len(result.content) <= 1000 + 10, (
            f"RED signature: the content is {len(result.content)} chars for a "
            "1000-char budget (the char cap is 10x the budget)"
        )

    @pytest.mark.parametrize("max_lines", [100, 4])
    def test_a_long_tail_line_respects_the_char_budget(self, max_lines):
        """FINAL FIX — the char-budget breach in the head+tail branch: the
        head-popping loop could exit with ``[marker, giant_tail_line]`` and
        the over-budget tail line was returned WHOLE (10,002 chars for a
        1,000-char budget, measured).  BOTH shapes are pinned."""
        from daemon.tools._truncate import truncate_output

        tail = "z" * 10000
        content = "\n".join(["h" for _ in range(200)]) + "\n" + tail
        result = truncate_output(content, max_chars=1000, max_lines=max_lines)
        assert result.truncated is True
        assert len(result.content) <= 1000 + 10, (
            f"RED signature: the content is {len(result.content)} chars for a "
            f"1000-char budget (max_lines={max_lines}) — the surviving tail "
            "line was returned whole"
        )

    def test_the_marker_wording_matches_the_house_module(self):
        """The marker wording is ACCEPTED from the house module
        (``daemon/tools/_tail_truncate.py::LINE_TRUNCATION_MARKER``) and is
        re-pinned here so it cannot drift silently."""
        from daemon.tools._tail_truncate import LINE_TRUNCATION_MARKER as HOUSE
        from daemon.tools._truncate import LINE_TRUNCATION_MARKER as MINE

        # The HOUSE constant embeds the newlines (it is a string-level
        # insert); this module's marker is ONE line in a "\n"-joined list,
        # so the WORDING is what must match.
        house_wording = HOUSE.strip("\n")
        assert MINE == house_wording, (
            "RED signature: the marker wording drifted from the house module "
            f"({MINE!r} != {house_wording!r})"
        )
        # and the emitted marker carries the SAME wording
        from daemon.tools._truncate import truncate_output

        lines = [f"line{i}" for i in range(400)]
        result = truncate_output("\n".join(lines), max_chars=100000, max_lines=50)
        assert "[... " in result.content and "lines truncated ...]" in result.content, (
            "the emitted marker does not carry the house wording"
        )

    def test_the_pagination_hint_still_names_the_first_unseen_item(self):
        """NEW-1: the marker is NOT an item — the hint keeps the house
        semantics (showing N of M, next offset = N+1 / N)."""
        from daemon.tools._truncate import truncate_output

        lines = [f"line{i}" for i in range(400)]
        content = "\n".join(lines)
        result = truncate_output(content, max_chars=100000, max_lines=50)
        assert result.shown_items == 50, (
            f"RED signature: shown_items={result.shown_items} — the marker "
            "line was counted as an item"
        )
        assert "offset=51" in result.pagination_hint
        indexed = truncate_output(
            content, max_chars=100000, max_lines=50, offset_indexed=True
        )
        assert "offset=50" in indexed.pagination_hint
