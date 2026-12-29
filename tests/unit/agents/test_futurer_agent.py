"""Futurer agent contract pack — commission ``futurer-agent`` (round 2).

The ``futurer`` agent is ensemble's dreamer-leader decision agent: a
CONSULT-ON-DEMAND adviser the front door hands what-to-do-next judgment to
— near/far-future weighing, quick win vs urgent vs deferrable, per-option
advantages and tradeoffs, the pick with its concrete next action.  It reads
evidence, reasons, answers, and never implements.

This file is the FUTURER'S CONTRACT PACK (the ``ba`` precedent's shape,
``tests/unit/agents/test_ba_agent.py``).  It pins, in the established house
style:

  1. **The EXACT tools.allow set** — the sixteen granted categories, IN
     ORDER.  The order is load-bearing: ``pok`` sits IMMEDIATELY BEFORE
     ``nest-report`` (the house insert-before rule) and ``dynamic-skill``
     sits AFTER ``nest-report`` (the permitted post-tail set), so a
     reordering is a change to the grant, not cosmetics.
  2. **The EXACT tools.deny set** — all fifty-eight names, IN ORDER.  The
     deny list IS the fence (a prompt sentence is not), so the whole list is
     pinned: a dropped name silently widens the grant, an added name
     silently narrows it.
  3. **The eight-part answer shape** — the canonical home is the soul's
     "The Answer I Deliver" section, and the shape is stated ONCE there:
     each of the eight section titles must appear exactly once in the whole
     charter, and the workflow must carry a POINTER, never a second copy.
  4. **The duty-block-last rule** — ``agents/futurer/rule.md`` ends with the
     byte-identical ``## Reporting Anomalies`` block, and that block is its
     LAST top-level section.  The template constant is IMPORTED from
     ``tests/unit/test_anomaly_report_duty_prompts.py`` (never re-typed
     here: a re-typed copy drifts silently and the byte-identity pin
     becomes a tautology).

  5. **The RESOLVED surface** — the EFFECTIVE grant is the allow-list AFTER
     ``expand_allow_for_innate_skills`` (the loader ``daemon/loader.py``
     and the instance build ``daemon/tools/instance.py`` both expand it),
     resolved against the REAL category map.  The four instance-lifecycle
     mutators and the operating-knowledge census must NOT survive; the
     skill read surface and the agent's own write gate MUST.
  6. **The plumbing-token closure** — the charter prose names tools and
     sections, never files, paths, categories or grant keys.
  7. **The front-door routing** — the ari delegation row, the ari triage
     row, and the pointer discipline (the "skip when quick/simple" clause
     lives ONLY in the rule section, which is the policy home).
  8. **The baseline coverage** — the four futurer artifacts are in
     ``agents/.prompt-artifacts.sha256`` and the manifest's PATH SET equals
     the versioned-artifact path set DERIVED AT RUNTIME from the tree.
  9. **The ari seal rows** — the ``agents/ari/rule.md`` and
     ``agents/ari/workflow.md`` rows of ``tests/test_chart_image_delivery_e2e.py``
     (``SEALED_SHA_BASELINES``) match the REAL bytes of those two files.
     The seal file is READ-ONLY here; the table is parsed by AST — never
     imported, because the chart e2e module drags the whole rendering stack.

MUTATION MATRIX (POK ``mutation-01-guards-need-counter-mutation``)
------------------------------------------------------------------
Every check above is a PURE checker over an in-memory :class:`FuturerFixture`.
Each leg below plants ONE defect into a COPY of the real fixture and proves
its checker REDs.  A leg that stays GREEN under its own counter-mutation is
a FAIL — never a skip.  NO repo bytes are touched: the mutations live in
memory only, so the legs run on every invocation instead of being a one-off
lane ritual.

  ==================  ========================================  ===========
  leg                 defect planted                            target
  ==================  ========================================  ===========
  M1                  drop ``dynamic-skill`` from the allow      allow
  M2                  swap ``pok`` / ``nest-report`` order       allow-order
  M3                  drop ``pause_instance`` from the deny      deny
  M4                  reorder the answer shape                   answer-shape
  M5                  strip the duty block                       duty
  M6                  plant a pause/resume grant                 resolved
  M7                  drop the ari delegation row (rule.md)      front-door
  M8                  plant a plumbing token in the charter      plumbing
  M9                  corrupt the ari/workflow.md seal row       seal
  M10                 drop ``inner_soul`` from the disclosure    resolved-split
  M11                 drop a reader from the class pin          resolved-class
  M12                 plant the false Cardinal-3 sentence       cardinal-truth
  M13                 re-add the guidelines category            guidelines-absent
  ==================  ========================================  ===========

The baseline path-set property carries its OWN committed matrix (four
SYNTHETIC cases — a dropped baseline row, a removed artifact, a malformed
baseline line, a reordered baseline), run through the shared comparison
helper: each case MUST be DETECTED (its expected diff field non-empty).
Committed, not described — a matrix leg that cannot go RED is a vacuous leg.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Path constants — resolved against THIS file's own location (never a
# hard-coded host path), so the suite runs on a plain clone, inside a
# worktree, or in a scratch copy.
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"
FUTURER_DIR = AGENTS_DIR / "futurer"
META_PATH = FUTURER_DIR / "meta.json"
BASELINE_PATH = AGENTS_DIR / ".prompt-artifacts.sha256"

ARI_RULE_MD = AGENTS_DIR / "ari" / "rule.md"
ARI_WORKFLOW_MD = AGENTS_DIR / "ari" / "workflow.md"

#: The seal table's own file — READ-ONLY here (module 3 owns those rows).
SEAL_FILE = REPO_ROOT / "tests" / "test_chart_image_delivery_e2e.py"

#: The duty-block template — IMPORTED from the duty-pack, never re-typed.
DUTY_PACK = REPO_ROOT / "tests" / "unit" / "test_anomaly_report_duty_prompts.py"

#: The SHARED baseline path-set property helper — the single source of the
#: runtime-derived versioned-artifact path set.  Loaded BY FILE PATH (see
#: :func:`_baseline_prop` below); never imported as a package.
BASELINE_PROP_PATH = (
    REPO_ROOT / "tests" / "unit" / "_prompt_artifact_baseline_prop.py"
)


# ---------------------------------------------------------------------------
# The contract constants
# ---------------------------------------------------------------------------

#: The EXACT tool allow-list the futurer carries, IN ORDER.
#:
#: ``pok`` sits IMMEDIATELY BEFORE ``nest-report`` (the house insert-before
#: rule, pinned by ``tests/unit/test_pok_grant_pins.py``), and
#: ``dynamic-skill`` sits AFTER ``nest-report`` (the permitted post-tail
#: set, pinned by ``tests/unit/test_anomaly_report_grant_pins.py``).
FUTURER_TOOLS_ALLOW: list[str] = [
    "council",
    "instance",
    "self",
    "project",
    "project_history",
    "critical_notes",
    "filesystem",
    "context",
    "job",
    "help",
    "knowledge",
    "time",
    "pok",
    "nest-report",
    "dynamic-skill",
]

#: The EXACT deny-list, IN ORDER.  The deny list IS the capability fence:
#: a prompt sentence is not.  The four instance-lifecycle mutators and the
#: operating-knowledge census are named here because a NAME is what the
#: runtime filter consumes.
FUTURER_TOOLS_DENY: list[str] = [
    "bash",
    "write_file", "edit_file",
    "experience",
    "pok_census", "pok_curate", "pok_reslug",
    "project_create", "project_update", "project_set_status",
    "project_add_directory", "project_remove_directory",
    "project_set_tags", "project_add_tag", "project_remove_tag",
    "project_set_shortnames", "project_add_shortname", "project_remove_shortname",
    "project_set_metadata", "project_delete_metadata",
    "project_link", "project_unlink", "project_delete",
    "project_history_add", "project_history_delete",
    "project_cn_add", "project_cn_remove", "project_cn_pin",
    "project_cn_supersede", "project_cn_backfill_embeddings",
    "project_future_add", "project_future_remove",
    "job_create", "job_cancel", "job_retry", "job_delete",
    "job_restore", "job_continue", "queue_create", "queue_update",
    "dlq_replay", "watch_job", "unwatch_job", "watch_jobs",
    "job_inject", "job_answer", "job_pause", "job_resume",
    "terminate_instance",
    "pause_instance", "resume_instance",
    "set_instance_tunable",
    "shared_meta_kv",
    "spawn_councilor", "clear_councilor_errors",
    "skill_create", "skill_fix", "skill_feedback",
]

#: The eight sections of the answer, IN ORDER — the canonical home is the
#: soul's "The Answer I Deliver" section (Guideline 9: one document, one
#: canonical home).
ANSWER_SHAPE: tuple[str, ...] = (
    "Near future",
    "Far future",
    "Quick win",
    "Urgent",
    "Can delay",
    "Advantages and tradeoffs",
    "The pick",
    "Confidence",
)

#: The heading of the canonical answer-shape section.
ANSWER_SHAPE_HEADING = "## The Answer I Deliver"

#: The rule section that is the POLICY home for the consult (the ari
#: routing surfaces point at it; the "skip when quick/simple" clause lives
#: ONLY there).  The heading is matched WITHOUT its decorative prefix
#: (emoji / "###") so a cosmetic re-heading does not silently unpin it.
CONSULT_POLICY_HEADING = "Consult Futurer — Non-Trivial Autonomous Decisions"

#: The charter files — the surface the plumbing-token closure reads.
CHARTER_FILES: tuple[str, ...] = ("soul.md", "rule.md", "workflow.md", "tools_note.md")

#: The guide's forbidden system-internals tokens.  The charter prose names
#: tools and sections; it never names a file, a path, a category key or a
#: grant key.
FORBIDDEN_TOKENS: tuple[str, ...] = (
    "agents/",
    ".md",
    "meta.json",
    "tools.allow",
    "tools.deny",
    "daemon/",
    "agent_id=",
    "skill-set",
    "tests/",
    ".agents/",
)

#: The instance-lifecycle verbs that must NOT survive the resolution (the
#: runtime gates are PROJECT-scoped, not ownership-scoped, so a prompt
#: sentence cannot fence them — only a deny name can).
FORBIDDEN_INSTANCE_MUTATORS: frozenset[str] = frozenset({
    "pause_instance",
    "resume_instance",
    "set_instance_tunable",
    "terminate_instance",
})

#: The skill READ surface the commission enumerated — it must survive.
REQUIRED_SKILL_READS: frozenset[str] = frozenset({
    "skill_list",
    "skill_search",
    "skill_view",
})

#: The FULL dynamic-skill category — the grant must expose the three reads
#: and NOTHING else (the three writers are denied by name).
DYNAMIC_SKILL_CATEGORY: frozenset[str] = frozenset({
    "skill_create",
    "skill_feedback",
    "skill_fix",
    "skill_list",
    "skill_search",
    "skill_view",
})

#: The MUTATORS inside the resolved surface — the EIGHTEEN writers the grant
#: deliberately keeps: the four dispatch/convening verbs, the two
#: operating-knowledge writers (its own lane's lessons, its own write gate),
#: the persona reflection (it writes MY OWN memory rows and never the
#: project's), the anomaly reporter, and the ten todo writers over its own
#: working state.  Everything ELSE the grant resolves is a READ surface.
#:
#: This set is the disclosure, made MACHINE-CHECKABLE: a count pin (not a
#: membership pin) is what makes a silent widening impossible.
MUTATORS: frozenset[str] = frozenset({
    "convene_council", "convene_council_with_skill",
    "send_message", "spawn_instance",
    "pok_upsert", "pok_gate_answer",
    "report_anomaly",
    "inner_soul",
    "todo_clear", "todo_graph_add_edge", "todo_graph_add_subtask",
    "todo_graph_create", "todo_graph_remove_edge",
    "todo_graph_remove_subtask", "todo_graph_update",
    "todo_graph_update_subtask", "todo_list_create", "todo_list_update",
})

#: The resolved surface size and its read/write split (53 = 35 + 18).
EXPECTED_RESOLVED_TOOLS = 53
EXPECTED_RESOLVED_READERS = 35

#: The READ class of the resolved surface — the exact 35 names the grant
#: resolves to once the eighteen mutators are removed.
#:
#: This set is HAND-MAINTAINED and DELIBERATELY BRITTLE: a COUNT pin alone
#: cannot see a silent widening, so the CLASS is pinned by exact equality.
#: If the registry adds a reader to a granted category, this pack REDs and
#: the lane must REVIEW the new capability — that is the whole point.
EXPECTED_READERS: frozenset[str] = frozenset({
    "access_memory",
    "dlq_list",
    "explore",
    "get_instance_info",
    "glob_files",
    "grep_files",
    "job_get",
    "job_list",
    "job_messages",
    "job_progress",
    "job_tree",
    "list_context",
    "list_directory",
    "list_instances",
    "list_watched_jobs",
    "pok_query",
    "project_cn_list",
    "project_get",
    "project_get_by_directory",
    "project_get_by_instance",
    "project_history_list",
    "project_history_search",
    "project_list",
    "project_search",
    "queue_list",
    "read_context",
    "read_file",
    "skill_list",
    "skill_search",
    "skill_view",
    "subtree_messages",
    "subtree_status",
    "time",
    "todo_view",
    "tool_help",
})

#: The FALSE Cardinal-3 claim (the round-2 wording) — it must never come
#: back.  ``send_message`` gates on the TARGET's membership in the
#: CALLER's ``team_members`` and enforces NO parent-ownership check, so
#: "reach only what I spawned myself" was never true of the grant.
FALSE_CARDINAL_CLAIM = "reach only what I spawned myself"

#: The TRUE Cardinal-3 fence — the sentence the charter must carry: the
#: four lifecycle mutators are denied BY NAME, so the fence is the GRANT.
TRUE_CARDINAL_FENCE = "the fence is the GRANT"

#: The TRUE reach clause.  ``send_message`` is team-gated on the TARGET's
#: agent id and has NO parent-ownership check, so the honest description is
#: "my grant can address", NOT "the team's instances" (kb-writer is not a
#: team member at all — it is the knowledge category's backing agent).
TRUE_SEND_CLAUSE = "send_message reaches the instances my grant can address"

#: The four versioned futurer prompt artifacts the baseline must carry.
FUTURER_VERSIONED_ARTIFACTS: tuple[str, ...] = (
    "agents/futurer/rule.md",
    "agents/futurer/soul.md",
    "agents/futurer/tools_note.md",
    "agents/futurer/workflow.md",
)

#: The manifest's row COUNT is NOT pinned here — it was a ROSTER artifact,
#: never a property: every prompt-artifact add/retire moved it (it moved
#: six times in a month) and it went RED on the roster move alone, with NO
#: behavioural change.  What IS pinned is the manifest's PATH SET, against
#: the versioned-artifact paths DERIVED AT RUNTIME from the tree (the
#: shared helper, :func:`_assert_baseline_path_set`): a roster add/retire
#: keeps the leg green until the manifest is re-stamped by the ONE
#: generator run.

#: The ari rows the seal table must carry, and whose REAL bytes it pins.
ARI_SEAL_ROWS: tuple[str, ...] = (
    "agents/ari/rule.md",
    "agents/ari/workflow.md",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    """Read a UTF-8 text file."""
    return path.read_text(encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_meta() -> dict:
    with open(META_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


#: The REAL category map, cached per process (the AST scan is pure but not
#: free; the map is read-only for every leg).
_REAL_CATEGORIES_CACHE: dict[str, list[str]] = {}


def _real_tool_categories() -> dict[str, list[str]]:
    """The REAL category → tool-name map (the runtime's ownership map).

    ``daemon.tools._tool_registry.list_tools_by_category()`` reads
    ``_tool_metadata``, which the RUNTIME populates at INSTANCE BUILD time
    (``scan_tools_for_full_docs`` over the built tool objects).  In a unit
    environment nothing has built an instance, so that map is EMPTY — a pin
    built on it would resolve no category at all and be VACUOUS.

    The registry's OWN source scan
    (``scan_category_module_sources_by_category``) walks every
    ``CATEGORY_MODULES`` source and attributes each ``@tool``-decorated
    function — at ANY nesting depth, i.e. the FACTORY-created tools — to
    its REAL category.  That is the same ownership map the runtime builds,
    derived without booting the daemon: a pure AST scan, no DB, no network.
    The live registry map is merged ON TOP, so a tool registered at import
    time wins over the source scan.
    """
    if _REAL_CATEGORIES_CACHE:
        return {k: list(v) for k, v in _REAL_CATEGORIES_CACHE.items()}
    from daemon.tools._tool_registry import (
        list_tools_by_category,
        scan_category_module_sources_by_category,
    )

    merged: dict[str, list[str]] = {
        category: sorted(tools)
        for category, tools in scan_category_module_sources_by_category().items()
    }
    for category, tools in list_tools_by_category().items():
        merged[category] = sorted(set(merged.get(category, [])) | set(tools))
    _REAL_CATEGORIES_CACHE.update(merged)
    return {k: list(v) for k, v in merged.items()}


#: The canonical duty block — IMPORTED, never re-typed (cached per process).
_DUTY_BLOCK_CACHE: dict[str, str] = {}


def _duty_block() -> str:
    """The canonical duty block — IMPORTED, never re-typed.

    The template lives in ``tests/unit/test_anomaly_report_duty_prompts.py``
    (``DUTY_BLOCK``).  It is loaded BY PATH here: a re-typed copy in this
    file would drift from the canonical one and the byte-identity pin would
    compare two copies of the same typo — a tautology.
    """
    if "block" in _DUTY_BLOCK_CACHE:
        return _DUTY_BLOCK_CACHE["block"]
    spec = importlib.util.spec_from_file_location(
        "_futurer_duty_pack", DUTY_PACK
    )
    assert spec is not None and spec.loader is not None, (
        f"cannot load the duty-pack template at {DUTY_PACK}"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _DUTY_BLOCK_CACHE["block"] = module.DUTY_BLOCK
    return _DUTY_BLOCK_CACHE["block"]


def _seal_map() -> dict[str, str]:
    """The ``SEALED_SHA_BASELINES`` table, read from the source by AST.

    The chart e2e module is NEVER imported: it drags the whole rendering
    stack.  The table is read as a literal dict out of its AST.
    """
    assert SEAL_FILE.is_file(), SEAL_FILE
    tree = ast.parse(SEAL_FILE.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.AnnAssign):
            continue
        target = node.target
        if not isinstance(target, ast.Name):
            continue
        if target.id != "SEALED_SHA_BASELINES":
            continue
        assert isinstance(node.value, ast.Dict)
        out: dict[str, str] = {}
        for key, value in zip(node.value.keys, node.value.values):
            assert isinstance(key, ast.Constant) and isinstance(value, ast.Constant)
            out[key.value] = value.value
        return out
    raise AssertionError("SEALED_SHA_BASELINES was not found")


def _baseline_rows() -> dict[str, str]:
    """The prompt-artifact baseline, parsed to ``{repo-relative path: digest}``."""
    rows: dict[str, str] = {}
    for line in _read(BASELINE_PATH).splitlines():
        if not line.strip():
            continue
        digest, _, rel = line.partition("  ")
        rows[rel] = digest
    return rows


#: The shared helper module, cached per process.
_BASELINE_PROP_MODULE = None


def _baseline_prop():
    """The SHARED baseline path-set property helper, loaded BY FILE PATH.

    Never imported as a package: the helper is loaded the same way the
    committed generator loads ``daemon/tools/prompt_artifacts.py`` — by file
    path, and REGISTERED in ``sys.modules`` BEFORE ``exec_module``.
    REGISTRATION-RATIONALE-POINTER: the true reason for registering THIS helper
    in sys.modules is stated ONCE, in tests/unit/_prompt_artifact_baseline_prop.py
    (the REGISTRATION-RATIONALE-CANONICAL block in that file's module docstring).
    Do not restate it here: a copy is how the false version spread.
    """
    global _BASELINE_PROP_MODULE
    if _BASELINE_PROP_MODULE is not None:
        return _BASELINE_PROP_MODULE
    spec = importlib.util.spec_from_file_location(
        "_prompt_artifact_baseline_prop", BASELINE_PROP_PATH
    )
    assert spec is not None and spec.loader is not None, (
        f"cannot load the baseline property helper at {BASELINE_PROP_PATH}"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _BASELINE_PROP_MODULE = module
    return module


#: The helper's COMMITTED mutation matrix — the synthetic baseline/tree
#: mutations the path-set comparison MUST detect.  Read at import time so
#: the matrix leg below is parametrized over the REAL cases (never a
#: hand-written copy of their ids).
try:
    _MUTATION_CASES = tuple(_baseline_prop().MUTATION_CASES)
except OSError as exc:  # pragma: no cover — merge-order guard
    raise AssertionError(
        "the shared baseline property helper is missing at "
        f"{BASELINE_PROP_PATH} — the baseline-pin-properties HELPER module "
        "must be merged BEFORE this file (merge order 3)"
    ) from exc


def _baseline_path_set_diff(baseline_rows):
    """The path-set diff between the baseline's rows and the DERIVED set.

    The DERIVED side is never a literal: it comes from the shared helper,
    which derives the versioned-artifact paths from the TREE at runtime —
    the same single source the committed generator uses.  The BASELINE side
    keeps this file's own parser.
    """
    prop = _baseline_prop()
    return prop.compare_baseline_paths(
        baseline_rows, prop.derived_versioned_paths()
    )


def _assert_baseline_path_set(baseline_rows) -> None:
    """The baseline's PATHS must EQUAL the runtime-derived path set.

    BOTH directions, and BOTH diffs named in the failure message.  A COUNT
    was never a property here (it moved on every roster add/retire).
    """
    diff = _baseline_path_set_diff(baseline_rows)
    assert not diff.missing and not diff.extra, (
        "the baseline's path set != the runtime-derived versioned-artifact "
        "path set — MISSING from the baseline (in the tree, not stamped): "
        f"{list(diff.missing) or '∅'}; EXTRA in the baseline (stamped, not "
        f"in the tree): {list(diff.extra) or '∅'}"
    )


def _delegation_row(text: str) -> str | None:
    """The ari Default Delegation Targets row whose agent is ``futurer``."""
    for line in text.splitlines():
        if line.lstrip().startswith("|") and "`futurer`" in line:
            return line
    return None


def _triage_row(text: str) -> str | None:
    """The ari Triage Decision Matrix row for the futurer consult."""
    for line in text.splitlines():
        if line.lstrip().startswith("|") and "Non-trivial open choice" in line:
            return line
    return None


# ---------------------------------------------------------------------------
# The in-memory fixture every checker is PURE over
# ---------------------------------------------------------------------------


@dataclass
class FuturerFixture:
    """Everything the contract checkers read, as an in-memory value.

    The checkers below take a fixture (not the tree), which is what makes
    the mutation matrix real: a leg plants a defect into a COPY and proves
    the checker REDs.  No repo byte is ever written.
    """

    meta: dict = field(default_factory=dict)
    charter: dict[str, str] = field(default_factory=dict)
    ari_rule: str = ""
    ari_workflow: str = ""
    baseline: dict[str, str] = field(default_factory=dict)
    seal: dict[str, str] = field(default_factory=dict)


def _real_fixture() -> FuturerFixture:
    """The fixture read from the REAL tree."""
    return FuturerFixture(
        meta=_load_meta(),
        charter={name: _read(FUTURER_DIR / name) for name in CHARTER_FILES},
        ari_rule=_read(ARI_RULE_MD),
        ari_workflow=_read(ARI_WORKFLOW_MD),
        baseline=_baseline_rows(),
        seal=_seal_map(),
    )


# ---------------------------------------------------------------------------
# The PURE checkers.  Each raises AssertionError with a human message.
# ---------------------------------------------------------------------------


def _check_meta_identity(fx: FuturerFixture) -> None:
    """The agent's identity + the innate-skill posture."""
    meta = fx.meta
    assert meta.get("id") == "futurer", (
        f"agent id must be 'futurer', got {meta.get('id')!r}"
    )
    assert meta.get("name") == "Futurer", (
        f"agent name must be 'Futurer', got {meta.get('name')!r}"
    )
    assert meta.get("innate_skills") == ["todo"], (
        "innate_skills must be ['todo'] — the chart skill IS a tool grant "
        "(the innate-skill expansion appends its category), and the "
        f"charter names no chart workflow; got {meta.get('innate_skills')!r}"
    )
    assert meta.get("skill_injection") in (None, False), (
        "skill_injection must stay unset — granting the skill TOOLS does not "
        f"enable skill injection; got {meta.get('skill_injection')!r}"
    )


def _check_allow_exact(fx: FuturerFixture) -> None:
    """PIN 1 — the EXACT allow-list, in order."""
    allow = list((fx.meta.get("tools") or {}).get("allow") or [])
    assert allow == FUTURER_TOOLS_ALLOW, (
        "the futurer's tools.allow must be EXACTLY the pinned set, IN ORDER:\n"
        f"  expected: {FUTURER_TOOLS_ALLOW!r}\n"
        f"  actual:   {allow!r}"
    )
    assert allow.count("pok") == 1 and allow.count("nest-report") == 1, (
        "the pok / nest-report grants must each appear exactly once"
    )
    assert allow[allow.index("pok") + 1] == "nest-report", (
        "'pok' must sit IMMEDIATELY BEFORE 'nest-report' (the house "
        "insert-before rule)"
    )
    assert allow.index("dynamic-skill") > allow.index("nest-report"), (
        "'dynamic-skill' must sit AFTER 'nest-report' — it is a documented "
        "post-tail entry, and the grant-ordering pins read the tail"
    )


def _check_guidelines_absent(fx: FuturerFixture) -> None:
    """The ``guidelines`` category is WITHHELD, and this pack says so.

    ``GUIDELINES_AUTHORIZED_AGENTS`` is the four-agent census
    (``ari``, ``leader``, ``devops``, ``sonic-leader``) enforced in the tool
    bodies: the category is privileged AND authority-gated, so an allow
    entry for any other agent is a grant that can only ever REFUSE.  A
    future re-add must RED here, not only in the census test.
    """
    allow = list((fx.meta.get("tools") or {}).get("allow") or [])
    assert "guidelines" not in allow, (
        "the futurer must NOT carry the guidelines category: it is "
        "privileged and census-pinned to four agents (ari, leader, devops, "
        "sonic-leader) in the tool bodies, so every call would refuse.  "
        "The guideline corpus stays readable as FILES through the "
        "filesystem reads."
    )


def _check_deny_exact(fx: FuturerFixture) -> None:
    """PIN 2 — the EXACT deny-list, in order."""
    deny = list((fx.meta.get("tools") or {}).get("deny") or [])
    assert deny == FUTURER_TOOLS_DENY, (
        "the futurer's tools.deny must be EXACTLY the pinned set, IN ORDER:\n"
        f"  expected ({len(FUTURER_TOOLS_DENY)}): {FUTURER_TOOLS_DENY!r}\n"
        f"  actual   ({len(deny)}): {deny!r}"
    )
    for name in FORBIDDEN_INSTANCE_MUTATORS:
        assert name in deny, (
            f"{name!r} must be denied by name — the runtime gates are "
            "PROJECT-scoped, not ownership-scoped, so a prompt sentence "
            "cannot fence it"
        )
    assert "pok_census" in deny, (
        "the operating-knowledge census must be denied — the tool refuses "
        "for every agent that is not the curator, so holding it is holding "
        "a refusal"
    )
    assert "pok_gate_answer" not in deny, (
        "the agent's OWN write gate must stay answerable — the gate is "
        "owner-scoped and it EXPIRES, so a denied gate-answer leaves the "
        "lane's own write unresolvable"
    )


def _check_answer_shape(fx: FuturerFixture) -> None:
    """PIN 3 — the eight-part answer shape, stated ONCE, in the soul."""
    soul = fx.charter.get("soul.md", "")
    assert ANSWER_SHAPE_HEADING in soul, (
        f"the soul must carry the canonical answer-shape section "
        f"{ANSWER_SHAPE_HEADING!r}"
    )
    section = soul.split(ANSWER_SHAPE_HEADING, 1)[1]
    found = tuple(re.findall(r"^\d+\. \*\*(.+?)\*\*", section, re.MULTILINE))
    assert found == ANSWER_SHAPE, (
        "the answer shape must be EXACTLY the eight sections, in order:\n"
        f"  expected: {ANSWER_SHAPE!r}\n"
        f"  actual:   {found!r}"
    )
    # ONE canonical home: each section title appears exactly once in the
    # whole charter, and only in the soul.
    for title in ANSWER_SHAPE:
        holders = [
            name for name, text in fx.charter.items()
            if f"**{title}**" in text
        ]
        assert holders == ["soul.md"], (
            f"the answer section {title!r} must be stated ONCE, in the soul; "
            f"it also appears in {holders!r}"
        )
    # The workflow POINTS at the shape — it never keeps a second copy of
    # the wording (Guideline 9).
    workflow = fx.charter.get("workflow.md", "")
    assert "The Answer I Deliver" in workflow, (
        "the workflow must POINT at the canonical answer shape"
    )
    for question in (
        "What does this option gain on the near horizon?",
        "How sure am I, and what evidence would flip the answer?",
    ):
        assert question not in workflow, (
            "the workflow must not keep a second copy of the answer shape — "
            f"the parallel question list is gone ({question!r})"
        )


def _check_duty_block_last(fx: FuturerFixture) -> None:
    """PIN 4 — the duty block is the LAST section, byte-identical."""
    rule = fx.charter.get("rule.md", "")
    block = _duty_block()
    assert rule.endswith(block), (
        "agents/futurer/rule.md must END with the canonical duty block "
        "(imported from the duty pack, never re-typed)"
    )
    headings = re.findall(r"^## .+$", rule, re.MULTILINE)
    assert headings, "agents/futurer/rule.md must carry top-level sections"
    assert headings[-1] == "## Reporting Anomalies", (
        "the duty block must be the LAST top-level section of "
        f"agents/futurer/rule.md; got {headings[-1]!r}"
    )


def _check_resolved_surface(fx: FuturerFixture) -> None:
    """The EFFECTIVE grant, resolved the way the runtime resolves it."""
    from daemon.tools.instance import (
        expand_allow_for_innate_skills,
        resolve_tool_filter,
    )

    categories = _real_tool_categories()
    tools = fx.meta.get("tools") or {}
    effective = expand_allow_for_innate_skills(
        tools.get("allow"), fx.meta.get("innate_skills")
    )
    resolved = resolve_tool_filter(
        allow=effective,
        deny=tools.get("deny"),
        tool_categories=categories,
    )
    assert resolved is not None, (
        "the futurer's allow-list must resolve to a tool set (an empty "
        "allow-list would inherit the whole default universe)"
    )
    for name in sorted(FORBIDDEN_INSTANCE_MUTATORS):
        assert name not in resolved, (
            f"{name!r} survived the resolution — the instance-lifecycle "
            "mutators must be denied by name"
        )
    assert "pok_census" not in resolved, (
        "the operating-knowledge census survived the resolution — it must "
        "be denied by name"
    )
    missing = sorted(REQUIRED_SKILL_READS - set(resolved))
    assert not missing, (
        "the skill READ surface must survive the resolution "
        f"(search / view / list); missing {missing!r}"
    )
    assert "pok_gate_answer" in resolved, (
        "the agent's own write gate must survive the resolution — the gate "
        "is owner-scoped and it expires"
    )
    skill_category = set(categories.get("dynamic-skill", []))
    assert skill_category == set(DYNAMIC_SKILL_CATEGORY), (
        "the dynamic-skill category must carry EXACTLY the six house skill "
        f"tools; got {sorted(skill_category)!r}"
    )
    granted_skill = skill_category & set(resolved)
    assert granted_skill == set(REQUIRED_SKILL_READS), (
        "the granted skill surface must be EXACTLY the three reads — the "
        f"three writers are denied by name; got {sorted(granted_skill)!r}"
    )
    # The COUNT pin — a membership pin alone let a silent widening through.
    assert len(resolved) == EXPECTED_RESOLVED_TOOLS, (
        "the resolved surface must be EXACTLY "
        f"{EXPECTED_RESOLVED_TOOLS} tools; got {len(resolved)}"
    )
    missing_mutators = sorted(MUTATORS - set(resolved))
    assert not missing_mutators, (
        "every disclosed mutator must be IN the resolved surface — the "
        f"disclosure names them; missing {missing_mutators!r}"
    )
    assert len(resolved) - len(MUTATORS) == EXPECTED_RESOLVED_READERS, (
        "the resolved surface must split "
        f"{EXPECTED_RESOLVED_READERS} readers / {len(MUTATORS)} mutators; "
        f"got {len(resolved) - len(MUTATORS)} readers"
    )
    # The CLASS pin — EXACT equality, not a subset.  A count alone cannot
    # see a silent widening; this can.
    resolved_readers = set(resolved) - MUTATORS
    assert resolved_readers == set(EXPECTED_READERS), (
        "the resolved READ class must be EXACTLY the pinned set — a new "
        "reader in a granted category is a capability change the lane must "
        f"review:\n  missing: {sorted(set(EXPECTED_READERS) - resolved_readers)!r}\n"
        f"  unexpected: {sorted(resolved_readers - set(EXPECTED_READERS))!r}"
    )


def _check_cardinal_three_is_true(fx: FuturerFixture) -> None:
    """Cardinal 3 must be TRUE of the grant — not merely reassuring.

    ``send_message`` gates on the TARGET's membership in the CALLER's
    ``team_members`` and enforces NO parent-ownership check — so the old
    "reach only what I spawned myself" sentence was FALSE of the grant.
    The charter must carry the grant-based fence instead (the four
    lifecycle mutators are denied by name), and the deny-list pin carries
    the same four names mechanically.
    """
    rule = fx.charter.get("rule.md", "")
    assert FALSE_CARDINAL_CLAIM not in rule, (
        "the charter must not claim the instance tools 'reach only what I "
        "spawned myself' — send_message reaches the TEAM's instances, not "
        "only my own children"
    )
    assert TRUE_CARDINAL_FENCE in rule, (
        "Cardinal 3 must state that the lifecycle mutators are denied "
        "outright — the fence is the GRANT, not the sentence"
    )
    assert TRUE_SEND_CLAUSE in rule, (
        "Cardinal 3 must describe the send reach honestly: send_message is "
        "team-gated on the TARGET's agent id with NO parent-ownership check, "
        "so it reaches the instances my grant can address"
    )
    assert "kb-writer" not in rule.split("Spawn creates what it spawns")[1].split(
        "The lifecycle mutators"
    )[0], (
        "the send clause must not name kb-writer as a team member — kb-writer "
        "is the knowledge category's implicit backing agent, not a member of "
        "my team"
    )
    for verb in ("terminate", "pause", "resume", "retune"):
        assert verb in rule, (
            f"Cardinal 3 must name the denied lifecycle verb {verb!r} — the "
            "grant is the fence and the charter must say what it denies"
        )


def _check_plumbing_closure(fx: FuturerFixture) -> None:
    """The charter prose carries no file / path / grant key."""
    for name in CHARTER_FILES:
        text = fx.charter.get(name, "")
        for token in FORBIDDEN_TOKENS:
            assert token not in text, (
                f"agents/futurer/{name} carries the forbidden token "
                f"{token!r} — the charter names tools and sections, never "
                "files, paths, categories or grant keys"
            )


def _check_front_door_routing(fx: FuturerFixture) -> None:
    """The two ari routing surfaces + the pointer discipline."""
    rule_row = _delegation_row(fx.ari_rule)
    assert rule_row is not None, (
        "agents/ari/rule.md must carry a Default Delegation Targets row "
        "whose agent is `futurer`"
    )
    assert any(
        line.startswith("###") and line.rstrip().endswith(CONSULT_POLICY_HEADING)
        for line in fx.ari_rule.splitlines()
    ), (
        "agents/ari/rule.md must carry the consult policy SECTION — the "
        "delegation row is a POINTER to it, and a bare inline mention of the "
        "heading does not prove the section exists"
    )
    triage_row = _triage_row(fx.ari_workflow)
    assert triage_row is not None, (
        "agents/ari/workflow.md must carry a Triage Decision Matrix row for "
        "the futurer consult"
    )
    assert "Consult Futurer" in triage_row, (
        "the triage row must POINT at the consult policy section"
    )
    # The "skip when quick/simple" clause lives ONLY in the policy home.
    assert "Quick, simple, or obvious calls proceed WITHOUT the futurer" in fx.ari_rule, (
        "the policy home (the rule section) must keep the skip clause"
    )
    for name, text in (("ari/workflow.md", fx.ari_workflow),):
        assert "Quick, simple, or obvious calls" not in text, (
            f"agents/{name} must not restate the skip clause — it lives "
            "ONLY in the rule section (the policy home)"
        )


def _check_baseline_coverage(fx: FuturerFixture) -> None:
    """The four charter artifacts are in the manifest; the manifest's PATH SET
    equals the runtime-derived versioned-artifact path set.

    A row COUNT was a roster artifact, never a property: it moved on every
    add/retire and went RED on the roster move alone.
    """
    _assert_baseline_path_set(fx.baseline)
    for rel in FUTURER_VERSIONED_ARTIFACTS:
        assert rel in fx.baseline, (
            f"{rel} is missing from the prompt-artifact baseline"
        )


def _check_seal_rows(fx: FuturerFixture) -> None:
    """The ari seal rows match the REAL bytes of the two ari files."""
    for rel in ARI_SEAL_ROWS:
        assert rel in fx.seal, f"{rel} is missing from the sealed map"
        actual = _sha256(REPO_ROOT / rel)
        assert fx.seal[rel] == actual, (
            f"the sealed row for {rel} is stale: baseline={fx.seal[rel][:12]}… "
            f"current={actual[:12]}…"
        )


# ---------------------------------------------------------------------------
# The tests
# ---------------------------------------------------------------------------


class TestTheMetaIdentity:
    def test_the_identity_and_innate_posture(self) -> None:
        _check_meta_identity(_real_fixture())


class TestTheExactAllowSet:
    """PIN 1 — the exact allow-list (the global walks count the agent, but
    nothing pinned its grant set — that is how a widening survived a green
    run)."""

    def test_the_allow_list_is_exact_and_ordered(self) -> None:
        _check_allow_exact(_real_fixture())

    def test_the_guidelines_category_is_absent(self) -> None:
        """The privileged, census-pinned category is withheld.

        ``GUIDELINES_AUTHORIZED_AGENTS`` = {ari, leader, devops,
        sonic-leader} (the tool bodies enforce it), so any other agent's
        allow entry is a grant that can only refuse.  Pinned HERE so a
        re-add REDs this pack, not just the census test.
        """
        _check_guidelines_absent(_real_fixture())


class TestTheExactDenySet:
    """PIN 2 — the exact deny-list (the deny list IS the fence)."""

    def test_the_deny_list_is_exact_and_ordered(self) -> None:
        _check_deny_exact(_real_fixture())


class TestTheAnswerShape:
    """PIN 3 — the eight-part answer shape, stated once."""

    def test_the_shape_is_exact_and_lives_in_one_place(self) -> None:
        _check_answer_shape(_real_fixture())


class TestTheDutyBlock:
    """PIN 4 — the duty block is the LAST section, byte-identical."""

    def test_the_duty_block_is_the_last_section(self) -> None:
        _check_duty_block_last(_real_fixture())


class TestTheResolvedSurface:
    def test_the_effective_grant_is_bounded(self) -> None:
        _check_resolved_surface(_real_fixture())


class TestTheCardinalThreeTruth:
    """The Cardinal must be TRUE of the grant, and pinned as such."""

    def test_cardinal_three_states_the_grant_based_fence(self) -> None:
        _check_cardinal_three_is_true(_real_fixture())


class TestThePlumbingClosure:
    def test_the_charter_carries_no_plumbing_token(self) -> None:
        _check_plumbing_closure(_real_fixture())


class TestTheFrontDoorRouting:
    def test_the_ari_surfaces_carry_the_futurer(self) -> None:
        _check_front_door_routing(_real_fixture())


class TestTheBaselineCoverage:
    def test_the_manifest_covers_the_charter(self) -> None:
        _check_baseline_coverage(_real_fixture())


class TestTheBaselinePathSetMutationMatrix:
    """The COMMITTED mutation matrix of the baseline path-set property.

    Four SYNTHETIC cases (a dropped baseline row, a removed artifact, a
    malformed baseline line, a reordered baseline) run through the shared
    comparison helper; each MUST be DETECTED — its expected diff field
    non-empty.  A case that stays undetected is a VACUOUS leg = a FAIL,
    never a skip.  No repo byte is touched.
    """

    @pytest.mark.parametrize(
        "case",
        _MUTATION_CASES,
        ids=[case.case_id for case in _MUTATION_CASES],
    )
    def test_the_comparison_detects_each_mutation(self, case) -> None:
        diff = case.run()
        detected = getattr(diff, case.expected_field)
        assert detected, (
            f"VACUOUS LEG: the baseline path-set comparison did not detect "
            f"the {case.case_id!r} mutation — expected a NON-EMPTY "
            f"{case.expected_field!r} diff, got missing={list(diff.missing)} "
            f"extra={list(diff.extra)} malformed={list(diff.malformed)} "
            f"misordered={list(diff.misordered)}"
        )


class TestTheSealRows:
    def test_the_ari_seal_rows_match_the_real_bytes(self) -> None:
        _check_seal_rows(_real_fixture())


# ---------------------------------------------------------------------------
# The counter-mutation matrix — every leg plants ONE defect into an
# in-memory COPY and proves its checker REDs.  A leg that stays GREEN under
# its own counter-mutation is a FAIL.
# ---------------------------------------------------------------------------


class TestTheCounterMutationMatrix:
    def test_m1_dropping_the_skill_category_reds_the_allow_pin(self) -> None:
        fx = _real_fixture()
        fx.meta["tools"]["allow"] = [
            c for c in fx.meta["tools"]["allow"] if c != "dynamic-skill"
        ]
        try:
            _check_allow_exact(fx)
        except AssertionError:
            return
        raise AssertionError("M1 VACUOUS — the allow pin stayed GREEN")

    def test_m2_swapping_the_grant_order_reds_the_allow_pin(self) -> None:
        fx = _real_fixture()
        allow = fx.meta["tools"]["allow"]
        i, j = allow.index("pok"), allow.index("nest-report")
        allow[i], allow[j] = allow[j], allow[i]
        try:
            _check_allow_exact(fx)
        except AssertionError:
            return
        raise AssertionError("M2 VACUOUS — the allow-order pin stayed GREEN")

    def test_m3_dropping_a_deny_name_reds_the_deny_pin(self) -> None:
        fx = _real_fixture()
        fx.meta["tools"]["deny"] = [
            d for d in fx.meta["tools"]["deny"] if d != "pause_instance"
        ]
        try:
            _check_deny_exact(fx)
        except AssertionError:
            return
        raise AssertionError("M3 VACUOUS — the deny pin stayed GREEN")

    def test_m4_reordering_the_answer_shape_reds_the_shape_pin(self) -> None:
        fx = _real_fixture()
        soul = fx.charter["soul.md"]
        head, _, tail = soul.partition("1. **Near future**")
        assert head and tail
        fx.charter["soul.md"] = head + "1. **Far future**" + tail.replace(
            "2. **Far future**", "2. **Near future**", 1
        )
        try:
            _check_answer_shape(fx)
        except AssertionError:
            return
        raise AssertionError("M4 VACUOUS — the answer-shape pin stayed GREEN")

    def test_m5_stripping_the_duty_block_reds_the_duty_pin(self) -> None:
        fx = _real_fixture()
        fx.charter["rule.md"] = fx.charter["rule.md"][: -len(_duty_block())]
        try:
            _check_duty_block_last(fx)
        except AssertionError:
            return
        raise AssertionError("M5 VACUOUS — the duty pin stayed GREEN")

    def test_m6_planting_a_pause_grant_reds_the_resolved_pin(self) -> None:
        fx = _real_fixture()
        fx.meta["tools"]["deny"] = [
            d for d in fx.meta["tools"]["deny"] if d != "pause_instance"
        ]
        try:
            _check_resolved_surface(fx)
        except AssertionError:
            return
        raise AssertionError("M6 VACUOUS — the resolved-surface pin stayed GREEN")

    def test_m7_dropping_the_ari_delegation_row_reds_the_routing_pin(self) -> None:
        fx = _real_fixture()
        fx.ari_rule = "\n".join(
            line for line in fx.ari_rule.splitlines()
            if not (line.lstrip().startswith("|") and "`futurer`" in line)
        )
        try:
            _check_front_door_routing(fx)
        except AssertionError:
            return
        raise AssertionError("M7 VACUOUS — the front-door pin stayed GREEN")

    def test_m8_planting_a_plumbing_token_reds_the_closure_pin(self) -> None:
        fx = _real_fixture()
        fx.charter["workflow.md"] = fx.charter["workflow.md"] + "\nsee meta.json\n"
        try:
            _check_plumbing_closure(fx)
        except AssertionError:
            return
        raise AssertionError("M8 VACUOUS — the plumbing closure stayed GREEN")

    def test_m9_corrupting_a_seal_row_reds_the_seal_pin(self) -> None:
        fx = _real_fixture()
        fx.seal = dict(fx.seal)
        fx.seal["agents/ari/workflow.md"] = "0" * 64
        try:
            _check_seal_rows(fx)
        except AssertionError:
            return
        raise AssertionError("M9 VACUOUS — the seal pin stayed GREEN")

    def test_m10_dropping_a_mutator_from_the_disclosure_reds_the_split(
        self, monkeypatch
    ) -> None:
        """The count/split pin must RED when a mutator leaves the disclosure.

        The disclosure is the set of mutators the grant deliberately keeps.
        Dropping one from it (here ``inner_soul`` — the persona reflection
        that writes MY OWN memory rows) must break the 37/18 split, so the
        entry can never quietly under-count its own writers.
        """
        monkeypatch.setattr(
            sys.modules[__name__], "MUTATORS", MUTATORS - {"inner_soul"}
        )
        fx = _real_fixture()
        try:
            _check_resolved_surface(fx)
        except AssertionError:
            return
        raise AssertionError("M10 VACUOUS — the resolved-surface split stayed GREEN")

    def test_m11_dropping_a_reader_from_the_class_pin_reds_the_equality(
        self, monkeypatch
    ) -> None:
        """The READ-CLASS equality must RED when a reader leaves the set.

        The expected-reader set is hand-maintained and deliberately brittle:
        it is the exact read surface of the grant.  Dropping one name from it
        must break the equality, so a new reader in a granted category (or a
        silently changed one) can never pass on a COUNT alone.
        """
        monkeypatch.setattr(
            sys.modules[__name__], "EXPECTED_READERS",
            EXPECTED_READERS - {"tool_help"},
        )
        fx = _real_fixture()
        try:
            _check_resolved_surface(fx)
        except AssertionError:
            return
        raise AssertionError("M11 VACUOUS — the reader-class equality stayed GREEN")

    def test_m12_the_false_cardinal_claim_reds_the_truth_pin(self) -> None:
        """The FALSE Cardinal-3 sentence must RED the truth pin.

        "The instance tools that act reach only what I spawned myself" was
        never true of the grant: ``send_message`` reaches the TEAM's
        instances.  Plant it and the truth pin must catch it.
        """
        fx = _real_fixture()
        fx.charter = dict(fx.charter)
        fx.charter["rule.md"] = (
            fx.charter["rule.md"] + "\nThe instance tools reach only what I "
            "spawned myself.\n"
        )
        try:
            _check_cardinal_three_is_true(fx)
        except AssertionError:
            return
        raise AssertionError("M12 VACUOUS — the Cardinal-3 truth pin stayed GREEN")

    def test_m13_readding_the_guidelines_category_reds_the_absence_pin(
        self,
    ) -> None:
        """Plant the withdrawn grant back → the absence pin must RED."""
        fx = _real_fixture()
        fx.meta["tools"]["allow"] = [
            *fx.meta["tools"]["allow"], "guidelines"
        ]
        try:
            _check_guidelines_absent(fx)
        except AssertionError:
            return
        raise AssertionError("M13 VACUOUS — the guidelines-absence pin stayed GREEN")

    def test_the_fixture_is_a_copy_of_the_real_tree(self) -> None:
        """Non-vacuity control: the mutation legs must not have written to
        the real tree."""
        fx = _real_fixture()
        mutated = copy.deepcopy(fx)
        mutated.meta["tools"]["deny"] = []
        assert _real_fixture().meta["tools"]["deny"], (
            "a mutation leg wrote through to the real tree"
        )
