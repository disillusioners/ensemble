"""ContextMessageBuilder — pure builder functions for context HumanMessages.

Phase 1 of the Context Injection Restructure plan. This module is a
standalone foundation that produces ``[SYSTEM CONTEXT: ...]`` tagged
``HumanMessage`` instances for all ``CONTEXT_KIND_*`` kinds
(``project``, ``shared_context``, ``auto_load_skills``, ``skills``,
``task_context``, ``blueprint``, ``project_scope_guide``).

The builders are intentionally pure and unit-testable in isolation —
they accept already-fetched data and return either a ``HumanMessage``
or ``None`` when there is no content to emit. Side-effecting concerns
(DB queries, RAG matching, skill search) are isolated inside the
async orchestrator :func:`assemble_context_messages`, which calls
into the existing services (``get_shared_context``,
``SkillInjectionService.inject_skills``, the project / metadata
repositories) and threads the results through the pure builders.

Design follows the plan:

* **ADR-4** — message format
  ``[SYSTEM CONTEXT: <title>]\\n\\n<content>``.
* **ADR-5** — ``additional_kwargs`` carries ``injected_message=True``
  and ``context_kind`` so downstream code (compaction re-append,
  ``GET /messages`` API display) can identify the message.
* **ADR-7** — drop XML fences for the data body, but keep character
  escaping (``&`` / ``<`` / ``>`` → unicode escapes) for embedded
  untrusted content so a malicious KV or note value cannot break the
  context block. The system-prompt-level prompt-injection defense
  instruction lives on the persona side (added in Phase 2).
* **ADR-10** — preserve the ``[System Inject]`` → ``[SYSTEM CONTEXT:
  Skills]`` switch — the old preamble is stripped before the new
  prefix is applied, so the rebuilt message reads cleanly.
* **ADR-11** — KV metadata merges into the same ``[SYSTEM CONTEXT:
  Related Project]`` message instead of a separate appender.
* **ADR-13** — pre-Phase-C stack is OUT OF SCOPE. These
  builders are consumed only by the ensemble ``agent_node`` path
  (Phase 3). Retired single-message merging is archived under
  ``legacy/`` per Phase A.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import uuid
from typing import Any, NamedTuple

from langchain_core.messages import HumanMessage

from daemon import constants as _constants
from daemon.config import _resolve_kv_ambient_system_default_enabled
from daemon.constants import BLUEPRINT_ACTIVE_METADATA_KEY, SYSTEM_DEFAULT_PROJECT_NAME
from daemon.loader import estimate_tokens
from daemon.repositories.skill.repository import is_servable_skill

# Phase 1a T3 — neutral leaves: the shared env-flag helper and the blueprint
# scoper. Both are imported here so the Phase 0 kill switches and the Phase 1a
# scope switch share ONE polarity rule, and so the file-refs helper exists once.
from .._env_flag import env_flag_enabled
from ._blueprint_scope import (
    BLUEPRINT_SCOPE_ENV,
    RULE_SCOPE_SWITCH_OFF,
    RULE_SCOPER_EXCEPTION,
    build_scoped_blueprint_block,
    safe_file_refs,
)
from .pok_injection import (  # noqa: F401 — __all__ re-export; the block lives in pok_context
    POK_INJECTION_FLAG,
)
from .skill_identity_dedupe import (
    inject_skills_deduped,
    strip_duplicate_skill_sections,
    turn1_skill_dedup_enabled,
)
from .skill_injection_metrics import (
    AUTO_LOAD_DROPPED_TOTAL,
    get_auto_load_dropped_by_reason,
    get_auto_load_dropped_total,
    record_auto_load_dropped,
    record_deactivated_served,
    reset_auto_load_dropped_total,
)
from .skill_head_selection import (
    ACTION_REFUSE,
    resolve_for_serving,
    resolution_envelope,
)
from .skill_lineage_head import (
    check_injected_skill_staleness,
    render_stale_version_marker,
)
from .skill_metrics_service import REPLACED_SKILLS_METADATA_KEY

# Phase-2 selector lazy import keeps the module-level surface
# small; the orchestrator itself owns imports of the heavier
# service dependencies it needs.
from .critical_notes_selection_orchestrator import (
    _maybe_tiered_critical_notes,
    install_critical_notes_selection_config,
)

# ── P6 H2 (2026-11-16): the moved blocks are RE-EXPORTED here so the
# historical import surface is unchanged (a MOVE, not a fork) —
# ``context_block`` owns the shared block primitives, ``joined_room_context``
# owns the agent group chat room block + its constants.
from .context_block import (
    CONTEXT_PREFIX,
    CONTEXT_SUFFIX,
    _make_context_message,
    _stable_id_for,
    escape_for_context_block,
)
from .joined_room_context import (
    CONTEXT_KIND_JOINED_ROOM,
    ROOM_BLOCK_MAX_CHARS,
    ROOM_DIGEST_LAST_N,
    ROOM_DIGEST_LINE_MAX_CHARS,
    ROOM_DIGEST_MAX_CHARS,
    ROOM_GUIDELINES_TEXT,
    ROOM_LABEL_MAX_CHARS,
    ROOM_LABEL_MIN_CHARS,
    ROOM_ROSTER_MAX_CHARS,
    build_joined_room_context_message,
)
# ── The functional-gate fix round (2026-11-24): the POK context block is
# RE-EXPORTED here so the historical import surface is unchanged (a MOVE,
# not a fork) — ``pok_context`` owns the block, its seam and the
# context-block kind (the same discipline as the P6 H2 extraction above).
from .pok_context import (
    CONTEXT_KIND_POK,
    _maybe_pok_context_message,
    _read_instance_metadata,
    build_pok_context_message,
)
# ── Empress_Love Part 2: the daemon-injected prompt block for ari ──
from .empress_lovely_care_context import (
    CONTEXT_KIND_EMPRESS_LOVELY_CARE,
    EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES,
    EMPRESS_LOVELY_CARE_TITLE,
    _maybe_empress_lovely_care_context_message,
    build_empress_lovely_care_context_message,
    empress_lovely_care_block_state_in,
)
# ── chat-bound-instance-lifecycle P4a: the successor's opening-context
# block is RE-EXPORTED here so the historical import surface is
# unchanged (the POK-seam pattern — a move/re-export, not a fork).
from .supersession_context import (
    CONTEXT_KIND_SUPERSESSION_NOTE,
    SUPERSESSION_NOTE_BLOCK_TITLE,
    SUPERSESSION_NOTE_FLAG,
    _maybe_supersession_note_message,
    build_supersession_note_message,
    supersession_note_block_present,
)

logger = logging.getLogger(__name__)


# ─── Module constants ─────────────────────────────────────────────────────────


# Context kind enum values — see ADR-5. Stored as plain string
# constants (rather than ``enum.StrEnum``) so ``additional_kwargs``
# values remain JSON-serializable in checkpoint snapshots / API
# responses without an explicit encoder.
CONTEXT_KIND_PROJECT = "project"
CONTEXT_KIND_SHARED_CONTEXT = "shared_context"
CONTEXT_KIND_AUTO_LOAD_SKILLS = "auto_load_skills"
CONTEXT_KIND_SKILLS = "skills"
CONTEXT_KIND_TASK_CONTEXT = "task_context"
CONTEXT_KIND_BLUEPRINT = "blueprint"
CONTEXT_KIND_PROJECT_SCOPE_GUIDE = "project_scope_guide"
# Standalone ambient shared-meta-KV host (kv-ambient-awareness-fix
# C2 / decisions.md D7 — RATIFIED). The system-default project path
# (which substitutes the scope guide for the project JSON dump) has
# no KV renderer of its own; this kind is the durable key downstream
# consumers (FE styling, compaction re-append, ``GET /messages``
# filters) key on — phase3-plan.md Risk 4: consumers filter by
# ``context_kind``, never by index or title.
CONTEXT_KIND_SHARED_META_KV = "shared_meta_kv"

# chat-bound-instance-lifecycle P4a (plan §2.8): the successor's
# opening-context line — a typed ``[SYSTEM CONTEXT: Superseded
# Predecessor]`` block, stable id ``supersession_note:{instance_id}``.
CONTEXT_KIND_SUPERSESSION_NOTE = "supersession_note"


# ── Phase 0 QW3 — blueprint progressive disclosure ──────────────────────────
#: Default ON. ``ENSEMBLE_BLUEPRINT_PROGRESSIVE=0`` restores the legacy full
#: verbatim blueprint dump (kill switch). The compact index emits a title, a
#: ~200-char summary and a ``blueprint_get`` pointer per matched blueprint.
_BLUEPRINT_PROGRESSIVE_ENV = "ENSEMBLE_BLUEPRINT_PROGRESSIVE"
_BLUEPRINT_SUMMARY_CHARS = 200


def blueprint_progressive_enabled() -> bool:
    """Return whether compact blueprint injection is active (default: True)."""
    return env_flag_enabled(_BLUEPRINT_PROGRESSIVE_ENV)


# ── Phase 1a — blueprint scope-trim (the 7th switch) ────────────────────────
#: Default ON. ``ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`` restores today's full
#: verbatim block for every role. This is a SEPARATE lever from
#: ``ENSEMBLE_BLUEPRINT_PROGRESSIVE`` (which stays the master restore of the
#: full block): the scope switch only gates the SCOPED path for roles
#: WITHOUT ``blueprint_get``.
# (the canonical name lives in daemon/services/_blueprint_scope.py as BLUEPRINT_SCOPE_ENV)


def blueprint_scope_trim_enabled() -> bool:
    """Return whether the scoped blueprint render is active (default: True)."""
    return env_flag_enabled(BLUEPRINT_SCOPE_ENV)


# ── Phase 0 QW5 — metadata absolute-cap supersession ─────────────────────────
#: Default ON. ``ENSEMBLE_METADATA_ABSOLUTE_CAP=0`` re-opens the legacy
#: ``dropped == len(variable_keys)`` recovery hatch (POK §4.8 AC6/AC15).
_METADATA_CAP_ENV = "ENSEMBLE_METADATA_ABSOLUTE_CAP"


def metadata_absolute_cap_enabled() -> bool:
    """Return whether the absolute 16,384-char metadata cap is active."""
    return env_flag_enabled(_METADATA_CAP_ENV)


# ── Ambient Shared-Meta-KV tool gate (kv-tool-gate, 2026-12-21) ─────────────
#: Default ON. ``ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0`` restores the
#: pre-change UNCONDITIONAL ambient KV injection (the incident-revert
#: path): the ``[SYSTEM CONTEXT: Shared Meta KV]`` block is emitted
#: whenever the tree-root partition is non-empty, regardless of the
#: agent's effective tool allow-list. With the switch ON (default) the
#: block is suppressed for an agent that does not hold the
#: ``shared_meta_kv`` tool category (see :func:`ambient_kv_tool_held`) —
#: an agent with no tool left to read or clear the partition must not
#: keep paying the block every turn (front-door order 2026-12-21).
_KV_AMBIENT_REQUIRE_TOOL_ENV = "ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL"


def kv_ambient_require_tool_enabled() -> bool:
    """Return whether the ambient KV block requires the tool (default: True)."""
    return env_flag_enabled(_KV_AMBIENT_REQUIRE_TOOL_ENV)


# ── The ``## Knowledge Base`` block gate (kb-block-gate, 2026-12-21) ──────
_KB_BLOCK_REQUIRE_TOOL_ENV = "ENSEMBLE_KB_BLOCK_REQUIRE_TOOL"


def kb_block_require_tool_enabled() -> bool:
    """Return whether the KB block requires the knowledge tool (default: True)."""
    return env_flag_enabled(_KB_BLOCK_REQUIRE_TOOL_ENV)


# Hallucination-recovery ladder phase 1 (A-4/T-11): the durable loop
# repair doc ("what was attempted" summary emitted by
# ``daemon/services/symptom_repair_engine.py``). Stamping the doc with
# this kind puts it in the permanently non-selectable / hoisted bucket
# of the compaction three-bucket partition — the doc survives every
# later compaction verbatim (mirrors how compaction docs and system
# context blocks are treated) instead of being summarizable history.
CONTEXT_KIND_SYMPTOM_REPAIR = "symptom_repair"
# Child-terminal contradiction detection CONTEXT_KIND retained (2026-09-18
# user decision, D-CTD-7): the ``child_report_check`` note MESSAGE is
# removed at the mint site, but the context_kind string stays as a
# stable enum value because
# ``daemon/services/attestation_resolver_activation.py::_is_child_report_check_note``
# uses it to detect note-shaped messages that older agents may have
# preserved through compaction (the resolver's A-signal surface is
# untouched — only the producer side is gone). The mint site's
# ``_stable_id_for('child_report_check', ...)`` call is the only
# production caller of the corresponding stable-id branch and is
# deleted with the note, so the branch is removed too (no remaining
# callers; tests for the branch are deleted in
# ``tests/unit/test_child_terminal_contradiction.py``).
CONTEXT_KIND_CHILD_REPORT_CHECK = "child_report_check"
# Agent Snapshot v1 (PR4 — design-exploration §4.3 / R2): the
# warm-start digest block. Stamping the digest with this kind places
# it in the permanently non-selectable / hoisted bucket of the
# compaction three-bucket partition (the hoist is truthy-keyed on any
# ``context_kind`` string — zero compaction changes), so the digest
# survives every later compaction verbatim. Stable message id
# ``snapshot_digest:{instance_id}`` — ``add_messages`` supersedes in
# place (one-digest-per-instance). Written to
# ``instance_metadata["snapshot_digest"]`` by the spawn tool's atomic
# ``set_metadata_many`` (Wave 2b); THIS module only reads/consumes.
CONTEXT_KIND_SNAPSHOT_DIGEST = "snapshot_digest"

# Memoir Store v1 (memoir P5, D5.1): the wake briefing kind. Stamping
# ``context_kind="memoir"`` is the WHOLE compaction change (D5.3/AM-40):
# the hoist is truthy-keyed on any ``context_kind``
# (``daemon/_content_hardening.py``, ``is_hoisted_injected``) — there is
# NO membership set to add the kind to. Stable message id
# ``memoir:{agent_id}`` — one block per agent, ``add_messages``
# supersedes in place. The block is BUILT here but the once-flag is
# written by the CONSUMER (``instance_messaging.py``, D5.4/AM-22).
CONTEXT_KIND_MEMOIR = "memoir"

# Memoir Store v2 (phase 6, T6.4 / V2-D 6.4 / V2-Q1 amended Option B): the
# WAKE-REFRESH block kind. Evaluated ONLY on a SCHEDULER wake of ari (the
# ``wake_source`` thread — see ``_maybe_memoir_refresh_message``), the block
# renders the FRESH briefing payload (persona, keepsakes, the [PROPOSALS]
# zone, dynamic catch-up) ALONGSIDE the scheduler's own message.
#
# NO ONCE-FLAG: the refresh must re-fire on EVERY qualifying wake. Dedup
# across turns is STRUCTURAL — the stable id ``memoir_refresh:{instance_id}``
# makes ``add_messages`` supersede the prior refresh row in place, so a
# session that wakes N times carries exactly ONE current refresh block.
# Stamping ``context_kind`` also lands the block in the truthy-keyed hoist
# bucket, so compaction preserves it verbatim with zero new plumbing.
#
# THE L4 PRODUCT RULING IS NOT VIOLATED: the scheduler's OWN message stays
# an unstamped bare ``MessageType.HUMAN`` (``scheduler`` is deliberately
# absent from ``INTERNAL_STAMPED_SOURCE_PREFIXES``). This block is a
# SEPARATE, parallel, stamped context message — it never touches the alarm
# template or the wake message's kwargs.
CONTEXT_KIND_MEMOIR_REFRESH = "memoir_refresh"

_AMBIENT_KV_FRESH: bool | None = None
_AMBIENT_KV_FRESH_BOOT_LOG_EMITTED = False


# ── Agent Snapshot digest (warm-start) — PR4 read/consume seam ────────────
# The metadata WRITE at spawn is Wave 2b's tool path (atomic
# ``set_metadata_many`` of ``instance_metadata["snapshot_digest"]`` +
# ``spawned_from_snapshot_id``, R6b). THIS seam only reads/consumes:
# on TURN 1, ``assemble_context_messages`` renders the stored digest
# into a ``[SYSTEM CONTEXT: Agent Snapshot Digest]`` block.
#
# Escape-then-cap ordering (developer-verified discipline, design
# §4.3): ``_make_context_message`` does NOT escape — run
# :func:`escape_for_context_block` FIRST (escaping can expand content
# up to ~6×), THEN enforce the D6-ratified hard ceiling of ~25k
# tokens, strictly counted (tiktoken cl100k via
# :func:`daemon.loader.estimate_tokens`), TAIL-truncating with a
# ``snapshot_search``-for-full-body hint. Truncate, never skip — a
# digest that silently doesn't land defeats warm-start. The cap
# bounds INJECTION, not knowledge — the full digest (with
# refs/artifacts) persists in the DB.
SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS = 25_000
# Wrapper that :func:`_make_context_message` prepends to the digest body
# to form the final ``HumanMessage.content``. The cap function subtracts
# this overhead from the body budget so the FINAL assembled message
# (wrapper + body) sits AT OR UNDER the ceiling — Wave 2a pre-step fix
# (the bare-body cap could let the final message exceed the ceiling by
# the wrapper's token cost; observed ~25008 against a 25k ceiling).
_SNAPSHOT_DIGEST_WRAPPER = (
    f"{CONTEXT_PREFIX}Agent Snapshot Digest{CONTEXT_SUFFIX}"
)
_SNAPSHOT_DIGEST_WRAPPER_TOKENS = estimate_tokens(_SNAPSHOT_DIGEST_WRAPPER)
_SNAPSHOT_DIGEST_TRUNCATION_HINT = (
    "\n\n… (digest truncated at the "
    f"{SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS}-token injection "
    "ceiling — use snapshot_search for the full body)"
)


def render_snapshot_digest_body(value: Any) -> str | None:
    """Render the stored ``snapshot_digest`` metadata value to block text.

    Accepts the two shapes the write side may produce:

    * ``dict`` — the digest JSONB (R11 8-tuple + provenance): the
      MANDATORY provenance block renders ATOP the digest (§9
      mitigation d), then the task summary, then the 8 sections.
    * ``str`` — a pre-rendered body (back-compat shape), passed
      through as-is.

    Returns ``None`` for empty/blank values (no block emitted).
    """
    if value is None:
        return None
    if isinstance(value, str):
        body = value.strip()
        return body or None
    if not isinstance(value, dict):
        return None

    lines: list[str] = []
    provenance = value.get("provenance") or {}
    if isinstance(provenance, dict) and provenance:
        lines.append("**Provenance** (a lead, not ground truth — hold "
                     "warm-started conclusions to the same evidence rule "
                     "as cold ones)")
        for key in (
            "source_instance_id",
            "effective_model",
            "prompt_version",
            "captured_at",
        ):
            if provenance.get(key):
                lines.append(f"- {key}: {provenance[key]}")
        for banner in provenance.get("banner") or []:
            lines.append(f"- ⚠ {banner}")
    if value.get("task_summary_text"):
        lines.append("")
        lines.append(str(value["task_summary_text"]))
    for key, header in (
        ("decisions", "Decisions"),
        ("gotchas", "Gotchas"),
        ("conventions", "Conventions"),
        ("open_threads", "Open threads"),
        ("artifact_refs", "Artifact refs"),
        ("worked_vs_wasted", "Worked vs wasted"),
        ("workflow_refinements", "Workflow refinements"),
        ("judgment_calls", "Judgment calls"),
    ):
        entries = value.get(key) or []
        if not entries:
            continue
        lines.append("")
        lines.append(f"## {header}")
        for entry in entries:
            lines.append(f"- {entry}")
    body = "\n".join(lines).strip()
    return body or None


def cap_snapshot_digest_for_injection(
    escaped_body: str,
    *,
    wrapper_overhead_tokens: int | None = None,
) -> str:
    """Enforce the D6 ~25k-token ceiling on the ESCAPED digest body.

    STRICTLY counted (:func:`daemon.loader.estimate_tokens`,
    tiktoken cl100k). TAIL-truncates (the provenance block and the
    steering-ordered decisions live at the head; dropped content is
    the tail) and appends the ``snapshot_search``-for-full-body hint
    — truncate, never skip.

    **Wave 2a pre-step fix (wrapper budget):** the FINAL injected
    message is ``wrapper_prefix + body``. The bare-body cap left the
    final message up to ~``wrapper_tokens`` over the ceiling (the
    observed case hit ~25008 against a 25k ceiling). The fix subtracts
    the wrapper's token cost from the body budget so the FINAL
    assembled message sits AT OR UNDER
    :data:`SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS`.

    The ``wrapper_overhead_tokens`` kwarg defaults to the
    snapshot-digest wrapper constant (:data:`_SNAPSHOT_DIGEST_WRAPPER_TOKENS`)
    and is exposed for unit-test scenarios that need a different
    overhead (or to assert against ``0`` for the legacy bare-body
    contract).

    The FINAL content (wrapper + truncated head + hint) is asserted
    to sit under the ceiling: the injection hook fails loud rather
    than ever landing an over-cap block.
    """
    if wrapper_overhead_tokens is None:
        wrapper_overhead_tokens = _SNAPSHOT_DIGEST_WRAPPER_TOKENS

    if estimate_tokens(escaped_body) <= SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS:
        return escaped_body

    hint = _SNAPSHOT_DIGEST_TRUNCATION_HINT
    hint_tokens = estimate_tokens(hint)
    # Body budget reserves BOTH the wrapper's tokens AND the hint's
    # tokens so wrapper + (head + hint) stays at or under the ceiling.
    body_budget = (
        SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS
        - wrapper_overhead_tokens
        - hint_tokens
    )
    if body_budget < 0:
        # Pathological: wrapper alone exceeds the ceiling. Fail loud
        # rather than silently produce an over-cap block.
        raise AssertionError(
            "snapshot digest wrapper overhead "
            f"({wrapper_overhead_tokens}t) + hint "
            f"({hint_tokens}t) exceeds the "
            f"{SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS}-token ceiling"
        )
    # Binary search the largest head (in chars) whose token count
    # fits the post-hint budget — deterministic, strictly counted.
    lo, hi = 0, len(escaped_body)
    best = escaped_body
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = escaped_body[:mid].rstrip()
        if estimate_tokens(candidate) <= body_budget:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    capped = best + hint
    # FINAL-message ceiling check: wrapper + body ≤ ceiling.
    # Replaces the prior bare-body assert (the Wave 2a fix); the
    # assert was converted to a raise so the guard survives
    # `python -O` (tidier pass).
    final_tokens = wrapper_overhead_tokens + estimate_tokens(capped)
    if final_tokens > SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS:
        raise RuntimeError(
            "snapshot digest injection exceeded the "
            f"{SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS}-token ceiling "
            f"(wrapper={wrapper_overhead_tokens}t + body={estimate_tokens(capped)}t "
            f"= {final_tokens}t)"
        )
    return capped


async def _build_snapshot_digest_message(
    instance_id: str,
    manager: Any,
) -> HumanMessage | None:
    """Build the turn-1 warm-start digest block, or ``None``.

    Reads ``instance_metadata["snapshot_digest"]`` (single DB read;
    a failed read must NOT abort context assembly — swallow and
    skip). Escape FIRST, then cap (see the module-seam comment
    above), then emit via :func:`_make_context_message` with the
    stable id ``snapshot_digest:{instance_id}``.
    """
    repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        return None
    try:
        row = await asyncio.to_thread(repo.get, instance_id)
        value = (row.instance_metadata or {}).get("snapshot_digest") if row else None
    except Exception as exc:
        logger.warning(
            f"[ContextMessages] snapshot_digest read failed for "
            f"{instance_id[:8]}...: {exc}"
        )
        return None
    body = render_snapshot_digest_body(value)
    if body is None:
        return None
    escaped = escape_for_context_block(body)
    capped = cap_snapshot_digest_for_injection(escaped)
    return _make_context_message(
        CONTEXT_KIND_SNAPSHOT_DIGEST,
        "Agent Snapshot Digest",
        capped,
        id_=f"snapshot_digest:{instance_id}",
    )


# ── Memoir wake briefing (memoir P5) — the seam gate ─────────────────────
# The briefing is BUILT here and NOWHERE ELSE is it gated: the seam runs
# on EVERY turn, the once-flag is read FRESH each assembly (revive-safe,
# D5.11), the ari gate reads ``row.agent_id`` from the SAME off-loop
# read that fetches the flag (D5.5 — ONE read, two consumers, DD-13:
# never a caller-supplied key), and the knob is re-read per assembly
# (D5.13). This function BUILDS ONLY — it NEVER writes the once-flag:
# ``daemon/graph.py`` discards this module's persistent half
# (``graph.py`` ContextSlot path), so a builder-written flag would
# consume the flag on a thrown-away block and permanently, silently
# lose the briefing for that instance (D5.4/AM-22 — the consumer,
# ``instance_messaging.py``, writes the flag after CONFIRMING the
# returned persistent half carries the block).


async def _assemble_memoir_briefing(
    instance_id: str,
    manager: Any,
    repo: Any,
) -> HumanMessage | None:
    """The memoir gate body: knob → off-loop row read → builder.

    Every await is deadline-bounded (AM-38): the row read under the
    per-read timeout, the content build under the whole-build budget
    (applied by :func:`_maybe_memoir_briefing_message`). Any failure
    DEGRADES (no block, no flag write) — the assembly seam is never
    hostage to memoir health (D5.14).
    """
    from .memoir_briefing import (
        MEMOIR_AGENT_ID,
        MEMOIR_BRIEFING_FLAG,
        MEMOIR_READ_TIMEOUT_S,
        _build_memoir_briefing_message,
        knob_allows,
    )

    if not knob_allows(getattr(manager, "config", None)):
        # D5.13: OFF ⇒ no block and NO flag write — a later enable
        # delivers on the next turn (intended); the memory is
        # unreadable meanwhile (no other read path exists in v1).
        return None

    row = await asyncio.wait_for(
        asyncio.to_thread(repo.get, instance_id),
        timeout=MEMOIR_READ_TIMEOUT_S,
    )
    if row is None:
        return None
    agent_id = getattr(row, "agent_id", None)
    if agent_id != MEMOIR_AGENT_ID:
        # D5.12: the briefing builds ONLY for ari, and the identity
        # comes from the row — never a caller-supplied key (DD-13).
        return None
    if (getattr(row, "instance_metadata", None) or {}).get(
        MEMOIR_BRIEFING_FLAG
    ):
        # D5.11: once per INSTANCE, read fresh each turn (revive-safe).
        return None

    return await _build_memoir_briefing_message(
        agent_id=agent_id,
        instance_id=instance_id,
        manager=manager,
    )


async def _maybe_memoir_briefing_message(
    instance_id: str,
    manager: Any,
    instance_repository: Any,
) -> HumanMessage | None:
    """The whole-build budget wrapper — degrade, never delay the turn.

    The ≤5 s budget (AM-38/D5.6) covers the ENTIRE memoir step: the
    knob read, the off-loop flag/agent read, and the content reads.
    A breach (or any failure) logs and returns ``None`` — no block, and
    therefore no flag write (the consumer only writes when the block is
    present in the returned persistent half).
    """
    from .memoir_briefing import MEMOIR_BUILD_BUDGET_S

    repo = (
        instance_repository
        if instance_repository is not None
        else getattr(manager, "_instance_repository", None)
    )
    if repo is None:
        return None
    try:
        return await asyncio.wait_for(
            _assemble_memoir_briefing(instance_id, manager, repo),
            timeout=MEMOIR_BUILD_BUDGET_S,
        )
    except asyncio.TimeoutError:
        logger.warning(
            f"[ContextMessages] memoir briefing exceeded the "
            f"{MEMOIR_BUILD_BUDGET_S}s whole-build budget for "
            f"{instance_id[:8]}... — degraded (no block, no flag write)"
        )
        return None
    except Exception as exc:
        logger.warning(
            f"[ContextMessages] memoir briefing build failed for "
            f"{instance_id[:8]}...: {exc}"
        )
        return None


# ── Memoir WAKE-REFRESH block (phase 6, T6.4 / V2-D 6.4 / V2-Q1) ──────────
#
# A SEPARATE parallel stamped context block, built on a SCHEDULER wake of
# ari. It is NOT the briefing: there is NO once-flag (every qualifying
# wake re-renders fresh memory), and dedup across turns is structural —
# the stable id ``memoir_refresh:{instance_id}`` collapses N refreshes to
# exactly ONE current checkpoint row via ``add_messages`` supersede.
#
# THE GATE IS A CONJUNCTION (V2-Q1): ari-only → the
# ``ENSEMBLE_MEMOIR_WAKE_REFRESH_ENABLED`` knob → ``wake_source ==
# "scheduler"``. The builder evaluates the three in COST order (the
# threaded source first, the row read last) — the AND makes order
# outcome-neutral, and the cost order keeps the daemon's ordinary
# traffic DB-free (implementation-notes §16.6.1). The wake signal does
# NOT exist at the assembly seam natively — it is THREADED from the
# dispatch site (``instance_messaging._process_message_with_tracking``
# holds ``message_source``) through ``assemble_context_messages`` into
# this builder. Gating on ``instance_metadata.original_source`` is WRONG
# by construction: it is first-write-only and identifies the session's
# FOUNDING source, not the current wake.
#
# THE L4 PRODUCT RULING SURVIVES: the scheduler's own message stays an
# unstamped bare ``MessageType.HUMAN`` (``scheduler`` is deliberately
# absent from ``INTERNAL_STAMPED_SOURCE_PREFIXES``). This block composes
# ALONGSIDE it; nothing here touches the alarm template or the wake
# message's kwargs.

#: The refresh block's title — ``_make_context_message`` renders the
#: canonical ``[SYSTEM CONTEXT: Memoir Refresh]`` prefix around it.
MEMOIR_REFRESH_BLOCK_TITLE = "Memoir Refresh"

#: The ``source`` stamp the refresh block carries (plan §3.2).
MEMOIR_REFRESH_SOURCE = "memoir_refresh"


async def _assemble_memoir_refresh(
    instance_id: str,
    manager: Any,
    repo: Any,
    *,
    wake_source: str | None,
) -> HumanMessage | None:
    """The wake-refresh gate body: the plan's AND-chain, cheapest first.

    THE GATE IS A PURE CONJUNCTION (V2-Q1): ``agent_id == "ari"`` AND the
    lane's own knob AND ``wake_source == "scheduler"``. All three must
    hold; evaluating them in a different ORDER cannot change the outcome,
    so this body orders them by COST — the threaded source (no I/O)
    first, the knob (env/config read, no I/O) second, the instance-row
    read (DB) last. Had the row read come first, every assembly for every
    instance would pay a DB round trip just to learn it is not ari.

    The agent identity comes from the ROW — never a caller-supplied key
    (DD-13), the v1 briefing seam's own discipline.
    """
    if wake_source != "scheduler":
        # NOT a scheduler wake — zero refresh blocks (ND-12). This gate
        # deliberately does NOT read ``original_source``: it is
        # first-write-only and identifies the session's FOUNDING source,
        # not the current wake.
        return None

    from .memoir_briefing import (
        MEMOIR_AGENT_ID,
        MEMOIR_READ_TIMEOUT_S,
        _render_briefing_body_for,
    )
    from daemon.tools.memoir_knob import resolve_memoir_wake_refresh_knob

    try:
        if not resolve_memoir_wake_refresh_knob(
            getattr(manager, "config", None)
        ).enabled:
            return None
    except Exception:  # noqa: BLE001 — the knob never raises; be defensive
        return None

    row = await asyncio.wait_for(
        asyncio.to_thread(repo.get, instance_id),
        timeout=MEMOIR_READ_TIMEOUT_S,
    )
    if row is None:
        return None
    agent_id = getattr(row, "agent_id", None)
    if agent_id != MEMOIR_AGENT_ID:
        # ari-only (the memoir lane's identity, read from the ROW).
        return None

    body = await _render_briefing_body_for(agent_id, instance_id, manager)
    if body is None:
        return None
    return _make_context_message(
        CONTEXT_KIND_MEMOIR_REFRESH,
        MEMOIR_REFRESH_BLOCK_TITLE,
        body,
        id_=_stable_id_for("memoir_refresh", instance_id=instance_id),
        source=MEMOIR_REFRESH_SOURCE,
    )


async def _maybe_memoir_refresh_message(
    instance_id: str,
    manager: Any,
    instance_repository: Any,
    *,
    wake_source: str | None = None,
) -> HumanMessage | None:
    """The whole-build budget wrapper for the WAKE-REFRESH block.

    Mirrors ``_maybe_memoir_briefing_message``: the ≤5 s budget covers the
    knob read, the off-loop row read and the content reads; a breach (or
    any failure) logs and returns ``None`` — the wake proceeds without a
    refresh, never delayed by memoir health.
    """
    from .memoir_briefing import MEMOIR_BUILD_BUDGET_S

    repo = (
        instance_repository
        if instance_repository is not None
        else getattr(manager, "_instance_repository", None)
    )
    if repo is None:
        return None
    try:
        return await asyncio.wait_for(
            _assemble_memoir_refresh(
                instance_id, manager, repo, wake_source=wake_source
            ),
            timeout=MEMOIR_BUILD_BUDGET_S,
        )
    except asyncio.TimeoutError:
        logger.warning(
            f"[ContextMessages] memoir refresh exceeded the "
            f"{MEMOIR_BUILD_BUDGET_S}s whole-build budget for "
            f"{instance_id[:8]}... — degraded (no refresh block)"
        )
        return None
    except Exception as exc:  # noqa: BLE001 — never delay the wake
        logger.warning(
            f"[ContextMessages] memoir refresh build failed for "
            f"{instance_id[:8]}...: {exc}"
        )
        return None


def _resolve_ambient_kv_fresh() -> bool:
    """Resolve per-turn ambient KV freshness (cached for process lifetime).

    W4 fail-loud contract (council-recommended alignment with Shape A
    ``config._parse_proactive_str``): an unrecognized NON-EMPTY env
    value raises :class:`ValueError` naming the flag and the valid
    vocabulary — an operator typo during an incident must not
    silently keep per-turn refresh ON. The error surfaces at boot via
    the manager-wired :func:`emit_ambient_kv_fresh_boot_log` call
    (``daemon/manager.py``), mirroring Shape A's boot-fail semantics.

    Accepted vocabulary (case-insensitive, whitespace-stripped —
    identical to Shape A's ``_PROACTIVE_FALSE_BOOLS`` /
    ``_PROACTIVE_TRUE_BOOLS``):

    * ``0`` / ``false`` / ``no`` / ``off`` → ``False`` (kill-switch)
    * ``1`` / ``true`` / ``yes`` / ``on`` → ``True``
    * unset / empty / whitespace-only → ``True`` (documented default;
      empty-string-safe so a bare ``KEY=`` line does NOT crash boot)
    """
    global _AMBIENT_KV_FRESH
    if _AMBIENT_KV_FRESH is not None:
        return _AMBIENT_KV_FRESH
    raw = os.environ.get(_constants.ENSEMBLE_AMBIENT_KV_FRESH)
    if raw is None or not raw.strip():
        _AMBIENT_KV_FRESH = True
    else:
        value = raw.strip().lower()
        if value in {"0", "false", "no", "off"}:
            _AMBIENT_KV_FRESH = False
        elif value in {"1", "true", "yes", "on"}:
            _AMBIENT_KV_FRESH = True
        else:
            raise ValueError(
                f"Invalid {_constants.ENSEMBLE_AMBIENT_KV_FRESH} value "
                f"{raw!r} — expected one of 0/false/no/off (disable) "
                f"or 1/true/yes/on (enable); unset/empty defaults to "
                f"enable"
            )
    return _AMBIENT_KV_FRESH


def _reset_ambient_kv_fresh_for_tests() -> None:
    global _AMBIENT_KV_FRESH
    _AMBIENT_KV_FRESH = None


def emit_ambient_kv_fresh_boot_log() -> None:
    global _AMBIENT_KV_FRESH_BOOT_LOG_EMITTED
    if _AMBIENT_KV_FRESH_BOOT_LOG_EMITTED:
        return
    _AMBIENT_KV_FRESH_BOOT_LOG_EMITTED = True
    return logger.info("Ambient KV freshness %s", "ENABLED (per-turn fresh)" if _resolve_ambient_kv_fresh() else "DISABLED (cadence-only legacy: turn-1 snapshot, no refresh)")


# ─── Project context builder ──────────────────────────────────────────────────


def _format_relative_time_standalone(created_at: Any) -> str:
    """Lightweight ``get_relative_time``-style helper.

    Mirrors ``_format_relative_time`` in :mod:`daemon.manager` but
    lives here so the builder is self-contained. Returns a short
    human string (``"5 minutes ago"``, ``"2 days ago"``, …) or
    ``"unknown"`` when the timestamp is missing / unparseable.

    Args:
        created_at: Timestamp-like value (``datetime``, ISO ``str``,
            ``None``).

    Returns:
        Compact human-readable relative-time string, or
        ``"unknown"`` when the input is unusable.
    """
    from datetime import datetime, timezone

    if created_at is None:
        return "unknown"

    if isinstance(created_at, str):
        try:
            # Accept ISO-8601 strings (with or without trailing ``Z``).
            raw = created_at.replace("Z", "+00:00")
            dt = datetime.fromisoformat(raw)
        except (ValueError, TypeError):
            return "unknown"
    elif isinstance(created_at, datetime):
        dt = created_at
    else:
        return "unknown"

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)
    delta = now - dt
    seconds = int(delta.total_seconds())
    if seconds < 0:
        return "just now"
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        minutes = seconds // 60
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    if seconds < 86400:
        hours = seconds // 3600
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    if seconds < 604800:
        days = seconds // 86400
        return f"{days} day{'s' if days != 1 else ''} ago"
    if seconds < 2_592_000:
        weeks = seconds // 604800
        return f"{weeks} week{'s' if weeks != 1 else ''} ago"
    if seconds < 31_536_000:
        months = seconds // 2_592_000
        return f"{months} month{'s' if months != 1 else ''} ago"
    years = seconds // 31_536_000
    return f"{years} year{'s' if years != 1 else ''} ago"


# ── Phase-1 critical-notes render knobs (config-installed; D4) ────────────────
#
# Render-side reference bound (§4.4 #11, defensive backstop only — the
# tool-layer write REJECT is authoritative). Tuned by
# ``config.yaml → critical_notes.reference_max`` via
# :func:`install_critical_notes_render_config` from ``load_config``. NO
# ``ENSEMBLE_*`` env var exists for this (D4: config-layer tuning only).
#
# N5 — Phase-1 budget derivation: with summaries tool-capped at 200
# chars and references render-bounded at 500, the injected notes block
# worst case at the OLD store cap 50 was ≈ 35k chars (~9k tokens) —
# down from the unbounded ≈100k+ legacy worst case. Phase 2 adds the 12k
# ``section_char_cap`` on the TIERED path. W8 (cap-fix review) extends
# the same 12k cap to the RENDER-ALL path inside the renderer, so the
# store-cap raise 50 → 200 cannot quadruple an unpinned project's
# injected block: the block now closes with the canonical truncation
# line instead.
_CRITICAL_NOTES_DEFAULT_REFERENCE_MAX = 500
_critical_notes_reference_max = _CRITICAL_NOTES_DEFAULT_REFERENCE_MAX

# W8 (cap-fix review, 2026-10-31): the render-ALL path (zero pins) has
# no selector-side budget — the 12k ``section_char_cap`` covers the
# TIERED path only. At the raised 200-entry store cap an unpinned
# project would inject ~4× the old block unbounded. The renderer now
# applies the SAME section cap to the render-all shape, closing with the
# canonical truncation line. Config-installed like reference_max (D4 —
# no env var); default mirrors ``CriticalNotesConfig.section_char_cap``.
_CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP = 12000
_critical_notes_section_char_cap = _CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP

# R19 injected-block ordering: pinned tier first (priority
# critical→high→medium, recency within tier), then the remainder
# (priority→recency). Phase 2 replaces the remainder ordering with
# fusion-score order; the pinned tier ordering stays.
_CRITICAL_NOTES_PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2}


def install_critical_notes_render_config(
    *,
    reference_max: int | None = None,
    section_char_cap: int | None = None,
) -> None:
    """Install boot-resolved render knobs (called once from ``load_config``).

    ``None`` leaves the current value untouched (partial yaml block →
    documented default). Mirrors the ``_install_vscode_webview_csp_fix``
    module-cache pattern.
    """
    global _critical_notes_reference_max, _critical_notes_section_char_cap
    if reference_max is not None:
        _critical_notes_reference_max = int(reference_max)
    if section_char_cap is not None:
        _critical_notes_section_char_cap = int(section_char_cap)


def reset_critical_notes_render_config() -> None:
    """Restore documented defaults (test isolation helper)."""
    global _critical_notes_reference_max, _critical_notes_section_char_cap
    _critical_notes_reference_max = _CRITICAL_NOTES_DEFAULT_REFERENCE_MAX
    _critical_notes_section_char_cap = _CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP


def _resolve_critical_notes_reference_max() -> int:
    """Return the effective render-side reference bound."""
    return _critical_notes_reference_max


def _resolve_critical_notes_section_char_cap() -> int:
    """Return the effective render-all section char cap (W8)."""
    return _critical_notes_section_char_cap


def _order_critical_notes_for_injection(notes: list[dict]) -> list[dict]:
    """Order the injected notes block (R19 — injected block ONLY).

    Pinned rows first, then the remainder; within each group priority
    ascending (critical→high→medium) and recency descending (newest
    first) within a priority tier. Two-pass stable sort: recency desc
    first, then a stable priority sort preserves recency inside tiers.
    Unparseable/missing ``created_at`` sorts last within its pass
    (empty string vs ISO strings under ``reverse=True``).
    """
    pinned = [n for n in notes if n.get("pinned")]
    rest = [n for n in notes if not n.get("pinned")]

    def _recency_desc(seq: list[dict]) -> list[dict]:
        return sorted(seq, key=lambda n: (n.get("created_at") or ""), reverse=True)

    def _priority_then_recency(seq: list[dict]) -> list[dict]:
        return sorted(
            _recency_desc(seq),
            key=lambda n: _CRITICAL_NOTES_PRIORITY_RANK.get(n.get("priority", ""), 3),
        )

    return _priority_then_recency(pinned) + _priority_then_recency(rest)


def _format_critical_notes_section(
    critical_notes: list[dict], *, pre_ordered: bool = False
) -> str:
    """Render the critical-notes subsection used by the project builder.

    Phase-1+2 render contract (critical-notes-retrieval, R19 + Phase 2
    tiered selection):

    - SUPERSEDED rows are never injected (``superseded_by_id``
      set OR non-``None`` per the 0b defensive review — empty
      string is also dropped).
    - Ordering is scoped to the INJECTED BLOCK ONLY, and has TWO
      modes (item 10 / spec §4.2 R19 render-order contract):
      ``pre_ordered=True`` (tiered path) renders the input order
      VERBATIM — the orchestrator already emitted pinned first
      (priority sort) then the tail in FUSION-score order, and
      re-sorting here would destroy that fusion order;
      ``pre_ordered=False`` (default, legacy / render-all path)
      applies the R19 re-sort: pinned rows first (priority
      critical→high→medium, recency within tier), then the rest.
    - ``project_cn_list`` output order stays ``created_at`` DESC
      — the tool surface is unchanged.
    - ``reference`` is bounded at the render bound below with a
      truncation suffix. This is the DEFENSIVE backstop only — the
      write-side tool REJECT is authoritative (reject-first
      precedence); truncation exists solely for rows that predate
      or bypass the bound. ``detail_ref`` is NEVER injected
      (list/router reads only).
    - No strike-through / staleness marks here — those render in
      the list/housekeeping surfaces (R19); the injected block
      stays clean.
    - **Phase-2 hint line**: when the selection orchestrator
      appended the ``__hint_drop_count`` sentinel to the last
      surviving row (architecture-recommendation §4.2 — "ALWAYS
      when notes are dropped"), the canonical hint line
      ``(N additional notes not shown — use project_cn_list for
      the full view)`` is emitted at the END of the block. The
      sentinel is consumed by this renderer and stripped from the
      row dict before serialization.
    - **Render-all section cap (W8, cap-fix review 2026-10-31)**:
      the ``pre_ordered=False`` (render-all) shape now applies the
      config-installed ``section_char_cap`` (default 12000 — the
      SAME knob the tiered selector uses), dropping whole rows and
      closing with the SAME canonical truncation line. The cap can
      never cut the trailing line (appended after the budget
      check), and the tiered path is never re-capped here (the
      selector already bounded it; re-capping could cut the row
      carrying the ``__hint_drop_count`` sentinel).

    Args:
        critical_notes: List of dicts with ``priority``, ``category``,
            ``summary``, optional ``reference`` / ``pinned`` /
            ``superseded_by_id`` / ``created_at`` /
            ``__hint_drop_count``. Non-dict entries are silently
            skipped (matches the legacy defensive contract).
        pre_ordered: ``True`` renders the input order verbatim
            (tiered fusion order preserved); ``False`` (default)
            applies the legacy R19 re-sort.

    Returns:
        Markdown subsection text including the leading ``\\n### ⚡
        Critical Notes`` header when there is at least one valid
        entry. Empty string when there is nothing to render.
    """
    if not critical_notes:
        return ""

    priority_icon = {
        "critical": "🔴",
        "high": "🟡",
        "medium": "🟢",
    }

    # Phase-1+2 injected rows: ALL active notes. Tiered tail selection
    # + the 12k section cap are Phase 2 — this phase only bounds
    # references and orders the block.
    #
    # 0b (Phase-2 review conditioning, 2026-09-15): ``is not None``
    # comparison. The previous ``not e.get("superseded_by_id")``
    # truthy-check FALSELY KEPT a row whose ``superseded_by_id`` was
    # an empty string ``""`` (a stray empty pointer bypassed the
    # filter). The strict comparison drops both ``NULL`` and ``""``.
    injected = [
        e for e in critical_notes
        if isinstance(e, dict) and e.get("superseded_by_id") is None
    ]
    if not injected:
        return ""

    rendered: list[str] = ["\n### ⚡ Critical Notes"]
    hint_drop_count: int | None = None
    ordered = (
        injected if pre_ordered
        else _order_critical_notes_for_injection(injected)
    )
    # W8 (cap-fix review, 2026-10-31): the render-ALL shape
    # (``pre_ordered=False``) reaches this renderer with NO selector
    # budget — at a 200-entry store the block would roughly quadruple.
    # Apply the SAME section_char_cap here (config-installed), dropping
    # WHOLE rows (selector ``_enforce_char_cap`` semantics) and always
    # closing with the canonical truncation line. The TIERED path
    # (``pre_ordered=True``) is already bounded by the selector and its
    # last surviving row may carry the ``__hint_drop_count`` sentinel —
    # the renderer MUST NOT re-cap there, or it could cut the row that
    # carries the sentinel and lose the hint line.
    section_cap = (
        None if pre_ordered else _resolve_critical_notes_section_char_cap()
    )
    used_chars = len(rendered[0])
    rendered_row_count = 0
    hidden_count = 0
    for entry in ordered:
        # Phase-2 sentinel: the orchestrator attaches
        # ``__hint_drop_count`` to the last surviving row when the
        # selection dropped ≥1 row. Consume it here AND strip
        # from the row so the sentinel never renders literally.
        if isinstance(entry, dict):
            sentinel = entry.pop("__hint_drop_count", None)
            if sentinel is not None:
                hint_drop_count = int(sentinel)
        icon = priority_icon.get(entry.get("priority", ""), "⚪")
        category = entry.get("category", "")
        summary = entry.get("summary", "")
        reference = entry.get("reference")
        if isinstance(reference, str) and len(reference) > _resolve_critical_notes_reference_max():
            # Defensive backstop ONLY (§4.4 #11): legacy pre-bound rows
            # or non-tool write paths. The tool layer REJECTS >bound on
            # write — reject-first, truncation is never the alternative.
            reference = (
                reference[:_resolve_critical_notes_reference_max()]
                + "… (truncated — project_cn_list for full text)"
            )
        ref_str = f" *(ref: {reference})*" if reference else ""
        line = f"- {icon} **[{category}]** {summary}{ref_str}"
        if section_cap is not None and used_chars + len(line) + 1 > section_cap:
            # W8: whole-row drop; every remaining row is named by the
            # count in the canonical truncation line below. (+1 = the
            # "\n" join separator, so the FINAL text — not just the row
            # budget — stays inside the cap.)
            hidden_count = len(ordered) - rendered_row_count
            break
        rendered.append(line)
        rendered_row_count += 1
        used_chars += len(line) + 1

    if hidden_count > 0:
        # W8 render-all truncation line — the EXISTING canonical copy
        # (same wording the Phase-2 hint line uses, so operator greps
        # match either path). The cap can never cut this line: it is
        # appended unconditionally AFTER the budget check.
        rendered.append(
            f"- …({hidden_count} additional notes not shown — use "
            "project_cn_list for the full view)"
        )

    if hint_drop_count and hint_drop_count > 0:
        # Phase-2 hint line (architect §4.2 — "ALWAYS when notes
        # are dropped"). Canonical copy; operators grep for it on
        # clean-window reviews.
        rendered.append(
            f"- …({hint_drop_count} additional notes not shown — use "
            "project_cn_list for the full view)"
        )

    return "\n".join(rendered) + "\n"


def _format_history_section(history_entries: list[dict]) -> str:
    """Render the recent-history subsection used by the project builder.

    Layout: entry-type icon + bracketed type + summary +
    relative-time suffix.

    Args:
        history_entries: List of history dicts with ``entry_type``,
            ``summary``, ``created_at``. Empty list → empty string.

    Returns:
        Markdown subsection text including the leading ``\\n### 📜
        Recent History`` header when there is at least one entry.
        Empty string when there is nothing to render.
    """
    if not history_entries:
        return ""

    entry_type_icons = {
        "milestone": "🏆",
        "commit": "📦",
        "phase": "🔀",
        "bugfix": "🐛",
        "deployment": "🚀",
        "note": "📝",
        "config_change": "⚙️",
        "feature": "✨",
        "other": "❓",
    }

    rendered: list[str] = ["\n### 📜 Recent History"]
    for entry in history_entries:
        if not isinstance(entry, dict):
            continue
        entry_type = entry.get("entry_type", "other")
        emoji = entry_type_icons.get(entry_type, "❓")
        summary = entry.get("summary", "")
        created_at = entry.get("created_at")
        relative = _format_relative_time_standalone(created_at)
        rendered.append(f"- {emoji} **[{entry_type}]** {summary} — _{relative}_")

    return "\n".join(rendered) + "\n"


# ─── POK D2 — Related-Project metadata ALLOWLIST + caps (arch §4.8 / A-14) ─────

# The 12 §4.8 key families, VERBATIM: 11 exact names + the ``plugin_*``
# prefix family. Allowlisted metadata values render VERBATIM, untruncated
# (the recovery path — AC6/AC15). Widening the allowlist is a deliberate
# one-line data change HERE (e.g. adding a prefix to
# ``POK_METADATA_ALLOWLIST_PREFIXES``) — the cap logic reads only these
# two constants. NOTE: ``staged_release_*_composition`` records are the
# cap TARGET (the bulk being cut) and are deliberately NOT allowlisted;
# only ``staged_release_v0290_ceremony_notes`` is named by the design.
POK_METADATA_ALLOWLIST: frozenset[str] = frozenset(
    {
        "ari_plane_tracking_policy",
        "plane_workspace_discipline",
        "deferred_key_rotation",
        "deferred_key_rotation_f7_addition",
        "upgrade_policy",
        "upgrade_workflow_preference",
        "blueprint_active",
        "dependency_self_install_philosophy",
        "self_provisioning_directive",
        "opendesign_decisions",
        "staged_release_v0290_ceremony_notes",
    }
)
POK_METADATA_ALLOWLIST_PREFIXES: tuple[str, ...] = ("plugin_",)

# QW5 — declared shed priority (LOWEST priority first). When the absolute cap
# forces shedding, these keys go before operationally critical ones. The
# recovery INTENT of the old hatch is preserved: critical keys survive first.
_POK_METADATA_SHED_PRIORITY: tuple[str, ...] = (
    "staged_release_v0290_ceremony_notes",
    "opendesign_decisions",
    "deferred_key_rotation_f7_addition",
    "self_provisioning_directive",
    "dependency_self_install_philosophy",
    "upgrade_workflow_preference",
    "ari_plane_tracking_policy",
    "plane_workspace_discipline",
    "deferred_key_rotation",
    "upgrade_policy",
    "blueprint_active",
)
# Conservative role gate: only these families are deprioritised for the named
# roles, and ONLY under cap pressure (never dropped when the section fits).
_ROLE_DEPRIORITISED_RANK_BOOST: int = 100
_POK_ROLE_DEPRIORITISED: dict[str, frozenset[str]] = {
    "ari_plane_tracking_policy": frozenset({"developer", "reviewer", "tester", "worker"}),
    "deferred_key_rotation_f7_addition": frozenset(
        {"developer", "reviewer", "tester", "worker"}
    ),
}


def _pok_shed_rank(key: str, agent_id: str | None) -> int:
    """Lower rank = shed earlier. Prefix-family keys shed first."""
    if key.startswith(POK_METADATA_ALLOWLIST_PREFIXES):
        rank = 0
    elif key in _POK_METADATA_SHED_PRIORITY:
        rank = 1 + _POK_METADATA_SHED_PRIORITY.index(key)
    else:
        rank = 1 + len(_POK_METADATA_SHED_PRIORITY)
    if agent_id in _POK_ROLE_DEPRIORITISED.get(key, ()):
        rank -= _ROLE_DEPRIORITISED_RANK_BOOST
    return rank

# Non-allowlisted metadata values cap at 2,000 serialized chars per key
# (truncation marker appended, design "2000c/key"). The whole rendered
# section caps at 16,384 chars measured on the FULL render (header +
# fence + escaped payload + closing fence — the §4.9 "full block incl.
# wrapper" precedent). Keys that cannot fit are OMITTED entirely and
# counted in a synthetic tail key — never stubbed (no dead pointers).
POK_METADATA_KEY_CAP_CHARS: int = 2_000
POK_METADATA_SECTION_CAP_CHARS: int = 16_384
POK_METADATA_OMITTED_TAIL_KEY: str = "_omitted_metadata_keys"
POK_METADATA_TRUNCATION_MARKER: str = "…[truncated +{omitted}c]"


# ─── Shared Meta KV render budget (btcost-r2-m1-gate) ───────────────────────
KV_RENDER_KEY_CAP_CHARS: int = 2_000
KV_RENDER_SECTION_CAP_CHARS: int = 4_096
KV_RENDER_OMITTED_TAIL_KEY: str = "_omitted_kv_keys"
KV_RENDER_TRUNCATION_MARKER: str = "…[truncated +{omitted}c]"


def _is_pok_allowlisted_metadata_key(key: str) -> bool:
    """§4.8 allowlist membership: exact names + the ``plugin_`` prefix family."""
    return key in POK_METADATA_ALLOWLIST or key.startswith(POK_METADATA_ALLOWLIST_PREFIXES)


def _cap_pok_metadata_value(value: Any) -> Any:
    """Cap one non-allowlisted metadata value at ``POK_METADATA_KEY_CAP_CHARS``.

    Values whose serialized form fits pass through UNCHANGED (identity
    preserved). Oversize values are truncated on their serialized form and
    carry an explicit remainder marker — the value stays a JSON string so
    the fenced dump remains parseable, and the marker states what was cut
    (no silent loss, no dead pointer).
    """
    try:
        serialized = json.dumps(value, ensure_ascii=True)
    except (TypeError, ValueError):
        serialized = str(value)
    if len(serialized) <= POK_METADATA_KEY_CAP_CHARS:
        return value
    omitted = len(serialized) - POK_METADATA_KEY_CAP_CHARS
    return serialized[:POK_METADATA_KEY_CAP_CHARS] + POK_METADATA_TRUNCATION_MARKER.format(
        omitted=omitted
    )


def _apply_pok_metadata_caps(project_dict: Any) -> Any:
    """Stage 1 — per-key caps on non-allowlisted ``metadata`` values.

    Returns the ORIGINAL object untouched when there is no ``metadata``
    dict or nothing needed capping (the empty/small-metadata path stays
    byte-identical to the pre-cap renderer). Never mutates the input
    (it may be ``vars(project)`` — live object state).
    """
    if not isinstance(project_dict, dict):
        return project_dict
    metadata = project_dict.get("metadata")
    if not isinstance(metadata, dict) or not metadata:
        return project_dict
    capped: dict[str, Any] = {}
    changed = False
    for key, value in metadata.items():
        if _is_pok_allowlisted_metadata_key(key):
            capped[key] = value
            continue
        new_value = _cap_pok_metadata_value(value)
        changed = changed or (new_value is not value)
        capped[key] = new_value
    if not changed:
        return project_dict
    out = dict(project_dict)
    out["metadata"] = capped
    return out


def _copy_with_metadata_dropped(project_dict: dict, dropped_keys: set[str]) -> dict:
    """Copy of ``project_dict`` whose ``metadata`` omits ``dropped_keys``."""
    out: dict[str, Any] = {}
    for key, value in project_dict.items():
        if key == "metadata" and isinstance(value, dict):
            out[key] = {k: v for k, v in value.items() if k not in dropped_keys}
        else:
            out[key] = value
    return out


def _format_project_json_section(
    project: Any,
    critical_notes: list[dict],
    agent_id: str | None = None,
) -> str:
    """Render the ``## Related Project`` JSON block for the builder.

    Pretty-prints the project dict inside a ``json`` fence with
    the ``critical_notes`` key removed (it's rendered as its own
    formatted subsection below).

    Args:
        project: Object exposing ``to_dict()`` (e.g. a
            :class:`ProjectData` model) or already a plain dict.
        critical_notes: List of critical note dicts already passed to
            the builder — used only to confirm removal of the
            ``critical_notes`` key from the JSON dump.

    Returns:
        Markdown subsection text starting with the ``## Related
        Project`` header followed by a fenced JSON dump, or an empty
        string when ``project`` is ``None``.

    POK §4.8 metadata caps (A-14/D2): the ``metadata`` dict inside the
    payload is allowlist-gated — the 12 §4.8 key families render
    VERBATIM untruncated; non-allowlisted values cap at
    ``POK_METADATA_KEY_CAP_CHARS`` (2,000) serialized chars per key
    with an explicit remainder marker; the FULL rendered section caps
    at ``POK_METADATA_SECTION_CAP_CHARS`` (16,384) incl. wrapper
    (original-order greedy: overflow non-allowlisted keys are dropped
    from the end and counted in the ``_omitted_metadata_keys`` tail —
    no dead pointers; allowlisted keys are never dropped, AC6/AC15).
    Payloads with no ``metadata`` (or nothing to cap) render
    byte-identically to the pre-cap renderer.
    """
    if project is None:
        return ""

    project_dict: Any
    if hasattr(project, "to_dict"):
        project_dict = project.to_dict()
    elif isinstance(project, dict):
        project_dict = project
    else:
        # Fall back to ``vars()`` so an unknown project-like object
        # still renders something useful rather than crashing.
        project_dict = vars(project)

    # ``critical_notes`` is emitted as its own formatted subsection
    # below — drop it from the JSON dump to avoid duplication.
    if isinstance(project_dict, dict) and "critical_notes" in project_dict:
        project_dict = {k: v for k, v in project_dict.items() if k != "critical_notes"}

    try:
        # POK §4.8 stage 1 — per-key caps on non-allowlisted metadata
        # values (no-op byte-identically when metadata is small/clean).
        project_dict = _apply_pok_metadata_caps(project_dict)

        metadata: Any = (
            project_dict.get("metadata") if isinstance(project_dict, dict) else None
        )
        variable_keys: list[str] = (
            [
                key
                for key in metadata
                if not _is_pok_allowlisted_metadata_key(key)
            ]
            if isinstance(metadata, dict) and metadata
            else []
        )

        def _section_len(dropped_keys: set[str]) -> int:
            trial = _copy_with_metadata_dropped(project_dict, dropped_keys)
            if dropped_keys:
                trial[POK_METADATA_OMITTED_TAIL_KEY] = len(dropped_keys)
            rendered = json.dumps(trial, indent=2, ensure_ascii=True)
            rendered = escape_for_context_block(rendered)
            return len("## Related Project\n\n```json\n" + rendered + "\n```\n")

        final_dict: Any = project_dict
        dropped = 0
        if metadata_absolute_cap_enabled():
            # QW5 SUPERSEDES the AC6/AC15 recovery hatch. ONE behaviour:
            # build a single shed order — non-allowlisted keys from the END
            # (original-order greedy survivors), then allowlisted keys in
            # declared priority order (lowest first, role gate applied) —
            # and shed until the ABSOLUTE 16,384-char cap is met. Critical
            # keys survive first; nothing bypasses the cap.
            shed_order: list[str] = list(reversed(variable_keys))
            allowlisted_keys = [
                key for key in metadata if _is_pok_allowlisted_metadata_key(key)
            ] if isinstance(metadata, dict) and metadata else []
            shed_order.extend(
                sorted(
                    allowlisted_keys,
                    key=lambda k: (_pok_shed_rank(k, agent_id), k),
                )
            )
            while (
                dropped < len(shed_order)
                and _section_len(set(shed_order[:dropped])) > (
                    POK_METADATA_SECTION_CAP_CHARS
                )
            ):
                dropped += 1
            if _section_len(set(shed_order[:dropped])) > (
                POK_METADATA_SECTION_CAP_CHARS
            ):
                # Even the fully-shed section cannot fit: the violation comes
                # from non-metadata fields, which cannot be shed. Keep the
                # metadata (highest fidelity) and accept the oversized section.
                logger.warning(
                    "[ContextMessages] Project metadata section still exceeds "
                    "the 16,384-char cap after dropping all sheddable keys; "
                    "accepting the oversized section (non-metadata fields)."
                )
                dropped = 0
            if dropped:
                final_dict = _copy_with_metadata_dropped(
                    project_dict, set(shed_order[:dropped])
                )
                final_dict[POK_METADATA_OMITTED_TAIL_KEY] = dropped
        else:
            # Kill switch OFF — legacy hatch (POK §4.8 AC6/AC15): allowlisted
            # keys are never dropped; when every variable key is gone the
            # oversized section is accepted as-is.
            while isinstance(metadata, dict) and metadata and variable_keys:
                trial_len = _section_len(
                    set(variable_keys[len(variable_keys) - dropped :]) if dropped else set()
                )
                if trial_len <= POK_METADATA_SECTION_CAP_CHARS or dropped == len(variable_keys):
                    if dropped:
                        final_dict = _copy_with_metadata_dropped(
                            project_dict, set(variable_keys[len(variable_keys) - dropped :])
                        )
                        final_dict[POK_METADATA_OMITTED_TAIL_KEY] = dropped
                    break
                dropped += 1

        payload = json.dumps(final_dict, indent=2, ensure_ascii=True)
    except (TypeError, ValueError) as exc:
        logger.warning(f"[ContextMessages] Failed to serialize project dict: {exc}")
        return ""

    # Escape the JSON body so a project field containing ``<`` / ``>``
    # / ``&`` (e.g. legacy description text with HTML) cannot later
    # be re-interpreted as instructions by a downstream parser.
    payload = escape_for_context_block(payload)

    return "## Related Project\n\n```json\n" + payload + "\n```\n"


def build_project_context_message(
    project: Any,
    critical_notes: list[dict] | None,
    history_entries: list[dict] | None,
    *,
    instance_id: str | None = None,
    notes_pre_ordered: bool = False,
    agent_id: str | None = None,
) -> HumanMessage | None:
    """Build the merged ``[SYSTEM CONTEXT: Related Project]`` message.

    One HumanMessage wrapping four pieces of project / project-
    related data (per ADR-11):

    1. Project JSON dump (``to_dict()`` minus ``critical_notes``).
    2. Critical notes (formatted as a markdown list).
    3. Recent project history (formatted as a markdown list).

    The builder is pure: it accepts already-fetched data and returns
    a single ``HumanMessage`` or ``None`` when there is no content
    to emit (no project, no notes, no history). KV metadata is
    rendered separately by :func:`build_shared_meta_kv_message` per
    decisions.md D4 / D7 — this function intentionally no longer
    takes a ``kv_metadata`` parameter.

    R25 (2026-09-15, ADOPTED architect pick): when ``instance_id`` is
    provided, the HumanMessage is minted with the stable
    construction-time id ``project:{instance_id}``. This honors the
    foundational Message-id invariant — id-less persisted HumanMessages
    break FE merge ordering via the moving-checkpoint-ts fallback
    (``persistence.py:527-528``) and drop ``MessageTapSlot``
    metadata. Per-instance determinism is revive-safe (same instance
    → same id → stable merge) and collision-free under first-turn-
    frozen semantics. Callers WITHOUT ``instance_id`` still get a
    uuid4 (legacy callers, internal tests) — the id is not optional
    in production paths.

    Args:
        project: Project model / dict exposing ``to_dict()``. ``None``
            → return ``None`` (nothing to render).
        critical_notes: List of critical-note dicts (each must have
            ``priority`` / ``category`` / ``summary``; ``reference``
            optional). ``None`` is treated as an empty list.
        history_entries: List of recent-history dicts, or ``None`` /
            empty list.
        instance_id: Owning instance id (only consumed for the R25
            stable-id path). Optional because legacy tests / callers
            pass dicts directly without an instance id; production
            callers (``assemble_context_messages``) always provide it.
        notes_pre_ordered: ``True`` when ``critical_notes`` arrives
            pre-ordered from the Phase-2 tiered orchestrator (pinned
            first, then tail in fusion-score order) — the renderer
            then preserves that order verbatim (spec §4.2/R19
            render-order contract). Default ``False`` keeps the
            legacy behavior: the renderer applies its own R19
            priority/recency re-sort (render-all fallback shape).

    Returns:
        Tagged :class:`HumanMessage`` carrying the merged body, or
        ``None`` when every input is empty / ``None``.
    """
    # Fast-path: nothing to render at all.
    has_project = project is not None
    has_notes = bool(critical_notes)
    has_history = bool(history_entries)

    if not (has_project or has_notes or has_history):
        return None

    # Render each subsection. Empty inputs return empty strings; the
    # trailing ``+`` concatenation below skips them cleanly.
    project_section = _format_project_json_section(
        project, critical_notes or [], agent_id=agent_id
    )
    notes_section = _format_critical_notes_section(
        critical_notes or [], pre_ordered=notes_pre_ordered,
    )
    history_section = _format_history_section(history_entries or [])

    body = project_section + notes_section + history_section

    if not body.strip():
        # Defensive — every section returned empty text. Mirror the
        # ``None`` return on the fast-path above.
        return None

    # R25 stable id (option (a), ADOPTED): mint ``project:{instance_id}``
    # at construction time so the persisted HumanMessage survives
    # revive-restore without a duplicate append (LangGraph
    # ``add_messages`` reducer SUPERSEDES on matching id). When the
    # caller did not pass ``instance_id`` (legacy internal callers /
    # tests), fall back to the uuid4 default — the construction-time
    # id stays "some stable" but is not per-instance.
    if instance_id:
        message_id = _stable_id_for("project", instance_id=instance_id)
    else:
        message_id = None

    return _make_context_message(
        kind=CONTEXT_KIND_PROJECT,
        title="Related Project",
        content=body,
        id_=message_id,
    )


# ─── Project scope guide (non-scoped mode) ────────────────────────────────────


# Static guide text injected when the instance operates under the system
# default project. ``_make_context_message`` wraps the text with the
# ``[SYSTEM CONTEXT: Project Scope Guide]`` prefix without escaping —
# this is trusted static text, NOT user content, so the nested code
# fences are intentional and safe.
_PROJECT_SCOPE_GUIDE_CONTENT = """\
## Non-Scoped Mode — Project Selection Required

You are currently operating **without a specific project scope**. Many ensemble tools (jobs, queues, project tools, knowledge tools) require a `project_id` to function correctly. Using the wrong project leads to misplaced jobs, lost context, and broken workflows.

### What You Should Do

1. **Identify the correct project** for your task. Use these tools:
   - `project_search(query="...")` — Search projects by name or description
   - `project_list()` — List all available projects

2. **Pass the correct `project_id`** when calling tools that need it (jobs, queues, etc.)

3. **When spawning child instances**, pass the correct `project_id` so they inherit the right scope.

### How to Identify the Right Project

- Match by **name** — the project name usually reflects the codebase or feature area
- Match by **description** — read what the project covers
- Match by **tags** and **shortnames** — useful aliases and categorization
- Match by **main_directory** — the filesystem path tells you which codebase it covers

### Example

If asked to "fix a bug in the ensemble scheduler":
```
project_search(query="scheduler")  → find the matching project
# Use the returned project_id for all subsequent tool calls
```

Do NOT guess or use a default project_id. Always verify the project matches your task scope before proceeding."""


def build_project_scope_guide_message() -> HumanMessage:
    """Build the ``[SYSTEM CONTEXT: Project Scope Guide]`` message.

    Injected when an instance operates under the system default project
    (``__system_default__``) instead of the unhelpful default-project
    JSON dump. The guide teaches the agent how to find and select the
    correct project for its task.

    The content is static guidance text — no arguments needed.

    Returns:
        Tagged :class:`HumanMessage` carrying the scope-guide body.
    """
    return _make_context_message(
        kind=CONTEXT_KIND_PROJECT_SCOPE_GUIDE,
        title="Project Scope Guide",
        content=_PROJECT_SCOPE_GUIDE_CONTENT,
    )


# ─── Shared Meta KV (standalone ambient host, kv-ambient C2) ─────────────────


def ambient_kv_tool_held(agent_meta: Any) -> bool:
    """Does the agent hold the ``shared_meta_kv`` tool category?

    Delegated to the ONE category-gate resolution
    (``daemon/tools/_category_gate.py::agent_holds_tool_category``) so there
    is exactly ONE allow-list resolution in the codebase.
    """
    from daemon.tools._category_gate import agent_holds_tool_category

    return agent_holds_tool_category(agent_meta, "shared_meta_kv")


def _ambient_kv_gate(agent_meta: Any) -> bool:
    """Should the ambient KV block be considered for this agent?

    The kill switch wins: ``ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0`` restores
    the pre-change unconditional injection. With the switch ON (default)
    the block is considered only when the agent holds the
    ``shared_meta_kv`` tool category (:func:`ambient_kv_tool_held`).
    """
    return (
        kv_ambient_require_tool_enabled() is False
        or ambient_kv_tool_held(agent_meta)
    )


def build_shared_meta_kv_message(
    kv_metadata: dict[str, Any] | None,
    *,
    stable_id: str | None = None,
) -> HumanMessage | None:
    """Build the ``[SYSTEM CONTEXT: Shared Meta KV]`` message.

    The standalone ambient KV host (kv-ambient-awareness-fix C2;
    decisions.md D7 RATIFIED, extended to all projects by D4). Mirrors
    the KV render path that :func:`build_project_context_message` uses
    for non-default projects, but as a standalone block so the
    system-default project path (which substitutes the scope guide
    instead of the project JSON dump) also surfaces ambient KV.

    Serialization is ``json.dumps(kv_metadata, sort_keys=True,
    separators=(",", ":"))`` (compact) — byte-stable between turns when the
    data is unchanged, so a stable-id re-emit is a zero-cost no-op from the
    reducer's perspective (D7 rationale). Per-key caps truncate oversize
    values with a POK-style remainder marker; the per-section cap sheds
    keys in DESCENDING KEY-NAME order (``sorted(keys, reverse=True)``)
    until the escaped body fits ``KV_RENDER_SECTION_CAP_CHARS``, counting
    the shed keys in the synthetic tail key ``_omitted_kv_keys`` (never a
    dead pointer) and naming the cap and the count in a WARNING. The 32k
    skip-on-overflow (W10) still runs on the full payload first.

    Degradation contract (all failure modes return ``None`` — the same
    observable outcome as an empty partition; never a truncated or
    malformed block):

    * empty / ``None`` partition → ``None`` (no empty-host noise).
    * non-JSON-serializable value → ``None`` + WARNING (Risk 9;
      mirrors the ``_fetch_kv_metadata`` swallow-and-log posture).
    * serialized payload over the 32k cap → ``None`` + WARNING (W10
      skip-on-overflow — a runaway KV set must never balloon the
      prompt).

    Args:
        kv_metadata: ``{meta_key: meta_value}`` dict for the resolved
            tree-root partition, or ``None`` / empty when the repo
            returned nothing.
        stable_id: Optional deterministic message id (C0
            :func:`_stable_id_for` contract — ``kv:{context_key}``).
            When ``None`` a fresh ``uuid4`` is minted (pre-C0
            behavior). Callers that re-emit a refreshable block MUST
            pass the stable id so ``add_messages`` supersedes in place
            instead of appending (Message-id invariant).

    Returns:
        Tagged :class:`HumanMessage` carrying the escaped JSON body,
        or ``None`` when there is nothing to render.
    """
    if not kv_metadata:
        return None

    # W10 cap (2026-09-08 revision, W2 post-escape fix): bound the
    # ESCAPED body. Runs on the FULL (un-budgeted) payload so a runaway
    # partition is skipped, not silently truncated (W10 stays as-is).
    try:
        full_payload = json.dumps(kv_metadata, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        logger.warning(
            f"[ContextMessages] Failed to serialize shared meta KV "
            f"({len(kv_metadata)} entries): {exc}"
        )
        return None
    body = escape_for_context_block(full_payload)
    if len(body) > 32 * 1024:
        logger.warning(
            "[ContextMessages] shared_meta_kv escaped body exceeds 32k "
            "(%d bytes); skipping ambient KV block this turn",
            len(body),
        )
        return None

    # ── Budget (btcost-r2-m1-gate): named caps, deterministic, visible. ──
    def _cap_value(value: Any) -> Any:
        try:
            serialized = json.dumps(value, ensure_ascii=True)
        except (TypeError, ValueError):
            serialized = str(value)
        if len(serialized) <= KV_RENDER_KEY_CAP_CHARS:
            return value
        omitted = len(serialized) - KV_RENDER_KEY_CAP_CHARS
        return serialized[:KV_RENDER_KEY_CAP_CHARS] + KV_RENDER_TRUNCATION_MARKER.format(
            omitted=omitted
        )

    capped: dict[str, Any] = {k: _cap_value(v) for k, v in kv_metadata.items()}

    def _escaped_len(d: dict[str, Any]) -> int:
        try:
            return len(
                escape_for_context_block(
                    json.dumps(d, sort_keys=True, separators=(",", ":"))
                )
            )
        except (TypeError, ValueError):
            return 0

    dropped = 0
    working: dict[str, Any] = dict(capped)
    if _escaped_len(working) > KV_RENDER_SECTION_CAP_CHARS:
        # The shed policy is DESCENDING KEY-NAME order (deterministic and
        # byte-stable): the greatest key name is shed first until the
        # escaped body fits the section cap.
        shed_order = sorted(working.keys(), reverse=True)
        while (
            dropped < len(shed_order)
            and _escaped_len(working) > KV_RENDER_SECTION_CAP_CHARS
        ):
            key_to_drop = shed_order[dropped]
            if key_to_drop in working:
                del working[key_to_drop]
            dropped += 1
        if dropped:
            working[KV_RENDER_OMITTED_TAIL_KEY] = dropped
            while (
                dropped < len(shed_order)
                and _escaped_len(working) > KV_RENDER_SECTION_CAP_CHARS
            ):
                key_to_drop = shed_order[dropped]
                if key_to_drop in working:
                    del working[key_to_drop]
                dropped += 1
                working[KV_RENDER_OMITTED_TAIL_KEY] = dropped
            logger.warning(
                "[ContextMessages] shared_meta_kv escaped body exceeds "
                "KV_RENDER_SECTION_CAP_CHARS (%d); dropped %d "
                "key(s) in descending key-name order",
                KV_RENDER_SECTION_CAP_CHARS,
                dropped,
            )

    try:
        payload = json.dumps(working, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        logger.warning(
            f"[ContextMessages] Failed to serialize shared meta KV "
            f"({len(kv_metadata)} entries): {exc}"
        )
        return None

    body = escape_for_context_block(payload)
    return _make_context_message(
        kind=CONTEXT_KIND_SHARED_META_KV,
        title="Shared Meta KV",
        content=body,
        id_=stable_id,
    )


# ─── Shared context (RAG) builder ────────────────────────────────────────────


# Strings returned by ``get_shared_context`` that mean "no usable
# context here" so the builder can short-circuit cleanly.
_NO_CONTEXT_SENTINELS = (
    "There is no context yet.",
    # Fallback for empty / whitespace-only payloads — see
    # ``get_shared_context._empty()`` in ``context_injection.py``.
)


def build_shared_context_message(
    rag_text: str | None,
) -> HumanMessage | None:
    """Build the ``[SYSTEM CONTEXT: Shared Context]`` message.

    Wraps the text returned by
    :func:`daemon.services.context_injection.get_shared_context` — the
    matched-file block plus the Available Context Files index. Per
    ADR-7 the ``<injected_project_context>`` XML fence is dropped on
    this path (the data-instruction boundary is now provided by the
    ``[SYSTEM CONTEXT: ...]`` prefix itself plus a system-level
    prompt-injection defense instruction added in Phase 2).

    Args:
        rag_text: Output of ``get_shared_context(...)`` — formatted
            markdown, or ``None`` when the lookup failed. Empty string
            and the legacy ``"There is no context yet."`` sentinel
            are also treated as "nothing to render".

    Returns:
        Tagged :class:`HumanMessage` carrying the RAG output, or
        ``None`` when the input is empty / unusable.
    """
    if not rag_text:
        return None

    # Defense: ``get_shared_context`` may return a payload that is
    # technically non-empty but contains only whitespace (e.g. a
    # ``_format_injection`` early-exit where the body is just
    # ``"\n"`` separators). Treat those as "no content" so the
    # caller doesn't get a context message whose body is blank.
    if not rag_text.strip():
        return None

    if any(sentinel in rag_text for sentinel in _NO_CONTEXT_SENTINELS):
        # ``get_shared_context`` returns the "There is no context yet."
        # payload when the context dir is missing or the match set
        # is empty. Suppress it in the HumanMessages mode so the
        # agent sees a clean break between context kinds instead of
        # a "no context yet" notice mid-flow.
        return None

    # The RAG output already starts with ``# Shared Context`` /
    # ``context_key: ...`` headers (see ``_format_injection`` in
    # ``context_injection.py``) — leave the body intact so the
    # existing file-index / pre-loaded structure survives the move
    # to HumanMessages.
    body = rag_text.rstrip() + "\n"

    return _make_context_message(
        kind=CONTEXT_KIND_SHARED_CONTEXT,
        title="Shared Context",
        content=body,
    )


# ─── Auto-load skills builder ─────────────────────────────────────────────────


def build_auto_load_skills_message(
    body: str,
    skill_ids: list[str] | None = None,
    skill_names: list[str] | None = None,
    instance_id: str | None = None,
    agent_id: str | None = None,
) -> HumanMessage | None:
    """Build the ``[SYSTEM CONTEXT: Auto-Load Skills]`` message.

    Wraps the always-on ``auto_load=True`` skills section as a
    persistent ``[SYSTEM CONTEXT: ...]`` HumanMessage. Unlike
    :func:`build_skills_message` (the BM25-search result), the
    auto-load block is **not** driven by message relevance — it is
    the foundational skill set the agent must see on every task.

    Ordered BEFORE the BM25 skills block so the canonical layout is
    ``project → shared_context → auto_load_skills → skills``. The
    foundational block lands first because an agent (e.g.
    ``developer`` / ``dev-strategy``) reads its always-on planning
    guidance before any relevance-matched skill.

    Stable identity (once-per-instance contract): when ``instance_id``
    and ``agent_id`` are both provided the message id is derived as
    ``"auto_load:{instance_id}:{agent_id}"`` so LangGraph's
    ``add_messages`` reducer REPLACES the slot on every rebuild
    instead of appending a duplicate. A fresh ``uuid4`` is used as a
    fallback for callers that don't pass both ids (keeps backward-
    compatible shape with the other builders at the cost of re-
    accumulation in that path — the orchestrator always passes them).

    Args:
        body: The concatenated skill markdown (each skill's
            ``content`` joined by the caller). Empty ``""`` →
            ``None`` (no message to emit).
        skill_ids: The auto-load skill IDs materialized for this
            instance + project. Stored on
            ``additional_kwargs["auto_load_skill_ids"]`` so the
            messaging path can dedup-merge them into the instance's
            ``last_injected_skill_ids`` metadata at checkpoint time
            (keeping the orchestrator itself free of DB writes — see
            :func:`assemble_context_messages`). The same stable id
            also lets a ``<meta>`` REPLACE sweep drop the stale block
            via :class:`RemoveMessage`.
        instance_id: Instance id for the stable message id.
        agent_id: Agent id for the stable message id.

    Returns:
        Tagged :class:`HumanMessage` carrying the auto-load block,
        or ``None`` when ``body`` is empty / ``None``.
    """
    body = (body or "").strip()
    if not body:
        return None

    if instance_id and agent_id:
        msg_id = f"auto_load:{instance_id}:{agent_id}"
    else:
        msg_id = str(uuid.uuid4())

    kwargs: dict[str, Any] = {
        "injected_message": True,
        "context_kind": CONTEXT_KIND_AUTO_LOAD_SKILLS,
    }
    if skill_ids:
        kwargs["auto_load_skill_ids"] = list(skill_ids)
    if skill_names:
        kwargs["auto_load_skill_names"] = list(skill_names)

    return HumanMessage(
        content=f"{CONTEXT_PREFIX}Auto-Load Skills{CONTEXT_SUFFIX}{body}\n",
        id=msg_id,
        additional_kwargs=kwargs,
    )


def auto_load_skills_message_id(instance_id: str, agent_id: str) -> str:
    """Return the stable message id for an instance+agent auto-load block.

    Centralizes the id derivation so the builder (:func:`build_auto_load_skills_message`)
    and the ``<meta>`` REPLACE sweep (:class:`RemoveMessage` emission in
    :mod:`daemon.services.instance_messaging`) reference exactly the same
    slot — the sweep can only drop the block it built.
    """
    return f"auto_load:{instance_id}:{agent_id}"


async def _fetch_auto_load_skills(
    agent_id: str,
    project_id: str | None,
    instance_id: str,
    manager: Any,
    instance_repository: Any,
) -> tuple[list[Any], list[str]]:
    """Fetch ``auto_load=True`` skills agent-scoped for the agent + project.

    Returns ONLY the skills belonging to ``agent_id`` (not the
    project-wide union), so a child agent (e.g. ``coder``) never
    inherits a parent's (e.g. ``developer``) foundational skill —
    preserving the one-skill-per-worker / per-agent auto_load contract.

    Live implementation: the per-turn orchestrator (HumanMessages
    mode) is responsible for auto-load delivery; this helper only
    fetches the agent-scoped auto_load skills, it does not inject
    them into the system prompt:

    1. Clone-on-miss via ``SkillCloneService.ensure_auto_load_skills_sync``,
       which returns THIS agent's materialized skills (cloned from
       ``skill_bank.get_auto_load_by_agent(agent_id)``). The return
       value is used directly — no second ``get_auto_load_skills``
       query, which also closes the cross-agent union gap (the project
       table has no ``agent_id`` column).
    2. Filter out skills explicitly REPLACED via ``<meta>`` tag
       (``explicitly_replaced_ids`` in instance metadata) so REPLACE
       semantics survive the move to HumanMessages (C3 invariant).

    All side-effecting calls (clone, metadata read) are wrapped
    in ``asyncio.to_thread`` (ADR-12) and guarded by ``try/except``
    so a missing skill-evolution stack or transient DB error degrades
    to ``(skills=[], trackable_ids=[])`` — the prompt is assembled
    without an auto-load block rather than crashing a message turn.

    Args:
        agent_id: The resolved base agent id (e.g. ``"developer"``).
        project_id: Project scope. ``None`` / empty → ``([], [])``
            (auto-load is project-scoped).
        instance_id: Instance id for the metadata read.
        instance_repository: Repository exposing ``get(instance_id)``
            with ``instance_metadata`` dict (duck-typed). ``None``
            skips the REPLACE filter.

    Returns:
        ``(skills, trackable_ids)``:

        * ``skills`` — this agent's :class:`Skill` rows to render
          (REPLACE'd ones already excluded).
        * ``trackable_ids`` — stringified skill IDs of ``skills`` for
          the dedup-merge metadata write on the messaging path.
    """
    if not project_id:
        return ([], [])

    clone_service = getattr(manager, "_skill_clone_service", None)
    if clone_service is None:
        # No skill-evolution stack → cannot materialize per-agent
        # auto_load skills. Degrade to "no block".
        return ([], [])

    # Clone-on-miss + return: this agent's cloned skills only.
    try:
        skills_list = await asyncio.to_thread(
            clone_service.ensure_auto_load_skills_sync,
            agent_id=agent_id,
            project_id=project_id,
        )
    except Exception as e:
        logger.warning(
            f"[ContextMessages] Clone-on-miss for auto_load skills "
            f"failed (agent={agent_id}, project={project_id[:8]}...): {e}"
        )
        return ([], [])

    if not skills_list:
        return ([], [])

    # Issue 2 / C3: skip skills explicitly REPLACED via ``<meta>`` tag.
    replaced_ids: set[str] = set()
    if instance_repository is not None:
        try:
            inst = await asyncio.to_thread(
                instance_repository.get, instance_id
            )
        except Exception as exc:
            logger.debug(
                f"[ContextMessages] instance_repository.get for REPLACE "
                f"filter failed ({instance_id[:8]}...): {exc}"
            )
            inst = None
        if inst is not None:
            meta = getattr(inst, "instance_metadata", None) or {}
            raw_replaced = meta.get(REPLACED_SKILLS_METADATA_KEY) or []
            if isinstance(raw_replaced, list):
                replaced_ids = {str(x) for x in raw_replaced if x}

    filtered: list[Any] = []
    trackable: list[str] = []
    for skill in skills_list:
        sid = getattr(skill, "id", None)
        if sid is not None and str(sid) in replaced_ids:
            continue
        filtered.append(skill)
        if sid is not None:
            trackable.append(str(sid))

    return (filtered, trackable)


async def _stale_skill_marker(_skill: Any, manager: Any) -> str | None:
    """Stale-version guard for ONE served auto-load skill.

    HARD FENCE: this never raises and never blocks message assembly.
    A guard failure (DB error, unparseable content, a repository that
    does not expose the cross-scope lister) degrades to a WARNING log
    and NO marker — no crash, no traceback spam.
    """
    try:
        _skill_repo = getattr(manager, "_skill_repo", None)
        if _skill_repo is None:
            _clone_service = getattr(manager, "_skill_clone_service", None)
            if _clone_service is not None:
                _skill_repo = getattr(_clone_service, "_skill_repo", None)
        if _skill_repo is None:
            return None
        _bank_repo = getattr(manager, "_skill_bank_repo", None)
        if _bank_repo is None:
            _clone_service = getattr(manager, "_skill_clone_service", None)
            if _clone_service is not None:
                _bank_repo = getattr(_clone_service, "_skill_bank_repo", None)
        check = await asyncio.to_thread(
            check_injected_skill_staleness,
            skill=_skill,
            skill_repo=_skill_repo,
            skill_bank_repo=_bank_repo,
        )
        if not check.stale:
            return None
        return render_stale_version_marker(check)
    except Exception as exc:
        logger.warning(
            "[ContextMessages] stale-skill guard failed for name=%s: %s",
            getattr(_skill, "name", None),
            exc,
        )
        return None


# ─── P6 — THE AUTO-LOAD DROP OBSERVABILITY (F4) ──────────────────
#
# Fail-closed is NOT silent.  The COUNTER machinery lives in
# ``daemon/services/skill_injection_metrics.py`` (the codebase's home
# for this shape: lock-guarded totals, record_*, get_*, reset_*).  This
# module keeps the drop-site WARNING (F4 — the operator-visible line is
# the point) and the seam-local reason tokens; the recorder is called
# from the drop site.

#: Drop reason: the S1 resolver returned a TYPED REFUSAL.  The
#: refusal's OWN token (``resolution.reason``) is the reason that is
#: recorded — never a "not found" story.
AUTO_LOAD_DROP_REASON_REFUSED: str = "auto_load_refused_by_head_selection"

#: Drop reason: the row carries no renderable body, so nothing could
#: be rendered for it.
AUTO_LOAD_DROP_REASON_NO_BODY: str = "auto_load_row_without_body"

#: Drop reason: the skill REPOSITORY could not be resolved, so the
#: head-preference guard could not evaluate the family AT ALL.  A
#: refusal that follows names a missing HEAD; this token names the
#: ACTUAL cause.
AUTO_LOAD_DROP_REASON_NO_REPO: str = "auto_load_guard_repository_unresolved"
class _AutoLoadSelection(NamedTuple):
    """The outcome of the P6 head-preferred selection.

    ``row`` is the row to RENDER (``None`` → the row is DROPPED).
    ``reason`` is the stable reason token of a drop and ``detail`` the
    operator-facing explanation of it (both empty when nothing was
    dropped).
    """

    row: Any = None
    reason: str = ""
    detail: str = ""


async def _head_preferred_auto_load_row(
    skill: Any,
    project_id: str | None,
    manager: Any,
) -> _AutoLoadSelection:
    """The row to RENDER at the auto-load boundary — the ACTIVE HEAD when
    the auto-load row is behind it.

    S1 (P6 of the three serving call sites).  This helper is the async
    ADAPTER — it owns NO selection logic: the ONE resolver
    (:func:`daemon.services.skill_head_selection.resolve_for_serving`)
    owns the algorithm, the class registry and the typed refusals.

    * the resolver says ``SERVE_HEAD`` -> the head is rendered;
    * the resolver REFUSES (a typed refusal) -> the SELECTION carries
      NO row; the caller DROPS the row (fail-closed) and reports the
      refusal through the P6 drop ledger (the operator-visible line
      and the counter);
    * anything else -> the row we had is rendered unchanged.

    The resolver NEVER raises out of a serving path; this adapter wraps
    it anyway, so a fault in the selection layer degrades to "render
    what we had" rather than breaking message assembly.

    THE P5 BELT IS THREADED HERE (F1): the A/B repository is read off
    the manager and handed to the resolver, so the resolver's half of
    the SHARED head election applies the same open-A/B belt the guard
    half applies.  Absent ⇒ the belt is SKIPPED, never fabricated.
    Returns:
        The :class:`_AutoLoadSelection` — the row to render plus the
        reason token / detail of a drop (empty when nothing was
        dropped).
    """
    name = (getattr(skill, "name", "") or "").strip()
    if not name:
        return _AutoLoadSelection(row=skill)
    repo = None
    try:
        clone_service = getattr(manager, "_skill_clone_service", None)
        repo = getattr(clone_service, "_skill_repo", None)
        if repo is None:
            # A manager (or a test double) that exposes the repository
            # directly.
            repo = getattr(manager, "_skill_repo", None)
    except Exception:  # noqa: BLE001 — the seam degrades
        repo = None
    if repo is None:
        # The guard CANNOT evaluate the family: the resolver sees an
        # EMPTY family and may refuse a destructive name for a reason
        # that describes a missing HEAD.  Say so, loudly, and name WHAT
        # could not be resolved — never a "not found" story.
        logger.warning(
            "[ContextMessages] AUTO-LOAD GUARD DEGRADED — the skill "
            "repository could not be resolved: name=%s scope=%s (neither "
            "manager._skill_clone_service._skill_repo nor "
            "manager._skill_repo resolved) — the head-preference guard "
            "could NOT evaluate the family; a refusal it returns names a "
            "missing HEAD, not this missing repository.",
            name,
            project_id or "-",
        )
    # THE P5 BELT IS THREADED HERE (F1): the resolver's half of the
    # SHARED head election applies the open-A/B belt only when BOTH
    # repositories are handed over.  The A/B repository is read off the
    # manager; when it cannot be obtained the belt is SKIPPED — never
    # fabricated.
    try:
        ab_test_repo = getattr(manager, "_skill_ab_test_repo", None)
    except Exception:  # noqa: BLE001 — the seam degrades
        ab_test_repo = None
    try:
        resolution = await asyncio.to_thread(
            resolve_for_serving,
            name,
            project_id,
            repo,
            served=skill,
            ab_test_repo=ab_test_repo,
        )
    except Exception as e:  # noqa: BLE001 — the seam degrades
        logger.warning(
            "[ContextMessages] the head-preferred selection for '%s' "
            "failed (%s) — rendering the row we had (fail-soft).",
            name,
            e,
        )
        return _AutoLoadSelection(row=skill)
    if resolution is None:
        return _AutoLoadSelection(row=skill)
    if resolution.action == ACTION_REFUSE:
        detail = resolution_envelope(resolution) or ""
        s1_reason = (getattr(resolution, "reason", "") or "").strip()
        if repo is None:
            # The refusal describes a missing HEAD; the ACTUAL cause is
            # the repository that could not be resolved.  Name both.
            reason = AUTO_LOAD_DROP_REASON_NO_REPO
            detail = (
                f"{detail} [the skill repository was not resolved, so the "
                f"family was never evaluated; s1_reason={s1_reason or '-'}]"
            ).strip()
        else:
            reason = s1_reason or AUTO_LOAD_DROP_REASON_REFUSED
        return _AutoLoadSelection(row=None, reason=reason, detail=detail)
    if resolution.row is not None:
        return _AutoLoadSelection(row=resolution.row)
    return _AutoLoadSelection(row=skill)


async def _build_auto_load_block(
    agent_meta: Any,
    instance_id: str,
    project_id: str | None,
    manager: Any,
    instance_repository: Any,
) -> HumanMessage | None:
    """Fetch + render the auto-load skills block for this instance + agent.

    Shared by the first-turn path (``not project_already_injected``) and
    the REPLACE-invalidation path (``auto_load_invalidated``) so the
    build instruction is defined exactly once. Returns the stable-id
    ``[SYSTEM CONTEXT: Auto-Load Skills]`` HumanMessage (filtered by
    ``explicitly_replaced_ids`` inside :func:`_fetch_auto_load_skills`),
    or ``None`` when the agent has no auto-load skills / skill stack /
    non-empty content.

    Args:
        agent_meta: Agent metadata (``id`` drives the agent-scoped fetch).
        instance_id: Instance id (stable block id component).
        project_id: Project scope (``None``/empty → no block).
        manager: :class:`InstanceManager` exposing
            ``_skill_clone_service``.
        instance_repository: Repository for the REPLACE-filter read.

    Returns:
        The auto-load HumanMessage, or ``None``.
    """
    al_agent_id = getattr(agent_meta, "id", None)
    if not al_agent_id:
        return None
    al_skills, al_trackable_ids = await _fetch_auto_load_skills(
        agent_id=al_agent_id,
        project_id=project_id,
        instance_id=instance_id,
        manager=manager,
        instance_repository=instance_repository,
    )
    al_sections: list[str] = []
    al_trackable_names: list[str] = []
    for _skill in al_skills:
        # ── THE AUTO-LOAD RENDER BOUNDARY (the tripwire) ──────────
        # This block renders ``_skill.content`` DIRECTLY — it bypasses
        # the injection service's ``_format_injection``, so it is a
        # SECOND serve/render boundary and needs its own guard: a
        # retired body (deactivated, or carrying a non-serving status)
        # is never rendered here. The upstream filter (the clone
        # service's auto-load sweep) drops such a row first, so the
        # tripwire must stay at 0; when it fires, that filter
        # regressed.
        if not is_servable_skill(_skill):
            logger.warning(
                "[ContextMessages] TRIPWIRE — a non-servable auto-load "
                "body reached the render boundary and was refused: id=%s "
                "name=%s is_active=%s status=%s",
                getattr(_skill, "id", None),
                getattr(_skill, "name", None),
                getattr(_skill, "is_active", None),
                getattr(_skill, "status", None),
            )
            record_deactivated_served(
                skill_id=getattr(_skill, "id", None),
                skill_name=getattr(_skill, "name", None),
                reason="auto_load_render_boundary",
            )
            continue
        # ── S1 — THE HEAD-PREFERRED SELECTION (P6) ─────────────────
        # This block renders ``_skill.content`` DIRECTLY, so it is a
        # SERVE BOUNDARY that bypasses P1/P2 — the head preference must
        # apply here too.  The ONE resolver
        # (:func:`daemon.services.skill_head_selection.resolve_for_serving`)
        # owns the decision; this block only adapts it.
        _served_name = (getattr(_skill, "name", "") or "").strip()
        _selection = await _head_preferred_auto_load_row(
            _skill, project_id, manager
        )
        if _selection.row is None:
            # A typed refusal (the only head is another project's body,
            # or no head and no verified body): the row is NOT rendered.
            # Fail-closed stays fail-closed — but the drop is now
            # OBSERVABLE: the recorder (in skill_injection_metrics) bumps
            # the counter, and THIS module emits ONE operator-visible
            # WARNING naming the skill, the scope and the ACTUAL reason.
            _reason_token = _selection.reason or AUTO_LOAD_DROP_REASON_REFUSED
            record_auto_load_dropped(
                skill_name=_served_name,
                scope=project_id,
                reason=_reason_token,
                detail=_selection.detail,
            )
            logger.warning(
                "[ContextMessages] %s=%d AUTO-LOAD ROW DROPPED — the agent "
                "did NOT receive this skill (fail-closed): skill_name=%s "
                "scope=%s reason=%s detail=%s",
                AUTO_LOAD_DROPPED_TOTAL,
                get_auto_load_dropped_total(),
                _served_name or "-",
                project_id or "-",
                _reason_token,
                _selection.detail or "-",
            )
            continue
        _skill = _selection.row
        _content = (getattr(_skill, "content", "") or "").strip()
        if _content:
            _al_name = (getattr(_skill, "name", "") or "").strip()
            _al_id = getattr(_skill, "id", None)
            _al_label = _al_name or str(_al_id or "")
            _al_header = f"📋 **Skill: {_al_label}** (id: {_al_id})"
            # ── STALE-VERSION GUARD — loud, additive, never blocking ─
            # The injected body may be BEHIND the lineage head that
            # lives in another project scope; when it is, render a
            # VISIBLE MARKER above the body. The guard NEVER raises
            # (DB error / unparseable content / a repo without the
            # cross-scope lister degrades to a WARNING + no marker)
            # and never removes/truncates/replaces the body.
            _stale_marker = await _stale_skill_marker(_skill, manager)
            if _stale_marker:
                al_sections.append(_stale_marker)
            al_sections.append(f"{_al_header}\n\n{_content}")
            if _al_name:
                al_trackable_names.append(_al_name)
        else:
            # A row that CANNOT be served: it carries no renderable
            # body, so the agent gets NOTHING for it.  The block was
            # silent about that — say so (the agent-visible content is
            # unchanged: the row is simply absent).  The recorder bumps
            # the counter; this module emits the operator-visible line.
            record_auto_load_dropped(
                skill_name=(getattr(_skill, "name", "") or "").strip(),
                scope=project_id,
                reason=AUTO_LOAD_DROP_REASON_NO_BODY,
                detail="the auto-load row carries no renderable body",
            )
            logger.warning(
                "[ContextMessages] %s=%d AUTO-LOAD ROW DROPPED — the agent "
                "did NOT receive this skill (fail-closed): skill_name=%s "
                "scope=%s reason=%s detail=%s",
                AUTO_LOAD_DROPPED_TOTAL,
                get_auto_load_dropped_total(),
                (getattr(_skill, "name", "") or "").strip() or "-",
                project_id or "-",
                AUTO_LOAD_DROP_REASON_NO_BODY,
                "the auto-load row carries no renderable body",
            )
    if not al_sections:
        return None
    al_body = "\n\n---\n\n".join(al_sections)
    msg = build_auto_load_skills_message(
        body=al_body,
        skill_ids=al_trackable_ids,
        skill_names=al_trackable_names,
        instance_id=instance_id,
        agent_id=al_agent_id,
    )
    if msg is not None:
        logger.info(
            f"[ContextMessages] Built auto-load skills block "
            f"({len(al_skills)} skill(s)) for "
            f"{instance_id[:8]}... (agent={al_agent_id})"
        )
    return msg


# ─── Skills builder ──────────────────────────────────────────────────────────


# Old prefix emitted by ``SkillInjectionService._format_injection``
# — the builder strips this preamble before applying
# ``[SYSTEM CONTEXT: Skills]`` so the rebuilt message reads cleanly.
_LEGACY_SKILL_PREFIX = "[System Inject] Relevant skills loaded:\n\n"


def build_skills_message(
    injection_text: str | None,
) -> HumanMessage | None:
    """Build the ``[SYSTEM CONTEXT: Skills]`` message.

    Wraps the output of :meth:`SkillInjectionService.inject_skills`
    or :meth:`SkillInjectionService.inject_explicit_skill` after
    replacing the legacy ``[System Inject]`` prefix with
    ``[SYSTEM CONTEXT: Skills]`` so every context kind reads under
    the same prefix family. Body content (skill IDs, scores, full
    markdown, low-match list, ``skill_search`` hint) is preserved
    verbatim — the legacy prefix is the only thing that changes.

    Per ADR-10, the ``<meta skill="…">`` tag carries REPLACE
    semantics; those callers should pass the rendered output through
    this wrapper unchanged.

    Args:
        injection_text: Output of ``SkillInjectionService.inject_*``
            — formatted markdown text. ``None`` or empty string →
            ``None`` (no message to emit).

    Returns:
        Tagged :class:`HumanMessage` carrying the skill block, or
        ``None`` when ``injection_text`` is empty / ``None``.
    """
    if not injection_text:
        return None

    # Strip the legacy ``[System Inject] Relevant skills loaded:\n\n``
    # preamble so the new ``[SYSTEM CONTEXT: Skills]`` prefix is the
    # sole header. ``startswith`` guard prevents accidental mangling
    # if the upstream formatter ever changes the preamble wording.
    body = injection_text
    if body.startswith(_LEGACY_SKILL_PREFIX):
        body = body[len(_LEGACY_SKILL_PREFIX):]

    return _make_context_message(
        kind=CONTEXT_KIND_SKILLS,
        title="Skills",
        content=body.rstrip() + "\n",
    )


def _dedupe_turn1_skills(
    injection_text: str | None,
    auto_load_msg: HumanMessage | None,
) -> str | None:
    """QW4 — drop BM25 skill bodies duplicated by the auto-load block.

    ``auto_load_msg`` carries the already-rendered skill ids AND names in
    ``additional_kwargs``. When the QW4 switch is on, those ids and names are
    removed from the BM25 injection text before it is rendered into the
    ``[SYSTEM CONTEXT: Skills]`` message. A no-op when there is no auto-load
    block, no ids/names, or the switch is off.
    """
    if not turn1_skill_dedup_enabled() or auto_load_msg is None:
        return injection_text
    kwargs = getattr(auto_load_msg, "additional_kwargs", None) or {}
    ids = kwargs.get("auto_load_skill_ids") or []
    names = kwargs.get("auto_load_skill_names") or []
    if not ids and not names:
        return injection_text
    return strip_duplicate_skill_sections(injection_text, set(str(x) for x in ids), set(str(x) for x in names))


# ─── Async orchestrator ──────────────────────────────────────────────────────


def _resolve_tree_root_id(
    instance_id: str,
    parent_id: str | None,
    instance_repository: Any,
) -> str:
    """Resolve the tree-root ``context_key`` for a context lookup.

    Logic:

    * Root instance (``parent_id is None``) → context key is its
      own ``instance_id``.
    * Child instance → ask the instance repository for the tree
      root via ``get_tree_root_id(parent_id)``.
    * Fallback to ``parent_id`` when the repo returns ``None`` so a
      transient repo error never blocks the rebuild.

    Wrapped in a defensive ``try``/``except`` so an unexpected repo
    crash returns the caller's own id instead of bubbling up.

    Args:
        instance_id: The current instance.
        parent_id: The parent instance id, or ``None`` for a root.
        instance_repository: Repository exposing
            ``get_tree_root_id(parent_id)`` (duck-typed).

    Returns:
        The context key string used to look up shared-context files
        and KV metadata.
    """
    if parent_id is None:
        return instance_id

    try:
        root_id = instance_repository.get_tree_root_id(parent_id)
    except Exception as exc:
        logger.warning(
            f"[ContextMessages] get_tree_root_id({parent_id}) "
            f"failed, falling back to parent_id: {exc}"
        )
        return parent_id

    return root_id if root_id is not None else parent_id


def _fetch_kv_metadata(
    context_key: str,
    manager: Any,
) -> dict[str, Any] | None:
    """Read shared-context KV metadata for ``context_key``.

    Pulls ``self._shared_meta_kv_repo`` off the manager
    (duck-typed; matches ``InstanceManager`` /
    ``InstanceLifecycleService``). The repo returns an empty dict
    when nothing is stored, which is the normal happy path.

    Args:
        context_key: The tree-root instance id.
        manager: The :class:`InstanceManager` or compatible object.

    Returns:
        Dict of ``{meta_key: meta_value}`` or ``None`` if no repo
        attached. Any exception is logged + swallowed so a missing
        repo or transient DB error never blocks context rebuild.
    """
    repo = getattr(manager, "_shared_meta_kv_repo", None)
    if repo is None:
        return None

    try:
        kvs = repo.get_all_as_dict(context_key)
    except Exception as exc:
        logger.warning(
            f"[ContextMessages] Failed to read shared context KV "
            f"for {context_key}: {exc}"
        )
        return None

    return kvs or None


def _fetch_project_payload(
    project_id: str | None,
    manager: Any,
) -> tuple[Any, list[dict], list[dict]]:
    """Fetch project + critical notes + recent history in one go.

    Each fetch is best-effort and degrades to an empty / ``None``
    fallback so a single broken repo does not break the whole
    ``[SYSTEM CONTEXT: Related Project]`` rebuild. The
    :func:`build_project_context_message` builder decides what to
    emit based on what came back.

    Args:
        project_id: The active project UUID, or ``None`` to skip
            project lookups entirely.
        manager: The :class:`InstanceManager` exposing
            ``self._project_repository`` (duck-typed).

    Returns:
        Tuple ``(project, critical_notes, history_entries)``. Any
        element may be ``None`` / ``[]`` when the lookup failed or
        the project id was missing.
    """
    if not project_id:
        logger.debug(
            "[ContextMessages] Skipping project context — "
            "project_id is None"
        )
        return (None, [], [])

    project_repo = getattr(manager, "_project_repository", None)
    if project_repo is None:
        return (None, [], [])

    project: Any = None
    critical_notes: list[dict] = []
    history_entries: list[dict] = []

    try:
        project = project_repo.get(project_id)
    except Exception as exc:
        logger.warning(f"[ContextMessages] Failed to load project {project_id}: {exc}")

    if project is not None:
        try:
            notes = project_repo.list_critical_notes(project_id)
            critical_notes = [n.to_dict() for n in notes if hasattr(n, "to_dict")]
        except Exception as exc:
            logger.warning(
                f"[ContextMessages] Failed to list critical notes "
                f"for {project_id}: {exc}"
            )

        try:
            history_entries = project_repo.get_recent_history(project_id, limit=10)
        except Exception as exc:
            logger.warning(
                f"[ContextMessages] Failed to load recent history "
                f"for {project_id}: {exc}"
            )

    return (project, critical_notes, history_entries)


async def _run_skill_search(
    user_query: str,
    project_id: str | None,
    instance_id: str,
    manager: Any,
    message_id: str | None = None,
    agent_id: str | None = None,
) -> tuple[str | None, list[str]]:
    """Run ``SkillInjectionService.inject_skills`` with graceful fallback.

    The skill search is async (BM25 → embedding → LLM); the manager's
    service is awaited directly. If the service is missing (e.g.
    older manager init order) or the call raises, we log + return
    ``(None, [])`` so the orchestrator can skip the skills message
    entirely.

    Args:
        user_query: The user message text.
        project_id: Project scope, or ``None`` for global-only.
        instance_id: Receiving instance id (used for A/B routing).
        manager: :class:`InstanceManager` exposing
            ``self._skill_injection_service``.
        message_id: Identifier of the user message the search
            attaches to. ``None`` → fall back to ``instance_id`` so
            legacy call sites keep working and search-result
            caching remains scoped to the instance.
        agent_id: The receiving agent's id. Forwarded to the
            injector for the agent-ownership search filter
            (2026-10-21) — bank-cloned skills owned by another
            agent are never injected here. ``None`` disables the
            filter.

    Returns:
        Tuple ``(injection_text, skill_ids)`` matching the
        underlying ``SkillInjectionService.inject_skills`` contract.
    """
    service = getattr(manager, "_skill_injection_service", None)
    if service is None:
        return (None, [])

    effective_message_id = message_id if message_id is not None else instance_id
    try:
        result = await inject_skills_deduped(
            service,
            user_query,
            project_id=project_id,
            instance_id=instance_id,
            message_id=effective_message_id,
            agent_id=agent_id,
        )
        if not isinstance(result, tuple) or len(result) != 2:
            logger.warning(
                f"[ContextMessages] Skill injector returned malformed "
                f"payload: {type(result).__name__}"
            )
            return (None, [])
        return result
    except Exception as exc:
        logger.warning(f"[ContextMessages] Skill injection failed: {exc}")
        return (None, [])


def _agent_has_blueprint_get(agent_meta: Any) -> bool:
    """QW3 — does the recipient agent expose a ``blueprint_get`` tool?

    Compact progressive disclosure instructs the agent to pull full content
    via ``blueprint_get``; emitting that pointer to an agent that lacks the
    tool is a dead instruction. We inspect the agent's ``tools.allow``
    list (categories and explicit names are both allowed forms).
    """
    if agent_meta is None:
        return False
    tools = getattr(agent_meta, "tools", None)
    allow = None
    if isinstance(tools, dict):
        allow = tools.get("allow")
    else:
        allow = getattr(tools, "allow", None)
    if not isinstance(allow, (list, tuple, set, frozenset)):
        return False
    lowered = {str(x).lower() for x in allow}
    return "blueprint" in lowered or "blueprint_get" in lowered


# ── Phase 1a M4 — per-rule fail-open counters (observable) ─────────────────
#: Module-level per-rule fail-open counters. Incremented whenever a fail-open
#: rule fires in the scoped path. Exposed via :func:`blueprint_scope_rule_counts`
#: for measurement (the harness / a future patrol reads them).
BLUEPRINT_SCOPE_RULE_COUNTS: dict[str, int] = {}

#: Guards every counter mutation and every snapshot read — the counters are
#: written from the request path and read by measurement, so the read-modify
#: write MUST be atomic.
_BLUEPRINT_SCOPE_RULE_LOCK = threading.Lock()


def _count_scope_rule(rule: str) -> None:
    """Increment a per-rule fail-open counter (atomic)."""
    with _BLUEPRINT_SCOPE_RULE_LOCK:
        BLUEPRINT_SCOPE_RULE_COUNTS[rule] = BLUEPRINT_SCOPE_RULE_COUNTS.get(rule, 0) + 1


def blueprint_scope_rule_counts() -> dict[str, int]:
    """Return a snapshot of the per-rule fail-open counters (M4, atomic)."""
    with _BLUEPRINT_SCOPE_RULE_LOCK:
        return dict(BLUEPRINT_SCOPE_RULE_COUNTS)


def _build_blueprint_full_block(matched: list[Any]) -> str:
    """Render the FULL verbatim blueprint block (today's block, unchanged).

    This is the fail-open target of every confidence rule (plan §4.5) and the
    pre-1a rendering — the bytes are unchanged by Phase 1a (AC14).

    TOTAL (review blocking 1): a malformed matched row degrades instead of
    raising — a ``None`` row is skipped, a wrong-typed ``score`` becomes
    ``"0.00"``, a wrong-typed ``content``/``name``/``kind`` becomes ``""``, and
    a wrong-typed ``file_refs`` becomes ``[]`` (never iterated). A bad row
    costs content; it never costs the whole context block.
    """
    rows = matched if isinstance(matched, (list, tuple)) else []
    lines = ["Matched Project Blueprints:"]
    for bp in rows:
        if bp is None:
            continue
        kind = getattr(bp, "kind", None)
        source_tag = "core" if isinstance(kind, str) and kind == "core" else "matched"
        name = getattr(bp, "name", None)
        name = name if isinstance(name, str) else ""
        score_raw = getattr(bp, "score", 0.0)
        try:
            score_text = f"{float(score_raw):.2f}"
        except (TypeError, ValueError):
            score_text = "0.00"
        lines.append(f"✓ {name} (score: {score_text}, source: {source_tag})")
    lines.append("")  # blank line
    for bp in rows:
        if bp is None:
            continue
        name = getattr(bp, "name", None)
        name = name if isinstance(name, str) else ""
        lines.append(f"--- {name} ---")
        content = getattr(bp, "content", None)
        lines.append(content if isinstance(content, str) else "")
        refs = safe_file_refs(bp)
        if refs:
            lines.append(f"For more detail read: {', '.join(refs)}")
        lines.append("")
    return "\n".join(lines)


def _build_blueprint_compact_index(matched: list[Any]) -> str:
    """Render the COMPACT INDEX (Phase 0 QW3 — the tool-bearing path).

    The bytes are unchanged by Phase 1a (AC14).
    """
    lines = [
        "Matched Project Blueprints: compact index — call "
        "blueprint_get(<id>) for full content:"
    ]
    for bp in matched:
        if bp is None:
            continue
        bp_kind = getattr(bp, "kind", None)
        source_tag = "core" if bp_kind == "core" else "matched"
        bp_name = str(getattr(bp, "name", "") or "")
        bp_id = getattr(bp, "id", None) or bp_name
        try:
            score_text = f"{float(getattr(bp, 'score', 0.0)):.2f}"
        except (TypeError, ValueError):
            score_text = "0.00"
        lines.append(
            f"✓ {bp_name} (score: {score_text}, source: {source_tag}, id: {bp_id})"
        )
        # Collapse whitespace so a summary is one readable line, and cap it
        # at the declared budget. The pointer guarantees no context is lost.
        summary = " ".join(str(getattr(bp, "content", "") or "").split())
        if len(summary) > _BLUEPRINT_SUMMARY_CHARS:
            summary = summary[:_BLUEPRINT_SUMMARY_CHARS] + "…"
        lines.append(f"  Summary: {summary}")
    return "\n".join(lines)


# SIZE RATIONALE (tidier LOW): this module is 3,257 lines (> 3,000) because
# _build_blueprint_block_text and its extracted helpers (full block / compact
# index / scoped render) live here alongside the context orchestrator. The
# growth is tolerated for 1a; the follow-up split (extracting the blueprint
# renderers into daemon/services/_blueprint_render.py) is tracked as a Phase
# 1b task. Do not re-inline the renderers here.
def _build_blueprint_block_text(
    matched: list[Any], agent_meta: Any = None, user_query: str = ""
) -> str:
    """Format matched blueprints into injection message text.

    QW3 (Phase 0): by default emit a COMPACT INDEX — title, ~200-char summary
    and a ``blueprint_get`` pointer — instead of the full ~25k-char dump. The
    agent pulls full content on demand via ``blueprint_get(id)``. Setting
    ``ENSEMBLE_BLUEPRINT_PROGRESSIVE=0`` restores the legacy verbatim block.

    Phase 1a: a role WITHOUT ``blueprint_get`` cannot pull anything on
    demand, so it keeps the full block today. The scoped branch renders only
    the paragraphs relevant to the task text (``user_query``) plus an index of
    what was dropped. ``ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`` restores today's
    block; ``ENSEMBLE_BLUEPRINT_PROGRESSIVE=0`` remains the master restore
    of the full block for every role.

    Branch topology (plan §4.7)::

        if   progressive and has_tool                          -> compact
        elif progressive and scope and not has_tool            -> scoped
        else                                                   -> full verbatim
    """
    # QW3: compact only when the switch is on AND the recipient can
    # actually call blueprint_get; otherwise render the full verbatim block
    # so agents without the tool are never deprived of content nor told to
    # call a tool they do not possess.
    progressive = blueprint_progressive_enabled()
    has_tool = _agent_has_blueprint_get(agent_meta)
    if progressive and has_tool:
        return _build_blueprint_compact_index(matched)

    scope_switch = blueprint_scope_trim_enabled()
    if not (progressive and scope_switch and not has_tool):
        # Rule 5 — the scope kill switch is OFF for a tool-less role: the full
        # block is the (rule 5) fail-open outcome. Counted + logged so ALL
        # eight rules are observable.
        if progressive and not has_tool and not scope_switch:
            _count_scope_rule(RULE_SCOPE_SWITCH_OFF)
            logger.debug(
                "[ContextMessages] Blueprint scope-trim skipped: rule=%s",
                RULE_SCOPE_SWITCH_OFF,
            )
        return _build_blueprint_full_block(matched)

    # Scoped path. The full block is the fail-open FALLBACK and is built ONCE,
    # BEFORE the scoper call, so the rule-4 handler below can return it
    # WITHOUT re-entering the renderer (re-entering a renderer that raised
    # would let the exception escape).
    try:
        full_block = _build_blueprint_full_block(matched)
    except Exception as exc:  # noqa: BLE001 — the renderer itself failed
        # The full block is UNAVAILABLE: re-raise so the SEAM logs the single
        # ERROR and counts the failure. Never re-enter the renderer here.
        raise

    try:
        outcome = build_scoped_blueprint_block(
            matched,
            user_query,
            agent_meta=agent_meta,
            full_block_chars=len(full_block),
        )
    except Exception as exc:  # noqa: BLE001 — rule 4: fail open, never partial
        # Rule 4 — the SCOPER raised. ``full_block`` is ALREADY built, so
        # returning it does NOT re-enter the renderer.
        _count_scope_rule(RULE_SCOPER_EXCEPTION)
        # Log the exception TYPE only — never the text (it can carry
        # agent-readable content).
        logger.warning(
            "[ContextMessages] Blueprint scope-trim failed (%s), using the full block",
            type(exc).__name__,
        )
        return full_block
    if outcome.text is not None:
        return outcome.text
    # M4 — a fail-open RULE fired (not an exception): count + DEBUG (routine).
    rule = outcome.rule
    if rule is not None:
        _count_scope_rule(rule)
        logger.debug("[ContextMessages] Blueprint scope-trim fail-open: rule=%s", rule)
    return full_block


async def assemble_context_messages(
    instance_id: str,
    user_query: str,
    project_id: str | None,
    agent_meta: Any,
    manager: Any,
    instance_repository: Any,
    parent_id: str | None = None,
    skill_injection_result: tuple[str | None, list[str]] | None = None,
    message_id: str | None = None,
    project_already_injected: bool = False,
    auto_load_invalidated: bool = False,
    wake_source: str | None = None,
) -> tuple[list[HumanMessage], list[HumanMessage]]:
    """Async orchestrator returning ``(persistent_msgs, ephemeral_msgs)``.

    Hybrid Context Injection (2026-07-29): project context + shared
    context (heuristic ``.md`` matches) **and** skills are now
    **persistent** — built once on the first user turn and prepended
    to ``graph_input`` so LangGraph's ``add_messages`` reducer
    checkpoints them with the user message. Subsequent turns read
    them straight from ``state['messages']`` for free, preserving
    the LLM prefix-cache and making the skill block visible in the
    message history for debugging.

    The split is still returned as a ``(persistent, ephemeral)``
    tuple so callers can route each part to its own delivery
    surface — but the **ephemeral** half is a documented
    no-op (currently always ``[]``). The pre-refactor
    per-turn ephemeral architecture is kept in place for future use
    (e.g. when explicit per-turn skill lifecycles are introduced).

    Partition rule (ADR-15 — Hybrid split, refactored 2026-07-29):

    * Persistent: ``"project"`` + ``"shared_context"`` + ``"skills"``
      — injected via ``graph_input`` once, then read from checkpoint.
    * Ephemeral: always ``[]`` (architectural code kept but disabled).
      Future versions may re-enable ephemeral injection with explicit
      skill lifecycles (e.g. per-turn debug, ephemeral scratch pads).

    When ``project_already_injected=True`` the orchestrator skips the
    entire project + shared_context build section (no project_repo /
    shared-context / RAG I/O) and only emits skills — preserving the
    per-turn freshness contract for skills while avoiding wasted DB
    work on every turn after the first.

    Skill injection takes two paths (B3 fix, risk register):

    * ``skill_injection_result`` is provided (messaging path
      pre-computed the result, stored it on the manager): reuse
      directly without re-running the search.
    * ``skill_injection_result`` is ``None`` (retry path, no prior
      search ran): fall back to
      :func:`_run_skill_search` so a retry never loses its
      skills just because the first attempt skipped the
      injection step.

    Per-turn freshness guarantee (ADR-2) for the ephemeral part:

    Although the skill ``HumanMessage`` itself is now checkpointed,
    the **search** is still re-run on every turn — a skill
    added/changed mid-session will be picked up by the next call to
    :func:`assemble_context_messages`. The orchestrator is **not** a
    one-shot snapshot captured at graph compile time; every
    invocation performs a live BM25 / embedding search via
    :class:`SkillInjectionService` (unless the caller passed a
    pre-computed ``skill_injection_result``).

    The persistent part is intentionally rebuilt ONCE for
    project + shared-context — its freshness guarantee is replaced
    by the once-per-instance contract enforced via the
    ``project_injected`` flag in instance metadata. Skills, in
    contrast, are searched every turn but the resulting
    HumanMessage becomes part of the persisted state, so a NEW
    skill result on turn 2 is APPENDED to the existing skill
    message in the checkpoint (LangGraph ``add_messages`` reducer
    semantics).

    Args:
        instance_id: The current instance id.
        user_query: The user message text — used for both the RAG
            query and the skill search query (same input drives
            both pipelines today).
        project_id: The active project id, or ``None`` when no
            project is attached.
        agent_meta: :class:`AgentMetadata` providing the
            ``context_injection`` / ``skill_injection`` feature
            flags. Duck-typed; ``getattr`` with ``False``
            default.
        manager: :class:`InstanceManager` exposing
            ``_project_repository``,
            ``_shared_meta_kv_repo``, and
            ``_skill_injection_service``.
        instance_repository: Repository exposing
            ``get_tree_root_id(parent_id)`` for tree-root
            resolution.
        parent_id: Parent instance id, or ``None`` when this is a
            tree-root instance. Mirrors ``append_context_key``.
        skill_injection_result: Optional pre-computed
            ``(injection_text, skill_ids)`` tuple from the
            messaging path. ``None`` → run the search inside
            this orchestrator.
        message_id: Identifier of the user message the skill
            search attaches to. Forwarded to
            :func:`_run_skill_search` so callers in the messaging
            path can attach the search result to the correct
            message rather than the instance. ``None`` → use
            ``instance_id`` as a stable fallback.
        project_already_injected: When ``True`` the project +
            shared_context build is skipped (no DB / RAG work) and
            only skills are emitted. Used by ``ContextSlot`` on
            every turn after the first to honour the once-per-
            instance ``project_injected`` flag. Default ``False``
            for backward-compatible first-turn callers.
        wake_source: The CURRENT dispatch's source tag (memoir phase 6,
            V2-Q1 amendment). Threaded from the dispatch site so the
            WAKE-REFRESH seam can answer "is this a scheduler wake?"
            WITHOUT reading ``instance_metadata.original_source`` (which
            is first-write-only and identifies the session's FOUNDING
            source, not the current wake). ``None`` on every path that
            does not know its source (retry, read-path rebuild, graph
            slot) — and ``None`` means "no wake-refresh block", so the
            default preserves byte-identical behaviour everywhere.

    Returns:
        ``(persistent_msgs, ephemeral_msgs)`` tuple.
        ``persistent_msgs`` carries zero-to-three tagged
        :class:`HumanMessage` instances (``[project?, shared_context?,
        skills?]``). ``ephemeral_msgs`` is always an empty list
        (architectural code retained for future use).
    """
    # Lazy imports to keep DB-touching imports out of unit-test
    # import paths where the test mocks the repos directly.
    from .context_injection import get_shared_context

    # Ambient shared-meta-KV tool gate (kv-tool-gate, 2026-12-21): the
    # agent's effective allow-list is resolved ONCE per assembly; every
    # emission site below (refresh branch + both turn-1 paths) consults
    # this local. A non-holder pays neither the block nor the DB read
    # (the fetched metadata feeds ONLY this block).
    _ambient_kv_allowed = _ambient_kv_gate(agent_meta)

    # Hybrid split — when persistent context was already injected on
    # a previous turn, skip the project + shared_context builders
    # entirely (no DB / RAG I/O) and only emit skills. This is the
    # steady-state hot path: every turn after the first for a given
    # instance pays only the skills-search cost.
    #
    # Skills have been moved into the persistent half (2026-07-29):
    # even on subsequent turns a freshly-found skill is appended to
    # the checkpoint via LangGraph's ``add_messages`` reducer, so the
    # skill block keeps growing turn-over-turn and is visible in
    # message history for debugging.
    if project_already_injected:
        # On turn 2+ the project + shared-context + auto-load blocks
        # are already checkpointed — only the per-turn BM25 skill search
        # rebuilds. Exception: a ``<meta>`` REPLACE recorded this turn
        # (``auto_load_invalidated``) may have changed the auto-load set
        # (``explicitly_replaced_ids``), so re-materialize the FILTERED
        # block under its stable id so ``add_messages`` supersedes the
        # stale one instead of leaving the replaced skill in context
        # (or, with the messaging path's RemoveMessage backstop,
        # dropping all auto-load skills for the session).
        persistent_after_inject: list[HumanMessage] = []

        # Refresh ambient KV on non-retry turns when enabled
        # (D4 composition: non-default trees always refresh;
        # default-project trees refresh only when D3 flag is ON).
        # kv-tool-gate (2026-12-21): a non-holder of the
        # ``shared_meta_kv`` category skips the fetch too — the block is
        # the only consumer of the fetched metadata.
        if _resolve_ambient_kv_fresh():
            context_key = _resolve_tree_root_id(instance_id, parent_id, instance_repository)
            kv_enabled = _resolve_kv_ambient_system_default_enabled()
            project = await asyncio.to_thread(_fetch_project_payload, project_id, manager)
            is_default = project[0] is not None and getattr(project[0], "name", None) == SYSTEM_DEFAULT_PROJECT_NAME
            if _ambient_kv_allowed and (not is_default or kv_enabled):
                kv_msg = build_shared_meta_kv_message(
                    await asyncio.to_thread(_fetch_kv_metadata, context_key, manager),
                    stable_id=_stable_id_for("shared_meta_kv", context_key=context_key),
                )
                if kv_msg is not None:
                    persistent_after_inject.append(kv_msg)

        al_msg: HumanMessage | None = None
        if auto_load_invalidated:
            al_msg = await _build_auto_load_block(
                agent_meta=agent_meta,
                instance_id=instance_id,
                project_id=project_id,
                manager=manager,
                instance_repository=instance_repository,
            )
            if al_msg is not None:
                persistent_after_inject.append(al_msg)
        skills_enabled_only = bool(getattr(agent_meta, "skill_injection", False))
        if skills_enabled_only:
            if skill_injection_result is not None:
                injection_text, _skill_ids = skill_injection_result
            else:
                injection_text, _skill_ids = await _run_skill_search(
                    user_query=user_query,
                    project_id=project_id,
                    instance_id=instance_id,
                    manager=manager,
                    message_id=message_id,
                    agent_id=getattr(agent_meta, "id", None),
                )
            skills_msg = build_skills_message(
                _dedupe_turn1_skills(injection_text, al_msg)
            )
            if skills_msg is not None:
                # Skills are now PERSISTENT (checkpointed). The pre-refactor
                # ephemeral path returned ``([], [skills_msg])`` — kept as a
                # comment here for traceability:
                #   return ([], [skills_msg])
                # Future versions may re-enable ephemeral injection with
                # explicit skill lifecycles.
                persistent_after_inject.append(skills_msg)

        # ── Memoir wake briefing (memoir P5) — PERSISTENT, every-turn gate ──
        # The seam runs on EVERY turn (this branch INCLUDED): the once-flag
        # is read fresh each assembly, so a knob enabled mid-life (or a
        # turn-1 flag-write failure) delivers on the next turn (D5.11/
        # D5.13). BUILD ONLY — the consumer writes the flag (D5.4/AM-22).
        memoir_msg = await _maybe_memoir_briefing_message(
            instance_id=instance_id,
            manager=manager,
            instance_repository=instance_repository,
        )
        if memoir_msg is not None:
            persistent_after_inject.append(memoir_msg)

        # ── Memoir WAKE-REFRESH (phase 6, T6.4 / V2-D 6.4 / V2-Q1) ────
        # A SEPARATE stamped block on a SCHEDULER wake. NO once-flag: the
        # block re-fires on every qualifying wake and the stable id
        # ``memoir_refresh:{instance_id}`` supersedes in place, so a
        # session that wakes N times carries exactly ONE current refresh.
        # Evaluated on BOTH assembly branches (the turn-1 path below).
        refresh_msg = await _maybe_memoir_refresh_message(
            instance_id=instance_id,
            manager=manager,
            instance_repository=instance_repository,
            wake_source=wake_source,
        )
        if refresh_msg is not None:
            persistent_after_inject.append(refresh_msg)

        # ── POK refresh (POK Phase 1, T6) — PERSISTENT, every-turn gate ──
        # The once-flag is read FRESH each assembly (this refresh branch
        # INCLUDED): a turn-1 store-down (no block built → no flag
        # written) delivers HERE on the next turn — the memoir-seam
        # lifecycle. BUILD ONLY — the consumer writes the flag after
        # confirming the block landed in the persistent half (AM-22).
        # Non-default projects only (the seam's inner gate).
        pok_refresh_msg = await _maybe_pok_context_message(
            instance_id=instance_id,
            project_id=project_id,
            agent_meta=agent_meta,
            manager=manager,
            instance_repository=instance_repository,
            user_query=user_query,
        )
        if pok_refresh_msg is not None:
            persistent_after_inject.append(pok_refresh_msg)

        # ── Empress_Love block (Part 2) — PERSISTENT, every-turn gate ──
        # Ari-only (the seam gates on agent_meta.id == "ari"); built
        # on demand, never-raise. Appended to the SAME list as the POK
        # refresh block above.
        empress_lovely_care_refresh_msg = await _maybe_empress_lovely_care_context_message(
            instance_id=instance_id,
            agent_meta=agent_meta,
            manager=manager,
            instance_repository=instance_repository,
            user_query=user_query,
        )
        if empress_lovely_care_refresh_msg is not None:
            persistent_after_inject.append(empress_lovely_care_refresh_msg)

        # ── JOINED-ROOM block (agent group chat P5) — PERSISTENT, every turn ──
        # The "system message = guidelines + short digest ONLY; full
        # history behind the read tool" ruling (architecture §5). The
        # stable id ``joined_room:{instance_id}`` supersedes the prior
        # block IN PLACE, so there is exactly ONE joined-room block per
        # instance and its digest is FRESH every turn (it never
        # accumulates). No block when the instance is not a room member
        # (the common case).
        joined_room_msg = await build_joined_room_context_message(
            instance_id=instance_id, manager=manager
        )
        if joined_room_msg is not None:
            persistent_after_inject.append(joined_room_msg)

        # ── SUPERSESSION opening-context (chat-bound P4a, §2.8) — the
        # POK model: the seam runs on EVERY assembly (turn-1 AND this
        # refresh branch) because the successor's first turn may be an
        # EVENT, not a user message. The once-flag is read FRESH here;
        # the CONSUMER writes it after the persistent half lands.
        supersession_msg = await _maybe_supersession_note_message(
            instance_id=instance_id,
            manager=manager,
            instance_repository=instance_repository,
        )
        if supersession_msg is not None:
            persistent_after_inject.append(supersession_msg)
        return (persistent_after_inject, [])

    persistent_msgs: list[HumanMessage] = []
    ephemeral_msgs: list[HumanMessage] = []

    context_key = _resolve_tree_root_id(instance_id, parent_id, instance_repository)

    # ── 1. Project context message (includes KV metadata) — PERSISTENT ──
    project, critical_notes, history_entries = await asyncio.to_thread(
        _fetch_project_payload, project_id, manager
    )

    # Detect the system default project. ``SYSTEM_DEFAULT_PROJECT_ID``
    # is set at startup (it is ``None`` at import time), so we read it
    # at call time via ``_constants.SYSTEM_DEFAULT_PROJECT_ID``. The
    # name-based check is a robust fallback that also works in unit
    # tests where the ID constant was never set.
    is_system_default = (
        project_id == _constants.SYSTEM_DEFAULT_PROJECT_ID
        or (
            project is not None
            and getattr(project, "name", None) == SYSTEM_DEFAULT_PROJECT_NAME
        )
    )

    # ── Ambient shared-meta-KV gate (kv-ambient-awareness-fix C2) ──
    # Pre-C2 the fetch was skipped unconditionally for system-default
    # instances ("KV metadata is only consumed by
    # build_project_context_message") — which silently dropped the
    # entire ambient KV signal for every default-project tree. The
    # gate now honors the ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED
    # kill-switch (Shape A, default ON; =0 restores the legacy
    # skip-the-DB-read behavior byte-for-byte — restart-to-flip).
    kv_ambient_enabled = _resolve_kv_ambient_system_default_enabled()

    kv_metadata: dict[str, Any] | None = None
    if _ambient_kv_allowed and (not is_system_default or kv_ambient_enabled):
        kv_metadata = await asyncio.to_thread(
            _fetch_kv_metadata, context_key, manager
        )

    if is_system_default:
        # Inject the scope guide instead of the unhelpful default-project
        # JSON dump.
        project_msg = build_project_scope_guide_message()
        persistent_msgs.append(project_msg)
        # Ambient KV block (flag-gated, default ON) — the STANDALONE
        # host (decisions.md D7), rendered only when the tree-root
        # partition is non-empty (builder returns ``None`` otherwise —
        # no empty-host noise). The scope guide above is untouched:
        # scope-guide content edits are out of scope (phase3-plan
        # Scope). Stable id ``kv:{context_key}`` = the FULL resolved
        # tree-root partition key (D3 canonical table; split-
        # extraction is a WRONG-ID hazard, S19) so a C3 refresh
        # supersedes this entry in place instead of appending.
        if kv_ambient_enabled and _ambient_kv_allowed:
            kv_msg = build_shared_meta_kv_message(
                kv_metadata,
                stable_id=_stable_id_for(
                    "shared_meta_kv", context_key=context_key
                ),
            )
            if kv_msg is not None:
                persistent_msgs.append(kv_msg)
    else:
        # Phase-2 tiered selection (critical-notes-retrieval §4.2):
        # the orchestrator pre-computes the selection here, on the
        # FIRST TURN only — the messaging path's ``project_already_injected``
        # gate (instance_messaging.py:2829-2929) ensures this block
        # never re-runs. The builder receives a pre-shaped
        # ``critical_notes`` list (pinned first, then tail, then a
        # sentinel hint drop count) so the existing
        # ``_format_critical_notes_section`` renderer emits the
        # ``(N additional notes not shown — use project_cn_list
        # for the full view)`` line when notes were dropped.
        # ``notes_pre_ordered`` (item 10 / R19 render-order contract):
        # the tiered path returns the tail in FUSION-score order —
        # the renderer must preserve it, not re-sort. The render-all
        # fallback (``pre_ordered=False``) keeps the legacy R19
        # priority/recency re-sort byte-identically.
        selected_critical_notes, notes_pre_ordered = (
            await _maybe_tiered_critical_notes(
                project_id=project_id,
                active_notes=critical_notes,
                user_query=user_query,
                instance_id=instance_id,
                manager=manager,
            )
        )
        # W4 (council fold, 2026-11-07): the builder runs the
        # section-cap re-render loop (POK §4.8 stage 2 — a
        # bounded-but-synchronous while loop over the overflow keys)
        # inside _format_project_json_section. Run it off the event
        # loop so a large/over-cap project metadata payload cannot
        # stall the agent-node async cycle; the fetch above already
        # ran via asyncio.to_thread.
        project_msg = await asyncio.to_thread(
            build_project_context_message,
            project,
            selected_critical_notes,
            history_entries,
            instance_id=instance_id,
            notes_pre_ordered=notes_pre_ordered,
            agent_id=getattr(agent_meta, "id", None),
        )
        if project_msg is not None:
            persistent_msgs.append(project_msg)
        if kv_metadata and _ambient_kv_allowed:
            kv_msg = build_shared_meta_kv_message(kv_metadata, stable_id=_stable_id_for("shared_meta_kv", context_key=context_key))
            if kv_msg is not None:
                persistent_msgs.append(kv_msg)

        # ── POK operating-knowledge block (POK Phase 1, T6) — PERSISTENT ──
        # Non-default projects only (the default-project leg is inside
        # the seam — belt-and-braces). The seam reads the once-flag
        # FRESH each assembly (a turn-1 flag-write failure delivers on
        # the next turn); the flag is WRITTEN by the consumer
        # (instance_messaging.py) after the persistent half is
        # confirmed to carry the block (AM-22 discipline). Stable id
        # ``pok:{project_id}``. The audience filter + per-view
        # admission live in pok_injection (ER-1.2 — filter FIRST, then
        # the pinned ∪ family semantics WITHIN the visible set).
        pok_msg = await _maybe_pok_context_message(
            instance_id=instance_id,
            project_id=project_id,
            agent_meta=agent_meta,
            manager=manager,
            instance_repository=instance_repository,
            user_query=user_query,
        )
        if pok_msg is not None:
            persistent_msgs.append(pok_msg)

    # ── Empress_Love block (Part 2) — PERSISTENT, TOP LEVEL ──
    # Ari-only (the seam gates on agent_meta.id == "ari"); built on
    # demand, never-raise. Runs for EVERY project (default and
    # non-default) on turn 1 — NOT project-gated (Ari is unscoped).
    # Appended to persistent_msgs after the project/scope-guide block.
    empress_lovely_care_msg = await _maybe_empress_lovely_care_context_message(
        instance_id=instance_id,
        agent_meta=agent_meta,
        manager=manager,
        instance_repository=instance_repository,
        user_query=user_query,
    )
    if empress_lovely_care_msg is not None:
        persistent_msgs.append(empress_lovely_care_msg)

    # ── 2. Shared context (RAG) message — PERSISTENT ──
    # Gate the entire RAG path on ``context_injection.heuristic_match_shared_md_files``
    # so the filesystem read + message build only runs when the agent
    # explicitly opts in. Project + metadata messages above are
    # always built.
    ci = getattr(agent_meta, "context_injection", None)
    heuristic_enabled = bool(
        ci and getattr(ci, "heuristic_match_shared_md_files", False)
    )
    rag_text: str | None = None
    if heuristic_enabled:
        # The RAG call is sync (filesystem + slug token overlap) —
        # wrap in ``asyncio.to_thread`` per ADR-12 so the agent-
        # node async loop doesn't block on disk I/O.
        try:
            rag_text = await asyncio.to_thread(
                get_shared_context,
                context_key,
                user_query,
                "internal",
                project_id=project_id,
            )
        except Exception as exc:
            logger.warning(
                f"[ContextMessages] get_shared_context failed for "
                f"{context_key}: {exc}"
            )
            rag_text = None

        shared_msg = build_shared_context_message(rag_text)
        if shared_msg is not None:
            persistent_msgs.append(shared_msg)

    # ── 3. Auto-load skills message — PERSISTENT (once-per-instance + REPLACE-rebuild) ─
    # Always-on ``auto_load=True`` skills (e.g. ``developer`` /
    # ``dev-strategy``). Unlike the BM25 skills block below, this is NOT
    # driven by message relevance — it is the foundational skill set the
    # agent must see on every task. Independent of the ``skill_injection``
    # boolean so an agent without per-turn search still gets its
    # always-on planning/strategy skill.
    #
    # Build + checkpoint contract: built on the first turn (when
    # ``project_already_injected`` is False) AND rebuilt — filtered by
    # ``explicitly_replaced_ids`` — on a ``<meta>``-REPLACE turn where
    # the messaging path sets ``auto_load_invalidated`` (see the
    # ``project_already_injected`` early-return above). The resulting
    # HumanMessage is prepended to ``graph_input`` by the messaging path
    # and lives in ``state['messages']`` from then on via LangGraph's
    # ``add_messages`` reducer — subsequent turns read it from the
    # checkpoint for free. The stable id (``auto_load:{iid}:{aid}``)
    # means a filtered rebuild SUPERSEDES the stale block instead of
    # appending (and lets the messaging path safely ``RemoveMessage``
    # the old one when the filtered result is empty).
    #
    # The orchestrator itself performs NO metadata writes (the
    # ``last_injected_skill_ids`` dedup-merge is deferred to the
    # messaging path via the ``auto_load_skill_ids`` additional_kwargs),
    # so the ``GET /messages`` read path that also calls this function
    # is structurally read-only.
    if not project_already_injected:
        # First turn: build + checkpoint the auto-load block. (On turn 2+
        # the gate above short-circuits; a REPLACE-invalidation rebuild is
        # handled in the ``project_already_injected`` branch via
        # ``auto_load_invalidated``.)
        al_msg = await _build_auto_load_block(
            agent_meta=agent_meta,
            instance_id=instance_id,
            project_id=project_id,
            manager=manager,
            instance_repository=instance_repository,
        )
        if al_msg is not None:
            persistent_msgs.append(al_msg)

        # ── 3.5. Blueprint message — PERSISTENT (once-per-instance, opt-out) ──
        # Project Blueprint: matched architectural knowledge injected once
        # on the first user turn. Gated by:
        #   (a) project_already_injected must be False (once-per-instance)
        #   (b) project must have opted in (default: false = no injection).
        #       The per-project opt-in lives in ``project_metadata_records``
        #       under ``BLUEPRINT_ACTIVE_METADATA_KEY``; absent = inactive.
        #   (c) blueprint_inactive must be False (opt-out via meta.json)
        #   (d) manager._blueprint_matcher must exist (graceful skip if absent)
        # matcher.match() is async — await DIRECTLY (assemble_context_messages
        # is already async). Do NOT wrap in asyncio.to_thread(asyncio.run(...)).
        #
        # ``get_metadata`` is sync SQLAlchemy — wrap in ``asyncio.to_thread``
        # per ADR-12 so we don't block the agent-node loop on a disk read.
        # A metadata lookup failure must NOT abort the whole context
        # assembly, so we swallow the exception and treat the project as
        # inactive (the safer default).
        project_blueprint_active = False
        project_repo_for_meta = getattr(manager, "_project_repository", None)
        if project_repo_for_meta is not None and project_id:
            try:
                val = await asyncio.to_thread(
                    project_repo_for_meta.get_metadata,
                    project_id,
                    BLUEPRINT_ACTIVE_METADATA_KEY,
                )
                project_blueprint_active = bool(val)
            except Exception:
                project_blueprint_active = False
        blueprint_inactive = bool(getattr(agent_meta, "blueprint_inactive", False))
        if project_blueprint_active and not blueprint_inactive:
            try:
                matcher = getattr(manager, "_blueprint_matcher", None)
                if matcher is None:
                    matched = []
                else:
                    matched = await matcher.match(
                        project_id=project_id,
                        query=user_query,
                    )
            except Exception as exc:
                logger.warning(
                    f"[ContextMessages] Blueprint matching failed for "
                    f"project {project_id}: {exc}"
                )
                matched = []

            if matched:
                # The blueprint block is a CONTEXT block, not the turn: a
                # render failure must OMIT the block, never crash the turn.
                try:
                    blueprint_text = _build_blueprint_block_text(
                        matched, agent_meta=agent_meta, user_query=user_query
                    )
                    persistent_msgs.append(
                        _make_context_message(
                            CONTEXT_KIND_BLUEPRINT,
                            "Project Blueprint",
                            blueprint_text,
                        )
                    )
                except Exception as exc:  # noqa: BLE001 — omit, never crash
                    # The ONE error log and the ONE failure counter for this
                    # path live here (the inner renderer only re-raises).
                    _count_scope_rule("full_block_render_failed")
                    logger.error(
                        "[ContextMessages] Blueprint block render failed (%s); "
                        "omitting the blueprint block",
                        type(exc).__name__,
                    )

        # ── 3.7. Snapshot digest (warm-start) — PERSISTENT (once-per-instance) ──
        # Agent Snapshot v1 (PR4 read seam): on TURN 1, if the spawn
        # tool stamped ``instance_metadata["snapshot_digest"]``
        # (Wave 2b write path — atomic ``set_metadata_many``), render
        # it into a ``[SYSTEM CONTEXT: Agent Snapshot Digest]``
        # block. Escape FIRST, then the D6 ~25k-token hard ceiling
        # (strictly counted, tail-truncate with a snapshot_search
        # hint — truncate, never skip). Stable id
        # ``snapshot_digest:{instance_id}`` so a re-spawn supersedes
        # in place. The hoisted bucket (``context_kind``-keyed) makes
        # the block survive every later compaction verbatim — zero
        # compaction changes.
        snap_digest_msg = await _build_snapshot_digest_message(
            instance_id=instance_id, manager=manager
        )
        if snap_digest_msg is not None:
            persistent_msgs.append(snap_digest_msg)

    # ── 4. Skills message — PERSISTENT (2026-07-29 refactor) ─────────────
    # Ephemeral skill injection is currently disabled. Skills are
    # persistent (checkpointed) for debugging and improvement. The
    # skill ``HumanMessage`` produced here is prepended to
    # ``graph_input`` by the messaging path so LangGraph's
    # ``add_messages`` reducer appends it to ``state['messages']``
    # alongside the user message — every subsequent turn then reads
    # the skill from the checkpoint via ``list(messages)``, no
    # per-turn rebuild required.
    #
    # Skill injection remains opt-in via the ``skill_injection``
    # boolean — there is no mode gate, so this flag is the sole
    # switch controlling per-turn skill injection.
    #
    # Per-turn freshness is preserved by re-running the BM25 / embedding
    # search on every orchestrator call (not by re-injecting into the
    # LLM-bound ``full_messages``): a new skill result is appended to
    # the checkpoint as a fresh ``HumanMessage``, leaving earlier
    # entries untouched.
    #
    # Future versions may re-enable ephemeral injection with explicit
    # skill lifecycles — see the partition rule in the module docstring
    # and the docstring of :func:`assemble_context_messages`.
    skills_enabled = bool(getattr(agent_meta, "skill_injection", False))
    if skills_enabled:
        if skill_injection_result is not None:
            injection_text, _skill_ids = skill_injection_result
        else:
            injection_text, _skill_ids = await _run_skill_search(
                user_query=user_query,
                project_id=project_id,
                instance_id=instance_id,
                manager=manager,
                message_id=message_id,
                agent_id=getattr(agent_meta, "id", None),
            )

        skills_msg = build_skills_message(
            _dedupe_turn1_skills(injection_text, al_msg)
        )
        if skills_msg is not None:
            # Skills are now PERSISTENT (checkpointed) — prepended to
            # ``graph_input`` by the messaging path, not re-injected
            # into the local ``full_messages`` by ``agent_node``.
            # The pre-refactor ephemeral append is preserved as a
            # comment for traceability:
            #   ephemeral_msgs.append(skills_msg)
            persistent_msgs.append(skills_msg)

    # ── 5. Memoir wake briefing (memoir P5) — PERSISTENT, every-turn gate ──
    # OUTSIDE the ``project_already_injected`` gate deliberately: the
    # seam runs on EVERY turn, the once-flag is read fresh each
    # assembly (revive-safe), and the ari identity comes from the SAME
    # off-loop instance read that fetches the flag (D5.5 — ONE read,
    # two consumers). BUILD ONLY — the once-flag is written by the
    # CONSUMER (``instance_messaging.py``) after it CONFIRMS the
    # returned persistent half carries the block (D5.4/AM-22): the
    # graph path discards this half, and a builder-written flag would
    # consume the flag on a thrown-away block (the permanent,
    # silent briefing loss).
    memoir_msg = await _maybe_memoir_briefing_message(
        instance_id=instance_id,
        manager=manager,
        instance_repository=instance_repository,
    )
    if memoir_msg is not None:
        persistent_msgs.append(memoir_msg)

    # ── 6. Memoir WAKE-REFRESH (phase 6, T6.4 / V2-D 6.4 / V2-Q1) ──────
    # The SAME seam as the refresh branch above, evaluated on the TURN-1
    # path too (a wake can be the session's first dispatch). Gated on the
    # threaded ``wake_source == "scheduler"`` inside the builder — this
    # call is a NO-OP for every non-scheduler assembly.
    refresh_msg = await _maybe_memoir_refresh_message(
        instance_id=instance_id,
        manager=manager,
        instance_repository=instance_repository,
        wake_source=wake_source,
    )
    if refresh_msg is not None:
        persistent_msgs.append(refresh_msg)

    # ── 7. JOINED-ROOM block (agent group chat P5) — every turn ──────────
    # The turn-1 path emits it too (the guidelines + the member's own
    # name must be in the FIRST system message a joined member sees —
    # that is the whole point of the "system message = guidelines +
    # short digest" ruling). The stable id supersedes the prior block
    # in place, so there is exactly ONE joined-room block per instance.
    joined_room_msg = await build_joined_room_context_message(
        instance_id=instance_id, manager=manager
    )
    if joined_room_msg is not None:
        persistent_msgs.append(joined_room_msg)

    # ── 8. SUPERSESSION opening-context (chat-bound P4a, plan §2.8) ──
    # The successor's first turn carries a typed ``[SYSTEM CONTEXT:
    # Superseded Predecessor]`` block naming the predecessor, its former
    # status, the detached/released arms and the binding key — ZERO
    # extra LLM calls (D9 holds). The seam runs on EVERY assembly (this
    # turn-1 path AND the refresh branch above); whichever turn comes
    # first delivers the line. BUILD ONLY — the consumer writes the
    # once-flag after the persistent half is confirmed to carry it.
    supersession_msg = await _maybe_supersession_note_message(
        instance_id=instance_id,
        manager=manager,
        instance_repository=instance_repository,
    )
    if supersession_msg is not None:
        persistent_msgs.append(supersession_msg)

    return (persistent_msgs, ephemeral_msgs)


__all__ = [
    # Module constants
    "CONTEXT_PREFIX",
    "CONTEXT_SUFFIX",
    "CONTEXT_KIND_PROJECT",
    "CONTEXT_KIND_SHARED_CONTEXT",
    "CONTEXT_KIND_AUTO_LOAD_SKILLS",
    "CONTEXT_KIND_SKILLS",
    "CONTEXT_KIND_TASK_CONTEXT",
    "CONTEXT_KIND_BLUEPRINT",
    "CONTEXT_KIND_PROJECT_SCOPE_GUIDE",
    "CONTEXT_KIND_SHARED_META_KV",
    "CONTEXT_KIND_SUPERSESSION_NOTE",
    "SUPERSESSION_NOTE_BLOCK_TITLE",
    "SUPERSESSION_NOTE_FLAG",
    "CONTEXT_KIND_SNAPSHOT_DIGEST",
    "CONTEXT_KIND_MEMOIR",
    "CONTEXT_KIND_MEMOIR_REFRESH",
    "MEMOIR_REFRESH_BLOCK_TITLE",
    "MEMOIR_REFRESH_SOURCE",
    "CONTEXT_KIND_POK",
    "CONTEXT_KIND_EMPRESS_LOVELY_CARE",
    "EMPRESS_LOVELY_CARE_TITLE",
    "EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES",
    # Agent group chat P5 — the joined-room block
    "CONTEXT_KIND_JOINED_ROOM",
    "ROOM_GUIDELINES_TEXT",
    "ROOM_DIGEST_MAX_CHARS",
    "ROOM_BLOCK_MAX_CHARS",
    "ROOM_ROSTER_MAX_CHARS",
    "ROOM_DIGEST_LAST_N",
    "ROOM_DIGEST_LINE_MAX_CHARS",
    "build_joined_room_context_message",
    "POK_INJECTION_FLAG",
    "SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS",
    # Pure builder functions
    "build_project_context_message",
    "build_project_scope_guide_message",
    "build_shared_meta_kv_message",
    "build_shared_context_message",
    "build_auto_load_skills_message",
    "auto_load_skills_message_id",
    "build_skills_message",
    "build_pok_context_message",
    "build_empress_lovely_care_context_message",
    # Snapshot digest seam (PR4 — read/consume side)
    "render_snapshot_digest_body",
    "cap_snapshot_digest_for_injection",
    # Shared helpers
    "escape_for_context_block",
    # Phase 0 quick-win switches
    "blueprint_progressive_enabled",
    "metadata_absolute_cap_enabled",
    # Ambient Shared-Meta-KV tool gate (kv-tool-gate)
    "ambient_kv_tool_held",
    "kv_ambient_require_tool_enabled",
    "kb_block_require_tool_enabled",
    # Phase 1a switch
    "blueprint_scope_trim_enabled",
    # Phase 1a M4 — per-rule fail-open counters
    "blueprint_scope_rule_counts",
    # P6 — the auto-load DROP ledger (F4): a row the auto-load render
    # boundary refused to deliver is observable, never silent.
    "AUTO_LOAD_DROPPED_TOTAL",
    "AUTO_LOAD_DROP_REASON_REFUSED",
    "AUTO_LOAD_DROP_REASON_NO_BODY",
    "AUTO_LOAD_DROP_REASON_NO_REPO",
    "get_auto_load_dropped_total",
    "get_auto_load_dropped_by_reason",
    "reset_auto_load_dropped_total",
    # Async orchestrator
    "assemble_context_messages",
]
