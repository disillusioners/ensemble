"""Phase 2 T2.4 — the contextual walk allowlist + the mirror sub-budget.

design.md §2.6.3: `.ephemeral` is traversable CONTEXTUALLY (sibling of a
`.agents` dir only); near-misses stay pruned; the mirror has its OWN
file+byte sub-budget with ``stopped_reason="ephemeral_budget"``; the
walk bounds themselves are UNCHANGED.

Mutations: M-WALK-1 — flatten the rule (traverse ANY `.ephemeral`) ⇒
``test_src_sibling_not_walkable`` RED; M-SUBBUDGET-1 — drop the
sub-budget ⇒ ``test_mirror_sub_budget_bounds_the_walk`` RED.
"""
from __future__ import annotations

from pathlib import Path

from daemon.tools import filesystem as fs


def _agents_with_sibling(tmp_path: Path, sibling: str = ".ephemeral") -> Path:
    (tmp_path / ".agents" / "plans").mkdir(parents=True)
    (tmp_path / sibling).mkdir()
    return tmp_path


class TestContextualAllowlist:
    def test_ephemeral_walkable_as_sibling_of_agents(self, tmp_path):
        root = _agents_with_sibling(tmp_path)
        (root / ".ephemeral" / "found.txt").write_text("needle_token\n")
        out = fs.grep_files.invoke({
            "pattern": "needle_token", "path": str(root), "workdir": str(root),
        })
        assert ".ephemeral/found.txt" in out or "found.txt" in out, (
            "M-WALK-1 RED signature: the mirror sibling was pruned — the "
            "agent cannot find what it just wrote"
        )

    def test_src_sibling_not_walkable(self, tmp_path):
        # The design's example: `<checkout>/src/.ephemeral` is NOT
        # walkable — because `src/` carries NO `.agents` sibling.  (The
        # RULE is `(current/".agents").is_dir()`; a tree that genuinely
        # plants a `.agents` sibling inside src/ admits it by the rule.)
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / ".ephemeral").mkdir()
        (tmp_path / "src" / ".ephemeral" / "hidden.txt").write_text("deep_needle\n")
        out = fs.grep_files.invoke({
            "pattern": "deep_needle", "path": str(tmp_path), "workdir": str(tmp_path),
        })
        assert "hidden.txt" not in out, (
            "RED signature: `.ephemeral` WITHOUT a `.agents` SIBLING was "
            "traversed — the rule must stay contextual, not flat"
        )

    def test_unrelated_hidden_dirs_stay_pruned_beside_the_admitted_sibling(self, tmp_path):
        # Named for what it ASSERTS: with a `.agents` sibling present (so
        # `.ephemeral` is admissible), an UNRELATED hidden dir stays
        # pruned — and the admission assertion pins the sibling really is
        # walkable in the same tree (no vacuous pass).
        root = _agents_with_sibling(tmp_path)
        (root / ".ephemeral" / "admitted.txt").write_text("admitted_needle\n")
        (root / ".other-hidden").mkdir()
        (root / ".other-hidden" / "n.txt").write_text("other_needle\n")
        out = fs.grep_files.invoke({
            "pattern": "needle", "path": str(root), "workdir": str(root),
        })
        # the ADMISSION the old name claimed — the sibling is walkable:
        assert "admitted.txt" in out, (
            "the admitted `.ephemeral` sibling must be traversable here"
        )
        # the negative control — an unrelated hidden dir stays pruned:
        assert "n.txt" not in out, (
            "NEGATIVE CONTROL: an unrelated hidden dir must stay pruned"
        )

    def test_near_miss_names_stay_pruned(self, tmp_path):
        root = _agents_with_sibling(tmp_path)
        for near in (".ephemeral-x", ".ephemerals"):
            (root / near).mkdir()
            (root / near / "leak.txt").write_text("near_needle\n")
        out = fs.grep_files.invoke({
            "pattern": "near_needle", "path": str(root), "workdir": str(root),
        })
        assert "leak.txt" not in out, (
            "near-miss names must stay pruned (exact-name matching)"
        )

    def test_ephemeral_is_not_in_the_flat_allowlist(self):
        # The allowlist FROZENSET itself is unchanged: `.agents` only. The
        # `.ephemeral` admission is the walker's CONTEXTUAL rule, not a
        # flat allowlist entry (architect ruling supersedes the flat add).
        assert fs.WALK_ALLOWED_HIDDEN_DIRS == frozenset({".agents"})
        assert fs.WALK_EPHEMERAL_DIR == ".ephemeral"


class TestMirrorSubBudget:
    def test_mirror_sub_budget_bounds_the_walk(self, tmp_path, monkeypatch):
        """M-SUBBUDGET-1: the mirror's own file sub-budget stops the walk
        with ``stopped_reason=ephemeral_budget`` BEFORE the global
        candidate cap, keeping the committed tree's share."""
        root = _agents_with_sibling(tmp_path)
        mirror = root / ".ephemeral"
        for i in range(12):
            (mirror / f"m{i}.txt").write_text("x")
        (root / ".agents" / "plans" / "later.txt").write_text("x")

        monkeypatch.setattr(fs, "WALK_EPHEMERAL_MAX_FILES", 3, raising=False)
        out = fs.glob_files.invoke({
            "pattern": "**/*.txt", "path": str(root), "workdir": str(root),
        })
        assert "Search incomplete" in out, out
        assert "ephemeral mirror sub-budget" in out, (
            "M-SUBBUDGET-1 RED signature: the mirror share exhausted the "
            "global cap without its own budget"
        )

    def test_committed_share_not_starved_by_mirror(self, tmp_path, monkeypatch):
        """The ordering accident pinned as an invariant: with a LARGE
        mirror, the committed `.agents` files are still found (the
        sub-budget bounds the mirror BEFORE the global cap)."""
        root = _agents_with_sibling(tmp_path)
        mirror = root / ".ephemeral"
        for i in range(40):
            (mirror / f"m{i}.txt").write_text("bulk")
        keep = root / ".agents" / "plans" / "keep.txt"
        keep.write_text("keepme_token\n")

        monkeypatch.setattr(fs, "WALK_EPHEMERAL_MAX_FILES", 5, raising=False)
        out = fs.grep_files.invoke({
            "pattern": "keepme_token", "path": str(root), "workdir": str(root),
        })
        assert "keep.txt" in out, (
            "the committed tree's share must survive the mirror's bulk"
        )

    def test_a_committed_dir_sorting_after_the_mirror_is_still_visited(self, tmp_path, monkeypatch):
        """I3: on the mirror-budget trip the walk PRUNES the mirror and
        CONTINUES — a committed directory that sorts AFTER `.ephemeral`
        must still be visited (the old shape returned, so the mirror starved
        the committed tree of the whole walk)."""
        root = _agents_with_sibling(tmp_path)
        mirror = root / ".ephemeral"
        for i in range(12):
            (mirror / f"m{i}.txt").write_text("x")
        # a committed directory that sorts AFTER `.ephemeral`
        late = root / "zzz-late"
        late.mkdir()
        (late / "late.txt").write_text("late_token\n")

        monkeypatch.setattr(fs, "WALK_EPHEMERAL_MAX_FILES", 3, raising=False)
        out = fs.grep_files.invoke({
            "pattern": "late_token", "path": str(root), "workdir": str(root),
        })
        assert "late.txt" in out, (
            "I3 RED signature: the committed tree was starved by the mirror "
            "budget — the walk must PRUNE the mirror and CONTINUE"
        )

    def test_mirror_budget_counts_bytes(self, tmp_path, monkeypatch):
        root = _agents_with_sibling(tmp_path)
        mirror = root / ".ephemeral"
        (mirror / "big.txt").write_text("y" * 10_000)
        monkeypatch.setattr(fs, "WALK_EPHEMERAL_MAX_BYTES", 1_000, raising=False)
        out = fs.glob_files.invoke({
            "pattern": "**/*.txt", "path": str(root), "workdir": str(root),
        })
        assert "ephemeral mirror sub-budget" in out, (
            "the byte half of the sub-budget must fire on its own"
        )


class TestWalkBoundsUnchanged:
    def test_walk_bounds_unchanged(self):
        assert fs.WALK_MAX_DEPTH == 10
        assert fs.WALK_MAX_FILE_COUNT == 10_000
        assert fs.WALK_MAX_FILE_SIZE_BYTES == 1_500_000
        assert fs.WALK_TIMEOUT_SECONDS == 20.0
        assert fs.WALK_MAX_MATCHES_PER_CALL == 10_000

    def test_depth_still_applies_inside_the_mirror(self, tmp_path, monkeypatch):
        root = _agents_with_sibling(tmp_path)
        deep = root / ".ephemeral"
        for i in range(14):
            deep = deep / f"d{i}"
        deep.mkdir(parents=True)
        (deep / "deep.txt").write_text("too_deep\n")
        monkeypatch.setattr(fs, "WALK_MAX_DEPTH", 5, raising=False)
        out = fs.grep_files.invoke({
            "pattern": "too_deep", "path": str(root), "workdir": str(root),
        })
        assert "deep.txt" not in out, (
            "the mirror gets NO depth exemption — walk bounds are unchanged"
        )


class TestPruneAtParentLevel:
    """NEW-2 (B2) — the mirror's sub-budget prunes at the PARENT level."""

    def test_the_prune_stops_the_mirror_subdirectories(self, tmp_path, monkeypatch):
        """The prune must stop the descent INTO the mirror's sub-directories.

        The pre-B2 shape removed only the dirs named ``.ephemeral`` (none
        exist inside the mirror), so the prune was a NO-OP: the walk
        reached d0..d4 and took 8 mirror files at a cap of 3.
        """
        root = _agents_with_sibling(tmp_path)
        mirror = root / ".ephemeral"
        for i in range(12):
            (mirror / f"m{i}.txt").write_text("x")
        for d in range(5):
            sub = mirror / f"d{d}"
            sub.mkdir()
            for i in range(3):
                (sub / f"f{i}.txt").write_text("x")

        monkeypatch.setattr(fs, "WALK_EPHEMERAL_MAX_FILES", 3, raising=False)
        report = fs._bounded_walk(
            root, max_depth=10, max_file_count=1000, timeout_seconds=30
        )
        mirror_files = [f for f in report.files if str(f).startswith(str(mirror))]
        assert len(mirror_files) == 3, (
            f"NEW-2 RED signature: the mirror took {len(mirror_files)} files "
            f"at a cap of 3 — the prune is not applied at the parent level"
        )
        subdirs = set()
        for f in mirror_files:
            rel = Path(f).relative_to(mirror)
            if len(rel.parts) > 1:
                subdirs.add(rel.parts[0])
        assert subdirs == set(), (
            f"NEW-2 RED signature: the walk entered the mirror's "
            f"sub-directories {sorted(subdirs)} — the prune is a no-op"
        )
