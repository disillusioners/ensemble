"""Phase 2b T2.7 — the NON-WALK allowlist arms (the walk arm landed in 2a).

Arms pinned here:
  1. LCA census: `.ephemeral/` paths are CLASSIFIED (``ephemeral_mirror``)
     while an unknown path still FAILS — the fail-set is never softened
     (M-LCA-1).
  2. Prompt reference-integrity regexes: BOTH widened —
     ``OPERATIONAL_AGENTS_PATHS_RE`` accepts `.ephemeral/…` lines and
     ``CROSS_AGENT_PATH_RE`` no longer matches `.ephemeral/<x>/rule.md`
     shapes (M-PROMPT-2: widening only ONE is a RED) — and the ORDERING
     contract (M-PROMPT-1): the widening lands BEFORE any prompt names
     `.ephemeral/`.
  3. stage.sh reads the COMMITTED tool-usage snapshot from its committed
     `.agents/shared/planning/...` path — a pin, no stage.sh change.
  4. The project-skill loader REJECTS `.ephemeral/` skills deliberately
     (fail-loud ``ephemeral_deny``), never silently misses them.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_lcancheck_family_separation import _classify_path
from tests.unit.tools.test_prompt_section_reference_integrity import (
    CROSS_AGENT_PATH_RE,
    OPERATIONAL_AGENTS_PATHS_RE,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


# ── arm 1: the LCA census classifier ────────────────────────────────────────


class TestLcaCensusArm:
    def test_ephemeral_mirror_classified_not_failed(self):
        """M-LCA-1 (green state): `.ephemeral/` census hits classify
        ``ephemeral_mirror`` — outside the fail-set."""
        assert _classify_path(".ephemeral/tester/RESULTS/2026-12-05-a.md") == (
            "ephemeral_mirror"
        )
        assert _classify_path(".ephemeral") == "ephemeral_mirror"

    def test_unclassified_path_fails_the_lcancheck_census(self):
        """M-LCA-1 (the binding): an UNKNOWN path still classifies
        ``other`` — which the census gate FAILS.  RED signature for a
        softened fail-set: an unknown path classifies as any new OK
        class instead of ``other`` (the fail-set softened to a skip)."""
        assert _classify_path("some/unknown/path.txt") == "other"
        assert _classify_path("brand_new_tree/file.py") == "other"
        assert _classify_path("other") in ("daemon", "frontend", "other")


# ── arm 2: the prompt reference-integrity regexes ───────────────────────────


class TestPromptRegexWidening:
    def test_operational_agents_paths_re_accepts_ephemeral(self):
        """A line carrying an `.ephemeral/` path token is OPERATIONAL
        (exempt), exactly like its `.agents/` siblings."""
        line = "write the bulk output to .ephemeral/tester/RESULTS/2026-12-05-run1/o.txt"
        assert OPERATIONAL_AGENTS_PATHS_RE.search(line) is not None, (
            "M-PROMPT-2 RED signature: OPERATIONAL_AGENTS_PATHS_RE was NOT "
            "widened — an .ephemeral/ line is not exempt"
        )

    def test_cross_agent_path_re_ignores_ephemeral_shapes(self):
        """``CROSS_AGENT_PATH_RE`` must NOT match `.ephemeral/<x>/rule.md`
        shapes (a filesystem reference, not a prompt-section cross-reference).
        The pre-widening form matched these (the `(?<!agents/)` lookbehind
        passes for `.ephemeral/coder/`)."""
        assert CROSS_AGENT_PATH_RE.search("see .ephemeral/coder/rule.md") is None, (
            "M-PROMPT-2 RED signature: CROSS_AGENT_PATH_RE was NOT widened "
            "— an .ephemeral/ path token is flagged as a cross-reference"
        )
        # The NEGATIVE CONTROL: a real cross-agent reference STILL matches,
        # so this leg cannot pass vacuously through a broken pattern.
        assert CROSS_AGENT_PATH_RE.search("see coder/rule.md") is not None

    def test_the_ephemeral_exclusion_is_anchored_at_the_path_start(self):
        """I10: the exclusion is anchored at the PATH START — the engine
        re-anchors after a hyphen, so `.ephemeral/sonic-leader/rule.md` used
        to match at "leader/rule.md" and was FLAGGED."""
        assert CROSS_AGENT_PATH_RE.search(".ephemeral/coder/rule.md") is None
        assert CROSS_AGENT_PATH_RE.search(".ephemeral/sonic-leader/rule.md") is None
        assert CROSS_AGENT_PATH_RE.search(".ephemeral/project-manager/workflow.md") is None

    def test_a_path_that_only_contains_the_mirror_is_not_a_sibling(self):
        """I10: `x.ephemeral/…` and `foo/.ephemeral/…` are NOT siblings of the
        mirror — they stay flagged."""
        assert CROSS_AGENT_PATH_RE.search("x.ephemeral/coder/rule.md") is not None
        assert CROSS_AGENT_PATH_RE.search("foo/.ephemeral/coder/rule.md") is not None

    def test_the_re_anchoring_is_exercised_on_a_real_corpus_line(self):
        """N7 — the widening is EXERCISED, not merely pinned.

        The shipped corpus carries no ``.ephemeral/<agent>/<section>.md``
        line (measured: the corpus-wide cross-agent match count is the
        same WITH and WITHOUT the widening), so the re-anchoring had NO
        positive corpus effect — the pin could not fail.

        This leg takes a REAL corpus line (read from the shipped prompt
        tree at test time — not a hand-typed one) and proves the
        discrimination: the PRE-I10 regex FLAGS the mirror cross-reference
        shape appended to that line, while the CURRENT regex exempts it.
        The corpus therefore stays clean when such a line lands, and the
        widening is load-bearing rather than decorative.
        """
        import re

        pre_i10 = re.compile(
            r"(?<!agents/)(?<!\.ephemeral/)\b[a-zA-Z][\w-]*/"
            r"(rule|workflow|soul|tools_note|builder-prompt|growth)\.md\b"
        )
        corpus_line = None
        for md in sorted((REPO_ROOT / "agents").rglob("*.md")):
            try:
                text = md.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for line in text.splitlines():
                if ".ephemeral/" in line:
                    corpus_line = line
                    break
            if corpus_line is not None:
                break
        assert corpus_line, (
            "the shipped prompt corpus carries no line naming .ephemeral/ — "
            "the re-anchoring probe has no real corpus line to ride"
        )
        probe = f"{corpus_line} see .ephemeral/sonic-leader/rule.md"
        assert pre_i10.search(probe) is not None, (
            "N7 RED signature: the PRE-I10 regex no longer flags the mirror "
            "cross-reference — the probe no longer proves the re-anchoring's "
            "positive effect"
        )
        assert CROSS_AGENT_PATH_RE.search(probe) is None, (
            "N7 RED signature: the CURRENT regex FLAGS a real corpus line "
            f"carrying the mirror cross-reference: {probe!r}"
        )

    def test_the_corpus_carries_no_mirror_cross_reference_today(self):
        """N7 — the corpus fact, stated honestly (0 mirror shapes today).

        The mirror cross-reference shape is EXEMPT (the re-anchoring), so
        the corpus-wide count of such shapes is ZERO.  The pin above
        proves the exemption is load-bearing; this leg pins the corpus
        fact so a future mirror reference cannot land unnoticed.
        """
        hits: list[str] = []
        for md in sorted((REPO_ROOT / "agents").rglob("*.md")):
            try:
                text = md.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                if ".ephemeral/" in line and re.search(
                    r"\.ephemeral/[\w.-]+/(rule|workflow|soul|tools_note|"
                    r"builder-prompt|growth)\.md",
                    line,
                ):
                    hits.append(f"{md.relative_to(REPO_ROOT)}:{lineno}")
        assert not hits, (
            "a shipped prompt now names a mirror cross-reference "
            f"(the exemption is scoped, but the shape must stay reviewed): {hits}"
        )

    def test_both_widened_single_sided_is_red(self):
        """M-PROMPT-2's structural form: BOTH regexes must carry the
        `.ephemeral` arm — widening only ONE leaves the OTHER flagging
        the same token shape.  This leg exercises both behaviors on the
        SAME shapes; a single-sided widening fails exactly one of the two
        assertions above AND this paired check."""
        token_line = "bulk goes to .ephemeral/coder/RESULTS/x.md (see coder/rule.md)"
        # The `.ephemeral/` path inside the line is exempt …
        assert OPERATIONAL_AGENTS_PATHS_RE.search(token_line) is not None
        # … while the REAL cross-agent reference in the same line is still
        # caught (the widening must not swallow genuine references).
        assert CROSS_AGENT_PATH_RE.search(token_line) is not None

    def test_regex_widening_lands_before_any_prompt_names_ephemeral(self):
        """M-PROMPT-1 — the ORDERING contract, in its enforceable form:
        EVERY prompt mention of ``.ephemeral`` must be operational-exempt
        by the WIDENED ``OPERATIONAL_AGENTS_PATHS_RE``, and no prompt may
        carry a ``.ephemeral/<x>/<section>.md`` shape for
        ``CROSS_AGENT_PATH_RE`` to flag.  The widening therefore always
        precedes (and covers) any reference-relevant prompt naming.

        Context: ``agents/ari/skills-template/resource-threshold-response.md``
        names the CLASS (a reservation note by the disk-management
        commission, inert for the closure patterns — it predates this
        widening and is accepted); ``agents/**`` is not edited by this
        lane, so the ordering is satisfied BY CONSTRUCTION for every
        reference-relevant shape.

        RED signature: a prompt names `.ephemeral/` in a shape the
        widened regexes do NOT exempt — the regex arm must be re-verified
        BEFORE that prompt lands."""
        unexempted: list[tuple[str, str]] = []
        cross_hits: list[tuple[str, str]] = []
        for md in sorted((REPO_ROOT / "agents").rglob("*.md")):
            try:
                text = md.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                if ".ephemeral" not in line:
                    continue
                if OPERATIONAL_AGENTS_PATHS_RE.search(line) is None:
                    unexempted.append(
                        (str(md.relative_to(REPO_ROOT)), line.strip()[:100])
                    )
                for m in CROSS_AGENT_PATH_RE.finditer(line):
                    if m.group(0).startswith(".ephemeral"):
                        cross_hits.append(
                            (str(md.relative_to(REPO_ROOT)), m.group(0))
                        )
        assert not unexempted, (
            "ORDERING VIOLATION — prompt line(s) name `.ephemeral` and are "
            f"NOT operational-exempt: {unexempted[:5]}. The regex widening "
            "must land BEFORE (and cover) any prompt that names the mirror."
        )
        assert not cross_hits, (
            f"ORDERING VIOLATION — .ephemeral cross-reference shape(s) "
            f"flagged: {cross_hits[:5]}"
        )


# ── arm 3: stage.sh reads the COMMITTED tool-usage snapshot ─────────────────


class TestStageReadsCommittedSnapshot:
    def test_stage_reads_committed_snapshot(self):
        """M-STAGE-READ (a PIN — no stage.sh change in this lane): the
        tool-usage-artifacts block reads allowlists.json / tool-weights.json
        from their COMMITTED `.agents/shared/planning/tool-usage-metrics-p1/`
        location — the release payload's input survives any re-point.
        RED signature: stage.sh's src_dir re-pointed to `.ephemeral/...`."""
        stage = (REPO_ROOT / "scripts" / "upgrade" / "stage.sh").read_text(
            encoding="utf-8"
        )
        assert 'src_dir="$repo_root/.agents/shared/planning/tool-usage-metrics-p1"' in stage
        assert 'local committed="$src_dir/allowlists.json"' in stage
        assert 'local weights="$src_dir/tool-weights.json"' in stage
        # The snapshot lines never point into the mirror:
        block = stage[
            stage.index("TOOL-USAGE-ARTIFACTS-BLOCK-BEGIN"):
            stage.index("TOOL-USAGE-ARTIFACTS-BLOCK-END")
            if "TOOL-USAGE-ARTIFACTS-BLOCK-END" in stage
            else stage.index("_stage_tool_usage_artifacts_generate") + 4000
        ]
        assert ".ephemeral" not in block, (
            "RED signature: the stage block reads the snapshot from the "
            "ephemeral mirror"
        )


# ── arm 4: the project-skill loader containment ─────────────────────────────


class TestProjectSkillLoaderContainment:
    def _repo_with_mirror_skill(self, tmp_path: Path) -> Path:
        repo = tmp_path / "repo"
        (repo / ".agents" / "shared" / "skills").mkdir(parents=True)
        skill = (
            repo / ".ephemeral" / ".agents" / "x" / "skills" / "ghost" / "skill.json"
        )
        skill.parent.mkdir(parents=True)
        skill.write_text('{"name": "ghost", "schema_version": 2, "body": "b"}')
        return repo

    def test_ephemeral_root_is_rejected_loudly(self, tmp_path):
        """A root resolving INTO the mirror is REJECTED (fail-loud
        ``ephemeral_deny``), never silently scanned-empty."""
        from daemon.services.project_skill_source import manifest as skm

        repo = self._repo_with_mirror_skill(tmp_path)
        reason = skm.validate_containment(str(repo / ".ephemeral"), "x", "ghost")
        assert reason is not None and reason.startswith("ephemeral_deny"), (
            "RED signature: a skill living under .ephemeral/ was ACCEPTED "
            f"(reason={reason!r})"
        )

    def test_ephemeral_namespace_is_rejected_deliberately(self, tmp_path):
        """A `.ephemeral` namespace gets the DELIBERATE deny reason — not
        the generic ``bad_component``."""
        from daemon.services.project_skill_source import manifest as skm

        repo = tmp_path / "repo"
        repo.mkdir()
        reason = skm.validate_containment(str(repo), ".ephemeral", "y")
        assert reason is not None and reason.startswith("ephemeral_deny")

    def test_discover_rejects_ephemeral_root_loudly(self, tmp_path):
        from daemon.services.project_skill_source import manifest as skm

        repo = self._repo_with_mirror_skill(tmp_path)
        candidates, notes = skm.discover_skill_dirs(str(repo / ".ephemeral"))
        assert candidates == [], "no skill may be discovered from the mirror"
        assert any("ephemeral" in n for n in notes), (
            "the scan must carry the LOUD deny note (rejected by design, "
            "not silently missed)"
        )

    def test_normal_root_still_discovers(self, tmp_path):
        """NEGATIVE CONTROL: a normal root still discovers a real skill —
        the deny arms did not over-reach."""
        from daemon.services.project_skill_source import manifest as skm

        repo = tmp_path / "repo"
        skill = repo / ".agents" / "shared" / "skills" / "real" / "skill.json"
        skill.parent.mkdir(parents=True)
        skill.write_text('{"name": "real", "schema_version": 2, "body": "b"}')
        candidates, notes = skm.discover_skill_dirs(str(repo))
        assert ("shared", "real") in candidates
        reason = skm.validate_containment(str(repo), "shared", "real")
        assert reason is None
