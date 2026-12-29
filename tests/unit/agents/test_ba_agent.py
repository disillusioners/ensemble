"""BA (Business Analyst) agent contract pack — commission ``wi-25d0d3c5``.

The ``ba`` agent is the ensemble's requirements lane: it elicits, analyses and
SPECIFIES (never implements, never fabricates a requirement), writes one
requirement document under a feature's planning directory, and reports the
document path, a one-line summary and the open questions.

This file is the BA's CONTRACT PACK.  It pins, in the established house style
(``tests/unit/test_gaia_agent.py`` + ``tests/unit/agents/test_aegis_security_family.py``):

  1. **meta.json shape** — id / name / version / llm_model / innate_skills,
     the EXACT tool allow-list (order pinned), the deny-list (the edit
     lane ONLY — the full db set is granted), the empty
     ``team_members`` (leaf), and the description's two negative clauses.
  2. **The ABSENCE pins** — the deliberate WITHHELD grants.  Each withheld
     category carries a comment naming WHY it is withheld; a grant that is not
     deliberate is a defect.
  3. **Registration / loadability** — ``AgentRegistry(...).discover()`` finds
     ``ba``; ``get_resolved("ba")`` resolves; the ``ToolFilter`` round-trips;
     the prompt composition loads (soul → rule → tools_note → workflow) with
     no errors.
  4. **The duty block** — ``agents/ba/rule.md`` ends with the byte-identical
     ``## Reporting Anomalies`` block.  The template constant is IMPORTED
     from ``tests/unit/test_anomaly_report_duty_prompts.py`` (never re-typed
     here: a re-typed copy drifts silently and the byte-identity pin becomes
     a tautology).
  5. **BOTH teams** — ``_check_team_membership("leader", "ba")`` is ``None``
     AND ``_check_team_membership("sonic-leader", "ba")`` is ``None``; both
     rosters END with ``"ba"`` (append-only — the historical rows never
     reorder); the leader's BA charter block and the sonic-leader's BA rule
     both exist.
  6. **Front-door routing** — ``agents/ari/rule.md`` carries a Default
     Delegation Targets row whose agent is ``ba``; ``agents/ari/workflow.md``
     carries a Triage Decision Matrix row for business analysis; AND the
     terminology contract still holds (``rule.md`` EXACTLY ONE ``plane``
     occurrence — the backing note — ``workflow.md`` ZERO).
  7. **Baseline coverage** — the four BA artifacts are in
     ``agents/.prompt-artifacts.sha256`` and the manifest's PATH SET equals
     the versioned-artifact path set DERIVED AT RUNTIME from the tree.
  8. **The ari seal rows** — the ``agents/ari/rule.md`` and
     ``agents/ari/workflow.md`` rows of ``tests/test_chart_image_delivery_e2e.py``
     (``SEALED_SHA_BASELINES``) match the REAL bytes of those two files.  The
     seal file is READ-ONLY here (module 3 owns those rows); the table is
     parsed by AST — never imported, because the chart e2e module drags the
     whole rendering stack.
  9. **The RUNTIME grant path** — the EFFECTIVE allow-list is the meta's
     ``tools.allow`` AFTER ``expand_allow_for_innate_skills`` (the loader
     ``daemon/loader.py`` and the instance build ``daemon/tools/instance.py``
     both expand it) and the RESOLUTION runs against the REAL category map.
     The chart category must not survive that resolution — and the
     expansion must be proven LIVE inside the same leg (re-adding the
     'chart' innate skill DOES yield the chart tool), so the green is
     informative and not vacuous.  This leg exists because the ABSENCE pins
     read the allow-LIST only: an innate skill is a grant that never
     appears in that list.

MUTATION MATRIX (POK ``mutation-01-guards-need-counter-mutation``)
------------------------------------------------------------------
Every check above is a PURE checker over an in-memory
:class:`BaFixture`.  Each leg below plants ONE defect into a COPY of the
real fixture and proves its checker REDs.  A leg that stays GREEN under its
own counter-mutation is a FAIL — never a skip.  NO repo bytes are touched:
the mutations live in memory only, so the legs run on every invocation
instead of being a one-off lane ritual.

  ==================  ========================================  ===========
  leg                 defect planted                            target
  ==================  ========================================  ===========
  M1                  drop ``ba`` from the LEADER roster         roster
  M2                  drop the ari delegation row (rule.md)      front-door
  M3                  plant ``ens-db`` in the allow-list        absence
  M4                  corrupt one BA baseline row                baseline
  M5                  swap ``pok`` / ``nest-report`` order        allow-order
  M6                  strip the duty block from ba/rule.md       duty
  M7                  a SECOND ``Plane`` in ari/rule.md          terminology
  M8                  corrupt the ari/workflow.md seal row       seal
  M9                  drop ``ba`` from the SONIC-LEADER roster   roster
  M10                 drop the ari triage row (workflow.md)      front-door
  M11                 add a write-capable ``instance`` grant     absence
  M12                 a spawn-capable allow is a live control    negative-control
  M13                 re-add the innate ``chart`` skill          runtime-path
  M14                 plant a db write DENY (narrowing)     db-narrowing
  M15                 drop the ``db`` category                  db-grant
  ==================  ========================================  ===========

The baseline path-set property carries its OWN committed matrix (four
SYNTHETIC cases — a dropped baseline row, a removed artifact, a malformed
baseline line, a reordered baseline), run through the shared comparison
helper: each case MUST be DETECTED (its expected diff field non-empty).
Committed, not described — a matrix leg that cannot go RED is a vacuous leg.

PREDICTIONS are recorded in each leg's docstring (BEFORE the leg runs); the
observed results are carried in the module report.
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
BA_DIR = AGENTS_DIR / "ba"
META_PATH = BA_DIR / "meta.json"
BASELINE_PATH = AGENTS_DIR / ".prompt-artifacts.sha256"

ARI_RULE_MD = AGENTS_DIR / "ari" / "rule.md"
ARI_WORKFLOW_MD = AGENTS_DIR / "ari" / "workflow.md"
LEADER_META_PATH = AGENTS_DIR / "leader" / "meta.json"
LEADER_WORKFLOW_MD = AGENTS_DIR / "leader" / "workflow.md"
SONIC_LEADER_META_PATH = AGENTS_DIR / "sonic-leader" / "meta.json"
SONIC_LEADER_RULE_MD = AGENTS_DIR / "sonic-leader" / "rule.md"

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

#: The EXACT tool allow-list BA carries, IN ORDER.  The order is pinned
#: because the last two entries are a pair: ``pok`` (read-only operating
#: rules) immediately before ``nest-report`` (the anomaly lane).  A
#: reordering is a change to the grant, not cosmetics.
BA_TOOLS_ALLOW: list[str] = [
    "filesystem",
    "explore",
    "todo",
    "context",
    "db",
    "self",
    "help",
    "time",
    "pok",
    "nest-report",
]

#: The deny-list.  ``edit_file`` is withheld explicitly: BA CREATES its one
#: document and never MODIFIES one (rule.md Cardinal 3 + Guideline 7).
#: NOTHING else is denied — the house's FULL db set (read AND write) is
#: granted, so no db tool may be named here: a narrowing deny entry would
#: silently put the grant back to a scoped role (the no-narrowing leg
#: proves exactly that).
BA_TOOLS_DENY: list[str] = ["edit_file"]

#: The FULL house ``db`` set BA holds — read AND write (the Emperor's
#: 2026-12-22 ruling): list the connections, test one, run a SELECT,
#: register a connection, remove a connection.  The resolved db surface
#: must be EXACTLY these five — no more, no fewer.
BA_DB_TOOLS: frozenset[str] = frozenset({
    "db_conn_list",
    "db_conn_test",
    "db_postgres_dml_select",
    "db_conn_add",
    "db_conn_delete",
})

#: The DELIBERATE absences — the categories BA does NOT hold, each with the
#: reason it is withheld.  A grant that is not deliberate is a defect, so
#: the WHY is pinned next to the WHAT.
WITHHELD_CATEGORIES: dict[str, str] = {
    "ens-db": (
        "it carries the house's own connection registry and is "
        "maintenancer-only — the full 'db' set (read AND write) is what BA "
        "holds instead"
    ),
    "question": (
        "unreachable for a job-dispatched root — a commission has no chat "
        "surface to ask through, so unknowns ride the report as open "
        "questions instead"
    ),
    "chart": (
        "the chart category carries the charter spawn right — "
        "generate_chart() delegates to the 'charter' agent via "
        "invoke_agent_and_wait() with NO team gate inside the tool — and "
        "the innate 'chart' skill IS that grant: "
        "INNATE_SKILL_TOOL_CATEGORIES maps 'chart' to the 'chart' "
        "category, and the loader / instance-build expansion appends that "
        "category to the allow list.  So neither the category nor the "
        "innate skill is held: BA's diagrams are drawn inline in diagram "
        "syntax by the agent itself"
    ),
    "knowledge": (
        "no knowledge WRITE grant — BA reads the stored knowledge ONCE at "
        "intake through the flat 'explore' tool and never writes to it"
    ),
    "bash": (
        "BA does not run anything — its work is reading and specifying; a "
        "command would be reaching for an implementation it has no mandate "
        "to touch"
    ),
    "proc": (
        "BA does not run anything — no process lane, no timing of a run, no "
        "waiting on a child"
    ),
    "instance": (
        "BA is a LEAF — it spawns nobody and fans nothing in; the caller is "
        "its only channel (rule.md Cardinal 7)"
    ),
    "mcp": (
        "BA analyses and specifies — an MCP server lane is an execution "
        "surface it has no use for"
    ),
}

#: The two teams BA joins.
BA_TEAMS: tuple[str, ...] = ("leader", "sonic-leader")

#: The four versioned BA prompt artifacts the baseline must carry.
BA_VERSIONED_ARTIFACTS: tuple[str, ...] = (
    "agents/ba/rule.md",
    "agents/ba/soul.md",
    "agents/ba/tools_note.md",
    "agents/ba/workflow.md",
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

#: The sanctioned backing-note token (the ONE ``plane`` occurrence in
#: ``agents/ari/rule.md``).
_BACKING_NOTE_TOKEN = "backed by Plane"

_PLANE_RE = re.compile(r"plane", re.IGNORECASE)

#: The REAL tool-category map is NOT a hand-written constant: it is read
#: from the registry's own sources by :func:`_real_tool_categories` below.
#: The synthetic map this file used to carry (``"chart": ["chart_render"]``,
#: ``"db": ["db_query"]``, ``"ens-db": ["ens_db_query"]`` — none of which is
#: a real tool name) let the resolution legs run against an INVENTED
#: universe, so the pin could never see the real grant path.  The real
#: chart tool is ``generate_chart``; the real db set is the FULL house
#: five (``db_conn_list`` / ``db_conn_test`` / ``db_postgres_dml_select``
#: / ``db_conn_add`` / ``db_conn_delete``); the real ens-db reader
#: is ``ens_db_postgres_select``; the real question tool is
#: ``ask_questions``.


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


def _load_meta_at(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


#: The REAL category map, cached per process (the AST scan is pure but not
#: free; the map is read-only for every leg).
_REAL_CATEGORIES_CACHE: dict[str, list[str]] = {}


def _real_tool_categories() -> dict[str, list[str]]:
    """The REAL category → tool-name map (the runtime's ownership map).

    ``daemon.tools._tool_registry.list_tools_by_category()`` reads
    ``_tool_metadata``, which the RUNTIME populates at INSTANCE BUILD time
    (``scan_tools_for_full_docs`` over the built tool objects, ``daemon/
    tools/instance.py``).  In a unit environment nothing has built an
    instance, so that map is EMPTY — a pin built on it resolves no category
    at all and is VACUOUS (this file's synthetic map was exactly that
    failure: it invented tool names and hid the real grant path).

    The registry's OWN source scan (``scan_category_module_sources_by_category``)
    walks every ``CATEGORY_MODULES`` source and attributes each
    ``@tool``-decorated function — at ANY nesting depth, i.e. the
    FACTORY-created tools (``generate_chart`` lives inside
    ``create_chart_tools``) — to its REAL category.  That is the same
    ownership map the runtime builds, derived without booting the daemon:
    a pure AST scan, no DB, no network.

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
        "_ba_duty_pack", DUTY_PACK
    )
    assert spec is not None and spec.loader is not None, (
        f"cannot load the duty-pack template at {DUTY_PACK}"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _DUTY_BLOCK_CACHE["block"] = module.DUTY_BLOCK
    return _DUTY_BLOCK_CACHE["block"]


def _duty_block_sha256() -> str:
    return hashlib.sha256(_duty_block().encode("utf-8")).hexdigest()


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
    """The ari Default Delegation Targets row whose agent is ``ba``."""
    for line in text.splitlines():
        if line.lstrip().startswith("|") and "`ba`" in line:
            return line
    return None


def _triage_row(text: str) -> str | None:
    """The ari Triage Decision Matrix row for business analysis."""
    for line in text.splitlines():
        if line.lstrip().startswith("|") and "Business analysis" in line:
            return line
    return None


# ---------------------------------------------------------------------------
# The in-memory fixture every checker is PURE over
# ---------------------------------------------------------------------------


@dataclass
class BaFixture:
    """Everything the contract checkers read, as an in-memory value.

    The checkers below take a fixture (not the tree), which is what makes
    the mutation matrix real: a leg plants a defect into a COPY and proves
    the checker REDs.  No repo byte is ever written.
    """

    meta: dict = field(default_factory=dict)
    leader_team: list[str] = field(default_factory=list)
    sonic_leader_team: list[str] = field(default_factory=list)
    ari_rule: str = ""
    ari_workflow: str = ""
    leader_workflow: str = ""
    sonic_leader_rule: str = ""
    ba_rule: str = ""
    baseline: dict[str, str] = field(default_factory=dict)
    seal: dict[str, str] = field(default_factory=dict)


def _real_fixture() -> BaFixture:
    """The fixture read from the REAL tree."""
    return BaFixture(
        meta=_load_meta(),
        leader_team=list(_load_meta_at(LEADER_META_PATH).get("team_members", [])),
        sonic_leader_team=list(
            _load_meta_at(SONIC_LEADER_META_PATH).get("team_members", [])
        ),
        ari_rule=_read(ARI_RULE_MD),
        ari_workflow=_read(ARI_WORKFLOW_MD),
        leader_workflow=_read(LEADER_WORKFLOW_MD),
        sonic_leader_rule=_read(SONIC_LEADER_RULE_MD),
        ba_rule=_read(BA_DIR / "rule.md"),
        baseline=_baseline_rows(),
        seal=_seal_map(),
    )


# ---------------------------------------------------------------------------
# The PURE checkers.  Each raises AssertionError with a human message.
# ---------------------------------------------------------------------------


def _check_meta_shape(fx: BaFixture) -> None:
    """meta.json identity + the exact grant + the leaf posture."""
    meta = fx.meta
    assert meta.get("id") == "ba", f"agent id must be 'ba', got {meta.get('id')!r}"
    assert meta.get("name") == "Business Analyst (BA)", (
        f"agent name must be 'Business Analyst (BA)', got {meta.get('name')!r}"
    )
    assert meta.get("version") == "1.2.0", (
        f"version must be '1.2.0', got {meta.get('version')!r}"
    )
    assert meta.get("llm_model") == "agentic", (
        f"llm_model must be 'agentic', got {meta.get('llm_model')!r}"
    )
    assert meta.get("innate_skills") == ["todo"], (
        "innate_skills must be ['todo'] — the innate 'chart' skill IS a tool "
        "grant (INNATE_SKILL_TOOL_CATEGORIES maps it to the 'chart' "
        "category, which the loader / instance-build expansion appends to "
        f"the allow list), so BA must not carry it; got {meta.get('innate_skills')!r}"
    )
    tools = meta.get("tools")
    assert isinstance(tools, dict), (
        f"tools must be an object, got {type(tools).__name__}"
    )
    assert tools.get("allow") == BA_TOOLS_ALLOW, (
        "tools.allow must be EXACTLY "
        f"{BA_TOOLS_ALLOW}, got {tools.get('allow')!r}"
    )
    assert tools.get("deny") == BA_TOOLS_DENY, (
        f"tools.deny must be {BA_TOOLS_DENY}, got {tools.get('deny')!r}"
    )
    assert meta.get("team_members") == [], (
        "BA is a LEAF — team_members must be [], got "
        f"{meta.get('team_members')!r}"
    )
    description = meta.get("description") or ""
    assert description.strip(), "description must be non-empty"
    assert "never implements" in description, (
        "the description must state that BA never implements — got: "
        f"{description[:120]!r}"
    )
    assert "never fabricates a requirement" in description, (
        "the description must state that BA never fabricates a requirement — "
        f"got: {description[:120]!r}"
    )


def _check_allow_order(fx: BaFixture) -> None:
    """``pok`` sits IMMEDIATELY before ``nest-report``."""
    allow = fx.meta.get("tools", {}).get("allow", [])
    if "pok" not in allow or "nest-report" not in allow:
        raise AssertionError(
            f"the allow-list must carry both 'pok' and 'nest-report', got {allow!r}"
        )
    idx_pok = allow.index("pok")
    idx_nest = allow.index("nest-report")
    assert idx_nest == idx_pok + 1, (
        "'pok' must sit IMMEDIATELY before 'nest-report' in the allow-list "
        f"(pok@{idx_pok}, nest-report@{idx_nest}): {allow!r}"
    )


def _check_absence(fx: BaFixture) -> None:
    """The DELIBERATE grants BA does NOT hold."""
    allow = set(fx.meta.get("tools", {}).get("allow", []))
    for category, why in WITHHELD_CATEGORIES.items():
        assert category not in allow, (
            f"'{category}' must NOT be granted to BA — {why}"
        )
    deny = set(fx.meta.get("tools", {}).get("deny", []))
    # The explicit deny is part of the contract: the edit lane is withheld
    # BY NAME, not merely by omission.
    assert "edit_file" in deny, (
        f"tools.deny must withhold 'edit_file' explicitly, got {sorted(deny)!r}"
    )


def _check_db_grant(fx: BaFixture) -> None:
    """The ``db`` grant resolves to EXACTLY the full house db set.

    The FULL set (read AND write, per the Emperor's 2026-12-22 ruling):
    list the connections, test one, run a SELECT, register a connection,
    remove a connection.  The deny-list carries the edit lane ONLY, so
    nothing narrows this surface — the narrowing property has its own
    leg (:func:`_check_db_no_narrowing`) so a planted deny is caught even
    if the resolution path itself changes.
    """
    from daemon.tools.instance import resolve_tool_filter

    categories = _real_tool_categories()
    resolved = resolve_tool_filter(
        allow=fx.meta.get("tools", {}).get("allow"),
        deny=fx.meta.get("tools", {}).get("deny"),
        tool_categories=categories,
    )
    assert resolved is not None, "BA's allow-list must resolve to a tool set"
    db_tools = set(categories.get("db", []))
    db_resolved = resolved & db_tools
    assert db_resolved == BA_DB_TOOLS, (
        "the resolved db surface must be exactly the full house db set "
        f"(read + write); got {sorted(db_resolved)!r}"
    )


def _check_db_no_narrowing(fx: BaFixture) -> None:
    """The deny-list must NOT narrow the granted db set.

    The full house db set is granted; a deny entry naming one of its
    tools would silently put the grant back to a scoped role — the
    failure mode this cut exists to close.
    """
    deny = set(fx.meta.get("tools", {}).get("deny", []))
    for tool in sorted(BA_DB_TOOLS):
        assert tool not in deny, (
            f"the deny-list must not narrow the db grant: {tool!r} is "
            "denied, but the full house db set is granted"
        )


def _runtime_path_chart_grant(fx: BaFixture) -> bool:
    """Does the RUNTIME grant path hand a chart tool to this fixture?

    PURE over the fixture: it reads the fixture's ``tools.allow`` and
    ``innate_skills``, expands the allow-list the way the loader
    (``daemon/loader.py``) and the instance build (``daemon/tools/instance.py``)
    do, and resolves it against the REAL category map.  Returns True when
    any tool of the ``chart`` category survives the resolution — i.e. the
    chart grant is LIVE for this fixture.

    This is a FUNCTION (not a file read) on purpose: the M13 leg plants a
    defect into an in-memory COPY of the fixture and proves this function
    flips, so no repo byte is ever written.
    """
    from daemon.tools.instance import (
        expand_allow_for_innate_skills,
        resolve_tool_filter,
    )

    tools = fx.meta.get("tools", {})
    categories = _real_tool_categories()
    effective = expand_allow_for_innate_skills(
        tools.get("allow"), fx.meta.get("innate_skills")
    )
    resolved = resolve_tool_filter(
        allow=effective,
        deny=tools.get("deny"),
        tool_categories=categories,
    )
    if resolved is None:
        # No allow-list at all → the default universe (every non-privileged
        # category) — the chart tool IS in it.  Fail CLOSED (a grant).
        return True
    chart_tools = set(categories.get("chart", []))
    return bool(chart_tools & set(resolved))


def _check_runtime_path_no_chart_grant(fx: BaFixture) -> None:
    """The RUNTIME grant path must not hand BA a chart tool.

    The absence pins read the allow-LIST; an innate skill is a grant that
    never appears in that list — the loader and the instance build expand
    it INTO the list at runtime.  This checker sees the EFFECTIVE grant.
    """
    if _runtime_path_chart_grant(fx):
        raise AssertionError(
            "the runtime path grants a chart tool to BA — the 'chart' "
            "category (generate_chart -> charter, no team gate in the tool) "
            "must not survive the innate-skill expansion + resolution"
        )


def _check_rosters(fx: BaFixture) -> None:
    """BOTH rosters END with ``ba`` (append-only)."""
    for team_name, team in (
        ("leader", fx.leader_team),
        ("sonic-leader", fx.sonic_leader_team),
    ):
        assert team, f"the {team_name} roster must not be empty"
        assert "ba" in team, (
            f"the {team_name} roster must include 'ba'; got {team!r}"
        )
        assert team[-1] == "ba", (
            f"'ba' must be the LAST entry of the {team_name} roster "
            f"(append-only — the historical rows never reorder); got {team!r}"
        )


def _check_front_door(fx: BaFixture) -> None:
    """The ari front-door rows that ROUTE to BA."""
    row = _delegation_row(fx.ari_rule)
    assert row is not None, (
        "agents/ari/rule.md must carry a Default Delegation Targets row "
        "whose agent is 'ba'"
    )
    assert "Business analysis" in row, (
        f"the delegation row must name the business-analysis domain; got {row!r}"
    )
    triage = _triage_row(fx.ari_workflow)
    assert triage is not None, (
        "agents/ari/workflow.md must carry a Triage Decision Matrix row for "
        "business analysis"
    )
    assert "Business analysis" in triage, (
        f"the triage row must name business analysis; got {triage!r}"
    )


def _check_terminology(fx: BaFixture) -> None:
    """The PM terminology contract still holds (the BA rows must not leak it)."""
    hits = _PLANE_RE.findall(fx.ari_rule)
    assert len(hits) == 1, (
        "agents/ari/rule.md must carry EXACTLY ONE case-insensitive 'plane' "
        f"occurrence (the backing note); found {len(hits)}"
    )
    carrying = [
        line for line in fx.ari_rule.splitlines() if _PLANE_RE.search(line)
    ]
    assert len(carrying) == 1, f"expected one carrying line, got {carrying!r}"
    assert _BACKING_NOTE_TOKEN in carrying[0], (
        "the surviving 'plane' occurrence must BE the backing note; got "
        f"{carrying[0].strip()!r}"
    )
    assert _PLANE_RE.findall(fx.ari_workflow) == [], (
        "agents/ari/workflow.md must be Plane-free"
    )


def _check_duty(fx: BaFixture) -> None:
    """``agents/ba/rule.md`` ends with the byte-identical duty block."""
    duty = _duty_block()
    assert fx.ba_rule.endswith(duty), (
        "agents/ba/rule.md must END with the canonical duty block "
        f"(sha256 {_duty_block_sha256()[:12]}…)"
    )
    # The duty block is the LAST top-level section — nothing follows it.
    headings = [
        line for line in fx.ba_rule.splitlines() if line.startswith("## ")
    ]
    assert headings, "agents/ba/rule.md must carry top-level sections"
    assert headings[-1] == "## Reporting Anomalies", (
        "the duty block must be the LAST top-level section of "
        f"agents/ba/rule.md; got {headings[-1]!r}"
    )
    assert duty.count("report_anomaly") == 1, (
        "the duty block must name the tool exactly once"
    )


def _check_baseline(fx: BaFixture) -> None:
    """The baseline manifest covers BA's four artifacts and matches the bytes.

    The manifest's PATH SET must equal the runtime-derived versioned-
    artifact path set (the shared helper).  A row COUNT was a roster
    artifact, never a property: it moved on every add/retire and went RED
    on the roster move alone.
    """
    _assert_baseline_path_set(fx.baseline)
    for rel in BA_VERSIONED_ARTIFACTS:
        assert rel in fx.baseline, (
            f"{rel} is not in the prompt-artifact baseline — the ceremony's "
            "re-stamp must cover every BA artifact"
        )
    for rel, digest in fx.baseline.items():
        path = REPO_ROOT / rel
        assert path.is_file(), f"{rel} is in the baseline but missing on disk"
        actual = _sha256(path)
        assert actual == digest, (
            f"{rel}: baseline={digest[:12]}… != actual={actual[:12]}…"
        )


def _check_seal(fx: BaFixture) -> None:
    """The ari seal rows match the REAL bytes of the two ari prompt files."""
    for rel in ARI_SEAL_ROWS:
        assert rel in fx.seal, (
            f"{rel} is missing from the seal table (SEALED_SHA_BASELINES)"
        )
        path = REPO_ROOT / rel
        assert path.is_file(), f"{rel} is missing on disk"
        actual = _sha256(path)
        assert actual == fx.seal[rel], (
            f"{rel}: seal={fx.seal[rel][:12]}… != actual={actual[:12]}…"
        )


def _check_leader_charter(fx: BaFixture) -> None:
    """The leader's BA charter block exists."""
    assert "### Business Analyst Enrichment" in fx.leader_workflow, (
        "agents/leader/workflow.md must carry the BA charter block "
        "('### Business Analyst Enrichment (Conditional)')"
    )
    assert 'spawn_instance(agent="ba")' in fx.leader_workflow, (
        "the leader's BA charter block must carry the BA dispatch contract"
    )


def _check_sonic_leader_rule(fx: BaFixture) -> None:
    """The sonic-leader's BA rule exists."""
    assert "`ba`" in fx.sonic_leader_rule, (
        "agents/sonic-leader/rule.md must carry the BA routing rule"
    )
    assert "Business analysis" in fx.sonic_leader_rule, (
        "agents/sonic-leader/rule.md must carry the BA business-analysis rule"
    )


#: The full checker set — the mutation matrix targets one of these per leg.
CHECKERS = {
    "meta": _check_meta_shape,
    "allow-order": _check_allow_order,
    "absence": _check_absence,
    "db-grant": _check_db_grant,
    "db-narrowing": _check_db_no_narrowing,
    "runtime-path": _check_runtime_path_no_chart_grant,
    "roster": _check_rosters,
    "front-door": _check_front_door,
    "terminology": _check_terminology,
    "duty": _check_duty,
    "baseline": _check_baseline,
    "seal": _check_seal,
    "leader-charter": _check_leader_charter,
    "sonic-leader-rule": _check_sonic_leader_rule,
}


# =============================================================================
# 1. meta.json contract
# =============================================================================


class TestBaMetaContract:
    """The meta.json shape — identity, the exact grant, the leaf posture."""

    def test_meta_json_exists_and_parses(self) -> None:
        assert META_PATH.exists(), f"meta.json not found at {META_PATH}"
        assert isinstance(_load_meta(), dict)

    def test_meta_shape_is_the_pinned_contract(self) -> None:
        _check_meta_shape(_real_fixture())

    def test_allow_list_is_the_exact_set_in_order(self) -> None:
        allow = _load_meta()["tools"]["allow"]
        assert allow == BA_TOOLS_ALLOW, (
            f"tools.allow must be EXACTLY {BA_TOOLS_ALLOW}, got {allow!r}"
        )
        assert allow[-2] == "pok" and allow[-1] == "nest-report", (
            f"'pok' must sit immediately before 'nest-report'; got {allow!r}"
        )

    def test_deny_list_withholds_the_edit_lane_by_name(self) -> None:
        deny = _load_meta()["tools"]["deny"]
        assert deny == ["edit_file"], (
            f"tools.deny must be ['edit_file'] — the full db set is granted, "
            f"so no db tool may be denied; got {deny!r}"
        )

    def test_team_members_is_empty_the_agent_is_a_leaf(self) -> None:
        assert _load_meta()["team_members"] == [], (
            "BA is a leaf — it spawns nobody (rule.md Cardinal 7)"
        )

    def test_absence_pins_hold_with_their_reasons(self) -> None:
        _check_absence(_real_fixture())
        # The reasons are pinned next to the WHAT: every withheld category
        # carries a non-empty WHY.
        for category, why in WITHHELD_CATEGORIES.items():
            assert why.strip(), f"the '{category}' absence carries no reason"


# =============================================================================
# 2. Registration / loadability
# =============================================================================


def _cached_is_fresh(cache, prompt: str) -> bool:
    """The prompt cache holds the same prompt it was handed."""
    cached = cache.get("ba")
    return cached is not None and cached[0] == prompt


class TestBaRegistration:
    """``ba`` is a REAL, loadable, registered agent."""

    def test_registry_discovers_ba(self) -> None:
        from daemon.registry import AgentRegistry

        registry = AgentRegistry(AGENTS_DIR)
        registry.discover()
        assert registry.exists("ba"), "'ba' must be discoverable via AgentRegistry"

    def test_get_resolved_returns_ba(self) -> None:
        from daemon.registry import AgentRegistry

        registry = AgentRegistry(AGENTS_DIR)
        registry.discover()
        meta = registry.get_resolved("ba")
        assert meta is not None, "registry.get_resolved('ba') must return metadata"
        assert meta.id == "ba", f"id mismatch: {meta.id}"
        assert meta.version == "1.2.0", f"version mismatch: {meta.version}"

    def test_registry_scans_THIS_worktrees_agents_dir(self) -> None:
        """The registry the real resolver uses must point at THIS tree.

        ``get_registry()`` derives its agents dir from ``daemon/registry.py``'s
        own location — so if the venv's editable install resolved ``daemon``
        to a DIFFERENT tree, the roster legs would read the wrong files and
        the contract would be pinned against the wrong bytes.  This guard
        makes that failure LOUD instead of silent.
        """
        from daemon.registry import get_registry

        registry = get_registry()
        agents_dir = Path(getattr(registry, "_agents_dir", AGENTS_DIR)).resolve()
        assert agents_dir == AGENTS_DIR.resolve(), (
            f"the global registry scans {agents_dir}, but this suite's tree is "
            f"{AGENTS_DIR.resolve()} — the wrong tree is on the path"
        )

    def test_tool_filter_round_trips(self) -> None:
        from daemon.registry import AgentRegistry, ToolFilter

        tool_filter = ToolFilter.model_validate(_load_meta()["tools"])
        assert tool_filter.allow == BA_TOOLS_ALLOW
        assert tool_filter.deny == BA_TOOLS_DENY

        registry = AgentRegistry(AGENTS_DIR)
        registry.discover()
        ba = registry.get("ba")
        assert ba is not None
        assert ba.tools is not None
        assert isinstance(ba.tools, ToolFilter)
        assert ba.tools.allow == BA_TOOLS_ALLOW
        assert ba.tools.deny == BA_TOOLS_DENY

    def test_filter_resolution_grants_the_held_surface_only(self) -> None:
        """Resolving BA's allow-list yields the sanctioned tools and nothing else.

        The resolution runs against the REAL category map (the registry's own
        category ownership, read from the tool sources) — never a hand-written
        stand-in: a synthetic map hid the real grant path and made this leg
        prove nothing.
        """
        from daemon.tools.instance import resolve_tool_filter

        resolved = resolve_tool_filter(
            allow=BA_TOOLS_ALLOW,
            deny=BA_TOOLS_DENY,
            tool_categories=_real_tool_categories(),
        )
        assert resolved is not None
        for tool in ("read_file", "write_file", "list_directory", "glob_files",
                     "grep_files", "explore", "todo_list_create", "todo_view",
                     "list_context", "read_context", "inner_soul",
                     "access_memory", "tool_help", "time", "pok_query",
                     "pok_upsert", "report_anomaly", "db_conn_list",
                     "db_conn_test", "db_postgres_dml_select", "db_conn_add",
                     "db_conn_delete"):
            assert tool in resolved, f"{tool} should resolve for BA"
        # The edit lane is withheld BY NAME (deny wins over the category).
        assert "edit_file" not in resolved, (
            "edit_file is denied by name — it must NOT resolve for BA"
        )
        # The negative space stays negative — REAL tool names only.
        for tool in ("spawn_instance", "send_message", "terminate_instance",
                     "bash", "proc_run", "ens_db_postgres_select",
                     "ask_questions", "generate_chart", "experience",
                     "mcp_rpc_command"):
            assert tool not in resolved, (
                f"{tool} must NOT resolve for BA — the grant is withheld"
            )
        # The dynamic MCP surface (resolved at runtime from the live tool
        # names) must not appear either.
        assert not any(tool.startswith("mcp_") for tool in resolved), (
            f"no MCP tool may resolve for BA; got {sorted(resolved)!r}"
        )

    def test_db_grant_resolves_the_full_house_set(self) -> None:
        """The ``db`` grant resolves to exactly the five house db tools."""
        from daemon.tools.instance import resolve_tool_filter

        resolved = resolve_tool_filter(
            allow=BA_TOOLS_ALLOW,
            deny=BA_TOOLS_DENY,
            tool_categories=_real_tool_categories(),
        )
        assert resolved is not None
        categories = _real_tool_categories()
        db_tools = set(categories.get("db", []))
        assert (resolved & db_tools) == BA_DB_TOOLS, (
            "the resolved db surface must be exactly the full house db set "
            f"(read + write); got {sorted(resolved & db_tools)!r}"
        )

    def test_db_grant_is_not_narrowed_by_a_deny_entry(self) -> None:
        """No deny entry narrows the granted db set.

        The deny-list carries the edit lane ONLY: a db write tool named
        there would put the grant back to a scoped role — the exact
        failure this cut closes.
        """
        _check_db_no_narrowing(_real_fixture())
        deny = _load_meta()["tools"]["deny"]
        for tool in sorted(BA_DB_TOOLS):
            assert tool not in deny, (
                f"{tool} must not be denied — the full house db set is "
                f"granted; got deny={deny!r}"
            )

    def test_filter_resolution_negative_control_is_live(self) -> None:
        """The negative control: a spawn-capable allow DOES resolve spawn tools.

        Without this leg the previous one could pass on an inert resolver.
        """
        from daemon.tools.instance import resolve_tool_filter

        resolved = resolve_tool_filter(
            allow=["instance"],
            deny=None,
            tool_categories=_real_tool_categories(),
        )
        assert resolved is not None
        assert "spawn_instance" in resolved, (
            "the negative control must stay live: an 'instance' grant DOES "
            "resolve spawn tools"
        )

    def test_prompt_composition_loads_in_order(self) -> None:
        """soul → rule → tools_note → workflow, with no errors."""
        from daemon.loader import compose_system_prompt, load_agent_prompts

        prompts = load_agent_prompts(BA_DIR)
        for key in ("soul", "rule", "tools", "workflow"):
            assert key in prompts, f"{key}.md must load for BA"
        system_prompt = compose_system_prompt(prompts)
        assert system_prompt.strip(), "the composed prompt must be non-empty"

        soul_pos = system_prompt.find("# Who I Am")
        rule_pos = system_prompt.find("# Rules")
        tools_pos = system_prompt.find("# Tool Usage Notes")
        workflow_pos = system_prompt.find("# Workflow")
        assert soul_pos != -1, "soul must be in the composed prompt"
        assert rule_pos != -1, "rule must be in the composed prompt"
        assert tools_pos != -1, "tools_note must be in the composed prompt"
        assert workflow_pos != -1, "workflow must be in the composed prompt"
        assert soul_pos < rule_pos < tools_pos < workflow_pos, (
            "the composition order must be soul → rule → tools → workflow"
        )

    def test_load_and_cache_prompt_works(self) -> None:
        from daemon.loader import PromptCache, load_and_cache_prompt

        cache = PromptCache()
        prompt, tokens = load_and_cache_prompt("ba", BA_DIR, cache)
        assert isinstance(prompt, str)
        assert len(prompt) > 0
        assert tokens > 0
        assert "Business Analyst" in prompt
        assert _cached_is_fresh(cache, prompt)


# =============================================================================
# 2b. The RUNTIME grant path (the innate-skill expansion)
# =============================================================================


class TestBaRuntimeGrantPath:
    """The EFFECTIVE grant — the allow-list AFTER the innate-skill expansion.

    The absence pins read the allow-LIST.  An innate skill is a grant that
    never appears in that list: the loader (``daemon/loader.py``) and the
    instance build (``daemon/tools/instance.py``) expand
    ``INNATE_SKILL_TOOL_CATEGORIES`` INTO the allow list before resolving
    it.  This class pins the EFFECTIVE surface, on the REAL category map.
    """

    def test_runtime_path_no_chart_grant_through_innate_expansion(self) -> None:
        """BA's effective grant carries NO chart tool — and the expansion is LIVE."""
        from daemon.tools.instance import (
            expand_allow_for_innate_skills,
            resolve_tool_filter,
        )

        meta = _load_meta()
        categories = _real_tool_categories()
        assert "chart" in categories, (
            "the REAL category map must carry the 'chart' category — without "
            "it this leg could not see the grant path at all"
        )
        assert "generate_chart" in categories["chart"], (
            "the 'chart' category must own the REAL chart tool "
            f"(generate_chart); got {categories['chart']!r}"
        )

        effective = expand_allow_for_innate_skills(
            meta["tools"]["allow"], meta.get("innate_skills")
        )
        resolved = resolve_tool_filter(
            allow=effective,
            deny=meta["tools"].get("deny"),
            tool_categories=categories,
        )
        assert resolved is not None
        assert "generate_chart" not in resolved, (
            "the chart tool must NOT resolve for BA — the 'chart' category "
            "carries the charter spawn right (generate_chart -> charter, no "
            "team gate inside the tool)"
        )
        assert not any(t in resolved for t in categories.get("chart", [])), (
            f"no chart-category tool may resolve for BA; got {sorted(resolved)!r}"
        )

        # POSITIVE CONTROL (same leg): the expansion is LIVE — re-adding the
        # innate 'chart' skill DOES yield the chart tool.  Without this, the
        # green above could be an inert resolver.
        with_chart = expand_allow_for_innate_skills(
            meta["tools"]["allow"], ["todo", "chart"]
        )
        assert "chart" in with_chart, (
            "the innate-skill expansion must append the 'chart' category to "
            f"the allow list; got {with_chart!r}"
        )
        assert any(
            t in resolve_tool_filter(
                allow=with_chart,
                deny=meta["tools"].get("deny"),
                tool_categories=categories,
            )
            for t in categories.get("chart", [])
        ), (
            "the positive control must stay live: re-adding the innate "
            "'chart' skill DOES resolve the chart tool"
        )


def cached_is_fresh(cache, prompt: str) -> bool:
    """The cache holds the same prompt it was handed."""
    cached = cache.get("ba")
    return cached is not None and cached[0] == prompt


# =============================================================================
# 3. The duty block
# =============================================================================


class TestBaDutyBlock:
    """``agents/ba/rule.md`` carries the byte-identical duty block."""

    def test_duty_block_is_the_canonical_template(self) -> None:
        """The imported constant IS the canonical one (sha256 pinned)."""
        assert _duty_block_sha256() == (
            "da18f1f9cf2ccda2c443e0edb5c76c13ec00c3368f8e284a65b61ae0091663e9"
        ), (
            "the imported duty template drifted — the canonical constant in "
            "tests/unit/test_anomaly_report_duty_prompts.py changed"
        )

    def test_ba_rule_ends_with_the_duty_block(self) -> None:
        _check_duty(_real_fixture())

    def test_duty_block_is_the_last_top_level_section(self) -> None:
        text = _read(BA_DIR / "rule.md")
        duty = _duty_block()
        assert text.endswith(duty)
        headings = [ln for ln in text.splitlines() if ln.startswith("## ")]
        assert headings[-1] == "## Reporting Anomalies", (
            f"the duty block must be the LAST top-level section; got {headings[-1]!r}"
        )


# =============================================================================
# 4. BOTH teams
# =============================================================================


class TestBaTeams:
    """BA is reachable from BOTH leaders — and only as a roster member."""

    def test_leader_can_spawn_ba(self) -> None:
        from daemon.tools.instance import _check_team_membership

        err = _check_team_membership("leader", "ba")
        assert err is None, (
            f"the leader must be allowed to spawn 'ba'; got: {err}"
        )

    def test_sonic_leader_can_spawn_ba(self) -> None:
        from daemon.tools.instance import _check_team_membership

        err = _check_team_membership("sonic-leader", "ba")
        assert err is None, (
            f"the sonic-leader must be allowed to spawn 'ba'; got: {err}"
        )

    def test_both_rosters_end_with_ba(self) -> None:
        _check_rosters(_real_fixture())

    def test_rosters_are_append_only(self) -> None:
        """The historical rows never reorder — 'ba' is APPENDED, not inserted."""
        leader = _load_meta_at(LEADER_META_PATH)["team_members"]
        sonic = _load_meta_at(SONIC_LEADER_META_PATH)["team_members"]
        assert leader[:21] == [
            "planner", "developer", "reviewer", "tidier", "approver",
            "architect", "tester", "giter", "devops", "explorer", "wanderer",
            "kb-writer", "doc-writer", "maintenancer", "designer", "gaia",
            "aegis", "video-producer", "video-capturer", "video-editor",
            "video-verifier",
        ], (
            "the leader's historical 21 rows must NOT reorder — only 'ba' was "
            f"appended; got {leader!r}"
        )
        assert sonic[:7] == [
            "sonic-developer", "sonic-coder", "sonic-reviewer", "sonic-tester",
            "giter", "devops", "maintenancer",
        ], (
            "the sonic-leader's historical 7 rows must NOT reorder — only 'ba' "
            f"was appended; got {sonic!r}"
        )

    def test_leader_carries_the_ba_charter_block(self) -> None:
        _check_leader_charter(_real_fixture())

    def test_sonic_leader_carries_the_ba_rule(self) -> None:
        _check_sonic_leader_rule(_real_fixture())


# =============================================================================
# 5. Front-door routing (ari)
# =============================================================================


class TestBaFrontDoorRouting:
    """Ari routes business-analysis work to BA."""

    def test_delegation_row_exists(self) -> None:
        _check_front_door(_real_fixture())

    def test_delegation_row_names_business_analysis(self) -> None:
        row = _delegation_row(_read(ARI_RULE_MD))
        assert row is not None
        assert "Business analysis" in row
        assert "`ba`" in row

    def test_triage_row_exists(self) -> None:
        row = _triage_row(_read(ARI_WORKFLOW_MD))
        assert row is not None
        assert "Business analysis" in row

    def test_terminology_contract_still_holds(self) -> None:
        _check_terminology(_real_fixture())

    def test_ari_rule_carries_exactly_one_plane(self) -> None:
        hits = _PLANE_RE.findall(_read(ARI_RULE_MD))
        assert len(hits) == 1, (
            f"agents/ari/rule.md must carry EXACTLY ONE 'plane' occurrence; "
            f"found {len(hits)}"
        )

    def test_ari_workflow_is_plane_free(self) -> None:
        assert _PLANE_RE.findall(_read(ARI_WORKFLOW_MD)) == [], (
            "agents/ari/workflow.md must be Plane-free"
        )


# =============================================================================
# 6. The prompt-artifact baseline + the ari seal rows
# =============================================================================


class TestBaBaselineCoverage:
    """The baseline carries BA's four artifacts; the ari seal rows are live."""

    def test_the_baseline_path_set_matches_the_derived_set(self) -> None:
        """The manifest's PATHS equal the runtime-derived versioned-artifact set.

        Replaces the old row-COUNT pin: the count moved on every roster
        add/retire (a latent re-break bomb — GREEN at base, RED on the next
        roster change) and was never a property.  The PATH SET is the
        property: the baseline covers exactly the tree's versioned artifacts.
        """
        _assert_baseline_path_set(_baseline_rows())

    def test_baseline_covers_the_four_ba_artifacts(self) -> None:
        rows = _baseline_rows()
        for rel in BA_VERSIONED_ARTIFACTS:
            assert rel in rows, f"{rel} is not in the baseline"

    def test_baseline_digests_match_the_real_bytes(self) -> None:
        _check_baseline(_real_fixture())

    def test_ari_seal_rows_match_the_real_bytes(self) -> None:
        _check_seal(_real_fixture())

    def test_ari_seal_rows_are_present_in_the_seal_table(self) -> None:
        seal = _seal_map()
        for rel in ARI_SEAL_ROWS:
            assert rel in seal, f"{rel} is missing from the seal table"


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


# =============================================================================
# 7. THE MUTATION MATRIX — every leg must RED under its own defect
# =============================================================================


class TestBaMutationMatrix:
    """Each leg plants ONE defect into an in-memory COPY and proves its
    checker REDs.  A leg that stays GREEN is a VACUOUS leg = a FAIL, never a
    skip.  No repo byte is touched.
    """

    @staticmethod
    def _mutated() -> BaFixture:
        return copy.deepcopy(_real_fixture())

    @staticmethod
    def _expect_red(checker_name: str, fx: BaFixture) -> None:
        checker = CHECKERS[checker_name]
        try:
            checker(fx)
        except AssertionError as exc:
            return
        raise AssertionError(
            f"VACUOUS LEG: the '{checker_name}' checker stayed GREEN under "
            "its counter-mutation — a pin that cannot fail proves nothing"
        )

    def test_the_clean_fixture_passes_every_checker(self) -> None:
        """The GREEN control — a fixture that fails here is a broken checker."""
        fx = _real_fixture()
        for name, checker in CHECKERS.items():
            checker(fx)

    # -- M1 ------------------------------------------------------------------
    def test_M1_dropping_ba_from_the_leader_roster_goes_red(self) -> None:
        """PREDICTION: RED — the roster leg must fail once 'ba' leaves the
        leader's team_members."""
        fx = self._mutated()
        fx.leader_team = [t for t in fx.leader_team if t != "ba"]
        self._expect_red("roster", fx)

    # -- M2 ------------------------------------------------------------------
    def test_M2_dropping_the_ari_delegation_row_goes_red(self) -> None:
        """PREDICTION: RED — the front-door leg must fail once the Default
        Delegation Targets row for 'ba' is deleted."""
        fx = self._mutated()
        kept = [
            line for line in fx.ari_rule.splitlines(keepends=True)
            if not (line.lstrip().startswith("|") and "`ba`" in line)
        ]
        assert len(kept) < len(fx.ari_rule.splitlines(keepends=True)), (
            "the mutation did not remove anything — the row was never found"
        )
        fx.ari_rule = "".join(kept)
        self._expect_red("front-door", fx)

    # -- M3 ------------------------------------------------------------------
    def test_M3_planting_ens_db_in_the_allow_goes_red(self) -> None:
        """PREDICTION: RED — the absence leg must fail once 'ens-db' is granted."""
        fx = self._mutated()
        fx.meta["tools"]["allow"] = [*fx.meta["tools"]["allow"], "ens-db"]
        self._expect_red("absence", fx)

    # -- M4 ------------------------------------------------------------------
    def test_M4_corrupting_a_ba_baseline_row_goes_red(self) -> None:
        """PREDICTION: RED — the baseline leg must fail once a BA digest
        disagrees with the real bytes."""
        fx = self._mutated()
        fx.baseline["agents/ba/rule.md"] = "0" * 64
        self._expect_red("baseline", fx)

    # -- M5 ------------------------------------------------------------------
    def test_M5_reordering_pok_and_nest_report_goes_red(self) -> None:
        """PREDICTION: RED — the allow-order leg must fail once 'pok' and
        'nest-report' swap places."""
        fx = self._mutated()
        allow = list(fx.meta["tools"]["allow"])
        allow.remove("nest-report")
        allow.remove("pok")
        allow.extend(["nest-report", "pok"])
        fx.meta["tools"]["allow"] = allow
        self._expect_red("allow-order", fx)

    # -- M6 ------------------------------------------------------------------
    def test_M6_stripping_the_duty_block_goes_red(self) -> None:
        """PREDICTION: RED — the duty leg must fail once the canonical block
        is no longer the tail of ba/rule.md."""
        fx = self._mutated()
        duty = _duty_block()
        assert fx.ba_rule.endswith(duty)
        fx.ba_rule = fx.ba_rule[: -len(duty)]
        self._expect_red("duty", fx)

    # -- M7 ------------------------------------------------------------------
    def test_M7_a_second_plane_in_ari_rule_goes_red(self) -> None:
        """PREDICTION: RED — the terminology leg must fail once ari/rule.md
        carries a second 'plane' occurrence."""
        fx = self._mutated()
        fx.ari_rule = fx.ari_rule + "\n<!-- Plane -->\n"
        self._expect_red("terminology", fx)

    # -- M8 ------------------------------------------------------------------
    def test_M8_corrupting_the_ari_workflow_seal_row_goes_red(self) -> None:
        """PREDICTION: RED — the seal leg must fail once the pinned digest
        disagrees with the real bytes."""
        fx = self._mutated()
        fx.seal["agents/ari/workflow.md"] = "0" * 64
        self._expect_red("seal", fx)

    # -- M9 ------------------------------------------------------------------
    def test_M9_dropping_ba_from_the_sonic_leader_roster_goes_red(self) -> None:
        """PREDICTION: RED — the roster leg must fail once 'ba' leaves the
        sonic-leader's team_members."""
        fx = self._mutated()
        fx.sonic_leader_team = [t for t in fx.sonic_leader_team if t != "ba"]
        self._expect_red("roster", fx)

    # -- M10 -----------------------------------------------------------------
    def test_M10_dropping_the_ari_triage_row_goes_red(self) -> None:
        """PREDICTION: RED — the front-door leg must fail once the Triage
        Decision Matrix row for business analysis is deleted."""
        fx = self._mutated()
        kept = [
            line for line in fx.ari_workflow.splitlines(keepends=True)
            if not (line.lstrip().startswith("|") and "Business analysis" in line)
        ]
        assert len(kept) < len(fx.ari_workflow.splitlines(keepends=True)), (
            "the mutation did not remove anything — the triage row was never found"
        )
        fx.ari_workflow = "".join(kept)
        self._expect_red("front-door", fx)

    # -- M11 -----------------------------------------------------------------
    def test_M11_granting_instance_goes_red(self) -> None:
        """PREDICTION: RED — the absence leg must fail once the leaf's
        spawn surface ('instance') is granted."""
        fx = self._mutated()
        fx.meta["tools"]["allow"] = [*fx.meta["tools"]["allow"], "instance"]
        self._expect_red("absence", fx)

    # -- M12 -----------------------------------------------------------------
    def test_M12_a_spawn_capable_allow_is_a_negative_control(self) -> None:
        """The NEGATIVE CONTROL for the absence pins: a resolver that grants
        spawn tools when 'instance' IS present is live — so the absence
        leg's green is informative, not vacuous."""
        from daemon.tools.instance import resolve_tool_filter

        resolved = resolve_tool_filter(
            allow=[*BA_TOOLS_ALLOW, "instance"],
            deny=BA_TOOLS_DENY,
            tool_categories=_real_tool_categories(),
        )
        assert resolved is not None
        assert "spawn_instance" in resolved, (
            "the negative control must stay live: an 'instance' grant DOES "
            "resolve spawn tools"
        )

    # -- M13 -----------------------------------------------------------------
    def test_M13_reinstating_the_innate_chart_skill_goes_red(self) -> None:
        """PREDICTION: RED — the runtime-path leg must fail once the innate
        'chart' skill is back in the fixture's ``innate_skills``.

        The innate 'chart' skill IS a tool grant: ``INNATE_SKILL_TOOL_CATEGORIES``
        maps it to the 'chart' category and the loader / instance-build
        expansion appends that category to the allow list — and the 'chart'
        category owns ``generate_chart`` (the charter spawn right).  The
        defect is planted in the in-memory fixture only; no repo byte moves.
        """
        fx = self._mutated()
        fx.meta["innate_skills"] = [*fx.meta.get("innate_skills", []), "chart"]
        self._expect_red("runtime-path", fx)


    # -- M14 -----------------------------------------------------------------
    def test_M14_planting_a_db_write_deny_goes_red(self) -> None:
        """PREDICTION: RED — planting EITHER db write tool in the deny-list
        must fail the no-narrowing leg.

        The full house db set is granted (the Emperor's 2026-12-22 ruling):
        a deny entry naming one of its tools would silently put the grant
        back to a scoped role.  Both write tools are planted, one at a
        time, so neither can hide behind the other.
        """
        for planted in ("db_conn_add", "db_conn_delete"):
            fx = self._mutated()
            fx.meta["tools"]["deny"] = [
                *fx.meta["tools"]["deny"], planted
            ]
            self._expect_red("db-narrowing", fx)

    # -- M15 -----------------------------------------------------------------
    def test_M15_dropping_db_from_allow_goes_red(self) -> None:
        """PREDICTION: RED — the db-grant leg must fail once the 'db'
        category is no longer granted."""
        fx = self._mutated()
        fx.meta["tools"]["allow"] = [
            a for a in fx.meta["tools"]["allow"] if a != "db"
        ]
        self._expect_red("db-grant", fx)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(
        __import__("pytest").main([__file__, "-q"])  # type: ignore[attr-defined]
    )
