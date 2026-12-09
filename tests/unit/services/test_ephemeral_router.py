"""Phase 2 T2.1 — the real classifier + the router (design.md §2.1/§2.2).

Discriminating assertions only: every leg names the mutation that turns
it RED (the M-* ids below cite test-strategy.md §4 / §10 / §11 / §12).

Gate legs (§10 / §11):
  * ``test_redirect_is_active_only_for_root_anchor`` — M-ROOTANCHOR-1
    (drop the anchor-parent == show-toplevel comparison ⇒ legs b/c RED).
  * ``test_redirect_requires_ignore_rule`` — M-IGNOREGATE-1 (drop the
    ignore-line check ⇒ leg b RED).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from daemon.services import ephemeral_leak_gate as LG
from daemon.services import ephemeral_manifest as M
from daemon.services import ephemeral_router as R


# ── helpers ─────────────────────────────────────────────────────────────────


def _flush_caches() -> None:
    """Flush every per-root cache the router consults (test isolation)."""
    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    LG._IGNORE_LINE_CACHE.clear()


def _make_repo(tmp_path: Path, *, ignore_line: bool = True) -> Path:
    """A synthetic git repo with a root ``.agents`` tree.

    ``ignore_line=False`` builds the NON-ADOPTING negative control.
    """
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
    lines = []
    if ignore_line:
        lines.append("/.ephemeral/")
    (root / ".gitignore").write_text("\n".join(lines))
    _flush_caches()
    return root


def _data(classes):
    return {"version": "1.0.0", "classes": classes}


EPH = {"regenerability_test": "cmd: regenerate"}


# ── classification: most-specific-wins (M-ROUTER-2) ─────────────────────────


class TestSpecificity:
    def test_most_specific_wins_more_segments(self):
        data = _data([
            {"id": "broad", "path_pattern": "tester/RESULTS/**",
             "class": "ephemeral", **EPH},
            {"id": "narrow", "path_pattern": "tester/RESULTS/keep/**",
             "class": "durable"},
        ])
        root = "/repo"
        d, cid, _pend = M.classify_path_detailed(
            f"{root}/.agents/tester/RESULTS/keep/a.md", data
        )
        assert d == "durable" and cid == "narrow", (
            "the 4-segment class must beat the 3-segment class "
            "(M-ROUTER-2 RED signature: the wrong class id is named)"
        )
        d2, cid2, _pend2 = M.classify_path_detailed(
            f"{root}/.agents/tester/RESULTS/other/a.md", data
        )
        assert d2 == "ephemeral" and cid2 == "broad"

    def test_equal_segments_longer_literal_prefix_wins(self):
        data = _data([
            {"id": "star_md", "path_pattern": "tester/RESULTS/*.md",
             "class": "ephemeral", **EPH},
            {"id": "dated2", "path_pattern": "tester/RESULTS/2*.md",
             "class": "durable"},
        ])
        # Both patterns match (3 segments each, ONE segment after RESULTS);
        # literal prefixes: "tester/RESULTS/" (15) vs "tester/RESULTS/2" (16).
        d, cid, _pend = M.classify_path_detailed(
            "/repo/.agents/tester/RESULTS/2026-12-05-x.md", data
        )
        assert d == "durable" and cid == "dated2", (
            "on a segment-count tie the LONGER LITERAL PREFIX must win "
            "(M-ROUTER-2 RED signature: the shorter-prefix winner is named)"
        )

    def test_match_time_tie_with_differing_durability_fails_loud(self):
        # Two patterns of EQUAL specificity (same segments, same literal
        # prefix length) that BOTH match one path and disagree ⇒ loud.
        data = _data([
            {"id": "q1", "path_pattern": "tester/RESULTS/[abc]*.md",
             "class": "ephemeral", **EPH},
            {"id": "q2", "path_pattern": "tester/RESULTS/[abd]*.md",
             "class": "durable"},
        ])
        with pytest.raises(M.ManifestError):
            M.classify_path_detailed(
                "/repo/.agents/tester/RESULTS/a-report.md", data
            )


# ── classification: fail-safe + shapes (M-DEFAULT-1, M-RESULTS-1/2) ─────────


class TestFailSafe:
    def test_unmatched_defaults_durable(self):
        assert M.classify_path("/repo/.agents/whatever/unknown.ini") == "durable"

    def test_unmatched_defaults_durable_across_both_layers(self):
        merged = M.merge_manifests(M.load_default_manifest(), None)
        assert M.classify_path("/repo/.agents/x/y.z", merged) == "durable"

    def test_no_agents_anchor_is_durable(self):
        assert M.classify_path("/repo/daemon/tools/filesystem.py") == "durable"

    def test_unanchored_relative_path_is_durable(self):
        assert M.classify_path("foo/bar.md") == "durable"

    def test_manifest_own_path_never_classified(self):
        assert M.classify_path("/repo/.agents/shared/ephemeral-manifest.yaml") == "durable"

    def test_normalization_realpath(self):
        # A path spelled through a non-normalized interior segment still
        # classifies by its REAL shape (§1.4 — realpath first).
        assert M.classify_path(
            "/repo/.agents/tester/../tester/RESULTS/raw/x.txt"
        ) == "ephemeral"

    def test_invalid_glob_fails_loud(self):
        # Python 3.13's full_match is lenient, so the validity rule is
        # structural (escape/NUL/empty/absolute) — each variant fails loud.
        for bad in (
            "../../**",
            "/absolute/x",
            "tester/../escape/**",
            "",
        ):
            with pytest.raises(M.ManifestError):
                M.classify_path(
                    "/repo/.agents/x.md",
                    _data([{"id": "bad", "path_pattern": bad, "class": "ephemeral"}]),
                ), bad


class TestResultsShapes:
    """A-1: the receipt class is the direct dated report; bulk is ephemeral."""

    DATED = "tester/RESULTS/2026-12-05-foo"

    def test_direct_dated_report_is_durable(self):
        assert M.classify_path(f"/repo/.agents/{self.DATED}.md") == "durable"

    def test_sonic_dated_report_is_durable(self):
        assert M.classify_path("/repo/.agents/tester/RESULTS/sonic-boot-results.md") == "durable"

    def test_nonmd_shapes_are_ephemeral(self):
        for ext in ("py", "txt", "png", "json", "sh"):
            p = f"/repo/.agents/tester/RESULTS/2026-12-05-artifact.{ext}"
            assert M.classify_path(p) == "ephemeral", p

    def test_raw_assets_evidence_are_ephemeral(self):
        assert M.classify_path("/repo/.agents/tester/RESULTS/raw/o.txt") == "ephemeral"
        assert M.classify_path("/repo/.agents/tester/RESULTS/assets/i.png") == "ephemeral"
        assert M.classify_path("/repo/.agents/tester/RESULTS/evidence/d/n.bin") == "ephemeral"

    def test_dated_run_dir_with_slug_is_ephemeral(self):
        assert M.classify_path(
            "/repo/.agents/tester/RESULTS/2026-12-05-run1/out.log"
        ) == "ephemeral"

    def test_nested_evidence_glob_is_recursive(self):
        # test_planning_evidence_glob_is_recursive's RESULTS twin: the
        # evidence class is `evidence/**` — 74 nested files classify
        # under the RECURSIVE form (a single-star form would unmatched
        # them into durable-BY-ACCIDENT; M-RESULTS-2's RED signature).
        assert M.classify_path(
            "/repo/.agents/tester/RESULTS/evidence/a/b/c/deep.bin"
        ) == "ephemeral"


class TestPlanningDurable:
    """M4 correction: the WHOLE served planning subtree is durable in v1."""

    def test_planning_subtree_is_durable(self):
        paths = [
            "/repo/.agents/shared/planning/ephemeral-split/plan-overview.md",
            "/repo/.agents/shared/planning/ephemeral-split/implementation-plan/step.md",
            "/repo/.agents/shared/planning/ephemeral-split/research/deep/data.tsv",
            "/repo/.agents/shared/planning/video-team/data/pixels/a.png",
            "/repo/.agents/shared/planning/anything/any/deep/nested.run.log",
            "/repo/.agents/shared/planning/t.jsonl",
        ]
        for p in paths:
            assert M.classify_path(p) == "durable", (
                f"the served planning root is NEVER redirected — {p} "
                "classified ephemeral (M-RESULTS-2 RED signature: a "
                "planning leg asserting an ephemeral redirect)"
            )

    def test_non_planning_ephemeral_shapes_still_redirect(self):
        shapes = [
            "/repo/.agents/tester/EVIDENCE/a/junit.xml",
            "/repo/.agents/tester/RESULTS/raw/x",
            "/repo/.agents/tester/RESULTS/assets/x",
            "/repo/.agents/tester/RESULTS/evidence/x",
            "/repo/.agents/tester/RESULTS/2026-12-05-run/x",
            "/repo/.agents/tester/RESULTS/x.py",
            "/repo/.agents/coder/RESULTS/a/b.txt",
            "/repo/.agents/devops/RESULTS/a/b.txt",
            "/repo/.agents/tester/harness/p/raw/o",
            "/repo/.agents/tester/harness/p/out/o",
            "/repo/.agents/tester/harness/a/o.out",
        ]
        for p in shapes:
            assert M.classify_path(p) == "ephemeral", p


class TestCanonicalCoverage:
    """M-RESULTS-1: every canonical §1.7 class list entry is covered."""

    DURABLE = [
        "tester/RESULTS/2026-12-05-a.md",
        "tester/RESULTS/sonic-x-results.md",
        "tester/LESSONS/l.md",
        "tester/PACKS.md",
        "tester/QUARANTINE.md",
        "tester/MOCK_TESTS.md",
        "tester/README.md",
        "tester/rules/r.md",
        "tester/skills/s/Skillfile",
        "tester/mutation/m.txt",
        "tester/harness/h.py",
        "shared/planning/p/p.md",
        "shared/context.md",
        "shared/conventions.md",
        "shared/metrics/tool-categories.json",
        "shared/incident-x.md",
        "shared/analysis-x.md",
        "shared/writing-block.md",
        "shared/tasks-job-investigation.md",
        "shared/job-system-review.md",
        "approver/a.md",
        "reviewer/RESULTS/2026-12-05-a.md",
        "tidier/notes.md",
        "project-skills/ns/s/skill.json",
    ]
    EPHEMERAL = [
        "tester/RESULTS/x.py",
        "tester/RESULTS/x.sh",
        "tester/RESULTS/raw/x",
        "tester/RESULTS/assets/x",
        "tester/RESULTS/evidence/x",
        "tester/RESULTS/2026-12-05-run/x",
        "tester/EVIDENCE/j.xml",
        "tester/harness/a/raw/o",
        "tester/harness/a/out/o",
        "tester/harness/a/o.out",
        "coder/RESULTS/a/b",
        "devops/RESULTS/a/b",
        "worker/probes/p.txt",
        "tidier/.scratch_9",
        "shared/working/s.md",
        "shared/handoff/h.md",
        "shared/ensemble-reviews/r.md",
        "reviewer/memory.md",
        "logs/deep/app.log",
        "nested/x.junit.xml",
        "shallow/coverage.xml",
    ]

    def test_canonical_class_list_is_fully_covered(self):
        for rel in self.DURABLE:
            got = M.classify_path(f"/repo/.agents/{rel}")
            assert got == "durable", f"canonical durable entry leaked: {rel} → {got}"
        for rel in self.EPHEMERAL:
            got = M.classify_path(f"/repo/.agents/{rel}")
            assert got == "ephemeral", f"canonical ephemeral entry unmatched: {rel} → {got}"

    def test_six_gray_rows_ship_durable_with_pending_true(self):
        merged = M.merge_manifests(M.load_default_manifest(), None)
        by_id = {c["id"]: c for c in merged["classes"]}
        # The §1.7 "first manifest review candidates" table, by manifest id.
        gray = [
            "planning_nonmd_data",
            "planning_impl_research",
            "planning_other_deeper",
            "pok_metadata_cap",
            "designer_specs",
            "oversized_reports",
        ]
        for cid in gray:
            row = by_id.get(cid)
            assert row is not None, f"gray row missing from the manifest: {cid}"
            assert row.get("class") == "durable", cid
            assert row.get("pending") is True, (
                f"{cid} must ship durable + pending:true (leader L4 — the "
                "amendment is a visible diff; M-PARITY-1's family)"
            )

    def test_cannot_split_a_file_documented_limitation(self):
        # A path router cannot split ONE file: the prose stays durable, the
        # embedded bulk is a prompt-discipline matter (§1.6). The dated
        # report classifies durable WHOLE — no partial routing exists.
        d, cid, _pend = M.classify_path_detailed(
            "/repo/.agents/tester/RESULTS/2026-12-05-embeds-bulk.md"
        )
        assert d == "durable" and cid == "tester_results_dated_md"

    def test_prompt_artifacts_out_of_reach(self):
        # check_write protects agents/<name>/*.md (NO dot) — the manifest's
        # patterns are rooted at .agents/ (dot). The two surfaces are
        # structurally disjoint: an agent prompt file classifies durable.
        assert M.classify_path("/repo/agents/coder/soul.md") == "durable"


# ── the router: RouteDecision provenance + gate legs ────────────────────────


class TestRouteDecision:
    def test_redirect_ephemeral_class_provenance(self, tmp_path):
        root = _make_repo(tmp_path)
        d = R.route_write_path(root / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt")
        assert d.redirected is True
        assert d.final == root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"
        assert d.class_id == "tester_results_raw"
        assert d.durability == "ephemeral"
        assert "manifest=default:" in d.manifest_token
        assert d.original == Path(os.path.realpath(str(root))) / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"

    def test_durable_class_no_redirect(self, tmp_path):
        root = _make_repo(tmp_path)
        d = R.route_write_path(root / ".agents" / "tester" / "RESULTS" / "2026-12-05-a.md")
        assert d.redirected is False
        assert d.final == d.original
        assert d.class_id == "tester_results_dated_md"

    def test_broken_project_layer_routes_nothing(self, tmp_path):
        root = _make_repo(tmp_path)
        (root / ".agents" / "shared").mkdir(parents=True, exist_ok=True)
        (root / ".agents" / "shared" / "ephemeral-manifest.yaml").write_text(
            "version: [broken\nclasses: []\n"
        )
        _flush_caches()
        d = R.route_write_path(root / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt")
        assert d.redirected is False, (
            "a broken project layer routes NOTHING (all durable) — the "
            "default layer never rescues routing"
        )
        assert d.durability == "durable"
        assert "unparseable" in d.manifest_token


class TestRootAnchorGate:
    """§10 — the redirect is ACTIVE only for a ROOT anchor (M-ROOTANCHOR-1)."""

    def test_redirect_is_active_only_for_root_anchor(self, tmp_path):
        root = _make_repo(tmp_path)
        # (a) the ROOT-anchored ephemeral shape IS redirected …
        adopted = R.route_write_path(
            root / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert adopted.redirected is True, (
            "NEGATIVE CONTROL for leg (b): the root-anchored shape must "
            "redirect so this leg cannot pass vacuously"
        )
        # … (b) the SAME shape under <repo>/legacy/.agents/ is NOT.
        legacy = R.route_write_path(
            root / "legacy" / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert legacy.redirected is False
        assert legacy.final == legacy.original, (
            "the nested-anchor write must land EXACTLY where written "
            "(M-ROOTANCHOR-1 RED signature: it redirects)"
        )
        # (c) nothing is created under legacy/.ephemeral.
        assert not (root / "legacy" / ".ephemeral").exists(), (
            "M-ROOTANCHOR-1 RED signature: a directory was created under "
            "legacy/.ephemeral"
        )

    def test_nested_anchor_without_root_agents_also_inert(self, tmp_path):
        # A repo whose ONLY .agents is nested: outermost anchor's parent
        # (<repo>/legacy) is not the git root ⇒ no redirect.
        root = tmp_path / "repo2"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / "legacy" / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
        (root / ".gitignore").write_text("/.ephemeral/\n")
        _flush_caches()
        d = R.route_write_path(
            root / "legacy" / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert d.redirected is False
        assert not (root / "legacy" / ".ephemeral").exists()

    def test_nested_anchor_in_an_adopting_root_stays_inert(self, tmp_path):
        """F-A (review): the DISCRIMINATING leg for the root-anchor
        comparison itself.  The fixture builds the configuration where a
        dropped comparison is observable: an ADOPTING root (root `.agents`
        + `/.ephemeral/` in the root .gitignore) AND a REAL nested
        `legacy/.agents/tester/RESULTS/raw/x.txt` tree.  With the
        comparison dropped the router classifies against the ROOT's
        vocabulary (anchor_parent <repo>/legacy ≠ show-toplevel <repo>),
        the shape matches `tester_results_raw`, and the write redirects to
        `<repo>/legacy/.ephemeral/...` — WRONG.
        RED signature (M-ROOTANCHOR-1): leg (a) flips to `redirected is
        True` with `final` naming `<repo>/legacy/.ephemeral/...`, and a
        full write creates `legacy/.ephemeral/`, failing leg (b)."""
        from daemon.tools import filesystem as fs

        root = _make_repo(tmp_path)  # ADOPTING: root .agents + /.ephemeral/ line
        nested = root / "legacy" / ".agents" / "tester" / "RESULTS" / "raw"
        nested.mkdir(parents=True)
        (nested / "x.txt").write_text("pre-existing committed shape\n")
        _flush_caches()

        # (a) the nested write is NOT redirected — it lands where written.
        d = R.route_write_path(nested / "x.txt")
        assert d.redirected is False, (
            "M-ROOTANCHOR-1 RED signature: with the root-anchor comparison "
            f"dropped, final={d.final} (a redirect under legacy/)"
        )
        assert d.durability == "durable"
        # (b) a FULL write through the tool creates NOTHING under legacy/.
        out = fs.write_file.invoke({
            "content": "bulk\n",
            "path": str(nested / "x.txt"),
            "workdir": str(root),
        })
        assert out.startswith("SUCCESS"), out
        assert (nested / "x.txt").read_text() == "bulk\n"
        assert not (root / "legacy" / ".ephemeral").exists(), (
            "M-ROOTANCHOR-1 RED signature: legacy/.ephemeral was created"
        )
        # the NEGATIVE CONTROL for this leg: the root-anchored sibling
        # shape DOES redirect in the same repo, so the leg cannot pass
        # vacuously through some global inertness.
        root_shape = R.route_write_path(
            root / ".agents" / "tester" / "RESULTS" / "raw" / "y.txt"
        )
        assert root_shape.redirected is True


class TestIgnoreRuleGate:
    """§11 — the ignore line is the per-repository opt-in (M-IGNOREGATE-1)."""

    def test_redirect_requires_ignore_rule(self, tmp_path):
        # (a) WITH the line ⇒ redirect active … (the negative control for
        # leg (b) — the leg must not pass vacuously).
        adopting = _make_repo(tmp_path / "a", ignore_line=True)
        d_on = R.route_write_path(
            adopting / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert d_on.redirected is True, (
            "NEGATIVE CONTROL: the adopting checkout must redirect"
        )
        # (b) the SAME checkout WITHOUT the line ⇒ NO redirect.
        non = _make_repo(tmp_path / "b", ignore_line=False)
        d_off = R.route_write_path(
            non / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert d_off.redirected is False, (
            "M-IGNOREGATE-1 RED signature: a checkout whose root "
            ".gitignore lacks /.ephemeral/ must NOT redirect"
        )
        assert d_off.durability == "durable"
        assert not (non / ".ephemeral").exists()

    def test_broader_ignore_patterns_do_not_adopt(self, tmp_path):
        # BL-1 matcher discipline: a broader/unanchored pattern is NOT the
        # activation switch (root_ignore_line_adopts owns the rule).
        assert LG.root_ignore_line_adopts(["/.ephemeral/"]) is True
        assert LG.root_ignore_line_adopts(["/.ephemeral"]) is True
        # I2 PIN FLIP (DISCLOSED — the same wrong pin the guard test carried):
        # a trailing comment is NOT adoption (git treats '#' as a comment only
        # at line START, so the line is a PATTERN that ignores NOTHING).
        assert LG.root_ignore_line_adopts(["/.ephemeral/  # lane"]) is False
        assert LG.root_ignore_line_adopts([".ephemeral/"]) is False
        assert LG.root_ignore_line_adopts(["**/.ephemeral/"]) is False
        assert LG.root_ignore_line_adopts(["/*"]) is False
        assert LG.root_ignore_line_adopts([]) is False


class TestMirrorGeometry:
    def test_mirror_path_is_anchor_parent_relative(self, tmp_path):
        root = _make_repo(tmp_path)
        m = R.mirror_path_for(root / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt")
        assert m == root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"

    def test_mirror_of_anchor_itself(self, tmp_path):
        root = _make_repo(tmp_path)
        m = R.mirror_path_for(root / ".agents")
        assert m == root / ".ephemeral"

    def test_no_anchor_no_mirror(self, tmp_path):
        root = _make_repo(tmp_path)
        assert R.mirror_path_for(root / "daemon" / "x.py") is None

    def test_shadow_candidate_inert_in_non_adopting_checkout(self, tmp_path):
        non = _make_repo(tmp_path, ignore_line=False)
        assert R.shadow_candidate(
            non / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        ) is None, (
            "the read side NEVER consults a mirror in a non-adopting "
            "checkout (M-ACTSET-1's read-side leg)"
        )

    def test_shadow_candidate_active_in_adopting_checkout(self, tmp_path):
        adopting = _make_repo(tmp_path, ignore_line=True)
        got = R.shadow_candidate(
            adopting / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert got == adopting / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt", (
            "NEGATIVE CONTROL for the leg above: the adopting checkout "
            "computes the mirror candidate"
        )
