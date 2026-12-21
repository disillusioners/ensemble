"""M1 (btcost-harness) — durable injected-context token measurement harness.

WHY (the Emperor's words, verbatim): "The blueprint look like very bloat (lot
of text - consume token) when inject to ensemble instance message. Let find
solution to improve. We need optimize token cost."

This harness measures, WITHOUT contacting any database, EVERYTHING the LLM is
sent per agent — the durable injected-context surface:

A. System-prompt sections (per-spawn; re-paid every LLM call), built through
   the REAL loader functions (``daemon.loader.load_agent_prompts``,
   ``load_agent_skills``, ``load_tools_doc_for_agent``,
   ``load_project_experience``, ``load_recent_memories``,
   ``load_shared_knowledge``, ``compose_system_prompt``) with a byte-exact
   reconstruction reconciliation.

B. Tool schema (every LLM call) — ``daemon.tools.instance.create_instance_tools``
   + ``daemon.tools._schema_registry.openai_tool_payloads``, canonical JSON,
   with a per-tool top-25 breakdown.

C. Persistent ``[SYSTEM CONTEXT: ...]`` blocks — built through the REAL
   ``context_messages`` builders with fixed offline fixtures (the committed
   REAL 5-blueprint set via ``measure_tokens.load_real_set_fixture``, a fixed
   KV partition, fixed critical-notes / history fixtures) plus the declared
   cap/budget ceilings (memoir, snapshot digest, room block, task context).

Discipline (inherited from ``measure_tokens.py`` — the Phase 0/1a basis):

* BOTH tokenizers — ``cl100k_base`` AND ``o200k_base`` — every figure states
  its basis;
* like-leg to like-leg, deterministic fixtures, no DB;
* helpers are REUSED by import from ``measure_tokens`` (never duplicated);
* an IMPORT GUARD (AC11 pattern): the harness fails LOUDLY when
  ``daemon.services.context_messages`` resolves outside the tree this file
  lives in (the stale main checkout is refused);
* the offline ``shared_knowledge`` row is measured directly from the file the
  loader WOULD read and is tagged as RAG-enabled production content
  (``is_rag_enabled()`` is False in an offline harness);
* the emitted receipt text must contain NO ``/home/`` substring (repo-relative
  paths only; the writer scrubs then HARD-asserts).

Usage (from the repo root, with the project venv)::

    python tests/benchmarks/measure_injected_context.py --label baseline \
        --agents ari,leader,sonic-leader,developer,worker,tester,explorer,sonic-coder \
        --json .agents/shared/planning/token-cost-optimization/btcost_baseline_tokens.json \
        --text .agents/shared/planning/token-cost-optimization/btcost_baseline_tokens.txt

A run WITHOUT ``--json`` / ``--text`` prints the tables to stdout and writes
NOTHING into the repo.

POK token-cost-03 fence: the harness pins its encoder offline. The tiktoken
cache exists at /tmp/data-gym-cache; if an encoding fetch errors, the harness
fails loudly and NEVER fetches anything over the network.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import tiktoken  # noqa: E402  (import after sys.path setup)

# Shared helpers live in _harness_common; insert THIS file's directory first
# so the harness also works when loaded by path (the unit-test pattern).
_HARNESS_DIR = Path(__file__).resolve().parent
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))
from _harness_common import (  # noqa: E402
    StalePrefixDerivationError,
    derive_stale_tree_prefixes,
    resolve_tree_root,
    strip_absolute_paths,
)

# The brief's import-guard seam: the repo root is THIS file's parents[2].
_REPO_ROOT = resolve_tree_root(__file__, levels=2)
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# ---------------------------------------------------------------------------
# Reuse, never duplicate: the Phase 0/1a harness is the helper source.
# ---------------------------------------------------------------------------


def _load_measure_tokens() -> Any:
    """Import ``tests.benchmarks.measure_tokens``; fall back to by-path load.

    The package import is the normal case (repo root on ``sys.path``, as
    inserted above). The by-path fallback keeps the harness runnable when it
    is executed as a bare script in a context where the ``tests`` package
    cannot be imported. ``_REPO_ROOT`` inside measure_tokens derives from its
    own ``__file__`` — the SAME worktree copy this harness lives in.
    """
    try:
        from tests.benchmarks import measure_tokens as module  # noqa: PLC0415

        return module
    except Exception:  # noqa: BLE001 — the fallback re-raises real breakage
        pass
    spec = importlib.util.spec_from_file_location(
        "measure_tokens", str(_REPO_ROOT / "tests" / "benchmarks" / "measure_tokens.py")
    )
    if spec is None or spec.loader is None:  # pragma: no cover — structural
        raise RuntimeError("cannot load tests/benchmarks/measure_tokens.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["measure_tokens"] = module
    spec.loader.exec_module(module)
    return module


_MT = _load_measure_tokens()

# tiktoken encoders — loaded from the OFFLINE cache (/tmp/data-gym-cache).
# POK token-cost-03: never lazily resolve an unwarmed encoder here; if the
# cache is cold the fetch raises and the harness refuses to run unfenced.
_ENC = _MT._ENCODING
_ENC_O200K = _MT._ENCODING_O200K

from daemon.loader import (  # noqa: E402
    KNOWLEDGE_FILE,
    KNOWLEDGE_NO_FORCE_EXPLORE_FILE,
    compose_system_prompt,
    load_agent_prompts,
    load_agent_skills,
    load_project_experience,
    load_recent_memories,
    load_shared_knowledge,
    load_tools_doc_for_agent,
)
from daemon.rag.config import is_rag_enabled  # noqa: E402

# ---------------------------------------------------------------------------
# Module-scope constants
# ---------------------------------------------------------------------------

#: The measured population (brief default list).
DEFAULT_AGENTS: tuple[str, ...] = (
    "ari",
    "leader",
    "sonic-leader",
    "developer",
    "worker",
    "tester",
    "explorer",
    "sonic-coder",
)

AGENTS_DIR = _MT.AGENTS_DIR

#: Receipt home (this module's OWN receipts — the phase0/1a/1b receipts are
#: immutable and are never touched).
PLAN_DIR = _REPO_ROOT / ".agents" / "shared" / "planning" / "token-cost-optimization"

#: The fixed spawn-time stamp for ``append_current_time`` — determinism.
FIXED_NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)

#: Fixture instance/context ids — obviously synthetic, deterministic.
FIXTURE_INSTANCE_ID = "btcost-measure-root"
FIXTURE_POK_PROJECT_ID = "btcost-fixture-project"
FIXTURE_KV_STABLE_ID = "kv:btcost-fixture"

#: The scope seam task text (M9/R2 default — corpus[0], deterministic).
SCOPE_QUERY, SCOPE_QUERY_SOURCE = _MT._default_scope_query()

#: Production-default switch states FORCED around every leg so ambient env
#: can never skew a receipt (and every receipt states that it forced them).
FORCED_SWITCHES: dict[str, str] = {
    "ENSEMBLE_BLUEPRINT_PROGRESSIVE": "1",
    "ENSEMBLE_METADATA_ABSOLUTE_CAP": "1",
    "ENSEMBLE_SLIM_TOOL_DOCSTRINGS": "1",
    "ENSEMBLE_SKILL_DEDUP_TURN1": "1",
    "ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL": "1",
    "ENSEMBLE_KB_BLOCK_REQUIRE_TOOL": "1",
}
_SCOPE_SWITCH = _MT.SCOPE_SWITCH  # "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"

#: daemon modules whose sha256 is stamped into the receipt basis — the
#: REPO-RELATIVE path is the key, the sha256 of the RESOLVED file is the value.
_MEASURED_MODULES: dict[str, str] = {
    "daemon/loader.py": "daemon.loader",
    "daemon/services/context_messages.py": "daemon.services.context_messages",
    "daemon/tools/_schema_registry.py": "daemon.tools._schema_registry",
    "daemon/services/instance_lifecycle.py": "daemon.services.instance_lifecycle",
    "daemon/tools/_tool_registry.py": "daemon.tools._tool_registry",
}

_SEPARATOR = "\n\n---\n\n"

_CAP_NOTE_PROSE_SENTENCE = (
    "Operational ruling text for the cap-ceiling fixture; the live content "
    "is DB-bound and this fixture only pins the ceiling arithmetic. "
)

_STALE_DERIVATION_ERROR: str | None = None
try:
    STALE_TREE_PREFIXES: tuple[str, ...] = derive_stale_tree_prefixes(_REPO_ROOT)
except StalePrefixDerivationError as exc:
    STALE_TREE_PREFIXES = ()
    _STALE_DERIVATION_ERROR = str(exc)


# ---------------------------------------------------------------------------
# Import guard (AC11 pattern — copied from measure_tokens)
# ---------------------------------------------------------------------------


class ImportGuardError(RuntimeError):
    """The measured tree is not the harness tree (AC11)."""


def assert_import_guard(expected_prefix: Path, stale_prefixes: tuple[str, ...] = ()) -> str:
    """Assert ``daemon.services.context_messages`` resolves under the harness tree.

    Fails loudly (the caller turns this into a non-zero exit) when the
    resolved module file falls outside ``expected_prefix`` or lands in a
    known STALE checkout. Returns the resolved path on success.
    """
    import daemon.services.context_messages as context_messages

    resolved_path = Path(context_messages.__file__).resolve()
    resolved = str(resolved_path)
    prefix_path = Path(expected_prefix).resolve()
    for stale in stale_prefixes:
        stale_path = Path(stale).resolve()
        if resolved_path == stale_path or resolved_path.is_relative_to(stale_path):
            raise ImportGuardError(
                f"daemon.services.context_messages resolved to the STALE tree {resolved!r} "
                f"(stale prefix {stale_path!r}) — refusing to measure the stale main checkout."
            )
    if resolved_path != prefix_path and not resolved_path.is_relative_to(prefix_path):
        raise ImportGuardError(
            f"daemon.services.context_messages resolved to {resolved!r}, which is NOT under "
            f"the harness tree {str(prefix_path)!r} — you are measuring a DIFFERENT tree than the "
            f"harness you invoked (run the worktree copy of the harness)."
        )
    return resolved


def _repo_rel_path(path: str | Path) -> str:
    """An absolute path under the tree → repo-relative; anything else → tagged."""
    text = str(path)
    root = str(_REPO_ROOT)
    if text == root:
        return "."
    if text.startswith(root + os.sep):
        return os.path.relpath(text, root).replace(os.sep, "/")
    return f"<outside-tree>/{Path(text).name}"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Fixed fixtures (deterministic across runs — no DB, no network)
# ---------------------------------------------------------------------------


def _critical_notes_fixture() -> list[dict[str, Any]]:
    """6 mixed-priority/category notes (one superseded row, one pinned)."""
    return [
        {
            "priority": "critical",
            "category": "convention",
            "summary": "Boot SLO: boot_epoch to readyz-green within 120 seconds "
            "— boot wall clock is 2 minutes; measure telemetry against it.",
            "reference": "docs/runbooks/boot-slo.md:12",
        },
        {
            "priority": "high",
            "category": "risk",
            "summary": "Never lazily resolve an unwarmed tiktoken encoder in a "
            "daemon hot path; o200k_base is a different BPE file from the "
            "cl100k_base warmed at boot.",
            "reference": "daemon/loader.py:1100",
        },
        {
            "priority": "medium",
            "category": "convention",
            "summary": "Exact-COUNT pins read the real agents/NAME/meta.json; "
            "any tool add or remove must re-stamp every one in the same change.",
            "pinned": True,
        },
        {
            "priority": "critical",
            "category": "risk",
            "summary": "A '#' comment inside a backslash-continued command "
            "SPLITS it — the continuation leg runs bare and can leak the "
            "whole environment into transcripts.",
            "reference": "daemon/tools/bash.py:1818",
        },
        {
            "priority": "high",
            "category": "convention",
            "summary": "Pause-first then quiesce: run pause_instance_cascade "
            "before any mutation that needs a quiescent instance.",
        },
        {
            "priority": "medium",
            "category": "risk",
            "summary": "SUPERSEDED row fixture — must never render into the "
            "injected block (the renderer drops superseded_by_id rows).",
            "superseded_by_id": "cn-fixture-superseded",
        },
    ]


def _history_fixture() -> list[dict[str, Any]]:
    """8 recent-history entries (mixed types, fixed timestamps)."""
    summaries = [
        ("milestone", "Milestone fixture A — merged to latest, stage only"),
        ("note", "Post-promote go checks recorded for the fixture lane"),
        ("commit", "Commit fixture — pathspec-limited module commit"),
        ("bugfix", "Bugfix fixture — separator accounting reconciled"),
        ("deployment", "Deployment fixture — receipt committed atomically"),
        ("config_change", "Config fixture — switch states forced to defaults"),
        ("feature", "Feature fixture — harness added with 4 files only"),
        ("other", "Other fixture — deterministic prose entry"),
    ]
    return [
        {
            "entry_type": entry_type,
            "summary": summary,
            "created_at": f"2026-12-{(20 - index) % 31 + 1:02d}T1{index % 10}:0{index}:00Z",
        }
        for index, (entry_type, summary) in enumerate(summaries)
    ]


def _kv_fixture() -> dict[str, Any]:
    """LIVE-SHAPE shared-meta-KV fixture: 45 ``fd.<NN>.status`` keys.

    Serialized sorted-indent JSON measures 7,232 bytes (~7.1 KB). The front
    door reported ~10 KB on a live Ari root — THIS IS THE OFFLINE FIXTURE,
    never a live measurement; the actual size is recorded in the receipt.
    """
    note = "slot ok; disjoint files; module branch"
    kv: dict[str, Any] = {}
    for index in range(1, 46):
        kv[f"fd.{index:02d}.status"] = {
            "state": "done" if index % 3 else "active",
            "task": "sonic/blueprint-token-cost",
            "attempts": 1 + (index % 4),
            "note": note,
        }
    return kv


def _kv_fixture_serialized_bytes() -> int:
    return len(json.dumps(_kv_fixture(), sort_keys=True, indent=2).encode("utf-8"))


def _kv_populated_10kb_fixture() -> dict[str, Any]:
    """LIVE-SHAPE populated shared-meta-KV fixture: ~45 ``fd.<NN>.status``
    day-note keys whose serialized sorted-indent JSON is ~10,000 chars.

    Mirrors the front door's live Ari-root partition before ari lost the
    ``shared_meta_kv`` tool (front-door order 2026-12-21): ~45 ``fd.*``
    keys ≈ 10 KB. Each value carries a day-note string so the partition
    looks like the real day-note shape rather than a synthetic stub.
    """
    note = (
        "day-note: slot ok; disjoint files; module branch landed; "
        "receipt regenerated on this tip (populated)"
    )
    kv: dict[str, Any] = {}
    for index in range(1, 46):
        kv[f"fd.{index:02d}.status"] = {
            "state": "done" if index % 3 else "active",
            "task": "sonic/blueprint-token-cost",
            "attempts": 1 + (index % 4),
            "note": note,
        }
    return kv


def _pok_stub_entries(count: int = 8) -> list[Any]:
    """8 stub POK entries — ``render()`` lines of ~250 chars each."""
    entries: list[Any] = []
    for index in range(1, count + 1):
        body = (
            f"- **pok-fixture-{index:02d}-stub** [other|both]: fixture-shaped "
            f"operating-knowledge row rendered through the real wrapper; the "
            f"admission pipeline (audience filter, pinned-first, per-view "
            f"8/2,900 wrapper-inclusive cap) is NOT exercised offline and the "
            f"cap POK_BLOCK_MAX_CHARS=2900 bounds this block in production. "
            f"Padding sentence {index} keeps every row ~250 chars long."
        )
        entries.append(SimpleNamespace(render=lambda body=body: body))
    return entries


def _prose_fixture(chars: int) -> str:
    """Deterministic prose sliced to EXACTLY ``chars`` characters."""
    unit = _CAP_NOTE_PROSE_SENTENCE * (chars // len(_CAP_NOTE_PROSE_SENTENCE) + 1)
    return unit[:chars]


def _agent_meta_from_disk(agent_id: str) -> dict[str, Any]:
    """The role's raw ``meta.json`` (the same file the registry would read)."""
    return json.loads((AGENTS_DIR / agent_id / "meta.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# A — system-prompt sections (per-spawn; re-paid every LLM call)
# ---------------------------------------------------------------------------

_SYSTEM_CADENCE = "per-spawn (re-paid every LLM call)"


def _row(name: str, text: str, cadence: str, note: str = "") -> dict[str, Any]:
    return {
        "name": name,
        "chars": len(text),
        "cl100k_base": _MT.count_text_tokens(text),
        "o200k_base": _MT.count_text_tokens_o200k(text),
        "cadence": cadence,
        "note": note,
    }


def _token_only_row(name: str, tokens: int, cadence: str, note: str) -> dict[str, Any]:
    """A DECLARED token figure (budget/ceiling) — encoding-independent by contract."""
    return {
        "name": name,
        "chars": None,
        "cl100k_base": tokens,
        "o200k_base": tokens,
        "cadence": cadence,
        "note": note,
    }


def _null_row(name: str, cadence: str, note: str) -> dict[str, Any]:
    return {
        "name": name,
        "chars": None,
        "cl100k_base": None,
        "o200k_base": None,
        "cadence": cadence,
        "note": note,
    }


def measure_system_prompt(agent_id: str) -> dict[str, Any]:
    """Section A — every system-prompt section + the composed total.

    Rows carry the EXACT text the LLM is sent (``compose_system_prompt``
    strips each section and synthesizes three headers — ``## Recent
    Memories``, ``## Knowledge Base``, ``## Project Experience`` — which are
    part of the row text, so a byte-exact reconstruction is possible).
    """
    meta = _agent_meta_from_disk(agent_id)
    agent_dir = AGENTS_DIR / agent_id

    prompts = load_agent_prompts(agent_dir)
    skills = load_agent_skills(agent_dir, meta)
    dynamic_tools_doc = load_tools_doc_for_agent(agent_id, None, None)
    project_experience = load_project_experience()
    recent_memories = load_recent_memories(agent_dir)
    # The RAG-enabled production content of the knowledge.md block (the
    # loader returns "" when RAG is off; the offline harness reads the file
    # directly to simulate the RAG-enabled production shape). The composer
    # applies the (3) loader gate per agent_meta, so the composed total
    # reflects the real injection (holders get the block, non-holders do not).
    knowledge_file = (
        KNOWLEDGE_NO_FORCE_EXPLORE_FILE
        if bool(meta.get("no_force_explore"))
        else KNOWLEDGE_FILE
    )
    shared_knowledge_production = (
        knowledge_file.read_text(encoding="utf-8") if knowledge_file.exists() else ""
    )
    composed = compose_system_prompt(
        prompts,
        skills,
        dynamic_tools_doc,
        project_experience,
        recent_memories,
        shared_knowledge_production,
        agent_meta=meta,
    )

    rows: list[dict[str, Any]] = []
    in_composed: list[dict[str, Any]] = []  # rows that ARE part of `composed`
    reconstructed_sections: list[str] = []

    def _add(name: str, text: str, note: str = "", *, in_prompt: bool = True) -> None:
        row = _row(name, text, _SYSTEM_CADENCE, note)
        rows.append(row)
        if in_prompt:
            in_composed.append(row)
            reconstructed_sections.append(text)

    # 1-3. soul, rule, base skill (each stripped by the composer).
    for key in ("soul", "rule", "skill"):
        if key in prompts and prompts[key].strip():
            _add(key, prompts[key].strip())

    # 4. Each innate/legacy skill as its own row (sorted — the composer's order).
    for skill_name in sorted(skills.keys()):
        _add(f"skills/{skill_name}", skills[skill_name].strip())

    # 5. dynamic_tools_doc, 6. tools_note (prompts["tools"] key).
    if dynamic_tools_doc.strip():
        _add("dynamic_tools_doc", dynamic_tools_doc.strip())
    if "tools" in prompts and prompts["tools"].strip():
        _add("tools_note", prompts["tools"].strip())

    # 7-8. workflow, memory.
    for key in ("workflow", "memory"):
        if key in prompts and prompts[key].strip():
            _add(key, prompts[key].strip())

    # 9. recent_memories — the composer synthesizes the section header.
    if recent_memories:
        _add("recent_memories", f"## Recent Memories\n\n{recent_memories}")

    # 10. shared_knowledge — measured through the NEW loader gate. The row is
    #     injected only when the agent holds the knowledge category (the
    #     composer applies the gate per agent_meta), so the composed total
    #     reflects the real injection (holders get the block, non-holders do
    #     not). RAG is off in this offline harness, so this is the RAG-enabled
    #     production shape, not the offline one.
    try:
        from daemon.tools._category_gate import agent_holds_tool_category
        from daemon.services.context_messages import kb_block_require_tool_enabled
        kb_gate_on = kb_block_require_tool_enabled()
        kb_injected = (not kb_gate_on) or agent_holds_tool_category(
            meta, "knowledge"
        )
    except Exception:
        kb_injected = True
    if knowledge_file.exists():
        raw = knowledge_file.read_text(encoding="utf-8")
        content = re.sub(r"^#\s+.*\n*", "", raw.strip(), count=1)
        _add(
            "shared_knowledge",
            f"## Knowledge Base\n\n{content}",
            note=(
                "measured through the NEW loader gate (ENSEMBLE_KB_BLOCK_REQUIRE_TOOL): "
                + ("INJECTED (agent holds the knowledge category)" if kb_injected
                   else "SUPPRESSED (agent does not hold the knowledge category)")
                + "; RAG-enabled production content (is_rag_enabled()=False offline, "
                f"measured from {_repo_rel_path(knowledge_file)}); the composed total "
                "reflects the real injection"
            ),
            in_prompt=kb_injected,
        )

    # 11. project_experience — composer-synthesized header.
    if project_experience.strip():
        _add("project_experience", f"## Project Experience\n\n{project_experience.strip()}")

    # Reconciliation — byte-exact reconstruction of the composed prompt.
    reconstructed = _SEPARATOR.join(reconstructed_sections)
    byte_identical = reconstructed == composed
    total_row = _row(
        "system_prompt_total",
        composed,
        _SYSTEM_CADENCE,
        note=(
            "composed via compose_system_prompt (real loader inputs); "
            f"reconstruction_byte_identical={byte_identical}"
        ),
    )
    rows.append(total_row)

    section_sum_cl = sum(row["cl100k_base"] for row in in_composed)
    section_sum_o2 = sum(row["o200k_base"] for row in in_composed)
    composed_cl = _MT.count_text_tokens(composed)
    composed_o2 = _MT.count_text_tokens_o200k(composed)
    separator_cl = composed_cl - section_sum_cl
    reconciliation = {
        "section_rows": len(in_composed),
        "section_sum_cl100k_base": section_sum_cl,
        "section_sum_o200k_base": section_sum_o2,
        "separator_overhead_cl100k_base": separator_cl,
        "separator_overhead_o200k_base": composed_o2 - section_sum_o2,
        "separator_unit_cl100k_base": _MT.count_text_tokens(_SEPARATOR),
        "composed_total_cl100k_base": composed_cl,
        "composed_total_o200k_base": composed_o2,
        "reconstruction_byte_identical": byte_identical,
        "reconciled": bool(
            byte_identical and section_sum_cl + separator_cl == composed_cl
        ),
    }
    return {
        "rows": rows,
        "reconciliation": reconciliation,
        "system_prompt_total": {"cl100k_base": composed_cl, "o200k_base": composed_o2},
        "knowledge_block_injected": bool(kb_injected),
    }


# ---------------------------------------------------------------------------
# A' — post-cache appends (spawn-time; system message)
# ---------------------------------------------------------------------------


def measure_post_cache_appends(agent_id: str) -> dict[str, Any]:
    """The spawn-time appends from ``_apply_post_cache_appends``.

    The individual appenders run on an EMPTY base so the row is exactly the
    append-only cost. Stubs per the brief: the instance repository resolves a
    fixed tree-root id, the project repository is None (language default
    ``Auto`` ⇒ no section; timezone None ⇒ legacy format), the manager's
    allowed-models list is empty, and the agent meta is the real disk meta.
    """
    from daemon.services.instance_lifecycle import (
        append_allowed_models,
        append_context_injection_defense,
        append_context_key,
        append_current_time,
        append_platform_context,
        append_user_language,
    )

    meta = _agent_meta_from_disk(agent_id)
    agent_meta = SimpleNamespace(
        inject_allowed_models=bool(meta.get("inject_allowed_models")),
        council_models=meta.get("council_models"),
    )
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    instance_repository = SimpleNamespace(
        get_tree_root_id=lambda _parent_id: FIXTURE_INSTANCE_ID
    )

    base = ""
    text = append_context_key(
        base, FIXTURE_INSTANCE_ID, instance_repository, parent_id=None
    )
    text = append_current_time(text, now=FIXED_NOW, user_timezone=None)
    text = append_allowed_models(text, agent_meta, manager)
    text = append_user_language(text, "Auto")  # the stored-preference default
    text = append_platform_context(text, source_type=None, parent_id=None)
    text = append_context_injection_defense(text)

    # Informative: the section a SET language preference would add.
    language_section = append_user_language("", "English")
    note = (
        "appender-by-appender on an empty base (suffix-only cost); fixed now="
        f"{FIXED_NOW.isoformat()}; language default 'Auto' renders NO section "
        f"(a set preference adds {len(language_section)} chars / "
        f"{_MT.count_text_tokens(language_section)} cl100k tokens); timezone "
        "None (legacy format); platform None (root fixture, no platform); "
        f"inject_allowed_models={bool(meta.get('inject_allowed_models'))} on "
        "this agent's meta.json (empty allowed_models fixture)"
    )
    row = _row("post_cache_appends", text, "per-spawn (system message)", note)
    return {
        "row": row,
        "tokens": {"cl100k_base": row["cl100k_base"], "o200k_base": row["o200k_base"]},
    }


# ---------------------------------------------------------------------------
# B — tool schema (every LLM call)
# ---------------------------------------------------------------------------


def measure_tool_schema(agent_id: str) -> dict[str, Any]:
    """Section B — the agent's OpenAI tool-payload surface."""
    from daemon.tools._schema_registry import openai_tool_payloads
    from daemon.tools.instance import create_instance_tools

    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    with _MT.env_state(**FORCED_SWITCHES):
        tools = create_instance_tools(manager, "btcost-measure", agent_id)
        payloads = openai_tool_payloads(tools)

    blob = _MT.canonical_json(payloads)
    per_tool = []
    desc_tokens_cl = 0
    desc_tokens_o2 = 0
    desc_chars = 0
    for payload in payloads:
        function = payload.get("function", {}) or {}
        name = function.get("name", "")
        description = function.get("description", "") or ""
        total_blob = _MT.canonical_json(payload)
        per_tool.append(
            {
                "name": name,
                "total_tokens_cl100k_base": _MT.count_text_tokens(total_blob),
                "total_tokens_o200k_base": _MT.count_text_tokens_o200k(total_blob),
                "description_tokens_cl100k_base": _MT.count_text_tokens(description),
                "description_tokens_o200k_base": _MT.count_text_tokens_o200k(description),
                "description_chars": len(description),
            }
        )
        desc_tokens_cl += _MT.count_text_tokens(description)
        desc_tokens_o2 += _MT.count_text_tokens_o200k(description)
        desc_chars += len(description)

    per_tool.sort(
        key=lambda item: (-item["total_tokens_cl100k_base"], item["name"])
    )
    top25 = per_tool[:25]

    rows = [
        _null_row(
            "tool_count",
            "every LLM call",
            note=(
                f"{len(tools)} tools built via create_instance_tools + "
                "openai_tool_payloads (MagicMock manager, allowed_models=[], "
                "port=0 — mirrors measure_tokens._build_role_payloads)"
            ),
        ),
        _row(
            "tool_schema_total",
            blob,
            "every LLM call",
            note="canonical JSON json.dumps(sort_keys=True, separators=(',', ':'))",
        ),
        {
            "name": "tool_schema_descriptions",
            "chars": desc_chars,
            "cl100k_base": desc_tokens_cl,
            "o200k_base": desc_tokens_o2,
            "cadence": "every LLM call",
            "note": "sum of function.description tokens across all tools (slim docstrings active)",
        },
    ]
    return {
        "rows": rows,
        "tool_count": len(tools),
        "tool_schema_total": {
            "cl100k_base": _MT.count_text_tokens(blob),
            "o200k_base": _MT.count_text_tokens_o200k(blob),
            "chars": len(blob),
        },
        "tool_schema_descriptions": {
            "cl100k_base": desc_tokens_cl,
            "o200k_base": desc_tokens_o2,
            "chars": desc_chars,
        },
        "tool_top25": top25,
    }


# ---------------------------------------------------------------------------
# C — persistent [SYSTEM CONTEXT: ...] blocks
# ---------------------------------------------------------------------------

_BLUEPRINT_CADENCE = "once per instance (checkpointed; re-paid every LLM call via history)"
_KV_CADENCE = "every turn (stable id kv:{context_key} in-place supersede; stays in history)"


def measure_blueprint_rows(
    matched: list[Any], receivers: dict[str, dict[str, Any]], agent_id: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The blueprint block — BOTH scope states for one agent.

    ``scope_on`` is what lands on the base tree (compact index for the
    tool-bearing roles, scoped block for tool-less); ``scope_off`` is the
    pre-1a full-block reference render.
    """
    info = receivers[agent_id]
    meta = _MT._agent_meta_for(info)
    legs: dict[str, tuple[str, bool]] = {}
    for state, flag in (("scope_on", "1"), ("scope_off", "0")):
        with _MT.env_state(
            **{**FORCED_SWITCHES, _SCOPE_SWITCH: flag},
        ):
            text, kwarg_accepted = _MT.render_blueprint_block(
                matched,
                meta,
                user_query=(SCOPE_QUERY if state == "scope_on" else None),
            )
        legs[state] = (text, kwarg_accepted)

    scope_on_text, scope_on_kwarg = legs["scope_on"]
    scope_off_text, scope_off_kwarg = legs["scope_off"]
    on_block = _MT.token_block(scope_on_text)
    off_block = _MT.token_block(scope_off_text)

    scope_on_row = {
        "name": "context:blueprint",
        "chars": on_block["cl100k_base"]["chars"],
        "cl100k_base": on_block["cl100k_base"]["tokens"],
        "o200k_base": on_block["o200k_base"]["tokens"],
        "cadence": _BLUEPRINT_CADENCE,
        "note": (
            f"capability={info['capability']}; render sha256={on_block['sha256'][:12]}; "
            f"real 5-set fixture; scope switch {_SCOPE_SWITCH}=1, PROGRESSIVE=1"
        ),
    }
    scope_off_row = {
        "name": "context:blueprint_scope_off_ref",
        "chars": off_block["cl100k_base"]["chars"],
        "cl100k_base": off_block["cl100k_base"]["tokens"],
        "o200k_base": off_block["o200k_base"]["tokens"],
        "cadence": "reference (pre-1a full block)",
        "note": (
            f"REFERENCE ONLY — excluded from per_call_total; render sha256="
            f"{off_block['sha256'][:12]}; scope switch {_SCOPE_SWITCH}=0"
        ),
    }
    extras = {
        "scope_on_sha256": on_block["sha256"],
        "scope_off_sha256": off_block["sha256"],
        "scope_on_kwarg_accepted": scope_on_kwarg,
        "scope_off_kwarg_accepted": scope_off_kwarg,
        "scope_query_source": SCOPE_QUERY_SOURCE,
        "scope_query_sha256": _MT.sha256_text(SCOPE_QUERY),
        "scope_query_chars": len(SCOPE_QUERY),
        "scope_on_equals_scope_off": on_block["sha256"] == off_block["sha256"],
    }
    return [scope_on_row, scope_off_row], extras


def measure_context_rows(
    matched: list[Any],
    receivers: dict[str, dict[str, Any]],
    agent_id: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Section C — the persistent context blocks for one agent."""
    from daemon.services.context_messages import (
        SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS,
        _format_critical_notes_section,
        _format_history_section,
        build_project_context_message,
        build_project_scope_guide_message,
        build_shared_meta_kv_message,
        build_skills_message,
    )
    from daemon.services.joined_room_context import ROOM_BLOCK_MAX_CHARS
    from daemon.services.memoir_briefing import (
        MEMOIR_DYNAMIC_TOKEN_BUDGET,
        MEMOIR_KEEPSAKE_ZONE_TOKEN_BUDGET,
        MEMOIR_PERSONA_TOKEN_BUDGET,
    )
    from daemon.services.pok_context import build_pok_context_message
    from daemon.services.pok_service import POK_BLOCK_MAX_CHARS
    from daemon.tools.instance import _TASK_CONTEXT_MAX_CHARS

    blueprint_rows, blueprint_extras = measure_blueprint_rows(matched, receivers, agent_id)

    # context:project_json — the merged builder with empty notes/history so
    # the row is the JSON section + wrapper (caps active on the fixture).
    project_msg = build_project_context_message(
        _MT._project_fixture(), None, None, agent_id=agent_id
    )
    project_text = (getattr(project_msg, "content", "") or "") if project_msg is not None else ""

    notes_text = _format_critical_notes_section(_critical_notes_fixture())
    history_text = _format_history_section(_history_fixture())

    kv_msg = build_shared_meta_kv_message(_kv_fixture(), stable_id=FIXTURE_KV_STABLE_ID)
    kv_text = (getattr(kv_msg, "content", "") or "") if kv_msg is not None else ""

    kv_populated_msg = build_shared_meta_kv_message(
        _kv_populated_10kb_fixture(), stable_id=FIXTURE_KV_STABLE_ID
    )
    kv_populated_text = (
        (getattr(kv_populated_msg, "content", "") or "")
        if kv_populated_msg is not None
        else ""
    )

    pok_msg = build_pok_context_message(
        _pok_stub_entries(), FIXTURE_POK_PROJECT_ID, omitted=0
    )
    pok_text = (getattr(pok_msg, "content", "") or "") if pok_msg is not None else ""

    guide_msg = build_project_scope_guide_message()
    guide_text = (getattr(guide_msg, "content", "") or "") if guide_msg is not None else ""

    skills_msg = build_skills_message(_MT._SKILLS_INJECTION_FIXTURE)
    skills_text = (getattr(skills_msg, "content", "") or "") if skills_msg is not None else ""

    rows: list[dict[str, Any]] = [
        *blueprint_rows,
        _row(
            "context:project_json",
            project_text,
            "every turn (persistent Related Project block; checkpointed)",
            note=(
                "build_project_context_message wrapper-inclusive; "
                "measure_tokens._project_fixture (QW5 metadata caps active)"
            ),
        ),
        _row(
            "context:critical_notes",
            notes_text,
            "every turn (inside Related Project block)",
            note="6-note fixture (mixed priority/category, 1 pinned, 1 superseded dropped); standalone section, wrapper excluded",
        ),
        _row(
            "context:history",
            history_text,
            "every turn (inside Related Project block)",
            note="8-entry fixture; standalone section, wrapper excluded",
        ),
        _row("context:shared_meta_kv", kv_text, _KV_CADENCE, note=(
            "45 keys fd.<NN>.status; serialized sorted-indent JSON = "
            f"{_kv_fixture_serialized_bytes()} bytes (~7.1 KB; the front door "
            "reported ~10 KB on a live Ari root — OFFLINE FIXTURE)"
        )),
        _row("context:shared_meta_kv_populated_10kb", kv_populated_text, (
            "every turn (stable id kv:{context_key} in-place supersede; stays in "
            "history) — ONLY for agents holding shared_meta_kv since the "
            "tool-gate (front-door order 2026-12-21)"
        ), note=(
            "45 keys fd.<NN>.status with a ~100-char day-note per key; "
            "serialized sorted-indent JSON = "
            f"{len(json.dumps(_kv_populated_10kb_fixture(), sort_keys=True, indent=2))} "
            "bytes (~10 KB; the front door's live Ari-root shape before ari "
            "lost the tool: ~45 fd.* keys ≈ 10 KB — OFFLINE FIXTURE)"
        )),
        _row(
            "context:pok",
            pok_text,
            "every turn (stable id pok:{project_id} in-place supersede)",
            note=(
                f"fixture-shaped (8 stub rows ~250 chars); wrapper-inclusive; "
                f"cap POK_BLOCK_MAX_CHARS={POK_BLOCK_MAX_CHARS}"
            ),
        ),
        _row(
            "context:scope_guide",
            guide_text,
            "every turn under the system default project only",
            note="EXCLUDED from per_call_total (the measured project context is the non-default blueprint-active shape, which renders context:project_json instead)",
        ),
        _row(
            "context:skills_bm25",
            skills_text,
            "per turn with BM25 skill matches (typically turn-1)",
            note="measure_tokens._SKILLS_INJECTION_FIXTURE via build_skills_message",
        ),
        _null_row(
            "context:auto_load_skills",
            "turn-1 + on dynamic-skill change",
            note="DB-bound skill_bank bodies; not measured offline",
        ),
        _row(
            "context:room_block_ceiling",
            _prose_fixture(ROOM_BLOCK_MAX_CHARS),
            "every turn when a member",
            note=f"cap ceiling (ROOM_BLOCK_MAX_CHARS={ROOM_BLOCK_MAX_CHARS} chars of prose fixture); live content DB-bound",
        ),
        _token_only_row(
            "context:memoir_budget_ceiling",
            MEMOIR_PERSONA_TOKEN_BUDGET
            + MEMOIR_KEEPSAKE_ZONE_TOKEN_BUDGET
            + MEMOIR_DYNAMIC_TOKEN_BUDGET,
            "once per instance (briefing) + scheduler-wake refresh",
            note=(
                "declared token budgets (persona "
                f"{MEMOIR_PERSONA_TOKEN_BUDGET} + keepsake "
                f"{MEMOIR_KEEPSAKE_ZONE_TOKEN_BUDGET} + dynamic "
                f"{MEMOIR_DYNAMIC_TOKEN_BUDGET}); ceiling, not content"
            ),
        ),
        _token_only_row(
            "context:snapshot_digest_ceiling",
            SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS,
            "turn-1 only when snapshot_digest metadata present",
            note="declared injection ceiling (SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS); ceiling, not content",
        ),
        _row(
            "context:task_context_cap",
            _prose_fixture(_TASK_CONTEXT_MAX_CHARS),
            "per send_message carrying context",
            note=f"cap ceiling (_TASK_CONTEXT_MAX_CHARS={_TASK_CONTEXT_MAX_CHARS} chars of fixture prose)",
        ),
    ]
    return rows, blueprint_extras


# ---------------------------------------------------------------------------
# Snapshot assembly
# ---------------------------------------------------------------------------

#: The exact per-call sum — stated verbatim in every receipt.
PER_CALL_TOTAL_COMPONENTS: tuple[str, ...] = (
    "system_prompt_total",
    "tool_schema_total",
    "context:blueprint (scope_on)",
    "context:project_json",
    "context:critical_notes",
    "context:history",
    "context:shared_meta_kv",
    "context:pok",
)


def _git_head() -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(_REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return result.stdout.strip()
    except Exception:  # noqa: BLE001 — recorded as None, never a crash
        return None



def _rich_agent_meta_for(agent_id: str) -> SimpleNamespace:
    """Build an agent_meta carrying allow/deny/innate_skills from the REAL
    meta.json, so ``ambient_kv_tool_held`` resolves exactly as the daemon.
    """
    meta_path = AGENTS_DIR / agent_id / "meta.json"
    allow: Any = None
    deny: Any = None
    innate_skills: Any = None
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tools = meta.get("tools")
        if isinstance(tools, dict):
            allow = tools.get("allow")
            deny = tools.get("deny")
        elif isinstance(tools, list):
            allow = tools
        innate_skills = meta.get("innate_skills")
    if not isinstance(allow, (list, tuple, set, frozenset, type(None))):
        allow = None
    if not isinstance(deny, (list, tuple, set, frozenset, type(None))):
        deny = None
    if not isinstance(innate_skills, (list, tuple, set, frozenset, type(None))):
        innate_skills = None
    return SimpleNamespace(
        tools=SimpleNamespace(
            allow=list(allow) if isinstance(allow, (list, tuple, set, frozenset)) else allow,
            deny=list(deny) if isinstance(deny, (list, tuple, set, frozenset)) else deny,
        ),
        innate_skills=(
            list(innate_skills)
            if isinstance(innate_skills, (list, tuple, set, frozenset))
            else innate_skills
        ),
    )



def build_snapshot(agent_ids: list[str], label: str) -> dict[str, Any]:
    """Build the full receipt payload for ``agent_ids`` (no writes)."""
    # Import guard FIRST — the same fence main() runs, so programmatic calls
    # (the unit tests) are fenced identically.
    resolved_context_messages = assert_import_guard(_REPO_ROOT, STALE_TREE_PREFIXES)

    from daemon.services.context_messages import (
        ambient_kv_tool_held,
        kv_ambient_require_tool_enabled,
        kb_block_require_tool_enabled,
    )

    # PIN the tool-metadata state to the production COLD-BOOT shape:
    # daemon.manager._warm_loader_caches_sync runs
    # _ensure_tool_metadata_populated() at startup, so a spawned agent's
    # ``dynamic_tools_doc`` is rendered against the WARM-SCAN universe.
    # Without this pin, the first ``create_instance_tools`` call BROADENS the
    # universe in-process and every LATER agent's doc silently changes
    # (observed: sonic-coder doc 674 chars warm vs 2,272 chars broadened).
    from daemon.loader import _ensure_tool_metadata_populated

    _ensure_tool_metadata_populated()

    receivers, _receiver_summary = _MT.load_receivers()
    matched, real_set_info = _MT.load_real_set_fixture()
    rag_enabled = bool(is_rag_enabled())

    agents: dict[str, Any] = {}
    for agent_id in agent_ids:
        if agent_id not in receivers:
            raise SystemExit(
                f"unknown agent {agent_id!r} — not a receiver under agents/ "
                "(check the directory name; bracket-named dirs are literal)"
            )
        system = measure_system_prompt(agent_id)
        post_cache = measure_post_cache_appends(agent_id)
        agents[agent_id] = {
            "role": agent_id,
            "capability": receivers[agent_id]["capability"],
            "tools_allow_count": receivers[agent_id]["tools_allow_count"],
            "kv_ambient_tool_held": bool(
                ambient_kv_tool_held(_rich_agent_meta_for(agent_id))
            ),
            "system": system,
            "post_cache": post_cache,
        }

    # Tool-schema legs run in a SECOND phase, after EVERY agent's system
    # prompt is measured — create_instance_tools broadens the tool-metadata
    # universe (see the note above), so the doc legs must all be taken in the
    # same warm state.
    for agent_id in agent_ids:
        agent = agents[agent_id]
        tools = measure_tool_schema(agent_id)
        # The BROADENED doc — the state after ANY create_instance_tools ran
        # in-process (production order-dependence; the no-TTL PromptCache
        # pins whichever doc rendered first). Reference row, excluded from
        # the composed total.
        broadened_doc = load_tools_doc_for_agent(agent_id, None, None)
        broadened_row = _row(
            "dynamic_tools_doc_post_create_ref",
            broadened_doc.strip() if broadened_doc.strip() else "(empty)",
            "reference (broadened tool-metadata state)",
            note=(
                "REFERENCE ONLY — excluded from the composed total; measured "
                "after this agent's own create_instance_tools (the tool "
                "registry scan broadens the metadata universe vs the boot "
                "warm scan)"
            ),
        )
        agent["broadened_doc_row"] = broadened_row
        agent["tools"] = tools

    for agent_id in agent_ids:
        agent = agents[agent_id]
        context_rows, blueprint_extras = measure_context_rows(matched, receivers, agent_id)
        system = agent["system"]
        post_cache = agent["post_cache"]
        tools = agent["tools"]
        broadened_row = agent["broadened_doc_row"]

        rows = [*system["rows"], post_cache["row"], *tools["rows"], broadened_row, *context_rows]

        # per_call_total — the EXACT component list stated in the receipt.
        def _context_row_value(row_name: str) -> dict[str, Any]:
            row = next(r for r in context_rows if r["name"] == row_name)
            return {"cl100k_base": row["cl100k_base"], "o200k_base": row["o200k_base"]}

        _held = bool(agents[agent_id].get("kv_ambient_tool_held", False))
        try:
            from daemon.services.context_messages import kv_ambient_require_tool_enabled
            _switch_on = kv_ambient_require_tool_enabled()
        except Exception:
            _switch_on = True
        _kv_injected = (not _switch_on) or _held
        _kv_component = (
            _context_row_value("context:shared_meta_kv")
            if _kv_injected
            else {"cl100k_base": 0, "o200k_base": 0}
        )
        component_values = {
            "system_prompt_total": system["system_prompt_total"],
            "tool_schema_total": tools["tool_schema_total"],
            "context:blueprint (scope_on)": _context_row_value("context:blueprint"),
            "context:project_json": _context_row_value("context:project_json"),
            "context:critical_notes": _context_row_value("context:critical_notes"),
            "context:history": _context_row_value("context:history"),
            "context:shared_meta_kv": _kv_component,
            "context:pok": _context_row_value("context:pok"),
        }
        per_call = {
            "cl100k_base": sum(v["cl100k_base"] for v in component_values.values()),
            "o200k_base": sum(v["o200k_base"] for v in component_values.values()),
            "components": list(PER_CALL_TOTAL_COMPONENTS),
            "component_values": component_values,
            "kv_ambient_tool_held": _held,
            "kv_ambient_require_tool": _switch_on,
            "kv_ambient_state": (
                "injected" if _kv_injected
                else "suppressed by ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL gate"
            ),
        }
        per_spawn = {
            "cl100k_base": (
                system["system_prompt_total"]["cl100k_base"]
                + post_cache["tokens"]["cl100k_base"]
            ),
            "o200k_base": (
                system["system_prompt_total"]["o200k_base"]
                + post_cache["tokens"]["o200k_base"]
            ),
            "note": (
                "system_prompt_total + post_cache_appends (context_key + "
                "current-time + defense appends; language/timezone/platform "
                "defaults render no extra section). NOT part of "
                "per_call_total, whose system-prompt leg is the composed "
                "prompt per the brief."
            ),
        }

        agents[agent_id] = {
            "role": agent_id,
            "capability": receivers[agent_id]["capability"],
            "tools_allow_count": receivers[agent_id]["tools_allow_count"],
            "kv_ambient_tool_held": bool(agents[agent_id].get("kv_ambient_tool_held", False)),
            "knowledge_block_injected": bool(system.get("knowledge_block_injected", False)),
            "rows": rows,
            "reconciliation": system["reconciliation"],
            "tool_count": tools["tool_count"],
            "tool_schema": {
                "tool_count": tools["tool_count"],
                "tool_schema_total": tools["tool_schema_total"],
                "tool_schema_descriptions": tools["tool_schema_descriptions"],
            },
            "tool_top25": tools["tool_top25"],
            "blueprint": blueprint_extras,
            "post_cache_appends_tokens": post_cache["tokens"],
            "per_call_total": per_call,
            "per_spawn_total": per_spawn,
        }

    module_sha256 = {}
    for rel, module_name in _MEASURED_MODULES.items():
        module = sys.modules.get(module_name)
        file_path = getattr(module, "__file__", None)
        if file_path and Path(file_path).exists():
            module_sha256[rel] = _sha256_file(Path(file_path))
        else:  # pragma: no cover — a missing module is a real bug
            raise RuntimeError(f"measured module not imported: {module_name}")

    kv_bytes = _kv_fixture_serialized_bytes()
    fixture_notes = [
        "real 5-set blueprint fixture: tests/benchmarks/fixtures/blueprints/"
        f"real-matched-set.json sha256={real_set_info['sha256'][:12]}… verified "
        f"(rows={real_set_info['row_count']}, content_chars="
        f"{real_set_info['content_chars_total']})",
        "scope query: " + SCOPE_QUERY_SOURCE + f" (chars={len(SCOPE_QUERY)})",
        "shared_knowledge row measured directly from agents/_prompt_system/"
        "knowledge*.md because is_rag_enabled()=False offline (the loader "
        "returns '' and RAG/knowledge tools are absent from the schema; the "
        "schema total under-counts by those tools)",
        "post-cache appends: individual appenders on an empty base; fixed now="
        f"{FIXED_NOW.isoformat()}; language default 'Auto' (no section); "
        "timezone None (legacy format); platform None; no default agent meta "
        "carries inject_allowed_models (allowed_models=[] stub)",
        "context:project_json measured via build_project_context_message "
        "(wrapper-inclusive [SYSTEM CONTEXT: Related Project]); "
        "context:critical_notes / context:history measured as standalone "
        "sections (they render INSIDE that block — summing both plus the "
        "project_json row slightly over-counts the merged block, stated "
        "here for honesty)",
        "context:shared_meta_kv fixture: 45 keys fd.<NN>.status, serialized "
        f"sorted-indent JSON = {kv_bytes} bytes (~7.1 KB; the front door "
        "reported ~10 KB on a live Ari root — offline fixture, NOT a live "
        "measurement)",
        "context:shared_meta_kv is now rendered COMPACT (separators=(',', ':')) "
        "with a NAMED per-key cap (KV_RENDER_KEY_CAP_CHARS=2000, truncate + "
        "POK-style marker) and a NAMED per-section cap (KV_RENDER_SECTION_CAP_CHARS"
        "=4096, shed keys in DESCENDING KEY-NAME order until the escaped "
        "body fits, count in _omitted_kv_keys); see the "
        "kv_render_caps entry in this receipt's basis",
        "context:shared_knowledge row is now GATE-AWARE (item 3): measured "
        "through the NEW loader gate — injected only for agents holding the "
        "knowledge category; the composed total reflects the real injection",
        "context:shared_meta_kv_populated_10kb fixture: 45 keys fd.<NN>.status "
        "with a ~100-char day-note per key, serialized sorted-indent JSON = "
        f"{len(json.dumps(_kv_populated_10kb_fixture(), sort_keys=True, indent=2))} "
        "bytes (~10 KB; the front door's live Ari-root shape before ari lost "
        "the tool — OFFLINE FIXTURE)",
        "context:pok fixture: 8 stub entries ~250 chars each, "
        "wrapper-inclusive; cap POK_BLOCK_MAX_CHARS=2900",
        "context:room_block_ceiling / context:task_context_cap: prose "
        "fixtures sliced to ROOM_BLOCK_MAX_CHARS=4000 / _TASK_CONTEXT_MAX_CHARS"
        "=4000 chars (cap ceilings; live content DB-bound)",
        "context:memoir_budget_ceiling: declared budgets 2000+4000+3000=9000 "
        "tokens (daemon.services.memoir_briefing); "
        "context:snapshot_digest_ceiling: declared 25000 "
        "(SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS)",
        "context:auto_load_skills: DB-bound skill_bank bodies; not measured "
        "offline (tokens null)",
        "dynamic-skill agents (developer/worker/tester): skill-set.yaml "
        "dynamic skills are loaded by the manager, NOT by daemon.loader — "
        "they are NOT in the system-prompt rows (stated honestly)",
        "dynamic_tools_doc is measured in the boot WARM-scan tool-metadata "
        "state (daemon.loader._ensure_tool_metadata_populated — the same "
        "state daemon.manager._warm_loader_caches_sync establishes at "
        "startup); each agent also carries "
        "dynamic_tools_doc_post_create_ref measured after its own "
        "create_instance_tools, because the registry scan BROADENS the "
        "universe in-process (observed sonic-coder doc 674 chars warm vs "
        "2,272 chars broadened) — production doc content is order-dependent "
        "on instance builds and the no-TTL PromptCache pins whichever "
        "rendered first (pre-existing production behavior, reported "
        "honestly)",
        "forced switch states (production defaults, ambient env cannot skew): "
        + ", ".join(f"{k}={v}" for k, v in FORCED_SWITCHES.items())
        + f"; {_SCOPE_SWITCH} forced per-leg (1=scope_on row, 0=scope_off reference)",
        "per_call_total_components = system_prompt_total + tool_schema_total "
        "+ context:blueprint(scope_on) + context:project_json + "
        "context:critical_notes + context:history + context:shared_meta_kv + "
        "context:pok — scope_guide and the scope_off reference row are "
        "EXCLUDED",
        "no database contact; all fixtures committed or synthetic; POSTGRES_* "
        "env never read; no network (encoders load from the local tiktoken "
        "cache /tmp/data-gym-cache)",
    ]

    return {
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "basis": {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "label": label,
            "tiktoken_version": tiktoken.__version__,
            "encodings": ["cl100k_base", "o200k_base"],
            "primary_encoding": "cl100k_base",
            "serialization": "json.dumps(sort_keys=True, separators=(',', ':'))",
            "python": sys.version.split()[0],
            "git_head": _git_head(),
            "module_sha256": module_sha256,
            "context_messages_resolved_path": _repo_rel_path(resolved_context_messages),
            "tree_under_test_is_worktree": (_REPO_ROOT / ".git").is_file(),
            "import_guard_passed": True,
            "rag_enabled": rag_enabled,
            "forced_switches": {**FORCED_SWITCHES, _SCOPE_SWITCH: "per-leg"},
            "kv_ambient_require_tool": bool(kv_ambient_require_tool_enabled()),
            "kb_block_require_tool": bool(kb_block_require_tool_enabled()),
            "kv_ambient_gate_helper": "daemon.services.context_messages.ambient_kv_tool_held",
            "kv_render_caps": {
                "KV_RENDER_KEY_CAP_CHARS": 2000,
                "KV_RENDER_SECTION_CAP_CHARS": 4096,
                "KV_RENDER_OMITTED_TAIL_KEY": "_omitted_kv_keys",
            },
            "fixture_notes": fixture_notes,
        },
        "agents": agents,
    }


# ---------------------------------------------------------------------------
# Receipt writer (atomic + scrubbed + the no-/home/ hard assert)
# ---------------------------------------------------------------------------


def _write_atomic(path: Path, text: str) -> None:
    """Atomic write — a failed write never corrupts a receipt."""
    path.parent.mkdir(parents=True, exist_ok=True)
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
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def render_receipt_json(snapshot: dict[str, Any]) -> str:
    """Scrub → serialize → HARD-assert no ``/home/`` substring escapes."""
    scrubbed = strip_absolute_paths(
        snapshot, _REPO_ROOT, stale_prefixes=STALE_TREE_PREFIXES
    )
    text = json.dumps(scrubbed, indent=2, sort_keys=True) + "\n"
    if "/home/" in text:
        raise RuntimeError(
            "RECEIPT REFUSED: the emitted JSON contains a '/home/' substring — "
            "absolute host paths must never reach a committed receipt."
        )
    if "/Users/" in text or "/root/" in text:
        raise RuntimeError(
            "RECEIPT REFUSED: the emitted JSON contains an absolute host path "
            "(/Users/ or /root/) — repo-relative paths only."
        )
    return text


# ---------------------------------------------------------------------------
# Text rendering
# ---------------------------------------------------------------------------

_COLUMNS = ("section", "chars", "cl100k", "o200k", "cadence")


def render_text(snapshot: dict[str, Any]) -> str:
    """One readable table per agent (section | chars | cl100k | o200k | cadence)."""
    basis = snapshot["basis"]
    lines: list[str] = []
    lines.append(
        f"=== injected-context tokens — label={basis['label']} "
        f"date={basis['date']} git_head={str(basis.get('git_head'))[:12]} ==="
    )
    lines.append(
        "import guard: "
        + ("PASS" if basis.get("import_guard_passed") else "FAIL")
        + f" module={basis.get('context_messages_resolved_path')}"
        + f" sha256={str(basis.get('module_sha256', {}).get('daemon/services/context_messages.py'))[:12]}"
        + f" worktree={basis.get('tree_under_test_is_worktree')}"
        + f" rag_enabled={basis.get('rag_enabled')}"
    )
    lines.append(
        "encodings: cl100k_base + o200k_base (tiktoken "
        f"{basis['tiktoken_version']}) — every figure states its basis"
    )
    lines.append("")
    for role, agent in snapshot["agents"].items():
        recon = agent["reconciliation"]
        lines.append(
            f"--- agent: {role} (capability={agent['capability']}, "
            f"tools_allow_count={agent['tools_allow_count']}) ---"
        )
        header = f"  {_COLUMNS[0]:<38}{_COLUMNS[1]:>9}{_COLUMNS[2]:>9}{_COLUMNS[3]:>9}  {_COLUMNS[4]}"
        lines.append(header)
        for row in agent["rows"]:
            chars = row["chars"] if row["chars"] is not None else "-"
            cl = row["cl100k_base"] if row["cl100k_base"] is not None else "-"
            o2 = row["o200k_base"] if row["o200k_base"] is not None else "-"
            lines.append(
                f"  {row['name']:<38}{str(chars):>9}{str(cl):>9}{str(o2):>9}  {row['cadence']}"
            )
        lines.append(
            f"  reconciliation: reconciled={recon['reconciled']} "
            f"reconstruction_byte_identical={recon['reconstruction_byte_identical']} "
            f"section_sum={recon['section_sum_cl100k_base']} + separators="
            f"{recon['separator_overhead_cl100k_base']} = composed="
            f"{recon['composed_total_cl100k_base']} (cl100k_base)"
        )
        lines.append(
            f"  per_call_total: cl100k={agent['per_call_total']['cl100k_base']} "
            f"o200k={agent['per_call_total']['o200k_base']}"
            f"  components={' + '.join(agent['per_call_total']['components'])}"
        )
        lines.append(
            f"  per_spawn_total (system + post-cache appends): "
            f"cl100k={agent['per_spawn_total']['cl100k_base']} "
            f"o200k={agent['per_spawn_total']['o200k_base']}"
        )
        top = agent["tool_top25"][:5]
        if top:
            lines.append("  top tools (cl100k_base total tokens):")
            for item in top:
                lines.append(
                    f"    {item['name']:<28}{item['total_tokens_cl100k_base']:>7}"
                    f"  (desc {item['description_tokens_cl100k_base']})"
                )
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--agents",
        default=",".join(DEFAULT_AGENTS),
        help="comma-separated agent list (default: the brief's 8-agent set)",
    )
    parser.add_argument(
        "--label",
        default="current",
        choices=("baseline", "current"),
        help="receipt label (recorded in the basis; cosmetic)",
    )
    parser.add_argument("--json", default=None, help="write the receipt JSON here")
    parser.add_argument("--text", default=None, help="write the readable tables here")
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
    args = parser.parse_args(argv)

    # M3 — a failed stale-prefix derivation must REFUSE, never run unfenced.
    if _STALE_DERIVATION_ERROR:
        print(f"STALE-PREFIX DERIVATION FAILED: {_STALE_DERIVATION_ERROR}", file=sys.stderr)
        return 8

    # AC11 import guard: fail LOUDLY before ANY measurement. Exit 3 = guard.
    expected_prefix = (
        Path(args.expect_prefix).expanduser().resolve() if args.expect_prefix else _REPO_ROOT
    )
    stale_prefixes = tuple(args.stale_prefix or ()) + STALE_TREE_PREFIXES
    try:
        assert_import_guard(expected_prefix, stale_prefixes)
    except ImportGuardError as exc:
        print(f"IMPORT GUARD FAILED: {exc}", file=sys.stderr)
        return 3

    agent_ids = [part.strip() for part in args.agents.split(",") if part.strip()]
    if not agent_ids:
        print("No agents requested — nothing to measure.", file=sys.stderr)
        return 2

    snapshot = build_snapshot(agent_ids, args.label)

    if args.json is None and args.text is None:
        # DEFAULT: print the tables to stdout and write NOTHING in the repo.
        print(render_text(snapshot))
        return 0

    if args.json:
        json_text = render_receipt_json(snapshot)
        _write_atomic(Path(args.json).expanduser().resolve(), json_text)
        print(f"receipt JSON written: {args.json}", file=sys.stderr)
    if args.text:
        _write_atomic(Path(args.text).expanduser().resolve(), render_text(snapshot) + "\n")
        print(f"receipt text written: {args.text}", file=sys.stderr)
    # Short stdout summary (the full tables live in the text receipt).
    for role, agent in snapshot["agents"].items():
        per_call = agent["per_call_total"]
        print(
            f"{role:<14} system={agent['reconciliation']['composed_total_cl100k_base']:>6}"
            f" tools={agent['tool_schema']['tool_schema_total']['cl100k_base']:>6}"
            f" per_call(cl100k)={per_call['cl100k_base']:>7}"
            f" per_call(o200k)={per_call['o200k_base']:>7}"
            f" reconciled={agent['reconciliation']['reconciled']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
