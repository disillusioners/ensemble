"""ari-managing-empyrea lane fence — a frontend lane must not touch agents/.

The lane touched (or will touch, after the module merges) ``frontend/**``;
the house rule it must obey is that an FE lane NEVER writes an agent prompt
artifact. This fence EXTENDS the house machinery — it does NOT re-implement
the hashing, never regenerates the baseline, never writes an agent prompt
file, and never edits
``scripts/protection/generate_prompt_artifact_baseline.py``:

  Leg 1 — HOUSE FENCE, measured on the REAL tree: the house generator runs
          as a SUBPROCESS in ``--check`` mode (read-only; the same check the
          stage leg runs — ``scripts/upgrade/stage.sh`` prompt_artifact_drift_leg)
          and must exit 0 with the ``PROMPT-BASELINE: OK`` token. At the lane
          base it prints "PROMPT-BASELINE: OK — 217 versioned artifact(s)
          match .prompt-artifacts.sha256"; the count is asserted for
          SELF-CONSISTENCY against the committed baseline's line count, not
          hard-pinned — a future lane that legitimately grows the versioned
          artifact set re-generates the baseline and stays green HERE (the
          pin that keeps such a lane honest is leg 2, not this leg).

  Leg 2 — THE PIN: the lane diff ``LANE_BASE..HEAD`` contains NO path under
          ``agents/``. Detection is delegated to the PURE helper
          ``agents_lane_breach`` (no git, no filesystem) so the negative
          control in leg 4 exercises the SAME code this leg trusts.

  Leg 3 — ARMED-NESS (non-vacuity): the same range must contain
          ``frontend/`` paths — the lane DID touch the FE. If the range
          contains no frontend/ path the leg SKIPs with an explicit reason
          string (a visible skip, never a silent green): on a pre-merge
          branch the FE module is absent, on the merged tree the leg must
          RUN and PASS.

  Leg 4 — NEGATIVE CONTROL: synthetic changed-path lists (including
          ``agents/ari/rule.md``) must breach. A detector that cannot go
          RED is worse than no detector.

**Fence discipline**: the generator subprocess is READ-ONLY (``--check``
writes nothing — its exit contract is 0 clean/absent, 1 drift, 2 no-agents-
tree); ``git diff --name-only`` is read-only; every helper is pure; no
fixture touches the live tree, and no HOME-derived path is resolved.

HOUSE PRECEDENT: the fixed-base pin follows the P11 frontend-UI lane guard
(``FRONTEND_UI_LANE_SANCTIONED_BASE`` in
``tests/unit/repositories/test_source_gc_repository.py``) — a FIXED committed
reference, deliberately NOT merge-relative, so the comparison judges the
tree on every run and never silently empties.
"""

from __future__ import annotations

import inspect
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pytest

# Repo root = this file at tests/unit/ → up three.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# The house generator (single-sourced hashing; this fence only invokes it).
GENERATOR = REPO_ROOT / "scripts" / "protection" / "generate_prompt_artifact_baseline.py"
BASELINE = REPO_ROOT / "agents" / ".prompt-artifacts.sha256"

# Interpreter override (house pack convention: PYTHON_BIN). When this suite
# runs under the canonical venv (the sanctioned invocation passes
# /home/nea/ensemble-src/.venv/bin/python -m pytest), sys.executable IS that
# interpreter — the generator is stdlib-only and file-loads its single
# source, so the subprocess never imports the daemon package.
PYTHON_BIN = os.environ.get("PYTHON_BIN") or sys.executable

# ── THE PIN ────────────────────────────────────────────────────────────────
# LANE_BASE is the FIXED committed-tree reference for this lane's diff:
# ``origin/latest`` at commission time (2026-12-02) — the tree the
# ari-managing-empyrea lane's three modules were committed against.
#
# It is deliberately NOT merge-relative (P11 precedent,
# FRONTEND_UI_LANE_SANCTIONED_BASE in
# tests/unit/repositories/test_source_gc_repository.py): a merge-relative
# reference empties when the merge absorbs the drift, while a fixed base
# NEVER empties — the pin judges the committed tree on every run.
#
# RE-SCOPING RULE: a FUTURE lane that legitimately re-pins the prompt
# baseline (a lane sanctioned to add a prompt artifact / agent dir, which
# MUST regenerate agents/.prompt-artifacts.sha256) MUST re-scope this
# constant to that lane's own base BEFORE its merge lands — advancing the
# pin is the sanctioned mechanism, silently breaching it is not. The pin is
# scoped to THIS lane; it is not a claim that agents/ is frozen forever.
LANE_BASE = "4bf02c122a901333321b704fd7abe1b8ebcfac0b"


# ── the PURE detector (leg 2's engine, leg 4's target) ────────────────────
def _normalize(path: str) -> str:
    """posix-normalize enough for prefix classification (no fs access)."""
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


def _is_agents_path(path: str) -> bool:
    """True iff the changed path lives under the agents/ tree.

    SEGMENT-prefix discipline: ``agentsfoo/bar.md`` is NOT a breach;
    ``agents/<anything>`` (any depth) IS — including the baseline file
    itself (agents/.prompt-artifacts.sha256), because regenerating it is
    exactly the write this fence exists to catch in an FE lane.
    """
    n = _normalize(path)
    return n == "agents" or n.startswith("agents/")


def _is_frontend_path(path: str) -> bool:
    n = _normalize(path)
    return n.startswith("frontend/")


@dataclass(frozen=True)
class FenceVerdict:
    """Verdict of the pure detector — breached + the offending paths."""

    breached: bool
    offending: tuple[str, ...] = ()


def agents_lane_breach(changed_paths: Iterable[str]) -> FenceVerdict:
    """PURE leg-2 detector: changed paths in → verdict out.

    No git, no filesystem, no clock — fully synthetic inputs are legal
    (that is what leg 4's negative control exploits). An empty input is
    clean; any path under agents/ breaches and is reported verbatim.
    """
    offenders = tuple(p for p in changed_paths if _is_agents_path(p))
    return FenceVerdict(breached=bool(offenders), offending=offenders)


def _lane_diff_paths() -> list[str]:
    """All paths changed in LANE_BASE..HEAD (read-only git inspection).

    No pathspec filter here on purpose: the raw changed set feeds the PURE
    detector (leg 2) AND the armed-ness census (leg 3), so both legs read
    the same measured input. A git failure fails LOUDLY — a fence that
    cannot measure must never go green.
    """
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "diff", "--name-only", f"{LANE_BASE}..HEAD"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        pytest.fail(
            "lane fence could not measure the pin range "
            f"git diff {LANE_BASE}..HEAD (rc={proc.returncode}): "
            f"{proc.stderr.strip()} — fail-closed, never silent-green"
        )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


# ===========================================================================
# Leg 1 — HOUSE FENCE on the REAL tree (subprocess, read-only --check)
# ===========================================================================
class TestLeg1HouseFenceOnRealTree:
    def test_house_generator_check_green_on_real_tree(self):
        """The house's own structural fence passes on this tree (rc=0 + OK token).

        Same check stage.sh's prompt_artifact_drift_leg runs; extended, not
        re-implemented. The OK token (not rc alone) is load-bearing: rc=0
        also covers 'baseline absent', which would NOT be a green fence.
        """
        assert GENERATOR.is_file(), f"house generator missing: {GENERATOR}"
        proc = subprocess.run(
            [PYTHON_BIN, str(GENERATOR), "--check", "--tree", "."],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert proc.returncode == 0, (
            "HOUSE FENCE RED — prompt-artifact baseline drift on the real tree:\n"
            f"{proc.stdout}{proc.stderr}"
        )
        first = proc.stdout.splitlines()[0] if proc.stdout else ""
        assert first.startswith("PROMPT-BASELINE: OK"), (
            f"rc=0 but the OK token is missing (baseline ABSENT?): {first!r}"
        )
        # Self-consistency, not a hard pin: the reported artifact count must
        # equal the committed baseline's line count. A legitimate re-pin of
        # the baseline by another lane keeps this green; a corrupt/short
        # baseline reds here.
        match = re.search(r"(\d+) versioned artifact", first)
        assert match, f"unexpected OK-line shape: {first!r}"
        assert BASELINE.is_file(), f"committed baseline missing: {BASELINE}"
        committed_lines = sum(
            1
            for line in BASELINE.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        assert int(match.group(1)) == committed_lines, (
            f"generator reports {match.group(1)} artifact(s) but the committed "
            f"baseline carries {committed_lines} line(s)"
        )


# ===========================================================================
# Leg 2 — THE PIN: LANE_BASE..HEAD touches no agents/ path
# ===========================================================================
class TestLeg2LanePinNoAgentsPath:
    def test_lane_diff_touches_no_agents_path(self):
        changed = _lane_diff_paths()
        verdict = agents_lane_breach(changed)
        assert not verdict.breached, (
            "LANE FENCE BREACH — the lane diff "
            f"{LANE_BASE}..HEAD touches agents/: "
            f"{', '.join(verdict.offending)}. A frontend lane must not write "
            "agent prompt files; if this lane legitimately re-pins the "
            "prompt baseline, re-scope LANE_BASE (see its docstring) — "
            "never delete this pin."
        )

    def test_leg2_routes_through_the_pure_detector(self):
        """Structural pin: leg 2 must DETECT through agents_lane_breach.

        Guards the wiring — a future editor that inlines a substring check
        (or drops the helper) makes leg 4's negative control a lie, because
        the code it proves non-vacuous would no longer be the code leg 2
        trusts.
        """
        source = inspect.getsource(TestLeg2LanePinNoAgentsPath)
        assert "agents_lane_breach(" in source, (
            "leg 2 no longer routes through the pure detector "
            "agents_lane_breach — leg 4's negative control would be "
            "proving a detector the pin does not use"
        )


# ===========================================================================
# Leg 3 — ARMED-NESS (non-vacuity): the lane DID touch frontend/
# ===========================================================================
class TestLeg3ArmedNess:
    def test_lane_did_touch_frontend_paths_or_skips_visibly(self):
        changed = _lane_diff_paths()
        fe_paths = [p for p in changed if _is_frontend_path(p)]
        if not fe_paths:
            pytest.skip(
                "armed-ness vacuity guard: git diff "
                f"{LANE_BASE}..HEAD contains NO frontend/ path — the "
                "frontend module is NOT merged into this tree yet, so the "
                "FE lane fence has no subject to arm on. This is a VISIBLE "
                "skip, never a silent green: on the merged tree this leg "
                "MUST run and pass."
            )
        assert fe_paths, "unreachable: the skip above returns first"


# ===========================================================================
# Leg 4 — NEGATIVE CONTROL: the detector must be able to go RED
# ===========================================================================
class TestLeg4NegativeControl:
    def test_synthetic_agents_ari_rule_md_breaches(self):
        """The brief's named breach shape: agents/ari/rule.md must RED."""
        verdict = agents_lane_breach(
            [
                "frontend/src/app/pages/settings/settings.component.ts",
                "agents/ari/rule.md",
            ]
        )
        assert verdict.breached, "detector went GREEN on a real breach shape"
        assert verdict.offending == ("agents/ari/rule.md",)

    def test_every_agent_prompt_artifact_shape_breaches(self):
        assert agents_lane_breach(["agents/ari/workflow.md"]).breached
        assert agents_lane_breach(["agents/sketcher/soul.md"]).breached
        assert agents_lane_breach(["agents/_baby_template/rule.md"]).breached

    def test_baseline_file_itself_is_in_scope(self):
        """Regenerating agents/.prompt-artifacts.sha256 IS an agents/ write."""
        assert agents_lane_breach(["agents/.prompt-artifacts.sha256"]).breached

    def test_deeply_nested_agents_path_breaches(self):
        assert agents_lane_breach(["agents/x/y/z/deep/artifact.md"]).breached

    def test_clean_changed_sets_do_not_breach(self):
        assert not agents_lane_breach([]).breached
        assert not agents_lane_breach(
            [
                "frontend/src/app/pages/settings/settings.component.ts",
                "frontend/src/app/services/settings.service.ts",
                "tests/unit/test_frontend_lane_agents_fence.py",
                "test/packs/ari_managing_empyrea_unit_test.sh",
                "daemon/manager.py",
                ".agents/tester/PACKS.md",
            ]
        ).breached

    def test_prefix_discipline_agentsfoo_is_not_a_breach(self):
        """Segment-prefix discipline: agents* must not swallow non-agents trees."""
        assert not agents_lane_breach(["agentsfoo/bar.md"]).breached
        assert not agents_lane_breach(["agents_extra/tool.md"]).breached

    def test_relative_dot_slash_forms_still_breach(self):
        assert agents_lane_breach(["./agents/ari/rule.md"]).breached
        assert agents_lane_breach([".\\agents\\ari\\rule.md"]).breached

    def test_verdict_reports_every_offender_verbatim(self):
        offenders = (
            "agents/ari/rule.md",
            "frontend/src/app/app.component.ts",
            "agents/critic/workflow.md",
        )
        verdict = agents_lane_breach(offenders)
        assert verdict.offending == (
            "agents/ari/rule.md",
            "agents/critic/workflow.md",
        )
