"""QW0a — deterministic token measurement harness (Phase 0, token-cost-optimization).

This harness is the SINGLE measurement basis for Phase 0. It uses:

* ``json.dumps(..., sort_keys=True, separators=(",", ":"))`` (canonical compact form), and
* ``tiktoken.get_encoding("cl100k_base")`` token counting.

It measures, without contacting any database:

1. Tool-schema tokens per primary role (leader / developer / reviewer / tester).
2. The two docstring-slimming targets (``spawn_instance`` / ``send_message``) in isolation.
3. Context-injection tokens for the three optimised blocks (blueprint, metadata, turn-1 skills).
4. The FC9 baseline budget rule (``growth_tokens <= max(10_000, 0.25 * baseline)`` AND
   ``growth_pct <= 0.25``).

Usage (from the repo root, with the project venv)::

    python tests/benchmarks/measure_tokens.py --baseline     # write phase0_baseline_tokens.json
    python tests/benchmarks/measure_tokens.py --current      # measure now + delta vs baseline

The BASELINE must be captured BEFORE any Phase 0 quick win lands. The same script is
re-run afterwards with ``--current`` to produce empirical per-lever savings.

All fixtures are synthetic and fixed in-module so a baseline and a current run differ
ONLY because of production-code changes, never because of fixture drift.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

# Resolve the repo root from THIS file so the harness works regardless of CWD.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import tiktoken  # noqa: E402  (import after sys.path setup)

_ENCODING = tiktoken.get_encoding("cl100k_base")
_SERIALIZE_KW: dict[str, Any] = {"sort_keys": True, "separators": (",", ":")}

ROLES: tuple[str, ...] = ("leader", "developer", "reviewer", "tester")
TARGET_TOOLS: tuple[str, ...] = ("spawn_instance", "send_message")

#: Every Phase 0 kill switch. ``--baseline`` forces these OFF (legacy
#: behaviour); ``--current`` forces them ON — ambient env cannot skew either.
_PHASE0_SWITCHES: tuple[str, ...] = (
    "ENSEMBLE_SLIM_TOOL_DOCSTRINGS",
    "ENSEMBLE_BASH_COMPACT",
    "ENSEMBLE_BLUEPRINT_PROGRESSIVE",
    "ENSEMBLE_SKILL_DEDUP_TURN1",
    "ENSEMBLE_METADATA_ABSOLUTE_CAP",
    "ENSEMBLE_PROC_LOGS_BOUND",
)

PLAN_DIR = _REPO_ROOT / ".agents" / "shared" / "planning" / "token-cost-optimization"
BASELINE_PATH = PLAN_DIR / "phase0_baseline_tokens.json"
CURRENT_PATH = PLAN_DIR / "phase0_current_tokens.json"


# ---------------------------------------------------------------------------
# Counting helpers
# ---------------------------------------------------------------------------


def canonical_json(obj: Any) -> str:
    """Canonical compact JSON — the single serialization form for all legs."""
    return json.dumps(obj, **_SERIALIZE_KW)


def count_text_tokens(text: str) -> int:
    """Count ``cl100k_base`` tokens in a raw string."""
    return len(_ENCODING.encode(text))


def count_obj_tokens(obj: Any) -> int:
    """Count tokens in an object serialized with the canonical form."""
    return count_text_tokens(canonical_json(obj))


def count_chars(text: str) -> int:
    return len(text)


# ---------------------------------------------------------------------------
# Fixed fixtures (deterministic across runs)
# ---------------------------------------------------------------------------

# A representative ~25k-char blueprint body. The real injected Blueprint block is
# ~25,000 chars / ~6,240 tokens (see investigation.md). We synthesise a body of the
# same order so the before/after delta reflects the production renderer, not fixture
# drift. The paragraph is repeated verbatim; the renderer is the thing under test.
_BP_PARAGRAPH = (
    "## Architecture invariant\n\n"
    "The daemon coordinates lifecycle, repositories, queues and graph assembly. "
    "Every tool factory is bound per instance; schemas are memoised per tool identity. "
    "LangGraph checkpoints normalise through the adapter and retention is bounded. "
    "Pause-first quiescence cancels the in-flight graph task before mutation, and "
    "resume is a DB-only state transition replayed from the last checkpoint. "
    "Repositories retain SQLite compatibility while PostgreSQL is primary. "
    "External sources are isolated by circuit breakers and bounded per-user locks.\n\n"
)


def _blueprint_fixture() -> SimpleNamespace:
    body = (_BP_PARAGRAPH * 90)[:25_000]
    return SimpleNamespace(
        name="Core Architecture",
        kind="core",
        score=1.00,
        content=body,
        file_refs=["daemon/manager.py", "daemon/graph.py"],
    )


def _project_fixture() -> dict[str, Any]:
    """A project dict whose allowlisted metadata blows past the 16,384-char cap.

    The keys mirror the real blueprint-active project's allowlisted families
    (upgrade_policy, plane_workspace_discipline, plugin_*, deferred_key_rotation, ...)
    so QW5's priority shedding is exercised on realistic input.
    """
    big = "operational ruling text; " * 180  # ~4.6k chars per key
    return {
        "id": "measure-project",
        "name": "token-cost-measure",
        "description": "Deterministic fixture for the QW0a harness",
        "metadata": {
            "upgrade_policy": big,
            "plane_workspace_discipline": big,
            "deferred_key_rotation": big,
            "plugin_direction_status": big,
            "plugin_architecture_philosophy": big,
            "plugin_path_model": big,
            "opendesign_decisions": big,
            "ordinary_key_1": "x" * 300,
            "ordinary_key_2": "y" * 300,
        },
    }


# A rendered BM25 skills block where the top-ranked skill is ALSO an auto-load
# skill on turn 1 (the QW4 duplication). The id is the dedup join key.
_DUP_SKILL_ID = "11111111-1111-4111-8111-111111111111"
_OTHER_SKILL_ID = "22222222-2222-4222-8222-222222222222"
_SKILL_BODY = "📋 **Skill: dev-strategy** (id: {sid}, match score: 0.91)\n" + "─" * 30 + "\n" + (
    "Always think in phases. Read the plan before editing. Verify by running tests. "
    "Report what changed and what you ran. " * 40
)
_SKILLS_INJECTION_FIXTURE = (
    "[System Inject] Relevant skills loaded:\n\n"
    + _SKILL_BODY.format(sid=_DUP_SKILL_ID)
    + "\n\n"
    + "📋 **Skill: code-fix** (id: {sid}, match score: 0.61)\n".format(sid=_OTHER_SKILL_ID)
    + "─" * 30
    + "\nA surgical fix is preferred over regeneration. " * 20
    + "\n\nUse `skill_search` tool to find more skills.\n"
)


# ---------------------------------------------------------------------------
# Measurement legs
# ---------------------------------------------------------------------------


def _build_role_payloads(role: str) -> list[dict[str, Any]]:
    """Build one role's tool surface exactly as a graph assembly does."""
    from daemon.tools._schema_registry import openai_tool_payloads
    from daemon.tools.instance import create_instance_tools

    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    tools = create_instance_tools(manager, "token-measure-instance", role)
    return openai_tool_payloads(tools)


def measure_schema_per_role() -> dict[str, int]:
    return {role: count_obj_tokens(_build_role_payloads(role)) for role in ROLES}


def measure_target_tool_schemas() -> dict[str, int]:
    payloads = _build_role_payloads("leader")
    out: dict[str, int] = {}
    for name in TARGET_TOOLS:
        payload = next((p for p in payloads if p.get("function", {}).get("name") == name), None)
        out[name] = count_obj_tokens(payload) if payload is not None else 0
    return out


def measure_docstring_tokens() -> dict[str, int]:
    """Docstring-only token counts (the QW1 lever, in isolation)."""
    from langchain_core.utils.function_calling import convert_to_openai_tool

    from daemon.tools.instance import create_instance_tools

    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    tools = create_instance_tools(manager, "token-measure-instance", "leader")
    out: dict[str, int] = {}
    for name in TARGET_TOOLS:
        tool = next((t for t in tools if getattr(t, "name", "") == name), None)
        if tool is None:
            out[name] = 0
            continue
        desc = convert_to_openai_tool(tool).get("function", {}).get("description", "")
        # Capability detection: the QW1 mode helper does not exist in the
        # BASELINE tree. Same harness, two trees — no forward reference.
        try:
            from daemon.tools._schema_registry import slim_docstrings_enabled

            slim = slim_docstrings_enabled()
        except ImportError:
            slim = True
        if not slim:
            full = getattr(tool, "_full_doc_", None)
            if full:
                desc = full
        out[name] = count_text_tokens(desc)
    return out


def measure_blueprint_block() -> dict[str, int]:
    from daemon.services.context_messages import _build_blueprint_block_text

    # Phase 0 QW3: progressive disclosure only fires for agents that can call
    # blueprint_get; the harness uses an agent meta carrying the category so the
    # compact path (and its savings) is measured.
    agent_meta = SimpleNamespace(
        tools=SimpleNamespace(allow=["blueprint", "blueprint_get"])
    )
    text = _build_blueprint_block_text([_blueprint_fixture()], agent_meta=agent_meta)
    return {"tokens": count_text_tokens(text), "chars": count_chars(text)}


def measure_metadata_section() -> dict[str, int]:
    from daemon.services.context_messages import _format_project_json_section

    text = _format_project_json_section(_project_fixture(), [])
    return {"tokens": count_text_tokens(text), "chars": count_chars(text)}


def measure_skills_turn1() -> dict[str, int]:
    from daemon.services.context_messages import build_skills_message

    injection = _SKILLS_INJECTION_FIXTURE
    # Capability detection: the QW4 helper does not exist in the BASELINE tree.
    # Same harness, two trees — no forward reference in the plan artifact.
    try:
        from daemon.services.skill_identity_dedupe import (
            strip_duplicate_skill_sections,
            turn1_skill_dedup_enabled,
        )

        if turn1_skill_dedup_enabled():
            injection = strip_duplicate_skill_sections(injection, {_DUP_SKILL_ID})
    except ImportError:
        pass
    msg = build_skills_message(injection)
    text = (getattr(msg, "content", "") or "") if msg is not None else ""
    return {"tokens": count_text_tokens(text), "chars": count_chars(text)}


def measure_context_blocks() -> dict[str, dict[str, int]]:
    return {
        "blueprint": measure_blueprint_block(),
        "metadata": measure_metadata_section(),
        "skills_turn1": measure_skills_turn1(),
    }


# ---------------------------------------------------------------------------
# FC9 budget rule
# ---------------------------------------------------------------------------


def fc9_check(baseline_tokens: int, current_tokens: int) -> dict[str, Any]:
    growth = current_tokens - baseline_tokens
    growth_pct = (growth / baseline_tokens) if baseline_tokens else 0.0
    allowed = max(10_000, 0.25 * baseline_tokens)
    passed = growth <= allowed and growth_pct <= 0.25
    return {
        "baseline_tokens": baseline_tokens,
        "current_tokens": current_tokens,
        "growth_tokens": growth,
        "growth_pct": round(growth_pct, 6),
        "allowed_growth_tokens": allowed,
        "pass": bool(passed),
    }


# ---------------------------------------------------------------------------
# Snapshot assembly + CLI
# ---------------------------------------------------------------------------


def measure_all() -> dict[str, Any]:
    schema = measure_schema_per_role()
    return {
        "basis": {
            "encoding": "cl100k_base",
            "serialization": "json.dumps(sort_keys=True, separators=(',', ':'))",
            "tiktoken_version": tiktoken.__version__,
            "python": sys.version.split()[0],
        },
        "schema_tokens_per_role": schema,
        "target_tool_schema_tokens": measure_target_tool_schemas(),
        "docstring_tokens": measure_docstring_tokens(),
        "context_block_tokens": measure_context_blocks(),
        "fc9_per_role": {
            role: fc9_check(schema[role], schema[role]) for role in ROLES
        },
    }


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _print_summary(snapshot: dict[str, Any], label: str) -> None:
    print(f"=== QW0a {label} ===")
    print("schema tokens per role:")
    for role, value in snapshot["schema_tokens_per_role"].items():
        print(f"  {role:<10} {value:>7}")
    print("target tool schema tokens:")
    for name, value in snapshot["target_tool_schema_tokens"].items():
        print(f"  {name:<16} {value:>7}")
    print("docstring tokens:")
    for name, value in snapshot["docstring_tokens"].items():
        print(f"  {name:<16} {value:>7}")
    print("context blocks:")
    for name, value in snapshot["context_block_tokens"].items():
        print(f"  {name:<16} tokens={value['tokens']:>6} chars={value['chars']:>7}")
    print("fc9 (vs itself):", "PASS" if all(v["pass"] for v in snapshot["fc9_per_role"].values()) else "FAIL")


def _print_deltas(base: dict[str, Any], cur: dict[str, Any]) -> None:
    print("=== Phase 0 deltas (baseline -> current) ===")
    print("schema tokens per role:")
    for role in ROLES:
        b = base["schema_tokens_per_role"][role]
        c = cur["schema_tokens_per_role"][role]
        print(f"  {role:<10} {b:>7} -> {c:>7}  delta={c - b:>+7} ({(c - b) / b * 100 if b else 0:+.1f}%)")
    print("target tool schema tokens:")
    for name in TARGET_TOOLS:
        b = base["target_tool_schema_tokens"][name]
        c = cur["target_tool_schema_tokens"][name]
        print(f"  {name:<16} {b:>7} -> {c:>7}  delta={c - b:>+7}")
    print("context blocks (tokens):")
    for name in ("blueprint", "metadata", "skills_turn1"):
        b = base["context_block_tokens"][name]["tokens"]
        c = cur["context_block_tokens"][name]["tokens"]
        print(f"  {name:<16} {b:>7} -> {c:>7}  delta={c - b:>+7}")
    print("FC9 (baseline vs current):")
    for role in ROLES:
        verdict = fc9_check(base["schema_tokens_per_role"][role], cur["schema_tokens_per_role"][role])
        print(f"  {role:<10} growth={verdict['growth_tokens']:>+7} pct={verdict['growth_pct']:+.3f} pass={verdict['pass']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--baseline", action="store_true", help="capture the pre-change baseline")
    group.add_argument("--current", action="store_true", help="measure now and diff vs baseline")
    args = parser.parse_args(argv)

    # WARNING 3/4 (reviewer): guarantee a clean measurement regardless of
    # ambient env. Baseline runs with ALL six switches forced OFF (legacy
    # behaviour); current runs with ALL six forced ON. The payload cache is
    # cleared so a stale cached payload cannot skew the result.
    try:
        from daemon.tools._schema_registry import clear_payload_cache
    except Exception:  # pragma: no cover - defensive
        clear_payload_cache = None
    if clear_payload_cache is not None:
        clear_payload_cache()

    forced = "0" if args.baseline else "1"
    for key in _PHASE0_SWITCHES:
        os.environ[key] = forced
    if clear_payload_cache is not None:
        clear_payload_cache()

    snapshot = measure_all()
    if args.baseline:
        _write(BASELINE_PATH, snapshot)
        _print_summary(snapshot, "BASELINE")
        print(f"baseline written to {BASELINE_PATH}")
        return 0

    _write(CURRENT_PATH, snapshot)
    _print_summary(snapshot, "CURRENT")
    if BASELINE_PATH.exists():
        base = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        _print_deltas(base, snapshot)
        cur_fc9 = {role: fc9_check(base["schema_tokens_per_role"][role], snapshot["schema_tokens_per_role"][role]) for role in ROLES}
        snapshot["fc9_per_role"] = cur_fc9
        _write(CURRENT_PATH, snapshot)
        if not all(v["pass"] for v in cur_fc9.values()):
            print("FC9: FAIL — schema growth exceeded the baseline budget")
            return 2
        print("FC9: PASS")
    else:
        print(f"no baseline at {BASELINE_PATH}; run --baseline first")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
