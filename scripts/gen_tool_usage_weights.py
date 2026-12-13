#!/usr/bin/env python3
"""Generate the committed per-tool schema-weight artifact (schema 2).

The tool-usage digest joins a per-tool SCHEMA weight to the call counts
(``phase3-plan.md`` §3.3).  The join source is a COMMITTED artifact — the
digest never reads the live tool registry at run time, because a live read
would make the digest non-deterministic (§3.4).  This script is the
BUILD/COMMIT-time producer of that artifact.

WHAT IS MEASURED (the frozen formula)
    weight(t) = estimate_tokens(
        json.dumps(convert_to_openai_tool(t), sort_keys=True, separators=(',',':'))
    )

``convert_to_openai_tool`` is reached through
``daemon/tools/_schema_registry.py::openai_tool_payloads`` — the house seam
that renders the EXACT bytes the provider sees (slim-docstring mode).  The
serialization form is the ``fc9_comparison_base_form`` recorded in
``.agents/shared/planning/plane-pm-issue-tools/task3-evidence/fc9_baselines.json``:
``sort_keys=True, separators=(',',':')``.  The tokenizer is
``daemon/loader.py::estimate_tokens`` (tiktoken ``cl100k_base``, offline).

HOW THE SURFACE IS ENUMERATED
    ``create_instance_tools()`` builds EVERY category's tools and applies
    ``_apply_tool_filter`` as a module global (``daemon/tools/instance.py``),
    so patching that global to the identity yields the FULL UNFILTERED surface
    in one build.  Three tools the registry surface does not reach are added
    from their own factories (``create_mother_tools`` → the five ``agent_*``
    tools, ``create_question_tools`` → ``ask_questions``); ``ask_questions``
    is otherwise gated behind ``_is_user_facing_root(parent_id, source_type)``.

    The manager stand-in is NUMERIC on purpose: the stock inert manager
    (``daemon/tools/_schema_registry.py::_InertManager``) dies inside
    ``create_pok_tools`` at ``daemon/tools/pok.py`` (``int(active_cap)`` on an
    ``_Inert``), which aborts the build before the surface is complete.

THE COMPLETENESS GATE
    Every name in the committed vocabulary
    (``daemon/tools/_tool_registry.py``: ``KNOWN_TOOL_NAMES`` |
    ``DYNAMIC_TOOL_NAMES``) must carry a measured weight.  A name that cannot
    be built is a HARD FAILURE here — it is never silently dropped.

THE UNWEIGHABLE FAMILIES
    Only two families have no static schema to measure, because their member
    names are CALL-TIME state: the MCP-provided tools (the server list comes
    from the DB/config at call time) and the ``plane_`` prefix sweep
    (``DYNAMIC_TOOL_PREFIXES``).  They are declared in ``unweighable`` as
    FAMILY MARKERS — their member names are not statically enumerable, so
    their members inherit the 230-token fallback by being ABSENT from
    ``weights``.

RECORDED COMMANDS
    # regenerate the committed artifact
    python3 scripts/gen_tool_usage_weights.py \\
        --out .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json

    # check the committed artifact against a fresh derivation (semantic
    # payload only: DRIFT warns and exits 1; a STRUCTURAL problem exits 2)
    python3 scripts/gen_tool_usage_weights.py --verify \\
        --out .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from daemon.loader import estimate_tokens  # noqa: E402
from daemon.tools._schema_registry import openai_tool_payloads  # noqa: E402

#: The artifact schema this producer emits (the reader accepts schema 2).
SCHEMA_VERSION = 2

#: The weight a tool falls back to when the artifact carries none.
FALLBACK_WEIGHT = 230

#: The tokenizer, named exactly as the house baseline names it.
TOKENIZER = "tiktoken cl100k_base via daemon/loader.py::estimate_tokens"

#: The frozen measurement formula.
FORMULA = (
    "estimate_tokens(json.dumps(convert_to_openai_tool(t), "
    "sort_keys=True, separators=(',',':'))) — the tool's PROMPT-SCHEMA SIZE in "
    "tokens (the JSON schema bytes sent to the provider); NOT execution cost."
)

#: How the fallback number was derived (the fc9 pre-narrowing average).
FALLBACK_DERIVATION = (
    "51218/223 = 230 tok/tool — the fc9 PRE-narrowing average "
    "(fc9_baselines.json: tool_schema_tokens_sorted_form=51218 over "
    "resolved_toolset_size=223, lines 134/135/151/153); the post-narrowing "
    "average is 19933/74 = 269 (lines 167/169). The digest's FALLBACK_WEIGHT "
    "is 230, the pre-narrowing average, because the pre-narrowing set is the "
    "whole tool surface this artifact re-derives."
)

#: The method, in one paragraph (the artifact's ``method`` member).
METHOD = (
    "Every statically-derivable tool of the registry surface carries a measured "
    "schema weight: the surface is enumerated by calling create_instance_tools() "
    "with the module-global _apply_tool_filter patched to the identity (the "
    "filter is applied inside create_instance_tools at daemon/tools/instance.py), "
    "then adding the six tools the surface does not reach from their own "
    "factories (create_mother_tools -> the five agent_* tools; "
    "create_question_tools -> ask_questions, otherwise gated behind "
    "_is_user_facing_root). Each tool is rendered by "
    "daemon/tools/_schema_registry.py::openai_tool_payloads (the EXACT provider "
    "bytes, house slim-docstring mode) and counted with the frozen formula "
    "estimate_tokens(json.dumps(payload, sort_keys=True, separators=(',',':'))) "
    "using daemon/loader.py::estimate_tokens (tiktoken cl100k_base, offline). "
    "The 283 names of the committed vocabulary are covered 283/283. The only "
    "tools that carry NO weight are the two CALL-TIME families declared in "
    "'unweighable' as FAMILY MARKERS (their member names are not statically "
    "enumerable): the MCP-provided tools (mcp_<server>_<tool>; the server list "
    "is DB/config state read at call time) and the plane_ prefix sweep "
    "(DYNAMIC_TOOL_PREFIXES in daemon/tools/_tool_registry.py). Their members "
    "inherit the 230-token fallback by being ABSENT from 'weights'; the static "
    "registry tools mcp_rpc_* and plane_sync_project are NOT members of those "
    "families and DO carry measured weights. The artifact is produced at "
    "BUILD/COMMIT time by scripts/gen_tool_usage_weights.py; the digest reads "
    "the COMMITTED file and never the live registry (phase3-plan.md 3.3/3.4). "
    "The weight is the tool's PROMPT-SCHEMA SIZE in tokens — the size of the "
    "JSON schema bytes the provider receives — NOT execution cost. Score = "
    "schema weight × calls is a schema-exposure ranking, not a runtime cost "
    "ranking. spawn_instance (1365) outranks read_file (88) regardless of what "
    "either tool costs to run. The stage-time drift report covers the "
    "allow-lists ONLY: tool-weights.json is copied VERBATIM at stage time "
    "(stage.sh:557) and is never re-derived or verified there, so its "
    "freshness is enforced by the committed pytest freshness gate, not by the "
    "stage."
)


# ---------------------------------------------------------------------------
# The numeric manager stand-in (see the module docstring)
# ---------------------------------------------------------------------------


class _Num:
    """A permissive, NUMERIC stand-in for anything a factory touches.

    Every attribute access returns the singleton; every call returns it too.
    It is falsy and empty (so "not found" branches behave like a miss) and it
    converts to 0 — which is the difference from the stock inert manager:
    ``daemon/tools/pok.py`` calls ``int(active_cap)`` on the manager's
    config, and a non-numeric stand-in aborts the build there.
    """

    __slots__ = ()

    def __getattr__(self, name: str):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return _NUM

    def __call__(self, *args, **kwargs):
        return _NUM

    def __getitem__(self, item):
        return _NUM

    def __iter__(self):
        return iter(())

    def __bool__(self) -> bool:
        return False

    def __len__(self) -> int:
        return 0

    def __int__(self) -> int:
        return 0

    def __index__(self) -> int:
        return 0

    def __str__(self) -> str:
        return ""


_NUM = _Num()


class _NumConfig:
    """The config shape the tool factories read at BUILD time."""

    class _Daemon:
        port = 0
        host = "127.0.0.1"

    class _LLM:
        allowed_models: list = []
        model = ""
        base_url = ""

    def __init__(self) -> None:
        self.daemon = _NumConfig._Daemon()
        self.llm = _NumConfig._LLM()

    def __getattr__(self, name: str):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return _NUM


class _NumManager:
    """A manager-shaped object with no database and no live state behind it."""

    def __init__(self) -> None:
        self.config = _NumConfig()
        self.ensemble_config = _NumConfig()
        self.project_store = _NUM
        self._mcp_service = None
        self._instance_repository = _NUM
        self._project_repository = _NUM

    def __getattr__(self, name: str):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return _NUM


# ---------------------------------------------------------------------------
# Surface enumeration
# ---------------------------------------------------------------------------


def build_surface() -> list:
    """Build the FULL static tool surface (every category, unfiltered)."""
    from daemon.tools import instance as inst
    from daemon.tools.agent_mother import create_mother_tools
    from daemon.tools.question_tools import create_question_tools

    manager = _NumManager()

    original_filter = inst._apply_tool_filter
    inst._apply_tool_filter = (
        lambda tools, agent_id, mcp_tool_names=None, version_tag=None: tools
    )
    try:
        tools = list(inst.create_instance_tools(manager, "derive-weights", ""))
    finally:
        inst._apply_tool_filter = original_filter

    # The per-instance factories the surface above does not reach.
    tools.extend(create_mother_tools(manager, "derive-weights"))
    tools.extend(create_question_tools(manager, "derive-weights"))
    return tools


def measure(tool: object) -> int:
    """The schema weight of ONE tool (the frozen formula)."""
    payload = openai_tool_payloads([tool])[0]
    return int(
        estimate_tokens(json.dumps(payload, sort_keys=True, separators=(",", ":")))
    )


def tool_name(tool: object) -> str:
    """The tool's registered name."""
    name = getattr(tool, "name", None)
    if not isinstance(name, str) or not name:
        raise ValueError(f"tool without a name: {tool!r}")
    return name


def derive_weights() -> dict:
    """Derive ``{tool_name: weight}`` for the whole static surface."""
    weights: dict[str, int] = {}
    for tool in build_surface():
        name = tool_name(tool)
        weight = measure(tool)
        previous = weights.get(name)
        if previous is not None and previous != weight:
            raise ValueError(
                f"conflicting weights for {name!r}: {previous} and {weight} "
                "(the same tool name was built twice with different schemas)"
            )
        weights[name] = weight
    return dict(sorted(weights.items()))


# ---------------------------------------------------------------------------
# The vocabulary, the completeness gate, the unweighable families
# ---------------------------------------------------------------------------


def known_tool_names() -> set:
    """The committed vocabulary (the registry's known + dynamic names)."""
    from daemon.tools import _tool_registry as reg

    return set(reg.KNOWN_TOOL_NAMES) | set(reg.DYNAMIC_TOOL_NAMES)


def unweighable_families() -> dict:
    """The CALL-TIME families that carry no static schema to measure.

    The keys are FAMILY MARKERS, not tool names: the member names of both
    families are discovered at call time, so they cannot be enumerated from
    the tree.  A member of either family is simply ABSENT from ``weights``
    and inherits the 230-token fallback.
    """
    from daemon.tools import _tool_registry as reg

    families: dict[str, str] = {
        "mcp_<server>_<tool>": (
            "MCP-provided tool family: the MCP server list is call-time state "
            "(DB/config read when the tools are built), so the tool has NO "
            "static schema to measure and every member inherits the 230-token "
            "fallback. The static registry tools mcp_rpc_* are NOT members of "
            "this family - they carry measured weights."
        ),
    }
    for prefix in sorted(reg.DYNAMIC_TOOL_PREFIXES):
        families[f"{prefix}*"] = (
            f"The {prefix} prefix sweep (DYNAMIC_TOOL_PREFIXES in "
            "daemon/tools/_tool_registry.py): the swept set is call-time state "
            "discovered at runtime, so the tool has NO static schema to measure "
            "and every member inherits the 230-token fallback. A static "
            "registry tool that merely shares the prefix (plane_sync_project) is "
            "NOT a swept member - it carries a measured weight."
        )
    return dict(sorted(families.items()))


def completeness_gate(weights: dict) -> list:
    """Return the vocabulary names that carry NO measured weight."""
    known = known_tool_names()
    return sorted(known - set(weights))


# ---------------------------------------------------------------------------
# The payload
# ---------------------------------------------------------------------------


def _git_sha(path: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
        )
        return out.decode().strip()
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return "unknown"


def build_payload(tree_commit: str | None = None, generated_at: str | None = None) -> dict:
    """Derive the whole artifact payload."""
    weights = derive_weights()
    missing = completeness_gate(weights)
    if missing:
        raise ValueError(
            "the completeness gate FAILED — these vocabulary names carry no "
            "measured weight (build them explicitly or fix the surface "
            f"enumeration): {missing}"
        )
    unknown = sorted(set(weights) - known_tool_names())
    if unknown:
        print(
            "warning: these measured tools are NOT in the committed vocabulary: "
            f"{unknown}",
            file=sys.stderr,
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "method": METHOD,
        "tokenizer": TOKENIZER,
        "formula": FORMULA,
        "fallback_weight": FALLBACK_WEIGHT,
        "fallback_derivation": FALLBACK_DERIVATION,
        "generated_at": generated_at
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_tree": tree_commit or _git_sha(REPO_ROOT),
        "weights": weights,
        "unweighable": unweighable_families(),
    }


# ---------------------------------------------------------------------------
# The writer and the verifier
# ---------------------------------------------------------------------------


def write_artifact(out_path: Path, payload: dict) -> None:
    """Write the artifact with the house's deterministic byte form."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def verify_artifact(out_path: Path, payload: dict) -> int:
    """Compare the COMMITTED artifact against a fresh derivation.

    DRIFT (a semantic difference) warns and exits 1 — the artifact is NOT
    regenerated at build time (stage.sh copies it verbatim and the stage
    drift report covers the allow-lists ONLY), so a stale artifact is a hard
    failure, not a warning.
    A STRUCTURAL problem (the file cannot be read, is not a schema-2
    envelope, or carries a non-positive weight) exits 2.
    """
    try:
        existing = json.loads(out_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"verify: STRUCTURAL — the artifact does not exist: {out_path}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"verify: STRUCTURAL — the artifact is unreadable: {exc}", file=sys.stderr)
        return 2

    if not isinstance(existing, dict):
        print("verify: STRUCTURAL — the artifact is not a JSON object", file=sys.stderr)
        return 2
    if existing.get("schema_version") != SCHEMA_VERSION:
        print(
            f"verify: STRUCTURAL — schema_version is "
            f"{existing.get('schema_version')!r}, expected {SCHEMA_VERSION}",
            file=sys.stderr,
        )
        return 2
    committed_weights = existing.get("weights")
    committed_unweighable = existing.get("unweighable")
    if not isinstance(committed_weights, dict) or not isinstance(committed_unweighable, dict):
        print(
            "verify: STRUCTURAL — 'weights' and 'unweighable' must be JSON objects",
            file=sys.stderr,
        )
        return 2
    bad = [
        name
        for name, value in committed_weights.items()
        if isinstance(value, bool)
        or not isinstance(value, (int, float))
        or int(value) <= 0
    ]
    if bad:
        print(
            f"verify: STRUCTURAL — these weights are not positive integers: {bad}",
            file=sys.stderr,
        )
        return 2

    drift: list[str] = []
    if {k: int(v) for k, v in committed_weights.items()} != payload["weights"]:
        drift.append("weights")
    if {k: str(v) for k, v in committed_unweighable.items()} != payload["unweighable"]:
        drift.append("unweighable")
    if drift:
        print(
            "verify: DRIFT — the committed artifact differs from the freshly "
            f"derived payload in: {', '.join(drift)} (regenerate with --out)",
            file=sys.stderr,
        )
        for member in drift:
            committed = committed_weights if member == "weights" else committed_unweighable
            derived = payload[member]
            for name in sorted(set(committed) - set(derived)):
                print(f"verify:   only in the committed artifact: {member}.{name}", file=sys.stderr)
            for name in sorted(set(derived) - set(committed)):
                print(f"verify:   only in the fresh derivation: {member}.{name}", file=sys.stderr)
            for name in sorted(set(committed) & set(derived)):
                if committed[name] != derived[name]:
                    print(
                        f"verify:   changed: {member}.{name}: "
                        f"{committed[name]!r} -> {derived[name]!r}",
                        file=sys.stderr,
                    )
        return 1
    print(
        f"verify: OK — the committed artifact matches the fresh derivation "
        f"({len(committed_weights)} weights, {len(committed_unweighable)} "
        "unweighable families)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="the artifact JSON path")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="verify the committed artifact against a fresh derivation",
    )
    parser.add_argument(
        "--tree-commit",
        default=None,
        help="override the artifact's source_tree (the sha the measurement ran at)",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="override the artifact's generated_at (for a byte-reproducible rebuild)",
    )
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    try:
        payload = build_payload(args.tree_commit, args.generated_at)
    except Exception as exc:  # noqa: BLE001 — the CLI reports, it never traces
        print(f"error: the derivation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.verify:
        return verify_artifact(out_path, payload)

    write_artifact(out_path, payload)
    weights = payload["weights"]
    print(f"wrote {out_path}")
    print(f"  tools measured      : {len(weights)}")
    print(f"  unweighable families: {len(payload['unweighable'])}")
    print(f"  vocabulary covered  : {len(known_tool_names())}/{len(known_tool_names())}")
    print(f"  weight range        : {min(weights.values())}..{max(weights.values())}")
    print(f"  source_tree         : {payload['source_tree']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
