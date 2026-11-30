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

Phase 1a extension (token-cost-optimization) — T1, TEST-ONLY:

The harness now also measures the 1a blueprint scope-trimming lever:

* per-role ``tools.allow`` loader (plan §8a) — reads ``agents/<role>/meta.json`` literally,
  bracket-named dirs (``developer[v2]`` …) included;
* the COMMITTED REAL 5-blueprint fixture loader, which VERIFIES its sha256 (AC17);
* the REAL task-text corpus loader (manifest order; a missing corpus is reported, never a crash);
* BOTH tokenizers — ``cl100k_base`` AND ``o200k_base`` (AC11) — every figure states its basis;
* the sibling keys ``blueprint_per_role`` / ``blueprint_real_set_per_role`` /
  ``blueprint_fallback_rate`` (AC10) — the committed phase0 JSON shape is NOT changed;
* an OUTPUT-PATH option (AC16 / R2): a normal run NEVER writes into the repo. The
  immutable ``phase0_*.json`` receipts are reachable only via an explicit request
  (``--write-phase0`` / ``--output`` + ``--force``); 1a snapshots land under the NEW
  ``phase1a_*.json`` filenames only when explicitly requested;
* the 7th kill switch ``ENSEMBLE_BLUEPRINT_SCOPE_TRIM`` joins the forced tuple;
* an IMPORT GUARD (AC11): every snapshot stamps the resolved
  ``daemon.services.context_messages.__file__`` and the harness FAILS LOUDLY when that
  path resolves outside the harness tree (the stale main checkout is refused).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import statistics
import sys
import tempfile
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
#: Second encoding (AC11) — every 1a figure states BOTH bases.
_ENCODING_O200K = tiktoken.get_encoding("o200k_base")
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
# Phase 1a — blueprint scope-trimming constants (plan §8, AC10/AC11/AC16/AC17)
# ---------------------------------------------------------------------------

#: M7 — the canonical constants are OWNED by the scoper; the harness imports
#: them instead of re-declaring. A DEFENSIVE fallback keeps this harness
#: runnable against the PRE-1a tree (no scoper module) for baseline re-capture;
#: whenever the scoper IS importable the fallback is asserted equal to it.
_FALLBACK_FLOOR_TOKENS: int = 6
_FALLBACK_FLOOR_CHARS: int = 40
_FALLBACK_SCOPE_ENV: str = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"

try:
    from daemon.services._blueprint_scope import (  # noqa: E402
        BLUEPRINT_SCOPE_ENV as SCOPE_SWITCH,
        FLOOR_CHARS as RULE1_FLOOR_CHARS,
        FLOOR_TOKENS as RULE1_FLOOR_TOKENS,
    )

    _SCOPE_CONSTANTS_SOURCE = "daemon.services._blueprint_scope"
    _SCOPE_CONSTANTS_SELFCHECK: bool | None = (
        RULE1_FLOOR_TOKENS == _FALLBACK_FLOOR_TOKENS
        and RULE1_FLOOR_CHARS == _FALLBACK_FLOOR_CHARS
        and SCOPE_SWITCH == _FALLBACK_SCOPE_ENV
    )
    if not _SCOPE_CONSTANTS_SELFCHECK:
        raise RuntimeError(
            "M7 self-check FAILED: scoper constants diverged from the harness fallback "
            f"(FLOOR_TOKENS={RULE1_FLOOR_TOKENS}, FLOOR_CHARS={RULE1_FLOOR_CHARS}, "
            f"BLUEPRINT_SCOPE_ENV={SCOPE_SWITCH!r})"
        )
except ModuleNotFoundError as exc:
    # PRE-1a tree: ONLY the scoper module itself may be absent. A renamed
    # constant raises ImportError (not caught here) and a broken transitive
    # dependency raises ModuleNotFoundError with a DIFFERENT name — both must
    # propagate instead of being conflated with "pre-1a tree".
    if exc.name not in ("daemon", "daemon.services", "daemon.services._blueprint_scope"):
        raise
    # Use the frozen literals; the self-check is SKIPPED (reported as None).
    SCOPE_SWITCH = _FALLBACK_SCOPE_ENV
    RULE1_FLOOR_TOKENS = _FALLBACK_FLOOR_TOKENS
    RULE1_FLOOR_CHARS = _FALLBACK_FLOOR_CHARS
    _SCOPE_CONSTANTS_SOURCE = "harness fallback (pre-1a tree — scoper not importable)"
    _SCOPE_CONSTANTS_SELFCHECK = None

#: The COMMITTED REAL 5-blueprint fixture (plan §8b). Its sha256 is pinned and
#: VERIFIED on every run — a mismatch is a hard gate failure (AC17).
REAL_SET_FIXTURE_PATH = (
    _REPO_ROOT / "tests" / "benchmarks" / "fixtures" / "blueprints" / "real-matched-set.json"
)
#: Re-pinned to the SCRUBBED fixture (2026-11-30). The pre-scrub value was
#: e5473245…; the scrub is CLOSED, so this pin is final.
REAL_SET_FIXTURE_SHA256 = "1bb0b335a9ca14749594fdf69901bc1cbe9da7bddf91d743bfbbaa219336d8fd"
REAL_SET_FIXTURE_ROWS = 5

#: The COMMITTED task-text corpus manifest (plan §8c). Pinned so the corpus
#: identity — not just its per-entry digests — is part of every receipt.
#: Cycle 2a: header gained `excerpt_semantics`; all 28 .txt texts unchanged.
CORPUS_MANIFEST_SHA256 = "ff950bf041717cc7c480cd1700a3fc2a9ffb9f6f6b6169279f2e53610498f377"

#: The COMMITTED τ-calibration artifact (AC13 (i)). Its sha256 rides every
#: receipt so a calibration drift is visible without re-deriving τ.
#: Re-pinned after the estimator record was corrected (byte-basis divisor-1).
CALIBRATION_SHA256 = "cefdc24d1645efca75c81d6da94ec40d4868133fa931a0a9c338efa8f173f659"
CALIBRATION_PATH = (
    _REPO_ROOT / "tests" / "benchmarks" / "fixtures" / "blueprints" / "scope-trim-calibration.json"
)

#: The synthetic single-blueprint fixture is BYTE-PINNED (AC10) — the harness
#: re-derives the full-verbatim render and asserts its digest every run.
SYNTHETIC_PIN_SHA256 = "6879cd192a8e7bd583ae001af062eab5c90b9ea9e52f7a7e13139a996cb54353"
SYNTHETIC_PIN_CHARS = 25161
SYNTHETIC_PIN_CL100K = 4464

#: The REAL task-text corpus (plan §8c, R4: N >= 20). T1 delivers it; a
#: missing corpus is reported as an EMPTY leg, never a crash.
CORPUS_DIR = _REPO_ROOT / "tests" / "benchmarks" / "fixtures" / "task_texts"
CORPUS_MANIFEST_PATH = CORPUS_DIR / "manifest.json"

#: Receiver population (plan F5): ``agents/*/meta.json`` minus the opt-outs.
AGENTS_DIR = _REPO_ROOT / "agents"
RECEIVER_OPT_OUT: tuple[str, ...] = ("blueprinter", "kb-writer")

def _derive_stale_tree_prefixes() -> tuple[str, ...]:
    """Derive the STALE checkout(s) from THIS tree's own git metadata.

    In a git WORKTREE the ``.git`` entry is a FILE whose content is a single
    ``gitdir:`` pointer into the main checkout's worktree administrative area.
    The MAIN checkout is then three levels up from that gitdir (the admin area
    lives two levels below the main checkout's own git directory, which is one
    level below the main checkout itself).

    In a PLAIN CLONE the ``.git`` entry is a DIRECTORY and there is no sibling
    checkout to be stale — an empty tuple is returned so the guard never flags
    the repository as its own stale sibling.

    No absolute host path is hardcoded: the value is derived, so the harness
    file itself carries no host literal.
    """
    marker = _REPO_ROOT / ".git"
    if not marker.is_file():
        return ()
    try:
        content = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return ()
    if not content.startswith("gitdir:"):
        return ()
    target = content.split(":", 1)[1].strip()
    if not target:
        return ()
    gitdir = Path(target)
    if not gitdir.is_absolute():
        gitdir = (marker.parent / gitdir).resolve()
    try:
        main_checkout = gitdir.parents[2]
    except IndexError:
        return ()
    resolved = str(main_checkout)
    if not resolved or resolved == str(_REPO_ROOT):
        return ()
    return (resolved,)


#: Known STALE trees — the main checkout the venv's editable install points at.
#: The import guard REFUSES to measure them (AC11). The comparison is
#: PATH-COMPONENT aware, so a sibling worktree is never "under" the main
#: checkout. DERIVED from the git metadata, never hardcoded (no host literal
#: lives in this file).
STALE_TREE_PREFIXES: tuple[str, ...] = _derive_stale_tree_prefixes()

#: Plan §4.5 rule 1 — the task-text floor ("< 6 tokens or < 40 chars").
#: M7: FLOOR_TOKENS/FLOOR_CHARS are imported from the scoper above (with a
#: defensive pre-1a fallback); no re-declaration here.

#: AC13 band — the ceiling and the denominator, o200k_base, on the REAL fixture.
BAND_CEILING_O200K = 3452
BAND_DENOMINATOR_O200K = 6905

#: 1a snapshot filenames (R2) — the phase0 receipts stay IMMUTABLE.
PHASE1A_BASELINE_PATH = PLAN_DIR / "phase1a_baseline_tokens.json"
PHASE1A_CURRENT_PATH = PLAN_DIR / "phase1a_current_tokens.json"

#: The committed phase0 JSON shape (AC10) — unchanged by 1a. ``--write-phase0``
#: writes ONLY these keys so a regenerated receipt stays byte-comparable.
_PHASE0_SHAPE_KEYS: tuple[str, ...] = (
    "basis",
    "schema_tokens_per_role",
    "target_tool_schema_tokens",
    "docstring_tokens",
    "context_block_tokens",
    "fc9_per_role",
)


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
# Phase 1a helpers — digests, both encodings, env fencing
# ---------------------------------------------------------------------------


def count_text_tokens_o200k(text: str) -> int:
    """Count ``o200k_base`` tokens in a raw string (AC11 — the second basis)."""
    return len(_ENCODING_O200K.encode(text))


def sha256_text(text: str) -> str:
    """sha256 of a string's UTF-8 bytes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    """sha256 of a file's bytes (streamed — the fixture is ~34 kB, so this is cheap)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def token_block(text: str) -> dict[str, Any]:
    """A rendered-text figure carrying BOTH encodings plus its digest."""
    return {
        "cl100k_base": {"tokens": count_text_tokens(text), "chars": count_chars(text)},
        "o200k_base": {"tokens": count_text_tokens_o200k(text), "chars": count_chars(text)},
        "sha256": sha256_text(text),
    }


@contextlib.contextmanager
def env_state(**values: str) -> Any:
    """Temporarily set env vars, restoring the previous state EXACTLY."""
    previous = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            os.environ[key] = value
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class ImportGuardError(RuntimeError):
    """The measured tree is not the harness tree (AC11)."""


class FixtureIntegrityError(RuntimeError):
    """A committed fixture failed its sha256 / shape check (AC17)."""


def resolve_context_messages_file() -> str:
    """The RESOLVED path of the daemon module this harness would measure."""
    import daemon.services.context_messages as context_messages

    return str(Path(context_messages.__file__).resolve())


def assert_import_guard(expected_prefix: Path, stale_prefixes: tuple[str, ...]) -> str:
    """AC11 — assert the measured tree IS the harness tree.

    Fails loudly (the caller turns this into a non-zero exit) when the resolved
    ``daemon.services.context_messages.__file__`` falls outside the harness tree
    or lands in a known STALE checkout (the main checkout whose venv editable
    install wins when ``sys.path`` is not fixed up).
    """
    resolved = resolve_context_messages_file()
    resolved_path = Path(resolved).resolve()
    prefix_path = Path(expected_prefix).resolve()
    # The STALE diagnosis comes FIRST: when the import lands in the main
    # checkout that is the precise cause, and it is the message the AC11 trap
    # probe looks for. Both checks refuse the same way (exit 3).
    for stale in stale_prefixes:
        stale_path = Path(stale).resolve()
        if resolved_path.is_relative_to(stale_path):
            raise ImportGuardError(
                f"daemon.services.context_messages resolved to the STALE tree {resolved!r} "
                f"(stale prefix {stale_path!r}) — refusing to measure the stale main checkout."
            )
    if not resolved_path.is_relative_to(prefix_path):
        raise ImportGuardError(
            f"daemon.services.context_messages resolved to {resolved!r}, which is NOT under "
            f"the harness tree {prefix_path!r} — you are measuring a DIFFERENT tree than the "
            f"harness you invoked (run the worktree copy of the harness)."
        )
    return resolved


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
# Phase 1a legs — receivers, fixtures, corpus, scope rendering
# ---------------------------------------------------------------------------


def classify_capability(allow: Any) -> str:
    """Classify a role by the ``blueprint_get`` gate (plan §4.5 rule 7).

    ``tool_bearing``     — the gate says the role CAN call ``blueprint_get``.
    ``tool_less``        — the gate says it cannot (the scannable population).
    ``capability_ambiguous`` — ``tools.allow`` is empty or absent, so the runtime
    grants EVERY tool; the gate's answer is not trustworthy ⇒ never scoped.
    """
    if not isinstance(allow, list) or not allow:
        return "capability_ambiguous"
    lowered = {str(item).lower() for item in allow}
    if "blueprint" in lowered or "blueprint_get" in lowered:
        return "tool_bearing"
    return "tool_less"


def load_receivers() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Enumerate ``agents/*/meta.json`` and read each role's ``tools.allow``.

    Plan §8(a): bracket-named directories (``developer[v2]``, ``planner[v2]``,
    ``approver[v2]``, ``reviewer[v2]``, ``tidier[v2]``) are read LITERALLY, so
    base-vs-versioned drift stays visible as a measurement difference (§12 S3).
    Directories starting with ``_`` are skipped (internal/template agents).
    """
    roles: dict[str, dict[str, Any]] = {}
    without_meta: list[str] = []
    for entry in sorted(AGENTS_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith("_"):
            continue
        meta_path = entry / "meta.json"
        if not meta_path.exists():
            without_meta.append(entry.name)
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tools = meta.get("tools")
        allow: Any = None
        if isinstance(tools, dict):
            allow = tools.get("allow")
        elif isinstance(tools, list):
            allow = tools
        roles[entry.name] = {
            "role": entry.name,
            "tools_allow": list(allow) if isinstance(allow, list) else None,
            "tools_allow_count": len(allow) if isinstance(allow, list) else 0,
            "capability": classify_capability(allow),
        }
    opted_out = sorted(name for name in roles if name in RECEIVER_OPT_OUT)
    for name in opted_out:
        roles.pop(name)

    capabilities = [info["capability"] for info in roles.values()]
    summary = {
        "enumeration": "agents/*/meta.json — directories starting with '_' skipped",
        "meta_files_on_disk": len(list(AGENTS_DIR.glob("*/meta.json"))),
        "non_underscore_roles": len(roles) + len(opted_out),
        "opted_out": opted_out,
        "receivers": len(roles),
        "tool_bearing": capabilities.count("tool_bearing"),
        "tool_less": capabilities.count("tool_less"),
        "capability_ambiguous": capabilities.count("capability_ambiguous"),
        "roles_without_meta": without_meta,
    }
    return roles, summary


def load_real_set_fixture() -> tuple[list[Any], dict[str, Any]]:
    """Load + VERIFY the committed REAL 5-blueprint fixture (plan §8b, AC17).

    The sha256 is checked BEFORE the rows are used — a mismatch is a hard
    failure, never a silently-truncated measurement.
    """
    path = REAL_SET_FIXTURE_PATH
    if not path.exists():
        raise FixtureIntegrityError(f"real-set fixture missing: {path}")
    actual = sha256_file(path)
    if actual != REAL_SET_FIXTURE_SHA256:
        raise FixtureIntegrityError(
            f"real-set fixture sha256 mismatch: expected {REAL_SET_FIXTURE_SHA256}, "
            f"got {actual} ({path})"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    provenance = data.get("_provenance") or {}
    rows = data.get("blueprints") or data.get("rows") or []
    if len(rows) != REAL_SET_FIXTURE_ROWS:
        raise FixtureIntegrityError(
            f"real-set fixture row_count != {REAL_SET_FIXTURE_ROWS}: got {len(rows)}"
        )
    matched: list[Any] = []
    for row in rows:
        matched.append(
            SimpleNamespace(
                id=row.get("id"),
                slug=row.get("slug"),
                name=row.get("name"),
                kind=row.get("kind"),
                score=float(row.get("matched_score", 0.0)),
                content=row.get("content") or "",
                file_refs=list(row.get("file_refs") or []),
                tags=row.get("tags") or [],
            )
        )
    info = {
        "path": str(path),
        "sha256": actual,
        "sha256_expected": REAL_SET_FIXTURE_SHA256,
        "sha256_verified": True,
        "row_count": len(rows),
        "bytes": path.stat().st_size,
        "export_time": provenance.get("export_time"),
        "source_ref": provenance.get("source_ref"),
        "scrub": provenance.get("scrub"),
        "content_chars_total": sum(len(item.content) for item in matched),
        "names": [item.name for item in matched],
        "scores": [item.score for item in matched],
        "kinds": [item.kind for item in matched],
    }
    return matched, info


def load_corpus() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load the REAL task-text corpus in MANIFEST ORDER (plan §8c).

    A missing corpus directory is NOT an error: the leg is reported as empty
    with an explicit note. Per-entry sha256/chars are re-derived and any
    mismatch is surfaced (the corpus is committed, so a mismatch means drift).
    """
    if not CORPUS_MANIFEST_PATH.exists():
        return [], {
            "present": False,
            "path": str(CORPUS_DIR),
            "manifest": str(CORPUS_MANIFEST_PATH),
            "entries": 0,
            "note": "corpus fixture not present — the corpus leg is EMPTY (no crash)",
            "digest_mismatches": [],
            "char_mismatches": [],
            "missing_files": [],
        }
    manifest_bytes = CORPUS_MANIFEST_PATH.read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest_sha != CORPUS_MANIFEST_SHA256:
        raise FixtureIntegrityError(
            f"corpus manifest sha256 mismatch: expected {CORPUS_MANIFEST_SHA256}, "
            f"got {manifest_sha} ({CORPUS_MANIFEST_PATH})"
        )
    manifest = json.loads(manifest_bytes)
    entries = manifest.get("entries") or []
    loaded: list[dict[str, Any]] = []
    digest_mismatches: list[dict[str, Any]] = []
    char_mismatches: list[dict[str, Any]] = []
    missing_files: list[str] = []
    for entry in entries:
        file_name = str(entry.get("file") or "")
        text_path = CORPUS_DIR / file_name
        if text_path.exists():
            text = text_path.read_text(encoding="utf-8")
        else:
            text = ""
            missing_files.append(file_name)
        actual_sha = sha256_text(text)
        expected_sha = entry.get("sha256")
        if expected_sha and actual_sha != expected_sha:
            digest_mismatches.append(
                {"id": entry.get("id"), "expected": expected_sha, "actual": actual_sha}
            )
        expected_chars = entry.get("chars")
        if isinstance(expected_chars, int) and len(text) != expected_chars:
            char_mismatches.append(
                {"id": entry.get("id"), "expected": expected_chars, "actual": len(text)}
            )
        loaded.append(
            {
                "id": entry.get("id"),
                "file": file_name,
                "source_path": entry.get("source_path"),
                "source_kind": entry.get("source_kind"),
                "chars": len(text),
                "sha256": actual_sha,
                "scrub_hits": entry.get("scrub_hits"),
                "whitespace_tokens": len(text.split()),
                "text": text,
            }
        )
    return loaded, {
        "present": True,
        "path": str(CORPUS_DIR),
        "manifest": str(CORPUS_MANIFEST_PATH),
        "manifest_sha256": manifest_sha,
        "manifest_version": manifest.get("version"),
        "entries": len(loaded),
        "ids_in_manifest_order": [item["id"] for item in loaded],
        "note": "",
        "digest_mismatches": digest_mismatches,
        "char_mismatches": char_mismatches,
        "missing_files": missing_files,
    }


def render_blueprint_block(
    matched: list[Any], agent_meta: Any, user_query: str | None = None
) -> tuple[str, bool]:
    """Render the blueprint block; returns ``(text, scoped_kwarg_accepted)``.

    The seam contract (T3) adds an optional ``user_query`` kwarg that carries the
    task text into the scoper. Pre-1a the kwarg does NOT exist, so the call MUST
    be defensive: a ``TypeError`` naming ``user_query`` falls back to the legacy
    2-arg call (fail-open — today\'s full block). Any OTHER ``TypeError`` is a real
    bug and is re-raised rather than masked.
    """
    from daemon.services.context_messages import _build_blueprint_block_text

    if user_query is None:
        return _build_blueprint_block_text(matched, agent_meta=agent_meta), False
    try:
        return (
            _build_blueprint_block_text(matched, agent_meta=agent_meta, user_query=user_query),
            True,
        )
    except TypeError as exc:
        if "user_query" not in str(exc):
            raise
        return _build_blueprint_block_text(matched, agent_meta=agent_meta), False


def _agent_meta_for(info: dict[str, Any]) -> SimpleNamespace:
    """A renderer-compatible ``agent_meta`` carrying the role\'s ``tools.allow``."""
    allow = info.get("tools_allow")
    return SimpleNamespace(
        tools=SimpleNamespace(allow=list(allow) if isinstance(allow, list) else None)
    )


def measure_synthetic_pin() -> dict[str, Any]:
    """Re-derive the synthetic FULL-VERBATIM render and assert its byte-pin (AC10)."""
    with env_state(ENSEMBLE_BLUEPRINT_PROGRESSIVE="0", **{SCOPE_SWITCH: "0"}):
        text, _ = render_blueprint_block([_blueprint_fixture()], _agent_meta_for({}), None)
    block = token_block(text)
    passed = (
        block["sha256"] == SYNTHETIC_PIN_SHA256
        and block["cl100k_base"]["chars"] == SYNTHETIC_PIN_CHARS
        and block["cl100k_base"]["tokens"] == SYNTHETIC_PIN_CL100K
    )
    return {
        "expected_sha256": SYNTHETIC_PIN_SHA256,
        "actual_sha256": block["sha256"],
        "expected_chars": SYNTHETIC_PIN_CHARS,
        "actual_chars": block["cl100k_base"]["chars"],
        "expected_cl100k_base_tokens": SYNTHETIC_PIN_CL100K,
        "actual_cl100k_base_tokens": block["cl100k_base"]["tokens"],
        "actual_o200k_base_tokens": block["o200k_base"]["tokens"],
        "render": "full verbatim (ENSEMBLE_BLUEPRINT_PROGRESSIVE=0, scope switch off)",
        "passed": bool(passed),
    }


def measure_blueprint_per_role(
    matched: list[Any],
    receivers: dict[str, dict[str, Any]],
    scope_query: str,
    progressive: str = "1",
) -> dict[str, Any]:
    """Per-role blueprint block, BOTH scope states x BOTH tokenizers.

    ``scope_off`` renders with the scope switch OFF (today\'s block); ``scope_on``
    renders with the scope switch ON and the task text handed to the seam.
    """
    out: dict[str, Any] = {}
    for role, info in receivers.items():
        meta = _agent_meta_for(info)
        legs: dict[str, Any] = {}
        for state, flag in (("scope_off", "0"), ("scope_on", "1")):
            with env_state(SCOPE_SWITCH=flag, ENSEMBLE_BLUEPRINT_PROGRESSIVE=progressive):
                text, kwarg_accepted = render_blueprint_block(
                    matched,
                    meta,
                    user_query=(scope_query if state == "scope_on" else None),
                )
            legs[state] = token_block(text)
            legs[state]["scoped_kwarg_accepted"] = kwarg_accepted
        out[role] = {
            "role": role,
            "capability": info["capability"],
            "scoped_applicable": info["capability"] == "tool_less",
            "tools_allow_count": info["tools_allow_count"],
            "tools_allow": info["tools_allow"],
            "scope_off": legs["scope_off"],
            "scope_on": legs["scope_on"],
            "scope_on_equals_scope_off": legs["scope_on"]["sha256"] == legs["scope_off"]["sha256"],
            "delta_cl100k_base": (
                legs["scope_on"]["cl100k_base"]["tokens"] - legs["scope_off"]["cl100k_base"]["tokens"]
            ),
            "delta_o200k_base": (
                legs["scope_on"]["o200k_base"]["tokens"] - legs["scope_off"]["o200k_base"]["tokens"]
            ),
        }
    return out


def _stats(values: list[int]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "mean": None, "median": None, "worst": None, "best": None}
    return {
        "count": len(values),
        "mean": round(sum(values) / len(values), 3),
        "median": statistics.median(values),
        "worst": max(values),
        "best": min(values),
    }


def measure_blueprint_fallback_rate(
    matched: list[Any],
    receivers: dict[str, dict[str, Any]],
    corpus_entries: list[dict[str, Any]],
    corpus_meta: dict[str, Any],
    real_set_info: dict[str, Any],
    progressive: str = "1",
) -> dict[str, Any]:
    """Fallback rate over the REAL corpus (plan §8c / §4.5).

    A corpus text FALLS BACK when the scoped render is byte-identical to today\'s
    full verbatim block — that is the observable consequence of ANY §4.5 rule
    firing (rules 2, 3, 4, 6, 8 all return the full block). Rule 1 (the floor)
    and rule 7 (capability ambiguity) are additionally attributed directly,
    because they are decidable without the scoper.
    """
    # The full-verbatim reference: scope OFF renders today\'s block and is
    # query-independent, so it is rendered once.
    with env_state(SCOPE_SWITCH="0", ENSEMBLE_BLUEPRINT_PROGRESSIVE=progressive):
        full_text, _ = render_blueprint_block(matched, _agent_meta_for({}), None)
    full_block = token_block(full_text)

    below_floor = [
        entry["id"]
        for entry in corpus_entries
        if entry["chars"] < RULE1_FLOOR_CHARS
        or entry["whitespace_tokens"] < RULE1_FLOOR_TOKENS
    ]

    per_role: dict[str, Any] = {}
    for role, info in receivers.items():
        capability = info["capability"]
        if capability == "tool_bearing":
            per_role[role] = {
                "role": role,
                "capability": capability,
                "scoped_applicable": False,
                "corpus_size": len(corpus_entries),
                "fallback_count": None,
                "fallback_rate": None,
                "note": "tool-bearing roles are never scoped (plan §4.7) — excluded from the fallback denominator",
            }
            continue
        if capability == "capability_ambiguous":
            per_role[role] = {
                "role": role,
                "capability": capability,
                "scoped_applicable": False,
                "corpus_size": len(corpus_entries),
                "fallback_count": len(corpus_entries),
                "fallback_rate": 1.0 if corpus_entries else None,
                "rule1_fallback_count": 0,
                "rule7_fallback_count": len(corpus_entries),
                "note": "capability ambiguous (tools.allow empty/absent) ⇒ plan §4.5 rule 7 ⇒ never scoped",
            }
            continue

        meta = _agent_meta_for(info)
        fallback_count = 0
        o200k_tokens: list[int] = []
        cl100k_tokens: list[int] = []
        for entry in corpus_entries:
            with env_state(SCOPE_SWITCH="1", ENSEMBLE_BLUEPRINT_PROGRESSIVE=progressive):
                scoped_text, _ = render_blueprint_block(
                    matched, meta, user_query=entry["text"]
                )
            if scoped_text == full_text:
                fallback_count += 1
            o200k_tokens.append(count_text_tokens_o200k(scoped_text))
            cl100k_tokens.append(count_text_tokens(scoped_text))
        size = len(corpus_entries)
        per_role[role] = {
            "role": role,
            "capability": capability,
            "scoped_applicable": True,
            "corpus_size": size,
            "fallback_count": fallback_count,
            "fallback_rate": (fallback_count / size) if size else None,
            "rule1_fallback_count": len(below_floor),
            "rule7_fallback_count": 0,
            "scoped_tokens_o200k_base": _stats(o200k_tokens),
            "scoped_tokens_cl100k_base": _stats(cl100k_tokens),
            "full_block_o200k_base_tokens": full_block["o200k_base"]["tokens"],
            "full_block_cl100k_base_tokens": full_block["cl100k_base"]["tokens"],
            "worst_case_is_full_block": bool(o200k_tokens) and max(o200k_tokens)
            == full_block["o200k_base"]["tokens"],
        }

    eligible = [row for row in per_role.values() if row.get("scoped_applicable")]
    if eligible and corpus_entries:
        first = eligible[0]
        identical = len({row["fallback_count"] for row in eligible}) == 1 and len(
            {row["fallback_rate"] for row in eligible}
        ) == 1
        aggregate = {
            "eligible_roles": len(eligible),
            "corpus_size": len(corpus_entries),
            "fallback_count": first["fallback_count"],
            "fallback_rate": first["fallback_rate"],
            "roles_identical": identical,
            "rule1_fallback_count": len(below_floor),
            "scoped_tokens_o200k_base": first["scoped_tokens_o200k_base"],
            "scoped_tokens_cl100k_base": first["scoped_tokens_cl100k_base"],
            "full_block_o200k_base_tokens": full_block["o200k_base"]["tokens"],
            "full_block_cl100k_base_tokens": full_block["cl100k_base"]["tokens"],
            "band_ceiling_o200k_base": BAND_CEILING_O200K,
            "band_denominator_o200k_base": BAND_DENOMINATOR_O200K,
            "band_mean_within_ceiling": bool(
                first["scoped_tokens_o200k_base"]["mean"] is not None
                and first["scoped_tokens_o200k_base"]["mean"] <= BAND_CEILING_O200K
            ),
            "mean_reduction_vs_full_block_pct": (
                round(
                    100.0
                    * (
                        1.0
                        - first["scoped_tokens_o200k_base"]["mean"]
                        / full_block["o200k_base"]["tokens"]
                    ),
                    3,
                )
                if first["scoped_tokens_o200k_base"]["mean"] is not None
                else None
            ),
        }
    else:
        aggregate = {
            "eligible_roles": len(eligible),
            "corpus_size": len(corpus_entries),
            "fallback_count": None,
            "fallback_rate": None,
            "note": "no corpus entries — the fallback leg is EMPTY",
        }

    ambiguous = sorted(
        role for role, row in per_role.items() if row["capability"] == "capability_ambiguous"
    )
    return {
        "corpus": corpus_meta,
        "real_set_fixture": {
            "path": real_set_info.get("path"),
            "sha256": real_set_info.get("sha256"),
            "sha256_verified": real_set_info.get("sha256_verified"),
            "row_count": real_set_info.get("row_count"),
        },
        "rules_evaluated": [
            "rule1_task_text_floor",
            "rule7_capability_ambiguous",
        ],
        "rules_attributed_via_block_identity": [
            "rule2_zero_paragraphs_over_tau",
            "rule3_scoped_not_smaller_than_full",
            "rule4_exception_fail_open",
            "rule6_zero_contribution",
            "rule8_oversized_retained_paragraph",
        ],
        "rule1_floor": {
            "floor_tokens": RULE1_FLOOR_TOKENS,
            "floor_chars": RULE1_FLOOR_CHARS,
            "tokenizer": "whitespace_split",
            "texts_below_floor": len(below_floor),
            "text_ids_below_floor": below_floor,
        },
        "ambiguous_roles": ambiguous,
        "per_role": per_role,
        "aggregate": aggregate,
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


def _default_scope_query() -> tuple[str, str]:
    """M9/R2 — the DEFINED, REPRODUCIBLE default scope-seam task text.

    CHOICE: the manifest's FIRST entry (``task-01``). It is deterministic under
    committed manifest order, carries a pinned sha256/chars, and is independent
    of ambient state — so every receipt states exactly which text it measured.
    Overrides (``--scope-query`` / ``--scope-query-file``) still win.
    """
    entries, _ = load_corpus()
    if entries:
        return entries[0]["text"], f"corpus[0] ({entries[0].get('id')})"
    return "", "empty (no corpus) — rule 1 floor ⇒ full block"


def measure_all(
    *,
    scope_query: str | None = None,
    scope_query_source: str | None = None,
    blueprint_legs_progressive: str = "1",
    corpus_limit: int = 0,
    context_messages_file: str = "",
    import_guard_prefix: str = "",
    stale_prefixes: tuple[str, ...] = (),
    mode: str = "current",
    payload_cache_cleared: bool = False,
) -> dict[str, Any]:
    if scope_query is None:
        resolved_query, resolved_source = _default_scope_query()
        scope_query = resolved_query
        if scope_query_source is None:
            scope_query_source = resolved_source
    if scope_query_source is None:
        scope_query_source = "explicit --scope-query"
    schema = measure_schema_per_role()
    snapshot: dict[str, Any] = {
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

    # ---- Phase 1a sibling legs (AC10 — additive; the phase0 shape is intact) --
    receivers, receiver_summary = load_receivers()
    real_set, real_set_info = load_real_set_fixture()
    corpus_entries, corpus_meta = load_corpus()
    if corpus_limit and len(corpus_entries) > corpus_limit:
        corpus_meta = dict(corpus_meta)
        corpus_meta["entries_truncated_to"] = corpus_limit
        corpus_meta["note"] = (
            f"corpus truncated to the first {corpus_limit} entries (--corpus-limit)"
        )
        corpus_entries = corpus_entries[:corpus_limit]

    synthetic_pin = measure_synthetic_pin()
    blueprint_per_role = measure_blueprint_per_role(
        [_blueprint_fixture()],
        receivers,
        scope_query,
        progressive=blueprint_legs_progressive,
    )
    blueprint_real_set_per_role = measure_blueprint_per_role(
        real_set,
        receivers,
        scope_query,
        progressive=blueprint_legs_progressive,
    )
    fallback_rate = measure_blueprint_fallback_rate(
        real_set,
        receivers,
        corpus_entries,
        corpus_meta,
        real_set_info,
        progressive=blueprint_legs_progressive,
    )

    snapshot["basis_1a"] = {
        "encodings": ["cl100k_base", "o200k_base"],
        "primary_encoding": "cl100k_base",
        "serialization": "json.dumps(sort_keys=True, separators=(',', ':'))",
        "tiktoken_version": tiktoken.__version__,
        "python": sys.version.split()[0],
        # AC11 (leader ruling): stamp the REPO-RELATIVE module path + the SHA256
        # of the ACTUAL resolved file under test + a worktree boolean. No
        # absolute host path is written; runtime assert_import_guard is the proof.
        "context_messages_module_path": "daemon/services/context_messages.py",
        "context_messages_sha256": (
            sha256_file(Path(context_messages_file)) if context_messages_file else None
        ),
        "tree_under_test_is_worktree": (_REPO_ROOT / ".git").is_file(),
        "import_guard_passed": True,
        "mode": mode,
        "blueprint_legs_progressive": blueprint_legs_progressive,
        "scope_switch": SCOPE_SWITCH,
        "scope_query_source": scope_query_source,
        "scope_query_sha256": sha256_text(scope_query),
        "scope_query_chars": len(scope_query),
        "payload_cache_cleared": payload_cache_cleared,
        "scope_constants_source": _SCOPE_CONSTANTS_SOURCE,
        "scope_constants_imported": ["BLUEPRINT_SCOPE_ENV", "FLOOR_TOKENS", "FLOOR_CHARS"],
        "scope_constants_selfcheck": _SCOPE_CONSTANTS_SELFCHECK,
        "fixture_sha256": REAL_SET_FIXTURE_SHA256,
        "corpus_manifest_sha256": CORPUS_MANIFEST_SHA256,
        "calibration_sha256": CALIBRATION_SHA256,
        "forced_switches": {
            key: os.environ.get(key) for key in _PHASE0_SWITCHES + (SCOPE_SWITCH,)
        },
    }
    snapshot["blueprint_receivers"] = receiver_summary
    snapshot["blueprint_synthetic_pin"] = synthetic_pin
    snapshot["blueprint_real_set_fixture"] = real_set_info
    snapshot["blueprint_per_role"] = blueprint_per_role
    snapshot["blueprint_real_set_per_role"] = blueprint_real_set_per_role
    snapshot["blueprint_fallback_rate"] = fallback_rate
    return snapshot


def _write(path: Path, payload: dict[str, Any]) -> None:
    """Write a receipt ATOMICALLY — a failed write never corrupts a receipt.

    The temp file lives in the target's own directory so ``os.replace`` is a
    same-filesystem atomic rename (and inherits the directory's permissions).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    # Preserve the target's mode when it exists; mkstemp would otherwise leave
    # the receipt 0600 (owner-only) where the committed receipts are 0644.
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        mode = 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# M9 — the SINGLE receipt slimming transform (writer AND --slim-existing)
# ---------------------------------------------------------------------------

#: Emperor condition 1 — the snapshot OUTPUT carries no base host literal.
#: Absolute host paths, host:port literals and canonical UUID shapes are
#: replaced by placeholders. MEASUREMENT CONTENT IS NEVER TOUCHED: a digest is
#: 64 hex chars with NO hyphen/colon (so it matches none of the rules below)
#: and every measured figure is a NUMBER, not a string.
_TREE_ROOT_PLACEHOLDER = "<tree-root>"
_PORT_PLACEHOLDER = "<port>"
_UUID_PLACEHOLDER = "<uuid>"

#: An absolute host path, whole-string or embedded. The host ROOT (plus the
#: user directory for /home and /Users) is what gets replaced; the repo-relative
#: tail is kept so the receipt stays auditable AND the user name never leaks.
_ABSOLUTE_PATH_RE = re.compile(
    r"(?<![\w~/])(?P<root>/(?:home|Users)(?:/[A-Za-z0-9_.~\-]+)?|/tmp|/root)"
    r"(?P<tail>(?:/[A-Za-z0-9_.~\-]+)*)"
)

#: ``host:port`` — the host MUST carry a dot (FQDN/IP) or be ``localhost``, so
#: an ISO timestamp (``2026-11-30T02:59:58.067219+00:00``) can NEVER match:
#: it has no dotted host followed by a colon.
_HOST_PORT_RE = re.compile(
    r"(?<![\w\-])((?:[A-Za-z0-9\-_]+\.)+[A-Za-z0-9\-_]+|localhost):(\d{2,5})(?![\w.])"
)

#: The canonical UUID shape (8-4-4-4-12 hex). A 64-hex sha256 has NO hyphens,
#: so it can never match this — every digest survives untouched.
_UUID_RE = re.compile(
    r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-"
    r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}(?![0-9A-Fa-f-])"
)


def _redact_host_literals(text: str) -> str:
    """Redact absolute host paths, host:port literals and UUID shapes.

    The ONLY string-level scrubber. It never touches a measured NUMBER (numbers
    are not strings) nor a digest (a digest has no hyphen, no colon and no
    dotted host, so it matches none of the three rules).
    """
    root = str(_REPO_ROOT)
    if text == root:
        text = _TREE_ROOT_PLACEHOLDER
    elif text.startswith(root + os.sep):
        text = _TREE_ROOT_PLACEHOLDER + text[len(root) :]
    for stale in STALE_TREE_PREFIXES:
        if text == stale:
            text = _TREE_ROOT_PLACEHOLDER
        elif text.startswith(stale + os.sep):
            text = _TREE_ROOT_PLACEHOLDER + text[len(stale) :]
    # Any remaining absolute host path (embedded in prose, or from a tree the
    # harness does not live in) — collapse the host ROOT, keep the tail.
    text = _ABSOLUTE_PATH_RE.sub(
        lambda match: _TREE_ROOT_PLACEHOLDER + match.group("tail"), text
    )
    text = _HOST_PORT_RE.sub(_PORT_PLACEHOLDER, text)
    text = _UUID_RE.sub(_UUID_PLACEHOLDER, text)
    return text


def _scrub_host_paths(obj: Any) -> Any:
    """Redact base host literals in a snapshot — the receipt carries SHAPE.

    Emperor class a/b: the receipt set must contain ZERO absolute host paths.
    The import guard's runtime assertion (``assert_import_guard``) is the real
    evidence; the receipt only records the placeholder-shaped result.
    """
    if isinstance(obj, str):
        return _redact_host_literals(obj)
    if isinstance(obj, dict):
        return {key: _scrub_host_paths(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_scrub_host_paths(value) for value in obj]
    return obj


def slim_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """M9 — slim a 1a snapshot. ONE function for the writer and --slim-existing.

    DROP (redundant arrays):
      * ``blueprint_per_role[*].tools_allow`` and
        ``blueprint_real_set_per_role[*].tools_allow`` — duplicated per role
        across both maps; ``capability`` + ``tools_allow_count`` retain the signal.
      * ``blueprint_fallback_rate.corpus.ids_in_manifest_order`` — the ``entries``
        count and the pinned manifest sha256 retain the corpus identity.

    RETAIN: basis + provenance + import guard; per-role role/capability/
    scope_off/scope_on tokens+chars+sha256 for BOTH bases + the delta; the
    fallback/band aggregates incl. the per-corpus-text aggregates; the
    fixture/corpus/calibration sha256s; FC9 + the byte-identical phase0 keys.
    """
    slim = json.loads(canonical_json(snapshot))  # deep copy via canonical form
    for key in ("blueprint_per_role", "blueprint_real_set_per_role"):
        for row in (slim.get(key) or {}).values():
            row.pop("tools_allow", None)
    corpus = (slim.get("blueprint_fallback_rate") or {}).get("corpus")
    if isinstance(corpus, dict):
        corpus.pop("ids_in_manifest_order", None)
    return _scrub_host_paths(slim)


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


def _print_1a_summary(snapshot: dict[str, Any], label: str) -> None:
    """Print the Phase 1a legs — every figure states its tokenizer basis."""
    basis = snapshot.get("basis_1a", {})
    print(f"=== Phase 1a {label} ===")
    print(
        "import guard:",
        "PASS" if basis.get("import_guard_passed") else "FAIL",
        f" module={basis.get('context_messages_module_path')}",
        f" sha256={basis.get('context_messages_sha256')}",
        f" is_worktree={basis.get('tree_under_test_is_worktree')}",
    )
    pin = snapshot.get("blueprint_synthetic_pin", {})
    print(
        "synthetic full-verbatim pin:",
        "PASS" if pin.get("passed") else "FAIL",
        f" sha256={pin.get('actual_sha256')} chars={pin.get('actual_chars')}",
        f" cl100k_base={pin.get('actual_cl100k_base_tokens')}",
        f" o200k_base={pin.get('actual_o200k_base_tokens')}",
    )
    fixture = snapshot.get("blueprint_real_set_fixture", {})
    print(
        "real-set fixture:",
        f" sha256={fixture.get('sha256')} verified={fixture.get('sha256_verified')}",
        f" rows={fixture.get('row_count')} content_chars={fixture.get('content_chars_total')}",
    )
    receivers = snapshot.get("blueprint_receivers", {})
    print(
        f"receivers: {receivers.get('receivers')}"
        f" (tool_bearing={receivers.get('tool_bearing')}"
        f" tool_less={receivers.get('tool_less')}"
        f" capability_ambiguous={receivers.get('capability_ambiguous')})",
        f" opted_out={receivers.get('opted_out')}",
    )
    real_set_roles = snapshot.get("blueprint_real_set_per_role", {})
    print("real-set per-role blueprint block (tokens; scope_off / scope_on):")
    for role, row in real_set_roles.items():
        print(
            f"  {role:<18} {row['capability']:<22}"
            f" cl100k {row['scope_off']['cl100k_base']['tokens']:>6} / {row['scope_on']['cl100k_base']['tokens']:>6}"
            f"  o200k {row['scope_off']['o200k_base']['tokens']:>6} / {row['scope_on']['o200k_base']['tokens']:>6}"
            f"  delta_o200k={row['delta_o200k_base']:>+7}"
        )
    fallback = snapshot.get("blueprint_fallback_rate", {})
    corpus = fallback.get("corpus", {})
    aggregate = fallback.get("aggregate", {})
    print(
        "corpus:",
        f" present={corpus.get('present')} entries={corpus.get('entries')}",
        f" note={corpus.get('note')!r}",
    )
    print(
        "fallback rate:",
        f" {aggregate.get('fallback_count')}/{aggregate.get('corpus_size')}",
        f" = {aggregate.get('fallback_rate')}",
        f" (eligible roles={aggregate.get('eligible_roles')})",
    )
    o2 = aggregate.get("scoped_tokens_o200k_base") or {}
    print(
        "scoped tokens (o200k_base):",
        f" mean={o2.get('mean')} median={o2.get('median')} worst={o2.get('worst')}",
        f" full_block={aggregate.get('full_block_o200k_base_tokens')}",
        f" band_ceiling={aggregate.get('band_ceiling_o200k_base')}",
    )


def _print_1a_deltas(base: dict[str, Any], cur: dict[str, Any]) -> None:
    """Per-role scope_on delta between two 1a snapshots (read-only)."""
    base_roles = base.get("blueprint_real_set_per_role") or {}
    cur_roles = cur.get("blueprint_real_set_per_role") or {}
    if not base_roles or not cur_roles:
        return
    print("=== Phase 1a deltas (baseline -> current), REAL 5-set, scope_on leg ===")
    for role in sorted(cur_roles):
        if role not in base_roles:
            continue
        b = base_roles[role]["scope_on"]["o200k_base"]["tokens"]
        c = cur_roles[role]["scope_on"]["o200k_base"]["tokens"]
        print(f"  {role:<18} o200k {b:>6} -> {c:>6}  delta={c - b:>+6}")


def _resolve_output_path(args: Any, mode: str) -> Path | None:
    """Resolve the (OPTIONAL) output path — a normal run writes NOTHING."""
    if args.output:
        return Path(args.output).expanduser().resolve()
    if args.output_dir:
        directory = Path(args.output_dir).expanduser().resolve()
        return directory / f"phase1a_{mode}_tokens.json"
    if args.write_phase1a:
        return PHASE1A_BASELINE_PATH if mode == "baseline" else PHASE1A_CURRENT_PATH
    if args.write_phase0:
        return BASELINE_PATH if mode == "baseline" else CURRENT_PATH
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--baseline", action="store_true", help="capture the pre-change baseline")
    group.add_argument("--current", action="store_true", help="measure now and diff vs baseline")
    parser.add_argument(
        "--output",
        default=None,
        help="write the snapshot to this exact path (a normal run writes NOTHING)",
    )
    parser.add_argument(
        "--slim-existing",
        default=None,
        metavar="PATH",
        help="slim an already-committed receipt IN PLACE with the SAME transform the writer uses",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="write the snapshot to <dir>/phase1a_{baseline,current}_tokens.json",
    )
    parser.add_argument(
        "--write-phase1a",
        action="store_true",
        help=f"write the 1a snapshot to {PHASE1A_BASELINE_PATH.name} / {PHASE1A_CURRENT_PATH.name}",
    )
    parser.add_argument(
        "--write-phase0",
        action="store_true",
        help="write the LEGACY phase0-shaped payload (phase0 receipts are IMMUTABLE — needs --force)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="allow overwriting an immutable phase0 receipt",
    )
    parser.add_argument(
        "--expect-prefix",
        default=None,
        help="import-guard prefix (default: the tree this harness lives in)",
    )
    parser.add_argument(
        "--stale-prefix",
        action="append",
        default=None,
        help="additional stale tree prefix the import guard refuses (repeatable)",
    )
    parser.add_argument(
        "--scope-query",
        default=None,
        help="task text handed to the scope seam (default: the first corpus entry)",
    )
    parser.add_argument(
        "--scope-query-file",
        default=None,
        help="read the scope-seam task text from this file",
    )
    parser.add_argument(
        "--corpus-limit",
        type=int,
        default=0,
        help="use only the first N corpus entries (0 = all)",
    )
    parser.add_argument(
        "--blueprint-legs-progressive",
        default="1",
        choices=("0", "1"),
        help="progressive-disclosure state for the 1a blueprint legs (default 1 = production default)",
    )
    args = parser.parse_args(argv)

    # ---- AC11 import guard: fail LOUDLY before ANY branch ------------------
    # HOISTED above the --slim-existing branch: the slim path rewrites a
    # COMMITTED receipt, so it must ALSO prove which tree is under test —
    # otherwise a receipt measured from the wrong tree could be rewritten
    # without the guard ever running. Exit code 3 = import guard.
    expected_prefix = (
        Path(args.expect_prefix).expanduser().resolve()
        if args.expect_prefix
        else _REPO_ROOT
    )
    stale_prefixes = tuple(args.stale_prefix or ()) + STALE_TREE_PREFIXES
    try:
        resolved_context_messages = assert_import_guard(expected_prefix, stale_prefixes)
    except ImportGuardError as exc:
        print(f"IMPORT GUARD FAILED: {exc}", file=sys.stderr)
        return 3

    # ---- M9: slim an existing receipt with the SAME writer transform --------
    if args.slim_existing:
        target = Path(args.slim_existing).expanduser().resolve()
        # The committed phase0 receipts are IMMUTABLE (AC16 / R2). Refuse by
        # committed PATH and by NAME (a copy under any directory is refused too).
        is_phase0_receipt = target.name in ("phase0_baseline_tokens.json", "phase0_current_tokens.json")
        is_committed_phase0 = target in (BASELINE_PATH.resolve(), CURRENT_PATH.resolve())
        if (is_phase0_receipt or is_committed_phase0) and not args.force:
            print(
                f"REFUSING to slim the IMMUTABLE phase0 receipt {target} — pass --force",
                file=sys.stderr,
            )
            return 6
        try:
            before = target.stat().st_size
            payload = json.loads(target.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not {
                "basis",
                "schema_tokens_per_role",
            }.issubset(payload):
                raise ValueError(
                    "expected a snapshot dict carrying 'basis' and 'schema_tokens_per_role'"
                )
            _write(target, slim_snapshot(payload))
        except (OSError, ValueError, TypeError) as exc:
            print(f"--slim-existing FAILED: {exc}", file=sys.stderr)
            return 4
        after = target.stat().st_size
        print(f"slimmed {target}: {before} -> {after} bytes")
        return 0

    mode = "baseline" if args.baseline else "current"

    # WARNING 3/4 (reviewer): guarantee a clean measurement regardless of
    # ambient env. Baseline runs with ALL switches forced OFF (legacy
    # behaviour); current runs with ALL switches forced ON.
    # LOW: the harness is a MEASUREMENT tool — it does NOT mutate production
    # module state. Each run is a fresh process (cold cache), so there is no
    # stale payload to clear; the old code swallowed an ImportError and called
    # clear_payload_cache() silently. Record the fact explicitly instead.
    _PAYLOAD_CACHE_CLEARED: bool = False

    forced = "0" if args.baseline else "1"
    for key in _PHASE0_SWITCHES:
        os.environ[key] = forced
    # The 7th switch (plan §9) joins the forced tuple.
    os.environ[SCOPE_SWITCH] = forced

    # ---- the scope-seam task text + measurement -----------------------------
    # Overrides win; the default is the single DEFINED corpus[0] query (M9/R2).
    # Resolving the default READS the manifest, so it belongs inside the same
    # clean-error try as measure_all(): a missing/malformed manifest (or a
    # CORPUS_MANIFEST_SHA256 mismatch) exits 4 with a message, no traceback.
    try:
        if args.scope_query is not None:
            scope_query = args.scope_query
            scope_query_source = "--scope-query"
        elif args.scope_query_file:
            scope_query = Path(args.scope_query_file).expanduser().read_text(encoding="utf-8")
            scope_query_source = f"--scope-query-file {args.scope_query_file}"
        else:
            scope_query, scope_query_source = _default_scope_query()
        snapshot = measure_all(
            scope_query=scope_query,
            scope_query_source=scope_query_source,
            blueprint_legs_progressive=args.blueprint_legs_progressive,
            corpus_limit=args.corpus_limit,
            context_messages_file=resolved_context_messages,
            import_guard_prefix=str(expected_prefix),
            stale_prefixes=stale_prefixes,
            mode=mode,
            payload_cache_cleared=_PAYLOAD_CACHE_CLEARED,
        )
    except (FixtureIntegrityError, ValueError, KeyError, OSError) as exc:
        print(f"FIXTURE/CORPUS INTEGRITY FAILED: {exc}", file=sys.stderr)
        return 4

    pin = snapshot.get("blueprint_synthetic_pin", {})
    if not pin.get("passed"):
        print(
            "SYNTHETIC BYTE-PIN FAILED (AC10): "
            f"expected sha256 {pin.get('expected_sha256')} / chars {pin.get('expected_chars')}"
            f" / cl100k {pin.get('expected_cl100k_base_tokens')},"
            f" got sha256 {pin.get('actual_sha256')} / chars {pin.get('actual_chars')}"
            f" / cl100k {pin.get('actual_cl100k_base_tokens')}",
            file=sys.stderr,
        )
        return 5

    _print_summary(snapshot, "BASELINE" if args.baseline else "CURRENT")
    _print_1a_summary(snapshot, "BASELINE" if args.baseline else "CURRENT")

    output_path = _resolve_output_path(args, mode)
    if args.write_phase0:
        payload = {key: snapshot[key] for key in _PHASE0_SHAPE_KEYS if key in snapshot}
    else:
        payload = snapshot

    def _emit_output() -> int:
        if output_path is None:
            print(
                "no output path requested — nothing was written "
                "(use --output / --output-dir / --write-phase1a / --write-phase0)"
            )
            return 0
        is_phase0_receipt = output_path.name.startswith("phase0_") and output_path.name.endswith(
            "_tokens.json"
        )
        if is_phase0_receipt and not args.force:
            print(
                f"REFUSING to overwrite the IMMUTABLE phase0 receipt {output_path} — "
                f"pass --force to do it deliberately (AC16 / R2)",
                file=sys.stderr,
            )
            return 6
        # M9: 1a receipts are ALWAYS emitted through the single slim transform.
        # The phase0 shape stays byte-identical (no arrays/paths to slim).
        emitted_payload = payload if args.write_phase0 else slim_snapshot(payload)
        _write(output_path, emitted_payload)
        print(f"snapshot written to {output_path}")
        return 0

    if args.baseline:
        return _emit_output()

    if BASELINE_PATH.exists():
        base = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        _print_deltas(base, snapshot)
        cur_fc9 = {role: fc9_check(base["schema_tokens_per_role"][role], snapshot["schema_tokens_per_role"][role]) for role in ROLES}
        snapshot["fc9_per_role"] = cur_fc9
        if args.write_phase0:
            payload["fc9_per_role"] = cur_fc9
        emitted = _emit_output()
        if emitted:
            return emitted
        if not all(v["pass"] for v in cur_fc9.values()):
            print("FC9: FAIL — schema growth exceeded the baseline budget")
            return 2
        print("FC9: PASS")
    else:
        print(f"no baseline at {BASELINE_PATH}; run --baseline first")
        emitted = _emit_output()
        if emitted:
            return emitted

    phase1a_baseline = PHASE1A_BASELINE_PATH
    if phase1a_baseline.exists():
        base1a = json.loads(phase1a_baseline.read_text(encoding="utf-8"))
        _print_1a_deltas(base1a, snapshot)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
